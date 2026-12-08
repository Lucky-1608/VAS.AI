"""Acceptance tests for VASBrain (6 execution modes), 42-role registry, EventBus, Calendar, Invoice, KG, Anomalies, and Evals."""

from __future__ import annotations

import pytest

from evaluations.runner import run_evaluations
from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_42_role_specialist_registry_and_filtering(test_env):
    client = test_env["client"]
    headers, _ = await login_headers(client, "admin@demo.local", "AdminPass123!")

    roster = (await client.get("/api/v1/agents/roster", headers=headers)).json()
    assert len(roster) == 42
    categories = {r["category"] for r in roster}
    assert categories == {"A", "B", "C", "D", "E", "F", "G", "H", "I"}

    # Distinguishes reasoning agents from deterministic services honestly
    reasoning = (await client.get("/api/v1/agents/roster?execution_kind=reasoning_agent", headers=headers)).json()
    deterministic = (await client.get("/api/v1/agents/roster?execution_kind=deterministic_service", headers=headers)).json()
    assert len(reasoning) + len(deterministic) == 42
    assert len(deterministic) >= 10


@pytest.mark.asyncio
async def test_vas_brain_six_execution_modes_and_event_bus(test_env):
    client = test_env["client"]
    headers, _ = await login_headers(client, "member@demo.local", "MemberPass123!")

    # 1. Direct mode (pure arithmetic -> 0 LLM calls)
    r_direct = await client.post("/api/v1/brain/interact", headers=headers, json={"message": "calculate 120 + 35 + 45"})
    assert r_direct.status_code == 200
    d1 = r_direct.json()
    assert d1["mode"] == "direct"
    assert "200.0" in d1["reply"]
    conv_id = d1["conversation_id"]

    # 2. Direct calendar mode (uses real calendar_lookup tool)
    r_cal = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "check my calendar", "conversation_id": conv_id},
    )
    assert r_cal.status_code == 200
    assert r_cal.json()["mode"] == "direct"
    assert "Hackathon Architecture Sync" in r_cal.json()["reply"]

    # 3. Proactive mode (morning briefing + calendar)
    r_pro = await client.post("/api/v1/brain/interact", headers=headers, json={"message": "Give me my morning briefing"})
    assert r_pro.status_code == 200
    assert r_pro.json()["mode"] == "proactive"
    assert "briefing" in r_pro.json()["artifacts"]

    # 4. Single-agent research mode (includes knowledge_graph triples)
    r_res = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "Research and compare Llama 3.1 8B VRAM citations"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["mode"] == "single_agent"
    assert len(r_res.json()["artifacts"]["report"]["knowledge_graph"]) >= 1

    # 5. Single-agent analytics mode (SQL + anomaly detection)
    r_an = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "Show total revenue_usd by region from our sales metrics dataset"},
    )
    assert r_an.status_code == 200
    assert r_an.json()["mode"] == "single_agent"
    assert "anomalies" in r_an.json()["artifacts"]

    # 6. Workflow invoice processing mode (flags >$10k discrepancy, never auto-pays)
    r_wf = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "Process invoice INV-2026-99 Vendor: CloudCore Labs Amount: $14,500.00 due 2026-12-25"},
    )
    assert r_wf.status_code == 200
    assert r_wf.json()["mode"] == "workflow"
    wf_out = r_wf.json()["artifacts"]["workflow_run"]
    assert wf_out["status"] == "escalated"
    assert wf_out["auto_paid"] is False
    assert wf_out["approval_id"] is not None

    # 7. Multi-agent mode
    r_multi = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "Prepare hackathon plan from requirements, tasks, and budget 120 + 35 + 45"},
    )
    assert r_multi.status_code == 200
    assert r_multi.json()["mode"] == "multi_agent"
    assert len(r_multi.json()["artifacts"]["agent_runs"]) >= 3

    # 8. Conversational mode + persisted conversation history & EventBus records
    r_conv = await client.post(
        "/api/v1/brain/interact",
        headers=headers,
        json={"message": "Hello VAS, how are you?", "conversation_id": conv_id},
    )
    assert r_conv.status_code == 200
    assert r_conv.json()["mode"] == "conversational"

    msgs = (await client.get(f"/api/v1/brain/conversations/{conv_id}", headers=headers)).json()
    assert len(msgs) >= 6

    events = (await client.get("/api/v1/events", headers=headers)).json()
    ev_types = {e["event_type"] for e in events}
    assert {"goal.received", "intent.resolved", "verification.completed"}.issubset(ev_types)


@pytest.mark.asyncio
async def test_invoice_endpoint_anomalies_and_evaluation_harness(test_env):
    client = test_env["client"]
    headers, _ = await login_headers(client, "admin@demo.local", "AdminPass123!")

    # Direct Invoice endpoint (Demo 3)
    inv = await client.post(
        "/api/v1/automation/invoices",
        headers=headers,
        json={
            "idempotency_key": "inv-demo-001",
            "raw_text": "Vendor: Apex AI Infra\nInvoice #INV-8842\nTotal: $8,500.00\nDue: 2026-12-30",
            "authorized_po_limit_usd": 10000.0,
        },
    )
    assert inv.status_code == 200
    assert inv.json()["status"] == "awaiting_approval"
    assert inv.json()["auto_paid"] is False

    # Anomaly endpoint (Demo 4)
    ds_list = (await client.get("/api/v1/analytics/datasets", headers=headers)).json()
    seeded = next(row for row in ds_list if row["table_name"] == "agency_sales_metrics" and row["profile"].get("synthetic"))
    an = await client.get(f"/api/v1/analytics/datasets/{seeded['id']}/anomalies", headers=headers)
    assert an.status_code == 200
    assert len(an.json()["missing_value_warnings"]) >= 1

    # Reproducible evaluation framework
    eval_report = await run_evaluations()
    assert eval_report["all_passed"] is True
