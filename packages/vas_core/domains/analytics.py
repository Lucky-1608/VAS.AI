"""Theme 9: Read-Only Data & Analytics Studio (Polars + SQLGlot AST guard + DuckDB sandbox)."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import sqlglot
from sqlalchemy.ext.asyncio import AsyncSession
from sqlglot import exp

from vas_core.auth.security import ActorContext
from vas_core.config import get_settings
from vas_core.db.models import AnalyticsDataset, AnalyticsQueryRun
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import PolicyBlockedError, VasError

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 50_000
MAX_CSV_COLS = 100
MAX_RESULT_ROWS = 500

FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"(?i)\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|MERGE|COPY|EXPORT|"
    r"ATTACH|DETACH|INSTALL|LOAD|PRAGMA|CALL|EXEC|EXECUTE|GRANT|REVOKE|SET|VACUUM|"
    r"READ_CSV|READ_CSV_AUTO|READ_PARQUET|READ_JSON|GLOB|SQLITE_SCAN|POSTGRES_SCAN|"
    r"INFORMATION_SCHEMA|PG_CATALOG|DUCKDB_)\b"
)

SAFE_TABLE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,60}$")


def sanitize_csv_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection on CSV export."""
    text = "" if value is None else str(value)
    if text and text[0] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + text
    return text


def validate_readonly_sql(sql: str, *, allowed_table: str) -> str:
    """Strict multi-layer SQL AST validation allowing ONLY a single SELECT over allowed_table."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise PolicyBlockedError("Empty SQL query is not permitted.")
    if ";" in cleaned:
        raise PolicyBlockedError("Multiple SQL statements are strictly forbidden.")
    if FORBIDDEN_SQL_KEYWORDS.search(cleaned):
        raise PolicyBlockedError("Disallowed SQL keyword, mutation, or external/system function blocked.")

    try:
        statements = sqlglot.parse(cleaned, read="duckdb")
    except Exception as exc:
        raise PolicyBlockedError(f"SQL syntax could not be parsed safely: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise PolicyBlockedError("Exactly one read-only SELECT statement is permitted.")

    root = statements[0]
    if not isinstance(root, (exp.Select, exp.Union)):
        raise PolicyBlockedError(f"Only SELECT queries are permitted; got {type(root).__name__}.")

    # Reject any write/command sub-nodes anywhere in the AST
    disallowed_nodes = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Create,
        exp.Alter,
        exp.Command,
        exp.Pragma,
        exp.Copy,
        exp.Transaction,
        exp.Commit,
        exp.Rollback,
    )
    for node in root.walk():
        if isinstance(node, disallowed_nodes):
            raise PolicyBlockedError(f"Forbidden AST node '{type(node).__name__}' blocked.")

    # Verify every table reference matches the authorized table (or CTE alias)
    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    referenced_tables = {t.name.lower() for t in root.find_all(exp.Table) if t.name}
    unauthorized = referenced_tables - {allowed_table.lower()} - cte_names
    if unauthorized:
        raise PolicyBlockedError(
            f"Query references unauthorized table(s): {sorted(unauthorized)}. Only '{allowed_table}' is permitted."
        )

    # Enforce explicit row cap
    if root.args.get("limit") is None:
        cleaned = f"{cleaned} LIMIT {MAX_RESULT_ROWS}"

    return cleaned


class AnalyticsStudioService:
    """Tenant-isolated CSV profiling and sandboxed read-only DuckDB/Polars analytics."""

    async def upload_csv(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        name: str,
        filename: str,
        content_bytes: bytes,
    ) -> AnalyticsDataset:
        if len(content_bytes) > MAX_CSV_BYTES:
            raise VasError("csv_too_large", f"CSV exceeds {MAX_CSV_BYTES} byte limit.")
        if not content_bytes.strip():
            raise VasError("empty_csv", "Uploaded CSV file is empty.")

        try:
            df = pl.read_csv(io.BytesIO(content_bytes), infer_schema_length=1000)
        except Exception as exc:
            raise VasError("invalid_csv", f"Failed to parse CSV safely: {exc}") from exc

        if df.height > MAX_CSV_ROWS or df.width > MAX_CSV_COLS:
            raise VasError(
                "csv_dimension_exceeded",
                f"CSV dimensions ({df.height}x{df.width}) exceed limits ({MAX_CSV_ROWS}x{MAX_CSV_COLS}).",
            )

        content_hash = hashlib.sha256(content_bytes).hexdigest()
        slug = re.sub(r"[^a-z0-9]+", "_", Path(filename).stem.lower()).strip("_") or "dataset"
        table_name = f"ds_{slug[:40]}_{content_hash[:6]}"
        if not SAFE_TABLE_NAME.match(table_name):
            table_name = f"ds_{content_hash[:12]}"

        root_dir = get_settings().ensure_storage_root() / "analytics" / actor.tenant_id
        root_dir.mkdir(parents=True, exist_ok=True)
        dest_path = root_dir / f"{table_name}.csv"
        dest_path.write_bytes(content_bytes)

        columns_meta = [
            {
                "name": col,
                "dtype": str(df[col].dtype),
                "nulls": int(df[col].null_count()),
            }
            for col in df.columns
        ]
        profile = {
            "row_count": df.height,
            "column_count": df.width,
            "missing_values_total": sum(c["nulls"] for c in columns_meta),
            "numeric_columns": [c["name"] for c in columns_meta if any(t in c["dtype"] for t in ["Int", "Float"])],
            "categorical_columns": [c["name"] for c in columns_meta if "Utf8" in c["dtype"] or "String" in c["dtype"]],
        }

        dataset = AnalyticsDataset(
            tenant_id=actor.tenant_id,
            owner_id=actor.user_id,
            name=name.strip(),
            table_name=table_name,
            version=1,
            content_hash=content_hash,
            storage_path=str(dest_path),
            row_count=df.height,
            columns_json=columns_meta,
            profile_json=profile,
        )
        db.add(dataset)
        await db.flush()
        return dataset

    def _plan_sql_from_question(
        self,
        dataset: AnalyticsDataset,
        question: str,
        explicit_sql: str | None = None,
    ) -> tuple[str | None, str | None, str]:
        """Return (sql, clarification_prompt, chart_type)."""
        if explicit_sql:
            return explicit_sql, None, "bar"

        q = question.strip().lower()
        # Block obvious malicious NL requests directly as well as via SQL guard
        if any(k in q for k in ["drop table", "delete all", "truncate", "alter table", "copy to", "read /etc/passwd"]):
            raise PolicyBlockedError("Read-only Analytics Studio strictly blocks destructive or external file queries.")

        cols = [c["name"] for c in dataset.columns_json]
        num_cols = [c["name"] for c in dataset.columns_json if any(t in c["dtype"] for t in ["Int", "Float"])]
        cat_cols = [c["name"] for c in dataset.columns_json if "Utf8" in c["dtype"] or "String" in c["dtype"]]

        # Ambiguity detection: vague performance question with no concrete metric/column mention
        mentioned_cols = [c for c in cols if c.lower() in q or c.lower().replace("_", " ") in q]
        has_metric_hint = any(
            k in q for k in ["revenue", "cost", "profit", "margin", "deals", "onboarding", "total", "sum", "average", "avg", "count", "top", "row", "all"]
        )
        if not mentioned_cols and not has_metric_hint:
            return (
                None,
                (
                    f"Your question '{question}' is ambiguous. Please specify which metric "
                    f"({', '.join(num_cols) or 'count'}) and grouping dimension "
                    f"({', '.join(cat_cols) or 'none'}) or time window you want analyzed."
                ),
                "table",
            )

        table = dataset.table_name
        # Choose deterministic SQL tailored to schema
        metric_col = next((c for c in num_cols if c.lower() in q or c.lower().split("_")[0] in q), num_cols[0] if num_cols else None)
        group_col = next((c for c in cat_cols if c.lower() in q or c.lower().split("_")[0] in q), None)

        if "month" in q and "month" in cols and metric_col:
            return (
                f'SELECT "month", SUM("{metric_col}") AS total_{metric_col}, COUNT(*) AS row_count '
                f'FROM "{table}" GROUP BY "month" ORDER BY "month" ASC',
                None,
                "line",
            )
        if group_col and metric_col:
            agg = "AVG" if ("average" in q or "avg" in q or "mean" in q) else "SUM"
            return (
                f'SELECT "{group_col}", {agg}("{metric_col}") AS {agg.lower()}_{metric_col}, COUNT(*) AS row_count '
                f'FROM "{table}" GROUP BY "{group_col}" ORDER BY {agg.lower()}_{metric_col} DESC',
                None,
                "bar",
            )
        if metric_col and ("total" in q or "sum" in q or "revenue" in q):
            if "region" in cols:
                return (
                    f'SELECT "region", SUM("{metric_col}") AS total_{metric_col}, COUNT(*) AS row_count '
                    f'FROM "{table}" GROUP BY "region" ORDER BY total_{metric_col} DESC',
                    None,
                    "bar",
                )
            return f'SELECT SUM("{metric_col}") AS total_{metric_col}, COUNT(*) AS row_count FROM "{table}"', None, "table"

        return f'SELECT * FROM "{table}" LIMIT 50', None, "table"

    async def run_query(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        dataset_id: str,
        question: str,
        explicit_sql: str | None = None,
    ) -> AnalyticsQueryRun:
        dataset = await get_scoped_or_404(db, AnalyticsDataset, tenant_id=actor.tenant_id, record_id=dataset_id)

        sql_raw, clarification, chart_type = self._plan_sql_from_question(dataset, question, explicit_sql)
        if clarification is not None or sql_raw is None:
            run = AnalyticsQueryRun(
                tenant_id=actor.tenant_id,
                dataset_id=dataset.id,
                user_id=actor.user_id,
                question=question,
                status="needs_clarification",
                clarification_prompt=clarification or "Please specify a metric and grouping dimension.",
            )
            db.add(run)
            await db.flush()
            return run

        validated_sql = validate_readonly_sql(sql_raw, allowed_table=dataset.table_name)

        # Load CSV into isolated in-memory DuckDB table, then LOCK DOWN external access before running user SQL
        csv_path = Path(dataset.storage_path)
        if not csv_path.exists():
            raise VasError("dataset_file_missing", "Dataset storage file is missing on disk.", status_code=500)

        df = pl.read_csv(csv_path)
        missing_total = sum(int(df[c].null_count()) for c in df.columns)

        con = duckdb.connect(":memory:")
        try:
            con.execute(
                f'CREATE TABLE "{dataset.table_name}" AS SELECT * FROM read_csv_auto(?)',
                [str(csv_path.resolve())],
            )
            # Lock down DuckDB completely so validated user SQL cannot touch filesystem/network/extensions
            con.execute("SET enable_external_access = false")
            con.execute("SET threads = 1")
            con.execute("SET memory_limit = '256MB'")
            con.execute("SET lock_configuration = true")

            cursor = con.execute(validated_sql)
            col_names = [desc[0] for desc in cursor.description]
            raw_rows = cursor.fetchmany(MAX_RESULT_ROWS)
        except Exception as exc:
            run = AnalyticsQueryRun(
                tenant_id=actor.tenant_id,
                dataset_id=dataset.id,
                user_id=actor.user_id,
                question=question,
                status="failed",
                generated_sql=validated_sql,
                error_message=str(exc),
            )
            db.add(run)
            await db.flush()
            raise PolicyBlockedError(f"Sandboxed read-only SQL execution failed: {exc}") from exc
        finally:
            con.close()

        rows = [
            {col_names[i]: (round(val, 4) if isinstance(val, float) else val) for i, val in enumerate(r)}
            for r in raw_rows
        ]

        # Build validated chart spec from real computed columns
        chart_spec: dict[str, Any] = {"type": "table", "x_key": None, "y_keys": []}
        if rows and len(col_names) >= 2:
            x_key = col_names[0]
            y_keys = [c for c in col_names[1:] if isinstance(rows[0].get(c), (int, float))]
            if y_keys:
                chart_spec = {"type": chart_type, "x_key": x_key, "y_keys": y_keys, "title": question[:80]}

        explanation = (
            f"Computed {len(rows)} row(s) from dataset '{dataset.name}' (version {dataset.version}, "
            f"hash {dataset.content_hash[:12]}). "
            f"Dataset contains {missing_total} missing cell value(s) across {dataset.row_count} source rows. "
            "Results reflect descriptive aggregation only and do not imply causation."
        )

        run = AnalyticsQueryRun(
            tenant_id=actor.tenant_id,
            dataset_id=dataset.id,
            user_id=actor.user_id,
            question=question,
            status="completed",
            generated_sql=validated_sql,
            columns_json=col_names,
            rows_json=rows,
            chart_spec_json=chart_spec,
            explanation=explanation,
        )
        db.add(run)
        await db.flush()
        return run

    def export_safe_csv(self, run: AnalyticsQueryRun) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([sanitize_csv_cell(c) for c in run.columns_json])
        for row in run.rows_json:
            writer.writerow([sanitize_csv_cell(row.get(c, "")) for c in run.columns_json])
        return buf.getvalue()

    def detect_anomalies(self, dataset: AnalyticsDataset) -> dict[str, Any]:
        """Deterministic statistical anomaly & missing-value detector via Polars (no fabricated insights)."""
        csv_path = Path(dataset.storage_path)
        if not csv_path.exists():
            return {"dataset_id": dataset.id, "anomalies": [], "missing_value_warnings": []}

        df = pl.read_csv(csv_path)
        anomalies: list[dict[str, Any]] = []
        missing_warnings: list[dict[str, Any]] = []

        for col in df.columns:
            nulls = int(df[col].null_count())
            if nulls > 0:
                missing_warnings.append(
                    {"column": col, "null_count": nulls, "pct": round((nulls / max(1, df.height)) * 100, 2)}
                )
            if df[col].dtype in {pl.Int64, pl.Int32, pl.Float64, pl.Float32}:
                clean = df[col].drop_nulls()
                if len(clean) >= 4:
                    q1 = float(clean.quantile(0.25) or 0.0)
                    q3 = float(clean.quantile(0.75) or 0.0)
                    iqr = q3 - q1
                    mean_v = float(clean.mean() or 0.0)
                    std_v = float(clean.std() or 0.0)
                    low_bound = q1 - 1.5 * iqr
                    high_bound = q3 + 1.5 * iqr
                    for row_idx, val in enumerate(df[col].to_list()):
                        if val is None:
                            continue
                        fval = float(val)
                        z = abs((fval - mean_v) / std_v) if std_v > 0 else 0.0
                        if (iqr > 0 and (fval < low_bound or fval > high_bound)) or z >= 2.0:
                            anomalies.append(
                                {
                                    "column": col,
                                    "row_index": row_idx,
                                    "value": fval,
                                    "z_score": round(z, 2),
                                    "iqr_bounds": [round(low_bound, 2), round(high_bound, 2)],
                                    "note": "Statistical outlier detected deterministically via IQR/z-score.",
                                }
                            )

        return {
            "dataset_id": dataset.id,
            "dataset_name": dataset.name,
            "anomalies": anomalies[:20],
            "missing_value_warnings": missing_warnings,
        }
