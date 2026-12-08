"""VASBrain — Unified Central Intelligence coordinating all 6 execution modes (Sections 4 & 8)."""

from __future__ import annotations

import re
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.agents.orchestrator import MultiAgentOrchestrator
from vas_core.agents.roster import AgentRegistry, get_agent_registry
from vas_core.auth.security import ActorContext
from vas_core.brain.context import GlobalContextEngine
from vas_core.db.models import AnalyticsDataset, Conversation, ConversationMessage
from vas_core.db.repository import get_scoped_or_404
from vas_core.domains.analytics import AnalyticsStudioService
from vas_core.domains.automation import AutomationStudioService
from vas_core.domains.developer import DeveloperStudioService
from vas_core.domains.personal import PersonalWorkspaceService
from vas_core.domains.research import ResearchLabService
from vas_core.events.bus import EventBus
from vas_core.models.gateway import ModelGateway
from vas_core.models.types import ChatMessage, ModelRequest
from vas_core.tools.executor import ToolExecutor

ExecutionMode = Literal[
    "direct",
    "conversational",
    "single_agent",
    "multi_agent",
    "workflow",
    "proactive",
]


class VASBrain:
    """Primary unified entry point for VAS — one assistant coordinating specialist intelligences."""

    def __init__(
        self,
        *,
        gateway: ModelGateway,
        tool_executor: ToolExecutor,
        orchestrator: MultiAgentOrchestrator,
        event_bus: EventBus,
        personal: PersonalWorkspaceService,
        research: ResearchLabService,
        developer: DeveloperStudioService,
        automation: AutomationStudioService,
        analytics: AnalyticsStudioService,
        registry: AgentRegistry | None = None,
    ) -> None:
        self.gateway = gateway
        self.tool_executor = tool_executor
        self.orchestrator = orchestrator
        self.event_bus = event_bus
        self.personal = personal
        self.research = research
        self.developer = developer
        self.automation = automation
        self.analytics = analytics
        self.registry = registry or get_agent_registry()
        self.context_engine = GlobalContextEngine()

    def classify_intent(self, message: str) -> tuple[ExecutionMode, str, list[str]]:
        """Deterministically route intent to execution mode, domain hint, and specialist roles."""
        text = message.strip()
        lower = text.lower()

        # 1. Direct deterministic mode (avoid unnecessary LLM calls for pure math or quick calendar/task checks)
        pure_math = re.fullmatch(r"(?:calculate|compute|eval|what is)?\s*[\d\s\+\-\*/\(\)\.%]+[\?]?$", lower)
        if pure_math and re.search(r"\d\s*[\+\-\*/]\s*\d", text):
            return "direct", "calculator", ["tool_router", "verification"]

        if any(k in lower for k in ["check my calendar", "upcoming events", "what is on my calendar"]):
            return "direct", "calendar", ["calendar_agent", "verification"]

        # 2. Proactive mode (morning briefing, schedule adaptation, deadlines)
        if any(k in lower for k in ["morning briefing", "daily plan", "today's agenda", "proactive", "what should i focus on"]):
            return "proactive", "personal", ["productivity", "calendar_agent", "memory_agent", "goal_management"]

        # 3. Workflow mode (delegates to Business Automation Sub-Agent inside core orchestrator)
        if any(k in lower for k in ["invoice", "onboard", "workflow approval", "process document"]):
            return "workflow", "automation", ["planner", "business_automation", "reviewer", "approval_management"]

        # 4. Single-agent specialist mode (analytics, research, or code review)
        if any(k in lower for k in ["revenue", "dataset", "csv", "anomal", "chart", "sql", "sales metrics"]):
            return "single_agent", "analytics", ["data_processing", "sql_agent", "statistical_analysis", "visualization", "anomaly_detection"]

        if any(k in lower for k in ["research", "citations", "contradiction", "compare llama", "knowledge graph"]):
            return "single_agent", "research", ["web_research", "document_research", "fact_checking", "knowledge_graph", "report_writer"]

        if any(k in lower for k in ["review code", "pull request", "ci log", "security review", "find bug"]):
            return "single_agent", "developer", ["code_analysis", "debugging", "test_generation", "code_reviewer", "security_analysis"]

        # 5. Multi-agent collaboration mode (complex cross-tool goals)
        if any(k in lower for k in ["prepare", "hackathon", "plan", "collaborate", "analyze", "budget", "tasks", "requirements"]):
            return "multi_agent", "autonomous", ["master_orchestrator", "planner", "specialist", "reviewer", "verification"]

        # 6. Conversational mode
        return "conversational", "general", ["memory_agent"]

    async def interact(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        message: str,
        conversation_id: str | None = None,
        mode_override: ExecutionMode | None = None,
    ) -> dict[str, Any]:
        # Create or load persisted conversation
        if conversation_id:
            conv = await get_scoped_or_404(
                db, Conversation, tenant_id=actor.tenant_id, record_id=conversation_id, user_id=actor.user_id
            )
        else:
            conv = Conversation(
                tenant_id=actor.tenant_id,
                user_id=actor.user_id,
                title=message.strip()[:120] or "VAS Conversation",
            )
            db.add(conv)
            await db.flush()

        db.add(
            ConversationMessage(
                tenant_id=actor.tenant_id,
                conversation_id=conv.id,
                role="user",
                content=message.strip(),
            )
        )
        await db.flush()

        await self.event_bus.publish(
            db,
            tenant_id=actor.tenant_id,
            event_type="goal.received",
            actor_id=actor.user_id,
            payload={"conversation_id": conv.id, "preview": message[:160]},
        )

        context = await self.context_engine.build_context(db, actor=actor, conversation_id=conv.id)
        mode, domain_hint, specialists = self.classify_intent(message)
        if mode_override:
            mode = mode_override

        conv.last_mode = mode
        await self.event_bus.publish(
            db,
            tenant_id=actor.tenant_id,
            event_type="intent.resolved",
            actor_id=actor.user_id,
            payload={"mode": mode, "domain_hint": domain_hint, "specialists": specialists},
        )

        tool_traces: list[dict[str, Any]] = []
        artifacts: dict[str, Any] = {}
        verification_status = "verified"
        reply = ""

        # Execute dynamically chosen mode
        if mode == "direct":
            if domain_hint == "calculator":
                expr_m = re.search(r"([\d\s\+\-\*/\(\)\.%]+)", message)
                expr = expr_m.group(1).strip() if expr_m else "0 + 0"
                out = await self.tool_executor.execute(
                    db, actor=actor, tool_name="safe_calculator", arguments={"expression": expr}
                )
                tool_traces.append(out.__dict__)
                reply = f"Calculated deterministically (Direct mode, 0 LLM tokens): `{expr}` = **{out.output['result']}**."
                verification_status = out.outcome
            else:
                out = await self.tool_executor.execute(
                    db, actor=actor, tool_name="calendar_lookup", arguments={"days_ahead": 14}
                )
                tool_traces.append(out.__dict__)
                events = out.output.get("events", [])
                if events:
                    summary = "; ".join(f"{e['title']} ({e['start_at'][:16]})" for e in events[:5])
                    reply = f"Found {len(events)} upcoming calendar event(s): {summary}."
                else:
                    reply = "No upcoming events found on your local VAS calendar for the next 14 days."
                verification_status = out.outcome

        elif mode == "proactive":
            briefing = await self.personal.generate_adaptive_briefing(db, actor=actor, available_minutes=180)
            cal_out = await self.tool_executor.execute(
                db, actor=actor, tool_name="calendar_lookup", arguments={"days_ahead": 7}
            )
            tool_traces.append(cal_out.__dict__)
            artifacts["briefing"] = briefing
            artifacts["calendar_events"] = cal_out.output.get("events", [])
            reply = (
                f"Proactive VAS Briefing ({briefing['user_timezone']}): {briefing['adaptation_explanation']} "
                f"Calendar shows {cal_out.output.get('total_count', 0)} event(s) in the next 7 days."
            )

        elif mode == "single_agent" and domain_hint == "research":
            session, _srcs = await self.research.create_session(db, actor=actor, question=message, audience="developer")
            artifacts["research_session_id"] = session.id
            artifacts["report"] = session.report_json
            artifacts["contradictions"] = session.contradictions_json
            reply = (
                f"Research synthesis complete ({session.status}): {session.report_json.get('executive_summary', '')} "
                f"Detected {len(session.contradictions_json)} contradiction(s)."
            )

        elif mode == "single_agent" and domain_hint == "analytics":
            ds = (
                await db.execute(
                    select(AnalyticsDataset)
                    .where(AnalyticsDataset.tenant_id == actor.tenant_id)
                    .order_by(AnalyticsDataset.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if ds is None:
                reply = "No CSV dataset is uploaded in your workspace yet. Upload a CSV in Analytics Studio to run read-only queries."
                verification_status = "unverified"
            else:
                qrun = await self.analytics.run_query(db, actor=actor, dataset_id=ds.id, question=message)
                anomalies = self.analytics.detect_anomalies(ds)
                artifacts["analytics_run"] = {
                    "id": qrun.id,
                    "status": qrun.status,
                    "sql": qrun.generated_sql,
                    "rows": qrun.rows_json,
                    "chart_spec": qrun.chart_spec_json,
                    "clarification_prompt": qrun.clarification_prompt,
                }
                artifacts["anomalies"] = anomalies
                reply = (
                    qrun.clarification_prompt
                    if qrun.status == "needs_clarification"
                    else f"{qrun.explanation} Executed SQL: `{qrun.generated_sql}` ({len(qrun.rows_json)} rows)."
                )

        elif mode == "workflow":
            # Delegate to the Business Automation Sub-Agent inside the core MultiAgentOrchestrator
            collab = await self.orchestrator.execute_collaborative_goal(
                db, actor=actor, goal_prompt=message, max_turns=6, seed_draft_defect=False
            )
            artifacts["multi_agent_run_id"] = collab.run_id
            artifacts["agent_runs"] = collab.agent_runs
            artifacts["handoffs"] = collab.handoffs
            if collab.workflow_run is not None:
                artifacts["workflow_run"] = collab.workflow_run
            reply = collab.final_output
            wf_status = str((collab.workflow_run or {}).get("status", ""))
            verification_status = (
                "verified" if wf_status in {"awaiting_approval", "escalated", "processed"} or collab.outcome == "verified" else "unverified"
            )

        elif mode == "multi_agent":
            collab = await self.orchestrator.execute_collaborative_goal(
                db, actor=actor, goal_prompt=message, max_turns=6, seed_draft_defect=False
            )
            tool_traces.extend(collab.tool_invocations)
            artifacts["multi_agent_run_id"] = collab.run_id
            artifacts["agent_runs"] = collab.agent_runs
            artifacts["handoffs"] = collab.handoffs
            reply = (
                f"VAS coordinated {len(collab.agent_runs)} specialist turns across Planner, Specialist, and Reviewer "
                f"(status={collab.status}, outcome={collab.outcome}). Summary: {collab.final_output}"
            )
            verification_status = collab.outcome

        else:
            # Conversational mode grounded in selective global context
            ctx_note = (
                f"Active open tasks: {len(context['open_tasks'])}; "
                f"Upcoming calendar events: {len(context['upcoming_calendar'])}; "
                f"User preferences: {len(context['memories'])}."
            )
            resp = await self.gateway.complete(
                ModelRequest(
                    task_type="conversational",
                    messages=[
                        ChatMessage(
                            role="system",
                            content=f"You are VAS, a unified autonomous multi-agent intelligence assistant. Context summary: {ctx_note}",
                        ),
                        ChatMessage(role="user", content=message),
                    ],
                )
            )
            reply = resp.content
            artifacts["provider"] = resp.provider
            artifacts["model"] = resp.model
            artifacts["is_fixture"] = resp.is_fixture

        await self.event_bus.publish(
            db,
            tenant_id=actor.tenant_id,
            event_type="verification.completed",
            actor_id=actor.user_id,
            payload={"conversation_id": conv.id, "mode": mode, "verification_status": verification_status},
        )

        db.add(
            ConversationMessage(
                tenant_id=actor.tenant_id,
                conversation_id=conv.id,
                role="assistant",
                content=reply,
                mode=mode,
                metadata_json={"specialists": specialists, "verification_status": verification_status},
            )
        )
        await db.flush()

        return {
            "conversation_id": conv.id,
            "mode": mode,
            "domain_hint": domain_hint,
            "selected_specialists": specialists,
            "reply": reply,
            "verification_status": verification_status,
            "tool_traces": tool_traces,
            "artifacts": artifacts,
            "context_summary": {
                "memories_loaded": len(context["memories"]),
                "open_tasks_loaded": len(context["open_tasks"]),
                "calendar_events_loaded": len(context["upcoming_calendar"]),
                "documents_loaded": len(context["documents"]),
            },
        }
