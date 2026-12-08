"""Four real, local, database/file-backed tools without paid APIs (Theme 2)."""

from __future__ import annotations

import ast
import operator
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from vas_core.config import utc_now
from vas_core.db.models import Artifact, CalendarEvent, PersonalTask
from vas_core.errors import NotFoundError, VasError
from vas_core.tools.registry import ToolExecutionContext, ToolRegistry, ToolSpec

# ---------------------------------------------------------------------------
# Tool 1: Safe Deterministic Calculator (AST allowlist — NO eval)
# ---------------------------------------------------------------------------
_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def safe_eval_arithmetic(expression: str) -> float:
    cleaned = expression.strip()
    if not cleaned or len(cleaned) > 120:
        raise VasError("invalid_expression", "Expression must be 1..120 characters.")
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise VasError("invalid_expression", f"Invalid arithmetic syntax: {exc}") from exc

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return float(_UNARY_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise VasError("invalid_expression", "Exponent magnitude exceeds safe limit (100).")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise VasError("division_by_zero", "Division by zero is not permitted.")
            return float(_BIN_OPS[type(node.op)](left, right))
        raise VasError("unsafe_expression", f"Unsupported AST construct: {type(node).__name__}")

    return round(_eval(tree), 6)


class CalcInput(BaseModel):
    expression: str = Field(..., min_length=1, max_length=120, description="Pure arithmetic expression e.g. '120 + 35 + 45'")


class CalcOutput(BaseModel):
    expression: str
    result: float


async def _run_safe_calculator(_ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = CalcInput.model_validate(data)
    return CalcOutput(expression=inp.expression, result=safe_eval_arithmetic(inp.expression))


# ---------------------------------------------------------------------------
# Tool 2: Scoped Document Search on Persisted User/Tenant Artifacts
# ---------------------------------------------------------------------------
class DocSearchInput(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=20)


class DocMatch(BaseModel):
    artifact_id: str
    title: str
    content_hash: str
    score: int
    snippet: str


class DocSearchOutput(BaseModel):
    query: str
    matches: list[DocMatch]
    total_scanned: int


async def _run_document_search(ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = DocSearchInput.model_validate(data)
    terms = [t.lower() for t in inp.query.split() if len(t) >= 2]
    stmt = (
        select(Artifact)
        .where(Artifact.tenant_id == ctx.actor.tenant_id)
        .order_by(Artifact.created_at.desc())
        .limit(100)
    )
    res = await ctx.db.execute(stmt)
    docs = list(res.scalars().all())
    scored: list[DocMatch] = []
    for doc in docs:
        haystack = f"{doc.title}\n{doc.content_text}".lower()
        score = sum(haystack.count(term) for term in terms) if terms else 1
        if score > 0:
            lines = [ln.strip() for ln in doc.content_text.splitlines() if ln.strip()]
            matched_lines = [ln for ln in lines if any(t in ln.lower() for t in terms)]
            snippet = " | ".join(matched_lines[:4]) if matched_lines else (doc.content_text[:280])
            scored.append(
                DocMatch(
                    artifact_id=doc.id,
                    title=doc.title,
                    content_hash=doc.content_hash,
                    score=score,
                    snippet=snippet[:500],
                )
            )
    scored.sort(key=lambda m: m.score, reverse=True)
    return DocSearchOutput(query=inp.query, matches=scored[: inp.limit], total_scanned=len(docs))


# ---------------------------------------------------------------------------
# Tool 3: Read-Only Task DB Lookup (Real Persisted PersonalTask Rows)
# ---------------------------------------------------------------------------
class TaskLookupInput(BaseModel):
    status: Literal["all", "todo", "in_progress", "done"] = "all"
    category: str | None = None


class TaskRow(BaseModel):
    id: str
    title: str
    category: str
    priority: int
    estimated_minutes: int
    status: str
    due_at: str | None = None


class TaskLookupOutput(BaseModel):
    tasks: list[TaskRow]
    total_count: int
    open_count: int
    completed_count: int
    total_open_minutes: int


async def _run_task_lookup(ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = TaskLookupInput.model_validate(data)
    stmt = select(PersonalTask).where(
        PersonalTask.tenant_id == ctx.actor.tenant_id,
        PersonalTask.user_id == ctx.actor.user_id,
    )
    if inp.status != "all":
        stmt = stmt.where(PersonalTask.status == inp.status)
    if inp.category:
        stmt = stmt.where(PersonalTask.category == inp.category)
    stmt = stmt.order_by(PersonalTask.priority.asc(), PersonalTask.created_at.desc())
    res = await ctx.db.execute(stmt)
    rows = list(res.scalars().all())

    items = [
        TaskRow(
            id=r.id,
            title=r.title,
            category=r.category,
            priority=r.priority,
            estimated_minutes=r.estimated_minutes,
            status=r.status,
            due_at=r.due_at.isoformat() if r.due_at else None,
        )
        for r in rows
    ]
    open_rows = [r for r in rows if r.status != "done"]
    done_rows = [r for r in rows if r.status == "done"]
    return TaskLookupOutput(
        tasks=items,
        total_count=len(rows),
        open_count=len(open_rows),
        completed_count=len(done_rows),
        total_open_minutes=sum(r.estimated_minutes for r in open_rows),
    )


# ---------------------------------------------------------------------------
# Tool 4: Approval-Gated Task Create/Update (with Dry-Run, Verification & Compensation)
# ---------------------------------------------------------------------------
class TaskMutateInput(BaseModel):
    action: Literal["create", "update_status"] = "create"
    task_id: str | None = None
    title: str = Field(default="", max_length=240)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="hackathon", max_length=64)
    priority: int = Field(default=2, ge=1, le=5)
    estimated_minutes: int = Field(default=45, ge=5, le=480)
    status: Literal["todo", "in_progress", "done"] = "todo"


class TaskMutateOutput(BaseModel):
    action: str
    task_id: str
    title: str
    status: str
    previous_status: str | None = None


def _preview_task_mutate(data: BaseModel) -> str:
    inp = TaskMutateInput.model_validate(data)
    if inp.action == "create":
        return f"Create personal task '{inp.title}' (category={inp.category}, priority={inp.priority}, {inp.estimated_minutes}m)"
    return f"Update personal task {inp.task_id} status -> '{inp.status}'"


async def _run_task_mutate(ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = TaskMutateInput.model_validate(data)
    if inp.action == "create":
        if not inp.title.strip():
            raise VasError("validation_error", "Task title is required when action='create'")
        task = PersonalTask(
            tenant_id=ctx.actor.tenant_id,
            user_id=ctx.actor.user_id,
            title=inp.title.strip(),
            description=inp.description.strip(),
            category=inp.category,
            priority=inp.priority,
            estimated_minutes=inp.estimated_minutes,
            status=inp.status,
        )
        ctx.db.add(task)
        await ctx.db.flush()
        return TaskMutateOutput(action="create", task_id=task.id, title=task.title, status=task.status)

    if not inp.task_id:
        raise VasError("validation_error", "task_id is required when action='update_status'")
    stmt = select(PersonalTask).where(
        PersonalTask.tenant_id == ctx.actor.tenant_id,
        PersonalTask.user_id == ctx.actor.user_id,
        PersonalTask.id == inp.task_id,
    )
    res = await ctx.db.execute(stmt)
    task = res.scalar_one_or_none()
    if task is None:
        raise NotFoundError("Personal task not found in actor scope")
    prev = task.status
    task.status = inp.status
    if inp.status == "done":
        task.completed_at = utc_now()
    await ctx.db.flush()
    return TaskMutateOutput(
        action="update_status",
        task_id=task.id,
        title=task.title,
        status=task.status,
        previous_status=prev,
    )


async def _verify_task_mutate(
    ctx: ToolExecutionContext,
    _inp: BaseModel,
    out: BaseModel,
) -> tuple[bool, dict[str, Any]]:
    res_out = TaskMutateOutput.model_validate(out)
    stmt = select(PersonalTask).where(
        PersonalTask.tenant_id == ctx.actor.tenant_id,
        PersonalTask.user_id == ctx.actor.user_id,
        PersonalTask.id == res_out.task_id,
    )
    row = (await ctx.db.execute(stmt)).scalar_one_or_none()
    if row is None or row.status != res_out.status:
        return False, {"read_after_write": "mismatch_or_missing", "task_id": res_out.task_id}
    return True, {"read_after_write": "confirmed", "task_id": row.id, "observed_status": row.status, "title": row.title}


async def _compensate_task_mutate(
    ctx: ToolExecutionContext,
    _inp: BaseModel,
    out: BaseModel,
) -> dict[str, Any]:
    res_out = TaskMutateOutput.model_validate(out)
    stmt = select(PersonalTask).where(
        PersonalTask.tenant_id == ctx.actor.tenant_id,
        PersonalTask.user_id == ctx.actor.user_id,
        PersonalTask.id == res_out.task_id,
    )
    row = (await ctx.db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return {"compensated": False, "reason": "task_not_found"}
    if res_out.action == "create":
        await ctx.db.delete(row)
        await ctx.db.flush()
        return {"compensated": True, "action": "deleted_created_task", "task_id": res_out.task_id}
    if res_out.previous_status:
        row.status = res_out.previous_status
        await ctx.db.flush()
        return {"compensated": True, "action": "reverted_status", "task_id": res_out.task_id, "restored_status": res_out.previous_status}
    return {"compensated": False, "reason": "no_previous_status"}


# ---------------------------------------------------------------------------
# Tool 5: Read-Only Scoped Calendar Lookup (Real Persisted CalendarEvent Rows)
# ---------------------------------------------------------------------------
class CalendarLookupInput(BaseModel):
    days_ahead: int = Field(default=14, ge=1, le=90)


class CalendarEventOut(BaseModel):
    id: str
    title: str
    start_at: str
    end_at: str
    timezone: str


class CalendarLookupOutput(BaseModel):
    events: list[CalendarEventOut]
    total_count: int


async def _run_calendar_lookup(ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = CalendarLookupInput.model_validate(data)
    now = utc_now()
    horizon = now + timedelta(days=inp.days_ahead)
    stmt = (
        select(CalendarEvent)
        .where(
            CalendarEvent.tenant_id == ctx.actor.tenant_id,
            CalendarEvent.user_id == ctx.actor.user_id,
            CalendarEvent.start_at <= horizon,
        )
        .order_by(CalendarEvent.start_at.asc())
    )
    rows = list((await ctx.db.execute(stmt)).scalars().all())
    return CalendarLookupOutput(
        events=[
            CalendarEventOut(
                id=r.id,
                title=r.title,
                start_at=r.start_at.isoformat(),
                end_at=r.end_at.isoformat(),
                timezone=r.timezone,
            )
            for r in rows
        ],
        total_count=len(rows),
    )


# ---------------------------------------------------------------------------
# Tool 6: Approval-Gated Calendar Event Schedule (with Verify & Compensate)
# ---------------------------------------------------------------------------
class CalendarScheduleInput(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    description: str = Field(default="", max_length=1000)
    start_at_iso: str = Field(..., description="ISO-8601 UTC start time")
    duration_minutes: int = Field(default=60, ge=15, le=480)


class CalendarScheduleOutput(BaseModel):
    event_id: str
    title: str
    start_at: str
    end_at: str


def _preview_calendar_schedule(data: BaseModel) -> str:
    inp = CalendarScheduleInput.model_validate(data)
    return f"Schedule calendar event '{inp.title}' at {inp.start_at_iso} ({inp.duration_minutes}m)"


async def _run_calendar_schedule(ctx: ToolExecutionContext, data: BaseModel) -> BaseModel:
    inp = CalendarScheduleInput.model_validate(data)
    start_dt = datetime.fromisoformat(inp.start_at_iso.replace("Z", "+00:00"))
    end_dt = start_dt + timedelta(minutes=inp.duration_minutes)
    ev = CalendarEvent(
        tenant_id=ctx.actor.tenant_id,
        user_id=ctx.actor.user_id,
        title=inp.title.strip(),
        description=inp.description.strip(),
        start_at=start_dt,
        end_at=end_dt,
        timezone=ctx.actor.timezone,
        source="local_calendar",
    )
    ctx.db.add(ev)
    await ctx.db.flush()
    return CalendarScheduleOutput(
        event_id=ev.id,
        title=ev.title,
        start_at=ev.start_at.isoformat(),
        end_at=ev.end_at.isoformat(),
    )


async def _verify_calendar_schedule(
    ctx: ToolExecutionContext, _inp: BaseModel, out: BaseModel
) -> tuple[bool, dict[str, Any]]:
    res_out = CalendarScheduleOutput.model_validate(out)
    row = (
        await ctx.db.execute(
            select(CalendarEvent).where(
                CalendarEvent.tenant_id == ctx.actor.tenant_id,
                CalendarEvent.user_id == ctx.actor.user_id,
                CalendarEvent.id == res_out.event_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return False, {"read_after_write": "missing", "event_id": res_out.event_id}
    return True, {"read_after_write": "confirmed", "event_id": row.id, "title": row.title}


async def _compensate_calendar_schedule(
    ctx: ToolExecutionContext, _inp: BaseModel, out: BaseModel
) -> dict[str, Any]:
    res_out = CalendarScheduleOutput.model_validate(out)
    row = (
        await ctx.db.execute(
            select(CalendarEvent).where(
                CalendarEvent.tenant_id == ctx.actor.tenant_id,
                CalendarEvent.user_id == ctx.actor.user_id,
                CalendarEvent.id == res_out.event_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return {"compensated": False, "reason": "event_not_found"}
    await ctx.db.delete(row)
    await ctx.db.flush()
    return {"compensated": True, "action": "deleted_calendar_event", "event_id": res_out.event_id}


def register_builtin_tools(registry: ToolRegistry) -> ToolRegistry:
    registry.register(
        ToolSpec(
            name="document_search",
            version="1.0.0",
            description="Search scoped local documents and uploaded artifacts for matching excerpts and hashes.",
            input_model=DocSearchInput,
            output_model=DocSearchOutput,
            action_type="read",
            side_effect_level="none",
            required_permission="tools:execute_low",
            destination_scope="local_db",
            data_sensitivity="internal",
            idempotent=True,
            capability_tags=["read", "documents", "local"],
            handler=_run_document_search,
        )
    )
    registry.register(
        ToolSpec(
            name="task_db_lookup",
            version="1.0.0",
            description="Read-only lookup of the authenticated user's persisted tasks, priorities, and estimated hours.",
            input_model=TaskLookupInput,
            output_model=TaskLookupOutput,
            action_type="read",
            side_effect_level="none",
            required_permission="tools:execute_low",
            destination_scope="local_db",
            data_sensitivity="internal",
            idempotent=True,
            capability_tags=["read", "tasks", "database", "local"],
            handler=_run_task_lookup,
        )
    )
    registry.register(
        ToolSpec(
            name="safe_calculator",
            version="1.0.0",
            description="Deterministic safe arithmetic calculator using Python AST (no eval).",
            input_model=CalcInput,
            output_model=CalcOutput,
            action_type="compute",
            side_effect_level="none",
            required_permission="tools:execute_low",
            destination_scope="local_cpu",
            data_sensitivity="public",
            idempotent=True,
            capability_tags=["compute", "math", "local"],
            handler=_run_safe_calculator,
        )
    )
    registry.register(
        ToolSpec(
            name="task_mutate",
            version="1.0.0",
            description="Create or update a persisted personal task (medium risk — requires explicit single-use approval).",
            input_model=TaskMutateInput,
            output_model=TaskMutateOutput,
            action_type="write_internal",
            side_effect_level="reversible_internal",
            required_permission="tools:execute_low",
            destination_scope="local_db",
            data_sensitivity="internal",
            idempotent=False,
            capability_tags=["write", "tasks", "database", "local"],
            handler=_run_task_mutate,
            dry_run_preview=_preview_task_mutate,
            verify_hook=_verify_task_mutate,
            compensate_hook=_compensate_task_mutate,
        )
    )
    registry.register(
        ToolSpec(
            name="calendar_lookup",
            version="1.0.0",
            description="Read-only lookup of the authenticated user's persisted local calendar events.",
            input_model=CalendarLookupInput,
            output_model=CalendarLookupOutput,
            action_type="read",
            side_effect_level="none",
            required_permission="tools:execute_low",
            destination_scope="local_db",
            data_sensitivity="internal",
            idempotent=True,
            capability_tags=["read", "calendar", "local"],
            handler=_run_calendar_lookup,
        )
    )
    registry.register(
        ToolSpec(
            name="calendar_schedule",
            version="1.0.0",
            description="Schedule a new persisted local calendar event (medium risk — requires single-use human approval).",
            input_model=CalendarScheduleInput,
            output_model=CalendarScheduleOutput,
            action_type="write_internal",
            side_effect_level="reversible_internal",
            required_permission="tools:execute_low",
            destination_scope="local_db",
            data_sensitivity="internal",
            idempotent=False,
            capability_tags=["write", "calendar", "local"],
            handler=_run_calendar_schedule,
            dry_run_preview=_preview_calendar_schedule,
            verify_hook=_verify_calendar_schedule,
            compensate_hook=_compensate_calendar_schedule,
        )
    )
    return registry
