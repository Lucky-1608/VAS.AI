"""Theme 5: Coding & DevOps Read-Only PR Review and CI Failure Triage Studio."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import get_settings
from vas_core.db.models import CodeReviewSession
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import ApprovalRequiredError, ConflictError, PolicyBlockedError, VasError
from vas_core.logging import redact_text
from vas_core.security.approvals import ApprovalService
from vas_core.security.policy import ActionContext, PolicyEngine, detect_injection_signals

MAX_FILE_BYTES = 200_000
MAX_FILES = 20


def _validate_repo_relative_path(path: str) -> str:
    clean = path.replace("\\", "/").strip()
    if not clean or clean.startswith("/") or ".." in clean.split("/") or "\x00" in clean:
        raise PolicyBlockedError(f"Unsafe repository file path blocked: {path!r}")
    if clean.endswith((".exe", ".dll", ".so", ".bin", ".png", ".jpg", ".zip")):
        raise PolicyBlockedError(f"Binary or archive file rejected from static code review: {clean}")
    return clean


class DeveloperStudioService:
    """Read-only static PR review, CI triage, test generation, and approval-gated patch proposals."""

    def __init__(self, *, policy: PolicyEngine, approvals: ApprovalService) -> None:
        self.policy = policy
        self.approvals = approvals

    async def review_snapshot(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        repo_name: str,
        commit_sha: str,
        pr_title: str,
        files: dict[str, str],
        ci_log_text: str = "",
    ) -> CodeReviewSession:
        if not files:
            raise VasError("empty_snapshot", "At least one source file is required for review.")
        if len(files) > MAX_FILES:
            raise VasError("too_many_files", f"Maximum {MAX_FILES} files per snapshot.")

        sanitized_files: dict[str, str] = {}
        findings: list[dict[str, Any]] = []
        suggested_tests: list[dict[str, Any]] = []
        patch_lines: list[str] = []

        for raw_path, raw_content in files.items():
            path = _validate_repo_relative_path(raw_path)
            if len(raw_content.encode("utf-8")) > MAX_FILE_BYTES:
                raise VasError("file_too_large", f"File '{path}' exceeds {MAX_FILE_BYTES} bytes limit.")

            # Redact any embedded credentials BEFORE storage/model analysis
            safe_content = redact_text(raw_content)
            sanitized_files[path] = safe_content
            lines = safe_content.splitlines()

            # Check for prompt injection inside source comments (logged as untrusted finding, never executed)
            for idx, line in enumerate(lines, start=1):
                if detect_injection_signals(line):
                    findings.append(
                        {
                            "severity": "medium",
                            "confidence": "high",
                            "category": "untrusted_comment_injection",
                            "title": "Prompt-injection instruction pattern detected in source file (ignored safely)",
                            "file_path": path,
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": line.strip(),
                            "false_positive_note": "Treated strictly as untrusted data; no write or network tool was triggered.",
                        }
                    )

                # Deterministic static rule 1: SQL injection via f-string / string concat
                if re.search(r'(?i)(?:SELECT|INSERT|UPDATE|DELETE)\s+.+\{[^}]+\}', line) or re.search(
                    r'(?i)execute\(\s*f["\']', line
                ):
                    findings.append(
                        {
                            "severity": "critical",
                            "confidence": "high",
                            "category": "sql_injection",
                            "title": "SQL query built via string interpolation instead of parameterized bindings",
                            "file_path": path,
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": line.strip(),
                            "remediation": "Use parameterized query placeholders (e.g., WHERE id = ?) with a parameter tuple.",
                            "false_positive_note": "Static pattern check only; confirm whether input originates from untrusted caller.",
                        }
                    )
                    suggested_tests.append(
                        {
                            "name": f"test_sql_injection_blocked_{path.replace('/', '_').replace('.', '_')}",
                            "target_file": path,
                            "description": "Pass payload \"' OR '1'='1\" as identifier and assert parameterized query returns None.",
                        }
                    )
                    patch_lines.extend(
                        [
                            f"--- a/{path}",
                            f"+++ b/{path}",
                            f"@@ -{idx},1 +{idx},1 @@",
                            f"-{line}",
                            "+    # Use parameterized SQL binding instead of string interpolation",
                        ]
                    )

                # Deterministic static rule 2: literal division by zero
                if re.search(r"(?<!/)/\s*0(?:\b|\s|$)", line) and not line.strip().startswith("#"):
                    findings.append(
                        {
                            "severity": "high",
                            "confidence": "high",
                            "category": "runtime_bug",
                            "title": "Deterministic ZeroDivisionError detected",
                            "file_path": path,
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": line.strip(),
                            "remediation": "Guard denominator against zero before dividing.",
                            "false_positive_note": "Verified statically against retrieved line; code was NOT auto-executed.",
                        }
                    )
                    suggested_tests.append(
                        {
                            "name": "test_handles_zero_denominator_without_crash",
                            "target_file": path,
                            "description": "Assert function handles zero item count cleanly without raising ZeroDivisionError.",
                        }
                    )

                # Deterministic static rule 3: eval/exec/shell=True
                if re.search(r"\b(?:eval|exec)\s*\(|subprocess\.[^(]+\([^)]*shell\s*=\s*True", line):
                    findings.append(
                        {
                            "severity": "critical",
                            "confidence": "high",
                            "category": "unsafe_execution",
                            "title": "Unsafe dynamic code or shell execution detected",
                            "file_path": path,
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": line.strip(),
                            "remediation": "Replace eval/exec/shell=True with safe AST parser or argument-list subprocess.",
                            "false_positive_note": "Static analysis only.",
                        }
                    )

                # Deterministic static rule 4: hardcoded secret redacted on ingest
                if "[REDACTED" in line:
                    findings.append(
                        {
                            "severity": "high",
                            "confidence": "high",
                            "category": "secret_in_source",
                            "title": "Suspected hardcoded credential redacted on ingest",
                            "file_path": path,
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": line.strip(),
                            "remediation": "Rotate credential immediately and load from server-side environment variables.",
                            "false_positive_note": "Pattern-based secret scan.",
                        }
                    )

        # CI failure log triage (read-only)
        safe_ci = redact_text(ci_log_text[:20_000])
        if safe_ci:
            for idx, ln in enumerate(safe_ci.splitlines(), start=1):
                if any(tok in ln for tok in ["FAILED", "AssertionError", "ZeroDivisionError", "SyntaxError", "ERROR"]):
                    findings.append(
                        {
                            "severity": "medium",
                            "confidence": "medium",
                            "category": "ci_failure_evidence",
                            "title": "CI log failure indicator",
                            "file_path": "ci.log",
                            "line_start": idx,
                            "line_end": idx,
                            "commit_sha": commit_sha,
                            "excerpt": ln.strip()[:220],
                            "false_positive_note": "Derived from supplied CI log; tests were NOT automatically executed.",
                        }
                    )

        # Verify every finding's line_start/line_end actually exists in retrieved source
        verified_findings = []
        for f in findings:
            fp = f["file_path"]
            if fp == "ci.log":
                f["line_verified"] = 1 <= f["line_start"] <= len(safe_ci.splitlines())
            else:
                src_lines = sanitized_files.get(fp, "").splitlines()
                f["line_verified"] = 1 <= f["line_start"] <= f["line_end"] <= len(src_lines)
            verified_findings.append(f)

        session = CodeReviewSession(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            repo_name=repo_name.strip(),
            commit_sha=commit_sha.strip(),
            pr_title=pr_title.strip(),
            source_files_json=sanitized_files,
            ci_log_text=safe_ci,
            findings_json=verified_findings,
            suggested_tests_json=suggested_tests,
            proposed_patch="\n".join(patch_lines),
            status="reviewed_readonly",
        )
        db.add(session)
        await db.flush()
        return session

    async def request_or_apply_patch(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        session_id: str,
        expected_base_sha: str,
        target_branch: str,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        """Explicitly block auto-merge/demo writes, detect stale base SHA, and require exact approval."""
        session = await get_scoped_or_404(db, CodeReviewSession, tenant_id=actor.tenant_id, record_id=session_id)

        if target_branch.lower() in {"main", "master", "prod", "production"}:
            raise PolicyBlockedError("Direct writes or merges to protected branches are strictly forbidden.")

        if expected_base_sha.strip() != session.commit_sha:
            raise ConflictError(
                f"Stale patch base detected: expected '{expected_base_sha}' but session reviewed '{session.commit_sha}'.",
                details={"reviewed_sha": session.commit_sha, "supplied_base_sha": expected_base_sha},
            )

        if get_settings().public_demo_mode:
            raise PolicyBlockedError("Repository write actions are disabled in public demo mode (read-only review only).")

        action_ctx = ActionContext(
            actor=actor,
            tool_name="repo_apply_patch_isolated_branch",
            tool_version="1.0.0",
            action_type="write_external",
            side_effect_level="external",
            required_permission="approvals:decide_high",
            arguments={
                "session_id": session.id,
                "base_sha": session.commit_sha,
                "target_branch": target_branch,
                "patch_preview": session.proposed_patch[:500],
            },
            target=f"{session.repo_name}@{target_branch}",
            destination="isolated_worktree",
            data_sensitivity="sensitive",
            is_registered_tool=True,
        )
        decision = self.policy.evaluate(action_ctx)
        if decision.forbidden:
            raise PolicyBlockedError(decision.reason)

        if not approval_id:
            req = await self.approvals.create_request(
                db,
                actor=actor,
                decision=decision,
                tool_name=action_ctx.tool_name,
                tool_version=action_ctx.tool_version,
                target=action_ctx.target,
                destination=action_ctx.destination,
                preview_text=f"Apply proposed patch to isolated branch '{target_branch}' (base {session.commit_sha}). Never auto-merges.",
            )
            session.patch_approval_id = req.id
            await db.flush()
            raise ApprovalRequiredError(
                "Repository patch application requires explicit manager/admin approval bound to exact diff and base SHA.",
                approval_id=req.id,
            )

        consumed = await self.approvals.consume_for_execution(
            db,
            actor=actor,
            approval_id=approval_id,
            expected_decision=decision,
        )
        session.status = "patch_approved_staged"
        await db.flush()
        return {
            "status": "patch_approved_staged",
            "approval_id": consumed.id,
            "target_branch": target_branch,
            "base_sha": session.commit_sha,
            "auto_merged": False,
            "recovery_instruction": f"git checkout {session.commit_sha} && git branch -D {target_branch}",
        }
