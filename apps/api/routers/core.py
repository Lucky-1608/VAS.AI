"""Core runtime routers: Models, Safety/Approvals/Evidence, Tools/MCP, Goals/Runs/SSE, Multi-Agent."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from vas_core.agents.roster import list_agent_specs
from vas_core.auth.security import ActorContext
from vas_core.brain.central import ExecutionMode
from vas_core.db.base import get_db
from vas_core.db.models import (
    AgentRun,
    ApprovalRequest,
    Conversation,
    ConversationMessage,
    EvidenceReceipt,
    Goal,
    HandoffRecord,
    PlanVersion,
    Run,
    RunStep,
    ToolInvocation,
    User,
)
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import ApprovalRequiredError, ForbiddenError, PolicyBlockedError
from vas_core.runtime.planner import PlanStepSpec

from apps.api.deps import ServiceContainer, get_current_actor, get_services

router = APIRouter(prefix="/api/v1", tags=["core"])


# ---------------------------------------------------------------------------
# Phase 02: Model Gateway Diagnostics & Oracle Self-Hosted Ollama Controls
# ---------------------------------------------------------------------------
class ModelConfigUpdateRequest(BaseModel):
    primary_provider: str | None = None
    oracle_model: str | None = None
    fallback_enabled: bool | None = None
    rpm_cap: int | None = Field(default=None, ge=1, le=600)
    oracle_max_concurrency: int | None = Field(default=None, ge=1, le=8)


@router.get("/models/diagnostics")
async def model_diagnostics(
    actor: ActorContext = Depends(get_current_actor),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("models:diagnostics")
    return await svc.gateway.diagnostics()


@router.post("/models/oracle/discover")
async def oracle_discover_models(
    actor: ActorContext = Depends(get_current_actor),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("models:diagnostics")
    from vas_core.models.providers import OracleOllamaProvider

    provider = svc.gateway.get_provider("oracle_ollama")
    if not isinstance(provider, OracleOllamaProvider):
        return {"status": "unconfigured", "connected": False, "models": [], "error": "Oracle provider not registered"}
    return await provider.discover_models()


@router.post("/models/oracle/test")
async def oracle_test_connection(
    actor: ActorContext = Depends(get_current_actor),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("models:diagnostics")
    from vas_core.models.providers import OracleOllamaProvider

    provider = svc.gateway.get_provider("oracle_ollama")
    if not isinstance(provider, OracleOllamaProvider):
        return {"status": "unconfigured", "connected": False, "error": "Oracle provider not registered"}
    return await provider.discover_models()


@router.put("/models/config")
async def update_model_config(
    body: ModelConfigUpdateRequest,
    actor: ActorContext = Depends(get_current_actor),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("models:diagnostics")
    return svc.gateway.update_config(
        primary_provider=body.primary_provider,
        oracle_model=body.oracle_model,
        fallback_enabled=body.fallback_enabled,
        rpm_cap=body.rpm_cap,
        oracle_max_concurrency=body.oracle_max_concurrency,
    )


# ---------------------------------------------------------------------------
# Phase 03 (Theme 10): Approvals, Audit History & Evidence Receipts
# ---------------------------------------------------------------------------
class ApprovalDecisionRequest(BaseModel):
    approve: bool
    reason: str = Field(default="", max_length=500)
    execute: bool = False
    execute_inline: bool = True


@router.get("/approvals")
async def list_approvals(
    status: str | None = None,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> list[dict[str, Any]]:
    stmt = select(ApprovalRequest).where(ApprovalRequest.tenant_id == actor.tenant_id)
    if not actor.has_permission("audit:read"):
        stmt = stmt.where(ApprovalRequest.requester_id == actor.user_id)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    stmt = stmt.order_by(ApprovalRequest.created_at.desc()).limit(100)
    rows = list((await db.execute(stmt)).scalars().all())
    out: list[dict[str, Any]] = []
    for r in rows:
        spec = svc.registry.get(r.tool_name)
        side_effect = spec.side_effect_level if spec else ("external" if r.risk_level == "high" else "reversible_internal")
        reversibility = (
            "read_only"
            if side_effect == "read_only"
            else "irreversible"
            if side_effect in {"external", "irreversible"} or r.risk_level == "high"
            else "reversible"
        )
        expected_consequences = (
            "External or irreversible state change; cannot be automatically undone after execution."
            if reversibility == "irreversible"
            else "Modifies internal tenant-scoped records; change is logged and can be rolled back manually."
        )
        payload = r.canonical_payload_json or {}
        out.append(
            {
                "id": r.id,
                "run_id": r.run_id,
                "step_id": r.step_id,
                "requester_id": r.requester_id,
                "tool_name": r.tool_name,
                "requested_operation": spec.description if spec else f"Execute protected operation '{r.tool_name}'",
                "responsible_agent": str(payload.get("agent_role") or "specialist"),
                "tool_version": r.tool_version,
                "risk_level": r.risk_level,
                "target": r.target or r.destination,
                "destination": r.destination,
                "arguments": payload.get("arguments", payload),
                "expected_consequences": expected_consequences,
                "reversibility": reversibility,
                "action_hash": r.action_hash,
                "preview_text": r.preview_text,
                "required_role": r.required_role,
                "status": r.status,
                "decided_by": r.decided_by,
                "decision_reason": r.decision_reason,
                "expires_at": r.expires_at.isoformat(),
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    req = await svc.approvals.decide(db, actor=actor, approval_id=approval_id, approve=body.approve, reason=body.reason)
    resumed_run_status = None
    execution = None
    requires_execution = False
    owner = await get_scoped_or_404(db, User, tenant_id=actor.tenant_id, record_id=req.requester_id)
    if not owner.is_active:
        raise ForbiddenError("The requester is no longer active")
    requester = ActorContext(
        user_id=owner.id, tenant_id=owner.tenant_id, email=owner.email,
        role=owner.role, timezone=owner.timezone, customer_id=owner.customer_id,
        is_guest=bool(owner.is_guest),
    )
    if body.approve and req.run_id and req.step_id:
        run = await svc.run_executor.resume_after_approval(
            db, actor=requester, run_id=req.run_id, step_id=req.step_id, approval_id=req.id,
            execute_inline=body.execute_inline,
        )
        resumed_run_status = run.status
    elif body.approve and body.execute:
        spec = svc.registry.get(req.tool_name)
        if spec and spec.side_effect_level in {"read_only", "reversible_internal"}:
            payload = req.canonical_payload_json or {}
            result = await svc.tool_executor.execute(
                db, actor=requester, tool_name=req.tool_name,
                arguments=payload.get("arguments", {}), approval_id=req.id,
            )
            execution = result.__dict__
        else:
            # Domain-specific writes retain their own explicit apply contract.
            requires_execution = True
    elif body.approve:
        requires_execution = True
    elif req.run_id and req.step_id:
        run = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=req.run_id)
        step = await get_scoped_or_404(db, RunStep, tenant_id=actor.tenant_id, record_id=req.step_id)
        if step.run_id == run.id and step.status == "awaiting_approval":
            step.status = "blocked"
            step.outcome = "blocked"
            step.error_message = "The requested action was rejected by the reviewer."
            await svc.run_executor.append_event(
                db, tenant_id=actor.tenant_id, run_id=run.id, step_key=step.step_key,
                event_type="approval.rejected", actor_role=actor.role,
                payload={"approval_id": req.id, "reason": body.reason},
            )
            await svc.run_executor._finalize_run(db, run)
            resumed_run_status = run.status
    await db.commit()
    return {
        "id": req.id,
        "status": req.status,
        "decided_by": req.decided_by,
        "resumed_run_status": resumed_run_status,
        "execution": execution,
        "outcome": execution["outcome"] if execution else None,
        "requires_execution": requires_execution,
    }


@router.get("/evidence")
async def list_evidence(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    stmt = (
        select(EvidenceReceipt)
        .where(EvidenceReceipt.tenant_id == actor.tenant_id)
        .order_by(EvidenceReceipt.created_at.desc())
        .limit(100)
    )
    if not actor.has_permission("audit:read"):
        stmt = stmt.where(or_(
            EvidenceReceipt.tool_invocation_id.in_(select(ToolInvocation.id).where(
                ToolInvocation.tenant_id == actor.tenant_id, ToolInvocation.actor_id == actor.user_id)),
            EvidenceReceipt.approval_id.in_(select(ApprovalRequest.id).where(
                ApprovalRequest.tenant_id == actor.tenant_id, ApprovalRequest.requester_id == actor.user_id)),
            EvidenceReceipt.run_id.in_(select(Run.id).where(
                Run.tenant_id == actor.tenant_id, Run.user_id == actor.user_id)),
        ))
    rows = list((await db.execute(stmt)).scalars().all())
    chain_valid, chain_count = await svc.approvals.verify_chain(db, tenant_id=actor.tenant_id)
    return {
        "chain_valid": chain_valid,
        "chain_length": chain_count,
        "trust_note": "Hash chaining provides local tamper-evidence; external anchoring is required for full non-repudiation.",
        "receipts": [
            {
                "id": r.id,
                "run_id": r.run_id,
                "step_id": r.step_id,
                "tool_invocation_id": r.tool_invocation_id,
                "approval_id": r.approval_id,
                "action_hash": r.action_hash,
                "outcome": r.outcome,
                "verification_method": r.verification_method,
                "observed_evidence": r.observed_evidence_json,
                "receipt_hash": r.receipt_hash,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------
# Phase 04 (Theme 2): Tools, Dynamic Tool Loop, MCP & REST Adapters
# ---------------------------------------------------------------------------
class ToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = None


class ToolLoopRequest(BaseModel):
    goal_prompt: str = Field(..., min_length=3, max_length=2000)


@router.get("/tools")
async def list_tools(
    actor: ActorContext = Depends(get_current_actor),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    specs = svc.registry.list_for_actor(actor)
    return {
        "tools": [
            {
                "name": s.name,
                "version": s.version,
                "description": s.description,
                "action_type": s.action_type,
                "side_effect_level": s.side_effect_level,
                "required_permission": s.required_permission,
                "idempotent": s.idempotent,
                "capability_tags": s.capability_tags,
                "parameters": s.input_model.model_json_schema(),
            }
            for s in specs
        ],
        "mcp_servers": svc.mcp_client.list_servers(),
        "mcp_exposed_tools": svc.mcp_server.list_tools(actor),
        "rest_operations": svc.rest_adapter.list_operations(),
    }


@router.post("/tools/execute")
async def execute_tool(
    body: ToolExecuteRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    try:
        outcome = await svc.tool_executor.execute(
            db,
            actor=actor,
            tool_name=body.tool_name,
            arguments=body.arguments,
            approval_id=body.approval_id,
        )
    except (ApprovalRequiredError, PolicyBlockedError):
        await db.commit()
        raise
    await db.commit()
    return outcome.__dict__


@router.post("/tools/loop")
async def run_tool_loop(
    body: ToolLoopRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.tool_executor.run_tool_calling_loop(
        db, gateway=svc.gateway, actor=actor, goal_prompt=body.goal_prompt
    )
    await db.commit()
    return {
        "final_answer": res.final_answer,
        "provider": res.provider,
        "model": res.model,
        "is_fixture": res.is_fixture,
        "degraded": res.degraded,
        "model_provenance": res.model_provenance,
        "verification_status": "unverified",
        "pending_approvals": res.pending_approvals,
        "tool_calls": [tc.__dict__ for tc in res.tool_calls],
    }


@router.get("/tools/invocations")
async def list_tool_invocations(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = (
        select(ToolInvocation)
        .where(ToolInvocation.tenant_id == actor.tenant_id)
        .order_by(ToolInvocation.created_at.desc())
        .limit(100)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return [
        {
            "id": r.id,
            "run_id": r.run_id,
            "tool_name": r.tool_name,
            "tool_version": r.tool_version,
            "risk_level": r.risk_level,
            "args": r.args_redacted_json,
            "output": r.output_redacted_json,
            "status": r.status,
            "outcome": r.outcome,
            "error_category": r.error_category,
            "duration_ms": r.duration_ms,
            "evidence_id": r.evidence_id,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Phase 05 (Theme 1): Goals, Editable Plans, Durable Runs, Cancel, Rerun & SSE
# ---------------------------------------------------------------------------
class CreateGoalRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    prompt: str = Field(..., min_length=3, max_length=4000)
    domain: str = Field(default="autonomous", max_length=64)
    explicit_steps: list[PlanStepSpec] | None = None


class EditPlanRequest(BaseModel):
    summary: str = Field(default="")
    steps: list[PlanStepSpec]


class StartRunRequest(BaseModel):
    plan_version: int | None = None
    execute_inline: bool = True
    inject_failure_step_key: str | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


@router.post("/goals")
async def create_goal(
    body: CreateGoalRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    goal, plan = await svc.planner.create_goal_with_plan(
        db,
        actor=actor,
        title=body.title,
        prompt=body.prompt,
        domain=body.domain,
        explicit_steps=body.explicit_steps,
    )
    await db.commit()
    return {
        "goal": {
            "id": goal.id,
            "title": goal.title,
            "prompt": goal.prompt,
            "domain": goal.domain,
            "status": goal.status,
            "active_plan_version": goal.active_plan_version,
            "created_at": goal.created_at.isoformat(),
        },
        "plan": {
            "id": plan.id,
            "version": plan.version,
            "summary": plan.summary,
            "steps": plan.steps_json,
            "clarifications_needed": plan.clarifications_needed,
            **plan.provenance_json,
        },
    }


@router.get("/goals")
async def list_goals(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(Goal).where(Goal.tenant_id == actor.tenant_id, Goal.user_id == actor.user_id).order_by(Goal.created_at.desc()).limit(50)
            )
        ).scalars().all()
    )
    out = []
    for g in rows:
        plan = (
            await db.execute(
                select(PlanVersion).where(
                    PlanVersion.tenant_id == actor.tenant_id,
                    PlanVersion.goal_id == g.id,
                    PlanVersion.version == g.active_plan_version,
                )
            )
        ).scalar_one_or_none()
        out.append(
            {
                "id": g.id,
                "title": g.title,
                "prompt": g.prompt,
                "domain": g.domain,
                "status": g.status,
                "active_plan_version": g.active_plan_version,
                "created_at": g.created_at.isoformat(),
                "active_plan": {
                    "version": plan.version,
                    "summary": plan.summary,
                    "steps": plan.steps_json,
                    "clarifications_needed": plan.clarifications_needed,
                    **plan.provenance_json,
                }
                if plan
                else None,
            }
        )
    return out


@router.put("/goals/{goal_id}/plan")
async def edit_goal_plan(
    goal_id: str,
    body: EditPlanRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    plan = await svc.planner.edit_plan(db, actor=actor, goal_id=goal_id, summary=body.summary, steps=body.steps)
    await db.commit()
    return {
        "goal_id": goal_id,
        "version": plan.version,
        "summary": plan.summary,
        "steps": plan.steps_json,
        **plan.provenance_json,
    }


@router.post("/goals/{goal_id}/start")
async def start_goal_run(
    goal_id: str,
    body: StartRunRequest = StartRunRequest(),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    run = await svc.run_executor.start_run(db, actor=actor, goal_id=goal_id, plan_version=body.plan_version,
                                         idempotency_key=body.idempotency_key)
    if body.execute_inline and run.status == "running":
        run = await svc.run_executor.run_until_settled(
            db,
            actor=actor,
            run_id=run.id,
            inject_failure_step_key=body.inject_failure_step_key,
        )
    await db.commit()
    return await get_run_detail(run.id, actor=actor, db=db)


@router.get("/runs")
async def list_runs(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(Run).where(Run.tenant_id == actor.tenant_id, Run.user_id == actor.user_id).order_by(Run.created_at.desc()).limit(50)
            )
        ).scalars().all()
    )
    return [
        {
            "id": r.id,
            "goal_id": r.goal_id,
            "plan_version": r.plan_version,
            "status": r.status,
            "outcome": r.outcome,
            "replan_count": r.replan_count,
            "retry_count": int(r.report_json.get("retry_count", 0)),
            **{key: r.report_json.get(key) for key in ("provider", "model", "is_fixture", "degraded", "model_provenance")},
            "final_summary": r.final_summary,
            "report": r.report_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/runs/{run_id}")
async def get_run_detail(
    run_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    run = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id, user_id=actor.user_id)
    steps = list(
        (
            await db.execute(
                select(RunStep).where(RunStep.tenant_id == actor.tenant_id, RunStep.run_id == run.id).order_by(RunStep.created_at.asc())
            )
        ).scalars().all()
    )
    agent_runs = list(
        (
            await db.execute(
                select(AgentRun).where(AgentRun.tenant_id == actor.tenant_id, AgentRun.run_id == run.id).order_by(AgentRun.turn_index.asc())
            )
        ).scalars().all()
    )
    handoffs = list(
        (
            await db.execute(
                select(HandoffRecord).where(HandoffRecord.tenant_id == actor.tenant_id, HandoffRecord.run_id == run.id).order_by(HandoffRecord.turn_index.asc())
            )
        ).scalars().all()
    )
    return {
        "id": run.id,
        "goal_id": run.goal_id,
        "plan_version": run.plan_version,
        "status": run.status,
        "outcome": run.outcome,
        "replan_count": run.replan_count,
        "retry_count": int(run.report_json.get("retry_count", 0)),
        **{key: run.report_json.get(key) for key in ("provider", "model", "is_fixture", "degraded", "model_provenance")},
        "cancel_requested": run.cancel_requested,
        "final_summary": run.final_summary,
        "report": run.report_json,
        "steps": [
            {
                "id": s.id,
                "step_key": s.step_key,
                "title": s.title,
                "description": s.description,
                "depends_on": s.depends_on,
                "agent_role": s.agent_role,
                "tool_hint": s.tool_hint,
                "risk_preview": s.risk_preview,
                "status": s.status,
                "outcome": s.outcome,
                "attempts": s.attempts,
                "approval_id": s.approval_id,
                "output": s.output_json,
                "error_message": s.error_message,
            }
            for s in steps
        ],
        "agent_runs": [
            {
                "id": a.id,
                "agent_role": a.agent_role,
                "turn_index": a.turn_index,
                "status": a.status,
                "summary": a.summary,
                "verdict": a.verdict,
                "issues": a.issues_json,
                "output": a.output_json,
            }
            for a in agent_runs
        ],
        "handoffs": [
            {
                "id": h.id,
                "from_role": h.from_role,
                "to_role": h.to_role,
                "turn_index": h.turn_index,
                "rationale": h.rationale,
                "artifact_ids": h.artifact_ids,
            }
            for h in handoffs
        ],
    }


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    run = await svc.run_executor.cancel_run(db, actor=actor, run_id=run_id)
    await db.commit()
    return {"id": run.id, "status": run.status, "outcome": run.outcome}


@router.post("/runs/{run_id}/rerun")
async def rerun_goal(
    run_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    prev = await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id, user_id=actor.user_id)
    fresh = await svc.run_executor.start_run(db, actor=actor, goal_id=prev.goal_id, plan_version=prev.plan_version)
    fresh = await svc.run_executor.run_until_settled(db, actor=actor, run_id=fresh.id)
    await db.commit()
    return await get_run_detail(fresh.id, actor=actor, db=db)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    cursor: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> StreamingResponse:
    await get_scoped_or_404(db, Run, tenant_id=actor.tenant_id, record_id=run_id, user_id=actor.user_id)
    events = await svc.run_executor.get_events_since(db, tenant_id=actor.tenant_id, run_id=run_id, cursor=cursor)

    async def _gen():
        for ev in events:
            payload = {
                "event_id": ev.id,
                "seq": ev.seq,
                "run_id": ev.run_id,
                "step_key": ev.step_key,
                "event_type": ev.event_type,
                "actor_role": ev.actor_role,
                "timestamp_utc": ev.created_at.isoformat(),
                "payload": ev.payload_json,
                "event_hash": ev.event_hash,
            }
            yield f"id: {ev.seq}\nevent: {ev.event_type}\ndata: {json.dumps(payload)}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# Phase 06 (Theme 3): Multi-Agent Studio
# ---------------------------------------------------------------------------
class MultiAgentRequest(BaseModel):
    goal_prompt: str = Field(..., min_length=3, max_length=2000)
    max_turns: int = Field(default=6, ge=2, le=12)
    seed_draft_defect: bool = False


@router.get("/agents/roster")
async def get_agent_roster(
    category: str | None = None,
    execution_kind: str | None = None,
    actor: ActorContext = Depends(get_current_actor),
) -> list[dict[str, Any]]:
    return list_agent_specs(category=category, execution_kind=execution_kind)


# ---------------------------------------------------------------------------
# Unified VAS Central Brain & Persistent Event Bus (Sections 8 & 24)
# ---------------------------------------------------------------------------
class BrainInteractRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: str | None = None
    mode_override: ExecutionMode | None = None


@router.post("/brain/interact")
async def brain_interact(
    body: BrainInteractRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.brain.interact(
        db,
        actor=actor,
        message=body.message,
        conversation_id=body.conversation_id,
        mode_override=body.mode_override,
    )
    await db.commit()
    return res


@router.get("/brain/conversations")
async def list_conversations(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(Conversation)
                .where(Conversation.tenant_id == actor.tenant_id, Conversation.user_id == actor.user_id)
                .order_by(Conversation.updated_at.desc())
                .limit(30)
            )
        ).scalars().all()
    )
    return [
        {
            "id": c.id,
            "title": c.title,
            "last_mode": c.last_mode,
            "updated_at": c.updated_at.isoformat(),
        }
        for c in rows
    ]


@router.get("/brain/conversations/{conversation_id}")
async def get_conversation_messages(
    conversation_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await get_scoped_or_404(
        db, Conversation, tenant_id=actor.tenant_id, record_id=conversation_id, user_id=actor.user_id
    )
    msgs = list(
        (
            await db.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.tenant_id == actor.tenant_id,
                    ConversationMessage.conversation_id == conversation_id,
                )
                .order_by(ConversationMessage.created_at.asc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "mode": m.mode,
            "metadata": m.metadata_json,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.get("/events")
async def list_system_events(
    event_type: str | None = None,
    limit: int = Query(default=40, ge=1, le=200),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> list[dict[str, Any]]:
    return await svc.event_bus.list_recent(db, tenant_id=actor.tenant_id, event_type=event_type, limit=limit)


@router.post("/agents/collaborate")
async def run_multi_agent(
    body: MultiAgentRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.orchestrator.execute_collaborative_goal(
        db,
        actor=actor,
        goal_prompt=body.goal_prompt,
        max_turns=body.max_turns,
        seed_draft_defect=body.seed_draft_defect,
    )
    await db.commit()
    return res.__dict__


@router.post("/agents/compare-baseline")
async def compare_baseline(
    body: MultiAgentRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.orchestrator.compare_with_single_agent_baseline(
        db, actor=actor, goal_prompt=body.goal_prompt
    )
    await db.commit()
    return res
