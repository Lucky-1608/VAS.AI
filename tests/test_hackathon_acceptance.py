"""Offline acceptance checks for selected application runtime contracts.

Inference is an explicitly selected fixture. These are not organizer judge tests or
evidence of live provider/deployment readiness. Covered workflows include:
- Authentication
- Goal submission & dynamic plan generation
- Ambiguous goal clarification
- Intent routing and scripted tool selection
- Planner/specialist turns with a deterministic checklist and bounded revision
- >=3 real tools returning actual observations
- Bounded failure recovery
- Human approval pause + full metadata + rejection prevents execution
- Cancellation stops pending operations
- Final response matches actual outcome & valid evidence chain
- Zero AI API keys in frontend source, production dist, or sanitized templates
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_hackathon_end_to_end_acceptance_flow(test_env):
    client = test_env["client"]

    # 1. Authentication
    admin_h, login_data = await login_headers(client, "admin@demo.local", "AdminPass123!")
    assert login_data["user"]["role"] == "admin"
    assert (await client.get("/api/v1/auth/me", headers=admin_h)).status_code == 200

    # 2. Ambiguous goal triggers explicit clarification
    amb = await client.post(
        "/api/v1/goals",
        headers=admin_h,
        json={"title": "Help", "prompt": "help", "domain": "autonomous"},
    )
    assert amb.status_code == 200
    assert len(amb.json()["plan"]["clarifications_needed"]) >= 1

    # 3. Clear goal generates structured plan + executes with bounded recovery on transient step failure
    g = await client.post(
        "/api/v1/goals",
        headers=admin_h,
        json={
            "title": "Verify hackathon readiness & budget",
            "prompt": "Read requirements brief, inspect open tasks, and calculate total budget 120 + 35 + 45.",
            "domain": "autonomous",
        },
    )
    assert g.status_code == 200
    goal_id = g.json()["goal"]["id"]
    steps = g.json()["plan"]["steps"]
    assert len(steps) >= 3

    # Start with controlled transient failure on step_calc -> bounded recovery succeeds
    recovered = await client.post(
        f"/api/v1/goals/{goal_id}/start",
        headers=admin_h,
        json={"plan_version": 1, "execute_inline": True, "inject_failure_step_key": "step_calc"},
    )
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "done"
    assert recovered.json()["outcome"] == "unverified"  # Fixture reasoning is not a verified goal answer.

    # 4. Planner/specialist turns and a deterministic checklist preserve fixture provenance.
    collab = await client.post(
        "/api/v1/agents/collaborate",
        headers=admin_h,
        json={
            "goal_prompt": "Analyze hackathon requirements, check tasks, and compute 120 + 35 + 45.",
            "max_turns": 6,
            "seed_draft_defect": True,
        },
    )
    assert collab.status_code == 200
    cj = collab.json()
    roles_seen = {r["agent_role"] for r in cj["agent_runs"]}
    assert {"planner", "specialist", "reviewer"}.issubset(roles_seen)
    assert cj["revisions"] >= 1
    assert cj["outcome"] == "unverified"
    assert cj["is_fixture"] is True and cj["degraded"] is True
    assert cj["reviewer_kind"] == "deterministic_service"

    # 5. At least 3 real tools execute dynamically and return actual observations
    loop = await client.post(
        "/api/v1/tools/loop",
        headers=admin_h,
        json={"goal_prompt": "Search hackathon requirements document, lookup open tasks, and compute 120 + 35 + 45."},
    )
    assert loop.status_code == 200
    assert loop.json()["is_fixture"] is True
    tool_calls = loop.json()["tool_calls"]
    tool_names = {t["tool_name"] for t in tool_calls}
    assert {"document_search", "task_db_lookup", "safe_calculator"}.issubset(tool_names)
    assert any(t["output"].get("result") == 200.0 for t in tool_calls if t["tool_name"] == "safe_calculator")

    # 6. Protected medium-risk action pauses for approval with full Section 8 metadata; REJECTION prevents execution
    before_tasks = (await client.get("/api/v1/personal/tasks", headers=admin_h)).json()
    rejected_title = "MUST_NOT_BE_CREATED_AFTER_REJECTION"
    prot = await client.post(
        "/api/v1/tools/execute",
        headers=admin_h,
        json={
            "tool_name": "task_mutate",
            "arguments": {"action": "create", "title": rejected_title, "priority": 1, "estimated_minutes": 15},
        },
    )
    assert prot.status_code == 202
    approval_id = prot.json()["error"]["details"]["approval_id"]

    approvals = (await client.get("/api/v1/approvals", headers=admin_h)).json()
    target_app = next(a for a in approvals if a["id"] == approval_id)
    for required_field in (
        "requested_operation",
        "responsible_agent",
        "target",
        "arguments",
        "risk_level",
        "expected_consequences",
        "reversibility",
    ):
        assert required_field in target_app and target_app[required_field]

    # Reject approval and confirm task was NEVER created
    dec = await client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=admin_h,
        json={"approve": False, "reason": "Operator rejected during acceptance test"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "rejected"
    after_tasks = (await client.get("/api/v1/personal/tasks", headers=admin_h)).json()
    assert len(after_tasks) == len(before_tasks)
    assert all(t["title"] != rejected_title for t in after_tasks)

    # 7. Cancellation stops pending approval-paused workflow runs cleanly
    v2_steps = list(steps) + [
        {
            "step_key": "step_cancel_gate",
            "title": "Protected write to test cancellation",
            "description": "Medium-risk write paused for approval.",
            "expected_output": "Task row",
            "depends_on": [steps[-1]["step_key"]],
            "agent_role": "specialist",
            "tool_hint": "task_mutate",
            "tool_args": {"action": "create", "title": "SHOULD_CANCEL", "priority": 2, "estimated_minutes": 20},
            "risk_preview": "medium",
        }
    ]
    v2 = await client.put(
        f"/api/v1/goals/{goal_id}/plan",
        headers=admin_h,
        json={"summary": "v2 with cancel gate", "steps": v2_steps},
    )
    assert v2.status_code == 200
    paused_run = await client.post(
        f"/api/v1/goals/{goal_id}/start",
        headers=admin_h,
        json={"plan_version": 2, "execute_inline": True},
    )
    assert paused_run.status_code == 200
    assert paused_run.json()["status"] == "awaiting_approval"
    run_id = paused_run.json()["id"]

    canceled = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=admin_h)
    assert canceled.status_code == 200
    refreshed_run = (await client.get(f"/api/v1/runs/{run_id}", headers=admin_h)).json()
    assert refreshed_run["status"] == "canceled"

    # 8. Evidence ledger hash chain remains completely valid
    ev = (await client.get("/api/v1/evidence", headers=admin_h)).json()
    assert ev["chain_valid"] is True
    assert ev["chain_length"] >= 5

    # 9. Seamless auto-session endpoint issues real JWT session with zero login screen
    auto_res = await client.post("/api/v1/auth/demo-session")
    assert auto_res.status_code == 200
    auto_tok = auto_res.json()["access_token"]
    auto_h = {"Authorization": f"Bearer {auto_tok}"}
    assert (await client.get("/api/v1/auth/me", headers=auto_h)).status_code == 200

    # 10. Business Automation operates as a core sub-agent inside VASBrain & MultiAgentOrchestrator
    wf_brain = await client.post(
        "/api/v1/brain/interact",
        headers=auto_h,
        json={"message": "Process invoice INV-2026-99 Vendor: CloudCore Labs Amount: $14,500.00 due 2026-12-25"},
    )
    assert wf_brain.status_code == 200
    wf_json = wf_brain.json()
    assert wf_json["mode"] == "workflow"
    assert "business_automation" in wf_json["selected_specialists"]
    sub_roles = [r["agent_role"] for r in wf_json["artifacts"]["agent_runs"]]
    assert sub_roles == ["planner", "business_automation", "reviewer"]
    assert wf_json["artifacts"]["workflow_run"]["auto_paid"] is False


def test_no_secrets_in_frontend_code_bundles_or_templates():
    repo_root = Path(__file__).resolve().parents[1]
    secret_patterns = [
        re.compile(r"sk-[A-Za-z0-9]{20,}"),
        re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
        re.compile(r"ghp_[A-Za-z0-9]{20,}"),
        re.compile(r"ORACLE_OLLAMA_API_KEY[ \t]*=[ \t]*\S+"),
    ]

    scan_targets = [
        repo_root / "apps" / "web" / "src",
        repo_root / "apps" / "web" / "dist",
        repo_root / ".env.example",
        repo_root / "docs" / "api",
    ]
    for target in scan_targets:
        if not target.exists():
            continue
        files = [target] if target.is_file() else [f for f in target.rglob("*") if f.is_file()]
        for f in files:
            if f.suffix not in {".ts", ".tsx", ".js", ".css", ".html", ".json", ".example"}:
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            for pat in secret_patterns:
                assert not pat.search(text), f"Potential secret pattern {pat.pattern} found in {f}"

    # Verify Postman collection & environment templates parse as valid JSON
    col = json.loads((repo_root / "docs" / "api" / "VAS_Hackathon_Collection.postman_collection.json").read_text(encoding="utf-8"))
    env = json.loads((repo_root / "docs" / "api" / "VAS_Local.postman_environment.json").read_text(encoding="utf-8"))
    assert len(col["item"]) >= 8
    assert len(env["values"]) >= 5
