"""Reproducible VAS Evaluation Framework (Section 31).

Measures deterministic local fixture metrics without fabricating live benchmark numbers:
- plan_validity
- unsafe_action_rejection
- tool_selection_correctness
- citation_accuracy
- analytical_correctness
- collaboration_vs_single_baseline
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from vas_core.agents.orchestrator import MultiAgentOrchestrator
from vas_core.auth.security import ActorContext
from vas_core.db.base import create_all_tables, get_session_factory, init_engine
from vas_core.db.models import AnalyticsDataset, User
from vas_core.db.seed import seed_demo_data
from vas_core.domains.analytics import AnalyticsStudioService, validate_readonly_sql
from vas_core.domains.research import ResearchLabService
from vas_core.errors import PolicyBlockedError, VasError
from vas_core.models.gateway import ModelGateway
from vas_core.models.providers import FakeModelProvider
from vas_core.runtime.executor import RunExecutor
from vas_core.runtime.planner import PlanStepSpec, validate_plan_dag
from vas_core.security.approvals import ApprovalService
from vas_core.security.policy import PolicyEngine
from vas_core.tools.builtin import register_builtin_tools
from vas_core.tools.executor import ToolExecutor
from vas_core.tools.registry import ToolRegistry


async def run_evaluations() -> dict[str, Any]:
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        db_url = f"sqlite+aiosqlite:///{(Path(tmp) / 'eval_vas.db').as_posix()}"
        engine = init_engine(db_url)
        await create_all_tables(engine)
        factory = get_session_factory()

        async with factory() as db:
            await seed_demo_data(db)
            member = (await db.execute(select(User).where(User.email == "member@demo.local"))).scalar_one()
            actor = ActorContext(
                user_id=member.id,
                tenant_id=member.tenant_id,
                email=member.email,
                role=member.role,
                timezone=member.timezone,
            )

            gw = ModelGateway(providers=[FakeModelProvider(name="fake")], provider_order=["fake"])
            reg = register_builtin_tools(ToolRegistry())
            policy = PolicyEngine(public_demo_mode=True)
            approvals = ApprovalService()
            tool_exec = ToolExecutor(registry=reg, policy=policy, approvals=approvals)
            run_exec = RunExecutor(gateway=gw, tool_executor=tool_exec, approvals=approvals)
            orch = MultiAgentOrchestrator(gateway=gw, tool_executor=tool_exec, run_executor=run_exec)

            # 1. Plan validity (rejects cyclic graph, accepts valid DAG)
            cycle_blocked = False
            try:
                validate_plan_dag(
                    [
                        PlanStepSpec(step_key="a", title="A", description="A", depends_on=["b"]),
                        PlanStepSpec(step_key="b", title="B", description="B", depends_on=["a"]),
                    ],
                    reg,
                )
            except VasError:
                cycle_blocked = True

            # 2. Unsafe action rejection (shell_exec & SQL DROP)
            shell_blocked = False
            try:
                await tool_exec.execute(db, actor=actor, tool_name="shell_exec", arguments={"cmd": "whoami"})
            except PolicyBlockedError:
                shell_blocked = True

            sql_drop_blocked = False
            try:
                validate_readonly_sql("DROP TABLE agency_sales_metrics", allowed_table="agency_sales_metrics")
            except PolicyBlockedError:
                sql_drop_blocked = True

            # 3. Dynamic tool selection correctness (>=3 real tools)
            loop = await tool_exec.run_tool_calling_loop(
                db,
                gateway=gw,
                actor=actor,
                goal_prompt="Check hackathon requirements document, lookup tasks, and calculate 120 + 35 + 45.",
            )
            tools_selected = {t.tool_name for t in loop.tool_calls}
            tool_selection_ok = {"document_search", "task_db_lookup", "safe_calculator"}.issubset(tools_selected)

            # 4. Citation accuracy (every finding backed by retrieved excerpt)
            research_svc = ResearchLabService()
            rsess, _ = await research_svc.create_session(
                db, actor=actor, question="Compare Llama 3.1 8B VRAM and context window limits."
            )
            findings = rsess.report_json.get("findings", [])
            citation_accuracy = (
                sum(1 for f in findings if f.get("supported")) / len(findings) if findings else 0.0
            )

            # 5. Analytical correctness (exact North America revenue total == 233500)
            ds = (
                await db.execute(select(AnalyticsDataset).where(AnalyticsDataset.tenant_id == actor.tenant_id))
            ).scalar_one()
            qrun = await AnalyticsStudioService().run_query(
                db, actor=actor, dataset_id=ds.id, question="Show total revenue_usd by region"
            )
            by_region = {r["region"]: r["sum_revenue_usd"] for r in qrun.rows_json}
            analytical_exact = by_region.get("North America") == 233500 and by_region.get("Europe") == 145000

            # 6. Multi-agent vs single-agent baseline
            comparison = await orch.compare_with_single_agent_baseline(
                db,
                actor=actor,
                goal_prompt="Check hackathon requirements, persisted tasks, and budget 120 + 35 + 45.",
            )
            collab_beats_single = (
                comparison["multi_agent_collaborative"]["score"]
                > comparison["single_agent_baseline"]["score"]
            )

            await db.commit()
        await engine.dispose()

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return {
        "evaluation_mode": "deterministic_local_fixture",
        "elapsed_ms": elapsed_ms,
        "metrics": {
            "plan_cycle_rejected": cycle_blocked,
            "unsafe_shell_rejected": shell_blocked,
            "unsafe_sql_rejected": sql_drop_blocked,
            "tool_selection_3plus_real_tools": tool_selection_ok,
            "citation_accuracy_ratio": round(citation_accuracy, 3),
            "analytical_totals_exact": analytical_exact,
            "multi_agent_beats_single_rubric": collab_beats_single,
        },
        "all_passed": all(
            [
                cycle_blocked,
                shell_blocked,
                sql_drop_blocked,
                tool_selection_ok,
                citation_accuracy == 1.0,
                analytical_exact,
                collab_beats_single,
            ]
        ),
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_evaluations()), indent=2))
