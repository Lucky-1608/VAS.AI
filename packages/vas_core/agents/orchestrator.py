"""Multi-Agent Orchestrator with typed handoffs, critique/revision loop, and turn caps (Theme 3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.agents.roster import AGENT_ROSTER
from vas_core.auth.security import ActorContext
from vas_core.db.models import AgentRun, Artifact, Goal, HandoffRecord, Run
from vas_core.errors import PolicyBlockedError
from vas_core.models.gateway import ModelGateway
from vas_core.models.types import ChatMessage, ModelRequest, response_provenance
from vas_core.runtime.executor import RunExecutor
from vas_core.tools.executor import ToolExecutor


@dataclass
class MultiAgentResult:
    run_id: str
    status: str
    outcome: str
    final_output: str
    revisions: int
    total_turns: int
    agent_runs: list[dict[str, Any]] = field(default_factory=list)
    handoffs: list[dict[str, Any]] = field(default_factory=list)
    tool_invocations: list[dict[str, Any]] = field(default_factory=list)
    escalated: bool = False
    workflow_run: dict[str, Any] | None = None
    provider: str = ""
    model: str = ""
    is_fixture: bool = False
    degraded: bool = False
    model_provenance: list[dict[str, Any]] = field(default_factory=list)
    reviewer_kind: str = "deterministic_service"


class MultiAgentOrchestrator:
    """Coordinates distinct Planner -> Specialist / Sub-Agent -> Reviewer roles through shared runtime & policy."""

    def __init__(
        self,
        *,
        gateway: ModelGateway,
        tool_executor: ToolExecutor,
        run_executor: RunExecutor,
        automation: Any | None = None,
    ) -> None:
        self.gateway = gateway
        self.tool_executor = tool_executor
        self.run_executor = run_executor
        self.automation = automation

    async def execute_collaborative_goal(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        goal_prompt: str,
        max_turns: int = 6,
        seed_draft_defect: bool = False,
        force_non_converging: bool = False,
        attempt_denied_tool_in_reviewer: bool = False,
    ) -> MultiAgentResult:
        goal = Goal(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            title=goal_prompt[:120],
            prompt=goal_prompt,
            domain="multi_agent",
            status="running",
        )
        db.add(goal)
        await db.flush()

        run = Run(
            tenant_id=actor.tenant_id,
            goal_id=goal.id,
            plan_version=1,
            user_id=actor.user_id,
            status="running",
            outcome="unverified",
        )
        db.add(run)
        await db.flush()

        agent_runs_out: list[dict[str, Any]] = []
        handoffs_out: list[dict[str, Any]] = []
        tool_traces: list[dict[str, Any]] = []
        turn = 0
        revisions = 0
        provenance: list[dict[str, Any]] = []

        # Detect whether this goal should delegate to the core Business Automation Sub-Agent
        lower_goal = goal_prompt.lower()
        is_business_auto = self.automation is not None and any(
            k in lower_goal
            for k in ["invoice", "onboard", "workflow approval", "process document", "client enquiry", "po limit"]
        )
        worker_role = "business_automation" if is_business_auto else "specialist"
        workflow_run_out: dict[str, Any] | None = None

        # ------------------------------------------------------------------
        # Turn 1: PLANNER — decomposes goal and establishes verifiable criteria
        # ------------------------------------------------------------------
        turn += 1
        planner_spec = AGENT_ROSTER["planner"]
        criteria = (
            [
                "Extract structured business fields from the request.",
                "Enforce deterministic PO/approval or escalation gate.",
                "Guarantee auto_paid=False (never auto-execute financial payouts).",
            ]
            if is_business_auto
            else [
                "Cite persisted document requirements if relevant.",
                "Include verified numeric calculation via safe_calculator.",
                "Include actual persisted user task status from task_db_lookup.",
            ]
        )
        planner_resp = await self.gateway.complete(
            ModelRequest(
                task_type="planner",
                messages=[
                    ChatMessage(role="system", content=planner_spec.system_instructions),
                    ChatMessage(role="user", content=f"Decompose goal: {goal_prompt}"),
                ],
            )
        )
        planner_provenance = response_provenance(planner_resp, task_type="planner")
        provenance.append(planner_provenance)
        plan_artifact = Artifact(
            tenant_id=actor.tenant_id,
            owner_id=actor.user_id,
            run_id=run.id,
            domain="multi_agent",
            kind="planner_brief",
            title="Deterministic Evidence Checklist",
            content_text="\n".join(criteria),
            metadata_json={"author_role": "planner", "criteria": criteria, "criteria_source": "deterministic_checklist", "model_provenance": [planner_provenance]},
        )
        db.add(plan_artifact)
        await db.flush()

        planner_run = AgentRun(
            tenant_id=actor.tenant_id,
            run_id=run.id,
            agent_role="planner",
            turn_index=turn,
            status="completed",
            summary=f"Recorded planner brief alongside {len(criteria)} deterministic checklist criteria.",
            output_json={"criteria": criteria, "brief": planner_resp.content, "model_provenance": [planner_provenance]},
            tokens_used=planner_resp.usage.total_tokens or 0,
        )
        db.add(planner_run)
        await db.flush()
        agent_runs_out.append(self._serialize_agent_run(planner_run))

        handoff_1 = HandoffRecord(
            tenant_id=actor.tenant_id,
            run_id=run.id,
            from_role="planner",
            to_role=worker_role,
            turn_index=turn,
            rationale=f"Handing scoped acceptance criteria to {worker_role} for verified execution.",
            artifact_ids=[plan_artifact.id],
            payload_json={"criteria": criteria},
        )
        db.add(handoff_1)
        await db.flush()
        handoffs_out.append(self._serialize_handoff(handoff_1))

        await self.run_executor.append_event(
            db,
            tenant_id=actor.tenant_id,
            run_id=run.id,
            actor_role="planner",
            event_type="agent.handoff",
            payload={"from": "planner", "to": worker_role, "artifact_id": plan_artifact.id},
        )

        # ------------------------------------------------------------------
        # Iterative Specialist <-> Reviewer Loop (bounded by max_turns)
        # ------------------------------------------------------------------
        specialist_spec = AGENT_ROSTER["specialist"]
        reviewer_spec = AGENT_ROSTER["reviewer"]
        reviewer_feedback: list[str] = []
        final_draft = ""
        final_verdict = "revise"

        while turn < max_turns:
            # SPECIALIST TURN
            turn += 1
            if turn > max_turns:
                break

            if is_business_auto and self.automation is not None:
                # Core Business Automation Sub-Agent execution (invoice PO check or onboarding)
                if "invoice" in lower_goal:
                    inv_res = await self.automation.process_invoice_document(
                        db,
                        actor=actor,
                        idempotency_key=f"core-auto-inv-{run.id[:8]}-{revisions}",
                        raw_text=goal_prompt,
                    )
                    workflow_run_out = inv_res
                    specialist_output = {
                        "draft": (
                            f"Business Automation Sub-Agent processed invoice (status={inv_res['status']}): "
                            f"{inv_res['decision_reason']} Payments are never auto-executed; human manager review enforced."
                        ),
                        "evidence_tools": ["business_automation_invoice", "policy_engine"],
                        "workflow_run": inv_res,
                    }
                else:
                    wf_run = await self.automation.submit_enquiry(
                        db,
                        actor=actor,
                        workflow_slug="agency-client-onboarding",
                        idempotency_key=f"core-auto-enq-{run.id[:8]}-{revisions}",
                        payload={"message": goal_prompt},
                    )
                    workflow_run_out = {
                        "id": wf_run.id,
                        "status": wf_run.status,
                        "decision_reason": wf_run.decision_reason,
                        "escalation_reason": wf_run.escalation_reason,
                        "approval_id": wf_run.approval_id,
                    }
                    specialist_output = {
                        "draft": f"Business Automation Sub-Agent routed workflow (status={wf_run.status}): {wf_run.decision_reason}",
                        "evidence_tools": ["business_automation_onboarding", "policy_engine"],
                        "workflow_run": workflow_run_out,
                    }
            elif seed_draft_defect and revisions == 0:
                # Deliberately omit calculator & task lookup on first pass so Reviewer catches it
                doc_out = await self.tool_executor.execute(
                    db,
                    actor=actor,
                    tool_name="document_search",
                    arguments={"query": "hackathon budget deadline"},
                    run_id=run.id,
                )
                tool_traces.append(doc_out.__dict__)
                specialist_output = {
                    "draft": "Initial draft from document notes only (missing budget total and persisted task status).",
                    "evidence_tools": ["document_search"],
                    "doc_matches": len(doc_out.output.get("matches", [])),
                }
            else:
                loop_res = await self.tool_executor.run_tool_calling_loop(
                    db,
                    gateway=self.gateway,
                    actor=actor,
                    goal_prompt=(
                        f"{goal_prompt}\nAddress criteria: {criteria}\n"
                        + (f"Fix reviewer issues: {reviewer_feedback}" if reviewer_feedback else "")
                    ),
                    allowlist=set(specialist_spec.authorized_tools - {"task_mutate"}),
                    run_id=run.id,
                )
                for tc in loop_res.tool_calls:
                    tool_traces.append(tc.__dict__)
                provenance.extend(loop_res.model_provenance)
                used_tools = [tc.tool_name for tc in loop_res.tool_calls]
                specialist_output = {
                    "draft": loop_res.final_answer,
                    "evidence_tools": used_tools,
                    "tool_results": [tc.output for tc in loop_res.tool_calls],
                    "provider": loop_res.provider,
                    "model": loop_res.model,
                    "is_fixture": loop_res.is_fixture,
                    "degraded": loop_res.degraded,
                    "model_provenance": loop_res.model_provenance,
                }

            final_draft = str(specialist_output["draft"])
            spec_artifact = Artifact(
                tenant_id=actor.tenant_id,
                owner_id=actor.user_id,
                run_id=run.id,
                domain="multi_agent",
                kind="specialist_draft",
                title=f"Specialist Draft (Revision {revisions})",
                content_text=final_draft,
                metadata_json={
                    "author_role": worker_role,
                    "revision": revisions,
                    "tools": specialist_output["evidence_tools"],
                    "model_provenance": specialist_output.get("model_provenance", []),
                },
            )
            db.add(spec_artifact)
            await db.flush()

            spec_run = AgentRun(
                tenant_id=actor.tenant_id,
                run_id=run.id,
                agent_role=worker_role,
                turn_index=turn,
                status="completed",
                summary=f"Produced draft (rev {revisions}) using tools: {specialist_output['evidence_tools']}",
                output_json=specialist_output,
            )
            db.add(spec_run)
            await db.flush()
            agent_runs_out.append(self._serialize_agent_run(spec_run))

            h_to_rev = HandoffRecord(
                tenant_id=actor.tenant_id,
                run_id=run.id,
                from_role=worker_role,
                to_role="reviewer",
                turn_index=turn,
                rationale=f"Submitting {worker_role} observations to the deterministic checklist reviewer.",
                artifact_ids=[spec_artifact.id],
                payload_json={"revision": revisions, "tools_used": specialist_output["evidence_tools"]},
            )
            db.add(h_to_rev)
            await db.flush()
            handoffs_out.append(self._serialize_handoff(h_to_rev))

            # REVIEWER TURN
            if turn >= max_turns:
                break
            turn += 1

            # Verify Reviewer cannot execute denied write tools
            if attempt_denied_tool_in_reviewer:
                if "task_mutate" not in reviewer_spec.authorized_tools:
                    raise PolicyBlockedError("Reviewer agent is not authorized to invoke write tool 'task_mutate'.")

            issues: list[str] = []
            used_set = set(specialist_output["evidence_tools"])
            if is_business_auto:
                if not workflow_run_out or workflow_run_out.get("auto_paid") is True:
                    issues.append("Business automation sub-agent must never auto-execute financial payouts.")
                if seed_draft_defect and revisions == 0:
                    issues.append("Confirm escalation/approval policy audit before finalizing.")
            else:
                if "safe_calculator" not in used_set:
                    issues.append("Missing deterministic safe_calculator verification for numeric totals.")
                if "task_db_lookup" not in used_set:
                    issues.append("Missing persisted task_db_lookup evidence.")
            if force_non_converging:
                issues.append("Forced unresolved acceptance issue to verify turn-cap termination.")

            if issues:
                final_verdict = "revise"
                reviewer_feedback = issues
            else:
                final_verdict = "accept"
                reviewer_feedback = []

            rev_run = AgentRun(
                tenant_id=actor.tenant_id,
                run_id=run.id,
                agent_role="reviewer",
                turn_index=turn,
                status="completed",
                summary="Deterministic evidence checklist passed; answer correctness is not independently verified." if final_verdict == "accept" else f"Checklist requested revision ({len(issues)} issues).",
                output_json={
                    "verdict": final_verdict,
                    "issues": issues,
                    "checked_tools": sorted(used_set),
                    "execution_kind": "deterministic_service",
                    "scope": "Tool-presence/workflow checklist only; no independent model critique.",
                },
                verdict=final_verdict,
                issues_json=issues,
            )
            db.add(rev_run)
            await db.flush()
            agent_runs_out.append(self._serialize_agent_run(rev_run))

            await self.run_executor.append_event(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                actor_role="reviewer",
                event_type="agent.review_verdict",
                payload={"verdict": final_verdict, "issues": issues, "turn": turn},
            )

            if final_verdict == "accept":
                h_final = HandoffRecord(
                    tenant_id=actor.tenant_id,
                    run_id=run.id,
                    from_role="reviewer",
                    to_role="final",
                    turn_index=turn,
                    rationale="Deterministic evidence checklist passed; synthesis remains subject to its provenance.",
                    artifact_ids=[spec_artifact.id],
                    payload_json={"verdict": "accept"},
                )
                db.add(h_final)
                await db.flush()
                handoffs_out.append(self._serialize_handoff(h_final))
                break

            revisions += 1
            h_back = HandoffRecord(
                tenant_id=actor.tenant_id,
                run_id=run.id,
                from_role="reviewer",
                to_role=worker_role,
                turn_index=turn,
                rationale=f"Returning draft to {worker_role} with concrete critique items.",
                artifact_ids=[spec_artifact.id],
                payload_json={"issues": issues},
            )
            db.add(h_back)
            await db.flush()
            handoffs_out.append(self._serialize_handoff(h_back))

        escalated = final_verdict != "accept"
        is_fixture = any(p["is_fixture"] for p in provenance)
        last_inference = provenance[-1] if provenance else {}
        run.status = "blocked" if escalated else "done"
        run.outcome = "unverified" if escalated or is_fixture else "verified"
        run.final_summary = (
            f"Collaboration {'escalated at turn cap' if escalated else 'passed the deterministic evidence checklist'} "
            f"after {turn} turns and {revisions} revision(s)."
            + (" Offline fixture reasoning is not a verified goal answer." if is_fixture else "")
        )
        run.report_json = {
            "total_turns": turn,
            "revisions": revisions,
            "verdict": final_verdict,
            "escalated": escalated,
            "tool_count": len(tool_traces),
            "provider": last_inference.get("provider", ""),
            "model": last_inference.get("model", ""),
            "is_fixture": is_fixture,
            "degraded": is_fixture,
            "model_provenance": provenance,
            "reviewer_kind": "deterministic_service",
        }
        goal.status = run.status
        await db.flush()

        return MultiAgentResult(
            run_id=run.id,
            status=run.status,
            outcome=run.outcome,
            final_output=final_draft,
            revisions=revisions,
            total_turns=turn,
            agent_runs=agent_runs_out,
            handoffs=handoffs_out,
            tool_invocations=tool_traces,
            escalated=escalated,
            workflow_run=workflow_run_out,
            provider=last_inference.get("provider", ""),
            model=last_inference.get("model", ""),
            is_fixture=is_fixture,
            degraded=is_fixture,
            model_provenance=provenance,
        )

    async def compare_with_single_agent_baseline(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        goal_prompt: str,
    ) -> dict[str, Any]:
        """Reproducible fixture rubric comparing single-pass draft vs Planner+Specialist+Reviewer."""
        single_resp = await self.gateway.complete(
            ModelRequest(
                task_type="single_baseline",
                messages=[
                    ChatMessage(role="system", content="Answer briefly without calling external tools."),
                    ChatMessage(role="user", content=goal_prompt),
                ],
            )
        )
        multi = await self.execute_collaborative_goal(
            db,
            actor=actor,
            goal_prompt=goal_prompt,
            seed_draft_defect=True,
        )
        return {
            "provider": multi.provider,
            "model": multi.model,
            "is_fixture": single_resp.is_fixture or multi.is_fixture,
            "degraded": single_resp.is_fixture or multi.degraded,
            "model_provenance": [response_provenance(single_resp, task_type="single_baseline"), *multi.model_provenance],
            "rubric": ["used_real_tools", "verified_numeric_calc", "deterministic_checklist_pass"],
            "single_agent_baseline": {
                "output_preview": single_resp.content[:200],
                "used_real_tools": False,
                "verified_numeric_calc": False,
                "independent_review_pass": False,
                "deterministic_checklist_pass": False,
                "provider": single_resp.provider,
                "model": single_resp.model,
                "is_fixture": single_resp.is_fixture,
                "degraded": single_resp.is_fixture,
                "score": 0,
            },
            "multi_agent_collaborative": {
                "run_id": multi.run_id,
                "revisions": multi.revisions,
                "used_real_tools": len(multi.tool_invocations) >= 3,
                "verified_numeric_calc": any(t["tool_name"] == "safe_calculator" for t in multi.tool_invocations),
                "independent_review_pass": False,
                "deterministic_checklist_pass": not multi.escalated,
                "provider": multi.provider,
                "model": multi.model,
                "is_fixture": multi.is_fixture,
                "degraded": multi.degraded,
                "model_provenance": multi.model_provenance,
                "score": 3 if not multi.escalated else 1,
            },
            "note": "Scores count tool/checklist features, not answer quality or independent model review. Fixture reasoning remains unverified; this is not a benchmark of intelligence.",
        }

    @staticmethod
    def _serialize_agent_run(row: AgentRun) -> dict[str, Any]:
        return {
            "id": row.id,
            "agent_role": row.agent_role,
            "execution_kind": (AGENT_ROSTER[row.agent_role].execution_kind if row.agent_role in AGENT_ROSTER else "deterministic_service"),
            "turn_index": row.turn_index,
            "status": row.status,
            "summary": row.summary,
            "verdict": row.verdict,
            "issues": row.issues_json,
            "output": row.output_json,
        }

    @staticmethod
    def _serialize_handoff(row: HandoffRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "from_role": row.from_role,
            "to_role": row.to_role,
            "turn_index": row.turn_index,
            "rationale": row.rationale,
            "artifact_ids": row.artifact_ids,
        }
