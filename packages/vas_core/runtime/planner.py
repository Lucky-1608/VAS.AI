"""Autonomous structured DAG planner and versioned plan validation (Theme 1)."""

from __future__ import annotations

from collections import deque
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.db.models import Goal, PlanVersion
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import VasError
from vas_core.models.gateway import ModelGateway
from vas_core.models.types import ChatMessage, ModelRequest, response_provenance
from vas_core.security.policy import FORBIDDEN_TOOLS
from vas_core.tools.registry import ToolRegistry


class PlanStepSpec(BaseModel):
    step_key: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    expected_output: str = Field(default="")
    depends_on: list[str] = Field(default_factory=list)
    agent_role: str = Field(default="specialist")
    tool_hint: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    risk_preview: str = Field(default="low")
    max_attempts: int = Field(default=2, ge=1, le=5)


class PlanDAGSpec(BaseModel):
    summary: str = Field(default="")
    clarifications_needed: list[str] = Field(default_factory=list)
    steps: list[PlanStepSpec] = Field(..., min_length=1, max_length=20)


def validate_plan_dag(steps: list[PlanStepSpec], registry: ToolRegistry) -> list[PlanStepSpec]:
    """Deterministically validate step keys, dependencies, cycles, and tool safety."""
    if not steps:
        raise VasError("invalid_plan", "Plan must contain at least one step.")

    by_key: dict[str, PlanStepSpec] = {}
    for step in steps:
        if step.step_key in by_key:
            raise VasError("invalid_plan", f"Duplicate step_key '{step.step_key}' in plan.")
        if step.tool_hint:
            if step.tool_hint in FORBIDDEN_TOOLS or registry.get(step.tool_hint) is None:
                raise VasError(
                    "unsupported_operation",
                    f"Step '{step.step_key}' references unsupported or forbidden tool '{step.tool_hint}'.",
                )
            spec = registry.get(step.tool_hint)
            assert spec is not None
            # Deterministic risk preview (never let planner downgrade)
            if spec.side_effect_level in {"external", "irreversible"}:
                step.risk_preview = "high"
            elif spec.side_effect_level == "reversible_internal":
                step.risk_preview = "medium"
            else:
                step.risk_preview = "low"
        by_key[step.step_key] = step

    # Check missing dependencies & self-dependency
    indegree: dict[str, int] = {k: 0 for k in by_key}
    adj: dict[str, list[str]] = {k: [] for k in by_key}
    for step in steps:
        for dep in step.depends_on:
            if dep == step.step_key:
                raise VasError("plan_cycle", f"Step '{step.step_key}' cannot depend on itself.")
            if dep not in by_key:
                raise VasError("missing_dependency", f"Step '{step.step_key}' depends on unknown step '{dep}'.")
            adj[dep].append(step.step_key)
            indegree[step.step_key] += 1

    # Kahn topological sort to reject cycles
    queue = deque([k for k, deg in indegree.items() if deg == 0])
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for nxt in adj[node]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if visited != len(by_key):
        raise VasError("plan_cycle", "Plan dependency graph contains a cycle.")

    return steps


PLAN_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["summary", "steps"],
    "properties": {
        "summary": {"type": "string"},
        "clarifications_needed": {"type": "array", "items": {"type": "string"}},
        "steps": {"type": "array"},
    },
}


class PlannerService:
    """Generates and versions editable structured DAG plans without auto-executing them."""

    def __init__(self, *, gateway: ModelGateway, registry: ToolRegistry) -> None:
        self.gateway = gateway
        self.registry = registry

    async def create_goal_with_plan(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        title: str,
        prompt: str,
        domain: str = "autonomous",
        project_id: str | None = None,
        explicit_steps: list[PlanStepSpec] | None = None,
    ) -> tuple[Goal, PlanVersion]:
        provenance = {"provider": "manual", "model": None, "is_fixture": False,
                      "degraded": False, "model_provenance": [], "verification_status": "unverified"}
        if explicit_steps is not None:
            validated_steps = validate_plan_dag(explicit_steps, self.registry)
            summary = f"Structured plan for: {title}"
            clarifications: list[str] = []
        else:
            allowed_specs = self.registry.list_for_actor(actor)
            tool_catalog = ", ".join(
                f"{sp.name} (risk={sp.side_effect_level})" for sp in allowed_specs
            )
            cleaned_prompt = f"{title} {prompt}".strip()
            lower_prompt = cleaned_prompt.lower()
            vague_phrases = {"help", "do it", "fix it", "run something", "do something", "handle this", "anything"}
            is_ambiguous = len(prompt.strip()) < 12 or prompt.strip().lower() in vague_phrases

            resp = await self.gateway.complete(
                ModelRequest(
                    task_type="planning",
                    messages=[
                        ChatMessage(
                            role="system",
                            content=(
                                "You are VAS Planner. Produce ONLY a valid JSON object matching: "
                                '{"summary": str, "clarifications_needed": [str], "steps": ['
                                '{"step_key": str, "title": str, "description": str, "expected_output": str, '
                                '"depends_on": [str], "agent_role": "planner"|"specialist"|"reviewer", '
                                '"tool_hint": str|null, "tool_args": object, "risk_preview": "low"|"medium"|"high"}]}. '
                                f"Allowed tool_hint values ONLY (or null for synthesis): {tool_catalog}. "
                                "Tailor every step strictly to the user's goal. If the goal is ambiguous, list concrete questions in clarifications_needed."
                            ),
                        ),
                        ChatMessage(role="user", content=f"Goal: {title}\nDetails: {prompt}"),
                    ],
                    json_schema=PLAN_JSON_SCHEMA,
                    require_structured=True,
                )
            )
            parsed = resp.parsed_json or {}
            provenance = {"provider": resp.provider, "model": resp.model, "is_fixture": resp.is_fixture,
                          "degraded": resp.is_fixture, "verification_status": "unverified",
                          "model_provenance": [response_provenance(resp, task_type="planning")]}
            # Normalize unknown non-forbidden tool_hint guesses from live LLMs while keeping forbidden tools strictly blocked
            raw_steps = parsed.get("steps") or []
            if isinstance(raw_steps, list):
                for st in raw_steps:
                    if isinstance(st, dict) and st.get("tool_hint"):
                        hint = str(st["tool_hint"]).strip()
                        if hint not in FORBIDDEN_TOOLS and self.registry.get(hint) is None:
                            if "calc" in hint or "math" in hint:
                                st["tool_hint"] = "safe_calculator"
                            elif "doc" in hint or "file" in hint or "search" in hint:
                                st["tool_hint"] = "document_search"
                            elif "task" in hint:
                                st["tool_hint"] = "task_db_lookup"
                            elif "calendar" in hint:
                                st["tool_hint"] = "calendar_lookup"
                            else:
                                st["tool_hint"] = None
            dag = PlanDAGSpec.model_validate(parsed)
            validated_steps = validate_plan_dag(dag.steps, self.registry)
            summary = dag.summary or f"Plan for {title}"
            clarifications = list(dag.clarifications_needed)
            if is_ambiguous and not clarifications:
                clarifications.append(
                    f"Your request ('{prompt.strip()}') is broad. Please specify the target artifact, metric, or concrete deliverable you want VAS to produce."
                )
            if "ambiguous" in lower_prompt and not clarifications:
                clarifications.append("Please clarify the specific scope, inputs, and expected output format before executing.")

        goal = Goal(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            project_id=project_id,
            title=title.strip(),
            prompt=prompt.strip(),
            domain=domain,
            status="planned",
            active_plan_version=1,
        )
        db.add(goal)
        await db.flush()

        plan = PlanVersion(
            tenant_id=actor.tenant_id,
            goal_id=goal.id,
            version=1,
            created_by=actor.user_id,
            summary=summary,
            steps_json=[s.model_dump() for s in validated_steps],
            clarifications_needed=clarifications,
            is_approved_to_run=False,
            provenance_json=provenance,
        )
        db.add(plan)
        await db.flush()
        return goal, plan

    async def edit_plan(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        goal_id: str,
        summary: str,
        steps: list[PlanStepSpec],
    ) -> PlanVersion:
        goal = await get_scoped_or_404(db, Goal, tenant_id=actor.tenant_id, record_id=goal_id, user_id=actor.user_id)
        await db.execute(select(Goal.id).where(Goal.id == goal.id).with_for_update())
        await db.refresh(goal)
        validated_steps = validate_plan_dag(steps, self.registry)
        new_version = goal.active_plan_version + 1
        previous = await self.get_active_plan(db, tenant_id=actor.tenant_id, goal_id=goal_id)
        plan = PlanVersion(
            tenant_id=actor.tenant_id,
            goal_id=goal.id,
            version=new_version,
            created_by=actor.user_id,
            summary=summary,
            steps_json=[s.model_dump() for s in validated_steps],
            clarifications_needed=[],
            is_approved_to_run=False,
            provenance_json={**previous.provenance_json, "edited_by_user": True, "verification_status": "unverified"},
        )
        db.add(plan)
        goal.active_plan_version = new_version
        await db.flush()
        return plan

    async def get_active_plan(self, db: AsyncSession, *, tenant_id: str, goal_id: str) -> PlanVersion:
        goal = await get_scoped_or_404(db, Goal, tenant_id=tenant_id, record_id=goal_id)
        stmt = select(PlanVersion).where(
            PlanVersion.tenant_id == tenant_id,
            PlanVersion.goal_id == goal.id,
            PlanVersion.version == goal.active_plan_version,
        )
        plan = (await db.execute(stmt)).scalar_one_or_none()
        if plan is None:
            raise VasError("plan_not_found", "Active plan version not found", status_code=404)
        return plan
