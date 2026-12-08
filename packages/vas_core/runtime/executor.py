"""Durable DAG RunExecutor with worker leases, retries, replanning, cancellation, and SSE events (Theme 1)."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import utc_now
from vas_core.db.models import Goal, PlanVersion, Run, RunEvent, RunStep, StepAttempt
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import ApprovalRequiredError, ConflictError, PolicyBlockedError, VasError
from vas_core.logging import redact_obj
from vas_core.models.gateway import ModelGateway
from vas_core.models.types import ChatMessage, ModelRequest
from vas_core.security.approvals import ApprovalService
from vas_core.security.policy import canonical_json
from vas_core.tools.executor import ToolExecutor


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class RunExecutor:
    """Durable state machine executing versioned DAG plans through PolicyEngine & ToolExecutor."""

    def __init__(
        self,
        *,
        gateway: ModelGateway,
        tool_executor: ToolExecutor,
        approvals: ApprovalService,
    ) -> None:
        self.gateway = gateway
        self.tool_executor = tool_executor
        self.approvals = approvals

    async def append_event(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        run_id: str,
        event_type: str,
        payload: dict[str, Any],
        step_key: str | None = None,
        actor_role: str = "runtime",
    ) -> RunEvent:
        prev_stmt = (
            select(RunEvent)
            .where(RunEvent.tenant_id == tenant_id, RunEvent.run_id == run_id)
            .order_by(RunEvent.seq.desc())
            .limit(1)
        )
        prev = (await db.execute(prev_stmt)).scalar_one_or_none()
        next_seq = (prev.seq + 1) if prev else 1
        prev_hash = prev.event_hash if prev else "GENESIS"
        sanitized = redact_obj(payload)
        material = canonical_json(
            {
                "prev_hash": prev_hash,
                "run_id": run_id,
                "seq": next_seq,
                "step_key": step_key,
                "event_type": event_type,
                "actor_role": actor_role,
                "payload": sanitized,
            }
        )
        event_hash = hashlib.sha256(material.encode("utf-8")).hexdigest()
        ev = RunEvent(
            tenant_id=tenant_id,
            run_id=run_id,
            seq=next_seq,
            step_key=step_key,
            event_type=event_type,
            actor_role=actor_role,
            payload_json=sanitized,
            prev_hash=prev_hash,
            event_hash=event_hash,
        )
        db.add(ev)
        await db.flush()
        return ev

    async def start_run(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        goal_id: str,
        plan_version: int | None = None,
        max_replans: int = 2,
    ) -> Run:
        goal = await get_scoped_or_404(db, Goal, tenant_id=actor.tenant_id, record_id=goal_id)
        target_ver = plan_version or goal.active_plan_version
        plan_stmt = select(PlanVersion).where(
            PlanVersion.tenant_id == actor.tenant_id,
            PlanVersion.goal_id == goal.id,
            PlanVersion.version == target_ver,
        )
        plan = (await db.execute(plan_stmt)).scalar_one_or_none()
        if plan is None:
            raise VasError("plan_not_found", f"Plan version {target_ver} not found", status_code=404)

        run = Run(
            tenant_id=actor.tenant_id,
            goal_id=goal.id,
            plan_version=plan.version,
            user_id=actor.user_id,
            status="running",
            outcome="unverified",
            max_replans=max_replans,
            started_at=utc_now(),
        )
        db.add(run)
        await db.flush()

        for raw_step in plan.steps_json:
            step = RunStep(
                tenant_id=actor.tenant_id,
                run_id=run.id,
                step_key=raw_step["step_key"],
                title=raw_step["title"],
                description=raw_step["description"],
                expected_output=raw_step.get("expected_output", ""),
                depends_on=list(raw_step.get("depends_on", [])),
                agent_role=raw_step.get("agent_role", "specialist"),
                tool_hint=raw_step.get("tool_hint"),
                tool_args_json=dict(raw_step.get("tool_args", {})),
                risk_preview=raw_step.get("risk_preview", "low"),
                status="pending",
                max_attempts=int(raw_step.get("max_attempts", 2)),
                idempotency_key=f"{run.id}:{raw_step['step_key']}",
            )
            db.add(step)

        goal.status = "running"
        await db.flush()
        await self.append_event(
            db,
            tenant_id=actor.tenant_id,
            run_id=run.id,
            event_type="run.started",
            payload={"goal_id": goal.id, "plan_version": plan.version, "step_count": len(plan.steps_json)},
        )
        return run

    async def claim_ready_steps(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        run_id: str,
        worker_id: str = "worker-local",
        lease_seconds: int = 60,
        limit: int = 4,
    ) -> list[RunStep]:
        run = await get_scoped_or_404(db, Run, tenant_id=tenant_id, record_id=run_id)
        if run.cancel_requested or run.paused or run.status in {"done", "failed", "canceled"}:
            return []

        now = utc_now()
        steps_stmt = select(RunStep).where(RunStep.tenant_id == tenant_id, RunStep.run_id == run_id)
        all_steps = list((await db.execute(steps_stmt)).scalars().all())
        status_by_key = {s.step_key: s.status for s in all_steps}

        # Reclaim expired worker leases cleanly on restart
        for s in all_steps:
            exp = _ensure_utc(s.lease_expires_at)
            if s.status == "running" and exp is not None and exp <= now:
                s.status = "pending"
                s.lease_owner = None
                s.lease_expires_at = None

        claimed: list[RunStep] = []
        for s in all_steps:
            if len(claimed) >= limit:
                break
            if s.status != "pending":
                continue
            if all(status_by_key.get(dep) == "done" for dep in s.depends_on):
                s.status = "running"
                s.lease_owner = worker_id
                s.lease_expires_at = now + timedelta(seconds=lease_seconds)
                claimed.append(s)

        await db.flush()
        return claimed

    async def execute_step(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        run: Run,
        step: RunStep,
        worker_id: str = "inline",
        approval_id: str | None = None,
        inject_failure_step_key: str | None = None,
        force_verify_failure: bool = False,
    ) -> RunStep:
        if run.cancel_requested:
            step.status = "canceled"
            step.outcome = "canceled"
            step.lease_owner = None
            await self.append_event(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                step_key=step.step_key,
                event_type="step.canceled",
                payload={"reason": "run_canceled"},
            )
            return step

        start = time.perf_counter()
        step.attempts += 1
        await self.append_event(
            db,
            tenant_id=actor.tenant_id,
            run_id=run.id,
            step_key=step.step_key,
            actor_role=step.agent_role,
            event_type="step.started",
            payload={"attempt": step.attempts, "tool_hint": step.tool_hint},
        )

        try:
            # Controlled failure injection for deterministic recovery/replan tests
            if inject_failure_step_key and step.step_key == inject_failure_step_key and step.attempts == 1:
                raise VasError("injected_transient_failure", "Simulated transient tool failure for recovery test")

            if step.tool_hint:
                outcome = await self.tool_executor.execute(
                    db,
                    actor=actor,
                    tool_name=step.tool_hint,
                    arguments=step.tool_args_json,
                    approval_id=approval_id,
                    run_id=run.id,
                    step_id=step.id,
                    force_verify_failure=force_verify_failure,
                )
                step.output_json = {
                    "tool": outcome.tool_name,
                    "output": outcome.output,
                    "evidence_id": outcome.evidence_id,
                    "outcome": outcome.outcome,
                }
                step.outcome = outcome.outcome
                step.status = "done"
                step.lease_owner = None
            else:
                # Reasoning/synthesis step (e.g. reviewer or planner summary)
                prior_stmt = select(RunStep).where(
                    RunStep.tenant_id == actor.tenant_id,
                    RunStep.run_id == run.id,
                    RunStep.status == "done",
                )
                prior_steps = list((await db.execute(prior_stmt)).scalars().all())
                evidence_context = "\n".join(
                    f"- {ps.step_key} ({ps.outcome}): {str(ps.output_json)[:260]}" for ps in prior_steps
                )
                resp = await self.gateway.complete(
                    ModelRequest(
                        task_type=step.agent_role,
                        messages=[
                            ChatMessage(role="system", content=f"You are VAS {step.agent_role}. Produce a concise, evidence-grounded summary."),
                            ChatMessage(role="user", content=f"Step: {step.title}\nTask: {step.description}\nPrior Evidence:\n{evidence_context}"),
                        ],
                    )
                )
                run.tokens_used += resp.usage.total_tokens or 0
                step.output_json = {
                    "summary": resp.content,
                    "provider": resp.provider,
                    "model": resp.model,
                    "is_fixture": resp.is_fixture,
                }
                step.outcome = "unverified" if force_verify_failure else "verified"
                step.status = "done"
                step.lease_owner = None

            duration_ms = int((time.perf_counter() - start) * 1000)
            db.add(
                StepAttempt(
                    tenant_id=actor.tenant_id,
                    run_id=run.id,
                    step_id=step.id,
                    attempt_number=step.attempts,
                    worker_id=worker_id,
                    status="done",
                    duration_ms=duration_ms,
                )
            )
            await self.append_event(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                step_key=step.step_key,
                actor_role=step.agent_role,
                event_type="step.completed",
                payload={"outcome": step.outcome, "output_preview": str(step.output_json)[:300]},
            )
            await db.flush()
            return step

        except ApprovalRequiredError as exc:
            approval_req_id = str(exc.details.get("approval_id", ""))
            step.status = "awaiting_approval"
            step.outcome = "blocked"
            step.approval_id = approval_req_id
            step.lease_owner = None
            run.status = "awaiting_approval"
            await self.append_event(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                step_key=step.step_key,
                actor_role="policy",
                event_type="step.awaiting_approval",
                payload={"approval_id": approval_req_id, "preview": exc.details.get("preview", "")},
            )
            await db.flush()
            return step

        except PolicyBlockedError as exc:
            step.status = "blocked"
            step.outcome = "blocked"
            step.error_message = exc.message
            step.lease_owner = None
            await self.append_event(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                step_key=step.step_key,
                actor_role="policy",
                event_type="step.blocked",
                payload={"reason": exc.message},
            )
            await db.flush()
            return step

        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            err_msg = str(exc)
            db.add(
                StepAttempt(
                    tenant_id=actor.tenant_id,
                    run_id=run.id,
                    step_id=step.id,
                    attempt_number=step.attempts,
                    worker_id=worker_id,
                    status="failed",
                    error_category=type(exc).__name__,
                    error_detail=err_msg[:500],
                    duration_ms=duration_ms,
                )
            )

            # Bounded retry or bounded automatic replanning
            if step.attempts < step.max_attempts:
                step.status = "pending"
                step.lease_owner = None
                step.error_message = err_msg
                if run.replan_count < run.max_replans:
                    run.replan_count += 1
                    await self.append_event(
                        db,
                        tenant_id=actor.tenant_id,
                        run_id=run.id,
                        step_key=step.step_key,
                        actor_role="planner",
                        event_type="run.replanned",
                        payload={
                            "replan_count": run.replan_count,
                            "reason": err_msg,
                            "recovery_action": "retry_with_preserved_completed_steps",
                        },
                    )
            else:
                step.status = "failed"
                step.outcome = "failed"
                step.error_message = err_msg
                step.lease_owner = None
                await self.append_event(
                    db,
                    tenant_id=actor.tenant_id,
                    run_id=run.id,
                    step_key=step.step_key,
                    actor_role=step.agent_role,
                    event_type="step.failed",
                    payload={"error": err_msg, "attempts": step.attempts},
                )
            await db.flush()
            return step

    async def run_until_settled(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        run_id: str,
        worker_id: str = "inline",
        inject_failure_step_key: str | None = None,
        force_verify_failure: bool = False,
    ) -> Run:
        run = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id)
        for _ in range(run.max_steps + 4):
            if run.cancel_requested:
                await self._finalize_run(db, run)
                return run
            ready = await self.claim_ready_steps(db, tenant_id=actor.tenant_id, run_id=run.id, worker_id=worker_id)
            if not ready:
                break
            for step in ready:
                await self.execute_step(
                    db,
                    actor=actor,
                    run=run,
                    step=step,
                    worker_id=worker_id,
                    inject_failure_step_key=inject_failure_step_key,
                    force_verify_failure=force_verify_failure,
                )
                if run.status == "awaiting_approval" or run.cancel_requested:
                    break
            if run.status == "awaiting_approval":
                break

        await self._finalize_run(db, run)
        return run

    async def resume_after_approval(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        run_id: str,
        step_id: str,
        approval_id: str,
    ) -> Run:
        run = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id)
        if run.cancel_requested:
            raise ConflictError("Cannot resume a canceled run.")
        step = await get_scoped_or_404(db, RunStep, tenant_id=actor.tenant_id, record_id=step_id)
        if step.run_id != run.id or step.status != "awaiting_approval":
            raise ConflictError("Step is not awaiting approval.")
        run.status = "running"
        step.status = "running"
        await self.execute_step(db, actor=actor, run=run, step=step, approval_id=approval_id)
        return await self.run_until_settled(db, actor=actor, run_id=run.id)

    async def cancel_run(self, db: AsyncSession, *, actor: ActorContext, run_id: str) -> Run:
        run = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id)
        run.cancel_requested = True
        run.status = "canceled"
        run.outcome = "canceled"
        run.completed_at = utc_now()
        await self.approvals.invalidate_for_run(db, tenant_id=actor.tenant_id, run_id=run.id)

        steps_stmt = select(RunStep).where(RunStep.tenant_id == actor.tenant_id, RunStep.run_id == run.id)
        for step in (await db.execute(steps_stmt)).scalars().all():
            if step.status in {"pending", "awaiting_approval"}:
                step.status = "canceled"
                step.outcome = "canceled"
        await self.append_event(
            db,
            tenant_id=actor.tenant_id,
            run_id=run.id,
            event_type="run.canceled",
            payload={"canceled_by": actor.user_id},
        )
        await self._finalize_run(db, run)
        return run

    async def _finalize_run(self, db: AsyncSession, run: Run) -> None:
        steps_stmt = select(RunStep).where(RunStep.tenant_id == run.tenant_id, RunStep.run_id == run.id)
        steps = list((await db.execute(steps_stmt)).scalars().all())
        completed = [s.step_key for s in steps if s.status == "done"]
        blocked = [s.step_key for s in steps if s.status in {"blocked", "awaiting_approval"}]
        failed = [s.step_key for s in steps if s.status == "failed"]
        remaining = [s.step_key for s in steps if s.status in {"pending", "running", "canceled", "skipped"}]

        if run.cancel_requested:
            run.status = "canceled"
            run.outcome = "canceled"
            run.completed_at = utc_now()
        elif any(s.status == "awaiting_approval" for s in steps):
            run.status = "awaiting_approval"
            run.outcome = "blocked"
        elif failed:
            run.status = "failed"
            run.outcome = "failed"
            run.completed_at = utc_now()
        elif blocked:
            run.status = "blocked"
            run.outcome = "blocked"
            run.completed_at = utc_now()
        elif len(completed) == len(steps) and steps:
            run.status = "done"
            any_unverified = any(s.outcome != "verified" for s in steps)
            run.outcome = "unverified" if any_unverified else "verified"
            run.completed_at = utc_now()

        run.report_json = {
            "completed": completed,
            "blocked": blocked,
            "failed": failed,
            "remaining": remaining,
            "replan_count": run.replan_count,
            "outcome": run.outcome,
        }
        run.final_summary = (
            f"Run status={run.status}, outcome={run.outcome}. "
            f"Completed {len(completed)}/{len(steps)} steps"
            + (f"; awaiting approval/blocked: {blocked}" if blocked else "")
            + (f"; failed: {failed}" if failed else "")
            + (f"; replans: {run.replan_count}" if run.replan_count else "")
            + "."
        )
        await db.flush()
        if run.status in {"done", "failed", "blocked"}:
            await self.append_event(
                db,
                tenant_id=run.tenant_id,
                run_id=run.id,
                event_type="run.finished",
                payload=run.report_json,
            )

    async def get_events_since(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        run_id: str,
        cursor: int = 0,
    ) -> list[RunEvent]:
        stmt = (
            select(RunEvent)
            .where(
                RunEvent.tenant_id == tenant_id,
                RunEvent.run_id == run_id,
                RunEvent.seq > cursor,
            )
            .order_by(RunEvent.seq.asc())
        )
        return list((await db.execute(stmt)).scalars().all())
