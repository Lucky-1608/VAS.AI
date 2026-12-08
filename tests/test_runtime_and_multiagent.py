"""Local editable DAG, bounded retry, approval, worker lease, and collaboration tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from vas_core.auth.security import ActorContext
from vas_core.config import utc_now
from vas_core.db.models import RunStep
from vas_core.errors import PolicyBlockedError, VasError
from vas_core.runtime.planner import PlanStepSpec, validate_plan_dag

from apps.api.deps import get_services
from apps.worker.main import run_worker_tick
from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_theme1_editable_dag_replan_approval_cancel_rerun_and_worker_recovery(test_env):
    client = test_env["client"]
    factory = test_env["factory"]
    svc = get_services()
    headers, user_data = await login_headers(client, "member@demo.local", "MemberPass123!")

    # DAG validation rejects cycles and missing dependencies
    with pytest.raises(VasError):
        validate_plan_dag(
            [
                PlanStepSpec(step_key="a", title="A", description="A", depends_on=["b"]),
                PlanStepSpec(step_key="b", title="B", description="B", depends_on=["a"]),
            ],
            svc.registry,
        )
    with pytest.raises(VasError):
        validate_plan_dag(
            [PlanStepSpec(step_key="a", title="A", description="A", depends_on=["missing"])],
            svc.registry,
        )

    # 1. Create goal -> generates editable plan without auto-executing
    created = await client.post(
        "/api/v1/goals",
        headers=headers,
        json={"title": "Hackathon Prep", "prompt": "Check docs, tasks, and calculate budget 120 + 35 + 45"},
    )
    assert created.status_code == 200
    goal_id = created.json()["goal"]["id"]
    steps = created.json()["plan"]["steps"]
    assert len(steps) >= 3

    # 2. Edit plan -> adds approval-gated write step -> creates version 2
    steps.append(
        {
            "step_key": "step_write_task",
            "title": "Create verified checklist task",
            "description": "Write task via policy gate",
            "expected_output": "Task row created",
            "depends_on": ["step_review"],
            "agent_role": "specialist",
            "tool_hint": "task_mutate",
            "tool_args": {"action": "create", "title": "Run final demo check", "priority": 1, "estimated_minutes": 25},
            "risk_preview": "medium",
        }
    )
    edited = await client.put(f"/api/v1/goals/{goal_id}/plan", headers=headers, json={"summary": "Edited v2", "steps": steps})
    assert edited.status_code == 200
    assert edited.json()["version"] == 2

    # 3. A bounded retry repeats the same step, then the run pauses for approval.
    run_res = await client.post(
        f"/api/v1/goals/{goal_id}/start",
        headers=headers,
        json={"plan_version": 2, "execute_inline": True, "inject_failure_step_key": "step_calc"},
    )
    assert run_res.status_code == 200
    run_data = run_res.json()
    assert run_data["replan_count"] == 0
    assert run_data["retry_count"] == 1
    assert run_data["status"] == "awaiting_approval"

    write_step = next(s for s in run_data["steps"] if s["step_key"] == "step_write_task")
    assert write_step["status"] == "awaiting_approval"
    approval_id = write_step["approval_id"]

    # 4. Approving resumes step and finishes entire DAG cleanly
    dec = await client.post(f"/api/v1/approvals/{approval_id}/decide", headers=headers, json={"approve": True})
    assert dec.status_code == 200
    assert dec.json()["resumed_run_status"] == "done"

    final_run = (await client.get(f"/api/v1/runs/{run_data['id']}", headers=headers)).json()
    assert final_run["status"] == "done"
    assert final_run["outcome"] == "unverified"
    assert final_run["is_fixture"] is True

    # 5. SSE cursor replay returns hash-chained events
    sse = await client.get(f"/api/v1/runs/{run_data['id']}/events?cursor=0", headers=headers)
    assert sse.status_code == 200
    assert "run.started" in sse.text
    assert "step.retry_scheduled" in sse.text
    assert "run.replanned" not in sse.text

    # 6. Rerun preserves history and requires fresh approval
    rerun = await client.post(f"/api/v1/runs/{run_data['id']}/rerun", headers=headers)
    assert rerun.status_code == 200
    assert rerun.json()["id"] != run_data["id"]
    assert rerun.json()["status"] == "awaiting_approval"

    # 7. Cancel prevents pending steps from executing
    canceled = await client.post(f"/api/v1/runs/{rerun.json()['id']}/cancel", headers=headers)
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "canceled"

    # 8. Durable worker lease recovery after simulated worker crash/restart
    async_start = await client.post(
        f"/api/v1/goals/{goal_id}/start",
        headers=headers,
        json={"plan_version": 1, "execute_inline": False},
    )
    w_run_id = async_start.json()["id"]
    # Simulate an expired lease from a crashed worker on step_docs
    async with factory() as db:
        st = (
            await db.execute(select(RunStep).where(RunStep.run_id == w_run_id, RunStep.step_key == "step_docs"))
        ).scalar_one()
        st.status = "running"
        st.lease_owner = "crashed-worker"
        st.lease_expires_at = utc_now() - timedelta(minutes=2)
        await db.commit()

    # Worker ticks reclaim expired lease and finish DAG
    for _ in range(4):
        await run_worker_tick("recovered-worker")
    recovered = (await client.get(f"/api/v1/runs/{w_run_id}", headers=headers)).json()
    assert recovered["status"] == "done"


@pytest.mark.asyncio
async def test_theme3_multi_agent_collaboration_critique_turn_cap_and_denied_tool(test_env):
    client = test_env["client"]
    factory = test_env["factory"]
    svc = get_services()
    headers, user_data = await login_headers(client, "member@demo.local", "MemberPass123!")

    # 1. Roster exposes planner/specialist roles and an honest deterministic checklist reviewer.
    roster = (await client.get("/api/v1/agents/roster", headers=headers)).json()
    assert {"planner", "specialist", "reviewer"}.issubset({r["role"] for r in roster})

    # 2. Seeded defect triggers checklist revision, but fixture reasoning remains unverified.
    collab = await client.post(
        "/api/v1/agents/collaborate",
        headers=headers,
        json={
            "goal_prompt": "Check hackathon requirements, persisted tasks, and compute budget 120 + 35 + 45.",
            "max_turns": 6,
            "seed_draft_defect": True,
        },
    )
    assert collab.status_code == 200
    c_data = collab.json()
    assert c_data["revisions"] == 1
    assert c_data["outcome"] == "unverified"
    assert c_data["is_fixture"] is True and c_data["degraded"] is True
    assert c_data["reviewer_kind"] == "deterministic_service"
    roles_seen = [ar["agent_role"] for ar in c_data["agent_runs"]]
    assert "planner" in roles_seen and "specialist" in roles_seen and "reviewer" in roles_seen

    # 3. Baseline comparison returns structured rubric
    comp = await client.post(
        "/api/v1/agents/compare-baseline",
        headers=headers,
        json={"goal_prompt": "Check hackathon requirements, tasks, and budget 120 + 35 + 45."},
    )
    assert comp.status_code == 200
    assert comp.json()["multi_agent_collaborative"]["score"] > comp.json()["single_agent_baseline"]["score"]

    # 4. Turn cap stops non-converging run; Reviewer denied write tool
    async with factory() as db:
        actor = ActorContext(
            user_id=user_data["user"]["id"],
            tenant_id=user_data["user"]["tenant_id"],
            email="member@demo.local",
            role="member",
        )
        capped = await svc.orchestrator.execute_collaborative_goal(
            db, actor=actor, goal_prompt="Non-converging check", max_turns=4, force_non_converging=True
        )
        assert capped.escalated is True
        assert capped.total_turns <= 4

        with pytest.raises(PolicyBlockedError):
            await svc.orchestrator.execute_collaborative_goal(
                db, actor=actor, goal_prompt="Try write in reviewer", attempt_denied_tool_in_reviewer=True
            )
