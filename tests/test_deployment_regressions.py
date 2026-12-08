"""Deployment regressions: durable migration history, provider URLs, and API examples."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from vas_core.db.base import Base, normalize_database_url

from tests.conftest import login_headers

ROOT = Path(__file__).resolve().parents[1]
HEAD = "0003_plan_provenance"


def migrate(database: Path, *arguments: str) -> None:
    env = {
        **os.environ,
        "VAS_ENV": "test",
        "VAS_DATABASE_URL": f"sqlite+aiosqlite:///{database}",
        "VAS_ALLOW_SEED_USERS": "false",
        "VAS_PRIMARY_PROVIDER": "fake",
    }
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", *arguments],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
def test_provider_database_url_preserves_credentials_and_components(scheme):
    original = sa.engine.make_url(
        f"{scheme}://vas:p%40ss%2Fword%3A%25@[2001:db8::1]:6543/vas-db"
        "?ssl=require&application_name=vas%20worker&search_path=one&search_path=two"
    )
    normalized = normalize_database_url(original)
    assert normalized.drivername == "postgresql+asyncpg"
    assert normalized.set(drivername=original.drivername) == original
    assert normalized.password == "p@ss/word:%"
    assert normalized.query["search_path"] == ("one", "two")


@pytest.mark.parametrize(
    "url", ["sqlite+aiosqlite:///./data/test.db", "postgresql+psycopg://vas:test@localhost/vas"]
)
def test_explicit_database_drivers_remain_unchanged(url):
    assert normalize_database_url(url) == sa.engine.make_url(url)


def test_fresh_migration_schema_matches_models_and_repeated_upgrade_is_safe(tmp_path):
    database = tmp_path / "fresh.db"
    migrate(database, "upgrade", "head")
    migrate(database, "upgrade", "head")
    engine = sa.create_engine(f"sqlite:///{database}")
    try:
        with engine.connect() as connection:
            assert connection.scalar(sa.text("SELECT version_num FROM alembic_version")) == HEAD
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "already_present", [(), ("is_guest",), ("expires_at",), ("is_guest", "expires_at")]
)
def test_legacy_initial_revision_upgrade_preserves_users_and_guest_fields(
    tmp_path, already_present
):
    database = tmp_path / "legacy.db"
    migrate(database, "upgrade", "0001_initial_schema")
    with sqlite3.connect(database) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
        assert {"is_guest", "expires_at"}.isdisjoint(columns)
        connection.execute(
            "INSERT INTO tenants (id, slug, name, is_demo, created_at, updated_at) "
            "VALUES ('tenant-before', 'tenant-before', 'Existing tenant', 0, "
            "'2026-01-01', '2026-01-01')"
        )
        connection.execute(
            "INSERT INTO users (id, tenant_id, email, display_name, password_hash, role, "
            "timezone, is_active, proactive_enabled, memory_enabled, quiet_hours_start, "
            "quiet_hours_end, created_at, updated_at) VALUES ('user-before', 'tenant-before', "
            "'existing@example.test', 'Existing user', 'unchanged-hash', 'member', 'UTC', "
            "1, 0, 1, 22, 7, '2026-01-01', '2026-01-01')"
        )
        if "is_guest" in already_present:
            connection.execute("ALTER TABLE users ADD COLUMN is_guest BOOLEAN NOT NULL DEFAULT 0")
            connection.execute("UPDATE users SET is_guest = 1")
        if "expires_at" in already_present:
            connection.execute("ALTER TABLE users ADD COLUMN expires_at DATETIME")
            connection.execute("UPDATE users SET expires_at = '2027-01-01 00:00:00'")
    migrate(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (HEAD,)
        row = connection.execute(
            "SELECT id, email, password_hash, is_guest, expires_at FROM users"
        ).fetchone()
        assert row == (
            "user-before",
            "existing@example.test",
            "unchanged-hash",
            int("is_guest" in already_present),
            "2027-01-01 00:00:00" if "expires_at" in already_present else None,
        )


def test_migration_accepts_unversioned_database_created_by_previous_startup(tmp_path):
    database = tmp_path / "unversioned.db"
    engine = sa.create_engine(f"sqlite:///{database}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            Base.metadata.tables["tenants"]
            .insert()
            .values(
                id="keep-tenant",
                slug="keep-tenant",
                name="Existing startup database",
                is_demo=False,
            )
        )
        connection.execute(
            Base.metadata.tables["users"]
            .insert()
            .values(
                id="keep-user",
                tenant_id="keep-tenant",
                email="kept@example.test",
                display_name="Existing guest",
                password_hash="kept-hash",
                is_guest=True,
            )
        )
    engine.dispose()
    migrate(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT id, password_hash, is_guest FROM users").fetchall() == [
            ("keep-user", "kept-hash", 1)
        ]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (HEAD,)


@pytest.mark.parametrize("already_present", [False, True])
def test_plan_provenance_migration_preserves_existing_plan_and_initializes_unknown_source(
    tmp_path, already_present
):
    database = tmp_path / "plan-provenance.db"
    migrate(database, "upgrade", "0002_guest_session_fields")
    engine = sa.create_engine(f"sqlite:///{database}")
    try:
        with engine.begin() as connection:
            connection.execute(
                Base.metadata.tables["tenants"]
                .insert()
                .values(id="plan-tenant", slug="plan-tenant", name="Plan tenant", is_demo=False)
            )
            connection.execute(
                Base.metadata.tables["users"]
                .insert()
                .values(
                    id="plan-user",
                    tenant_id="plan-tenant",
                    email="plan@example.test",
                    display_name="Plan user",
                    password_hash="unchanged-hash",
                )
            )
            connection.execute(
                Base.metadata.tables["goals"]
                .insert()
                .values(
                    id="plan-goal",
                    tenant_id="plan-tenant",
                    user_id="plan-user",
                    title="Existing goal",
                    prompt="Preserve this plan",
                )
            )
            connection.execute(
                sa.text(
                    "INSERT INTO plan_versions (id, tenant_id, goal_id, version, created_by, summary, "
                    "steps_json, clarifications_needed, is_approved_to_run, created_at, updated_at) "
                    "VALUES ('old-plan', 'plan-tenant', 'plan-goal', 1, 'plan-user', 'Keep this plan', "
                    "'[]', '[]', 0, '2026-01-01', '2026-01-01')"
                )
            )
            if already_present:
                connection.execute(
                    sa.text(
                        "ALTER TABLE plan_versions ADD COLUMN provenance_json JSON NOT NULL DEFAULT '{}'"
                    )
                )
                connection.execute(
                    sa.text("UPDATE plan_versions SET provenance_json = :provenance"),
                    {"provenance": json.dumps({"is_fixture": True, "provider": "fake"})},
                )
    finally:
        engine.dispose()
    migrate(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT id, summary, provenance_json FROM plan_versions"
        ).fetchone()
        assert row[:2] == ("old-plan", "Keep this plan")
        assert json.loads(row[2]) == (
            {"is_fixture": True, "provider": "fake"} if already_present else {}
        )
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (HEAD,)


@pytest.mark.asyncio
async def test_postman_requests_match_openapi_and_corrected_public_and_conversation_routes(
    test_env,
):
    client = test_env["client"]
    collection = json.loads(
        (ROOT / "docs/api/VAS_Hackathon_Collection.postman_collection.json").read_text()
    )
    schema = (await client.get("/api/v1/openapi.json")).json()
    items = [item for folder in collection["item"] for item in folder["item"]]
    for item in items:
        request = item["request"]
        path = request["url"].removeprefix("{{base_url}}")
        openapi_path = re.sub(r"\{\{(\w+)\}\}", r"{\1}", path)
        assert request["method"].lower() in schema["paths"].get(openapi_path, {}), item["name"]

    health = await client.get(items[0]["request"]["url"].replace("{{base_url}}", ""))
    assert health.status_code == 200 and health.json() == {"status": "ok"}
    ready = await client.get(items[1]["request"]["url"].replace("{{base_url}}", ""))
    assert ready.status_code == 200 and ready.json() == {"status": "ready"}
    headers, _ = await login_headers(client)
    created = await client.post(
        "/api/v1/brain/interact", headers=headers, json={"message": "calculate 2 + 2"}
    )
    assert created.status_code == 200
    conversation_request = next(
        item for item in items if item["name"] == "List Persisted Conversations"
    )
    conversations = await client.get(
        conversation_request["request"]["url"].replace("{{base_url}}", ""), headers=headers
    )
    assert conversations.status_code == 200
    assert created.json()["conversation_id"] in {item["id"] for item in conversations.json()}
