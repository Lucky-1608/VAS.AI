"""Theme 10 & Theme 2 acceptance tests: Policy Engine, Approvals, Evidence, Real Tools, and MCP."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from vas_core.auth.security import ActorContext
from vas_core.config import utc_now
from vas_core.db.models import ApprovalRequest
from vas_core.errors import ApprovalRequiredError, PolicyBlockedError, VasError
from vas_core.tools.builtin import safe_eval_arithmetic
from vas_core.tools.mcp import (
    AllowlistedRestAdapter,
    MCPClientRegistry,
    MCPServerConfig,
    RestOperationSpec,
)

from apps.api.deps import get_services
from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_policy_approvals_replay_tamper_expiry_and_evidence_chain(test_env):
    client = test_env["client"]
    factory = test_env["factory"]
    svc = get_services()

    member_headers, member_data = await login_headers(client, "member@demo.local", "MemberPass123!")
    beta_headers, _ = await login_headers(client, "beta.member@demo.local", "BetaPass123!", "demo-beta")

    # 1. Low-risk real tool succeeds automatically
    calc_res = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "safe_calculator", "arguments": {"expression": "120 + 35 + 45"}},
    )
    assert calc_res.status_code == 200
    assert calc_res.json()["output"]["result"] == 200.0
    assert calc_res.json()["outcome"] == "verified"

    # 2. Forbidden tool blocked even if caller tries shortcut
    forb = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "shell_exec", "arguments": {"cmd": "rm -rf /", "confirmed": True}},
    )
    assert forb.status_code == 403

    # 3. Caller-supplied confirmed=true shortcut rejected on valid write tool
    shortcut = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "task_mutate", "arguments": {"action": "create", "title": "Hack", "confirmed": True}},
    )
    assert shortcut.status_code == 403

    # 4. Medium-risk write tool pauses with ApprovalRequiredError (202)
    args = {"action": "create", "title": "Approved Security Audit Task", "priority": 1, "estimated_minutes": 30}
    req_res = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "task_mutate", "arguments": args},
    )
    assert req_res.status_code == 202
    approval_id = req_res.json()["error"]["details"]["approval_id"]

    # Cross-tenant user CANNOT approve it
    cross = await client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=beta_headers,
        json={"approve": True},
    )
    assert cross.status_code == 404

    # Approve properly in tenant
    dec = await client.post(
        f"/api/v1/approvals/{approval_id}/decide",
        headers=member_headers,
        json={"approve": True, "reason": "Verified preview"},
    )
    assert dec.status_code == 200

    # Modified arguments MUST invalidate approval
    tampered = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "task_mutate", "arguments": {**args, "title": "TAMPERED TITLE"}, "approval_id": approval_id},
    )
    assert tampered.status_code == 403

    # Exact arguments succeed and consume approval atomically
    ok_exec = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "task_mutate", "arguments": args, "approval_id": approval_id},
    )
    assert ok_exec.status_code == 200
    assert ok_exec.json()["outcome"] == "verified"

    # Replaying consumed approval MUST be blocked
    replay = await client.post(
        "/api/v1/tools/execute",
        headers=member_headers,
        json={"tool_name": "task_mutate", "arguments": args, "approval_id": approval_id},
    )
    assert replay.status_code == 403

    # Expired approval blocked + forced verification failure reports unverified (never verified)
    async with factory() as db:
        actor = ActorContext(
            user_id=member_data["user"]["id"],
            tenant_id=member_data["user"]["tenant_id"],
            email="member@demo.local",
            role="member",
        )
        # Forced verification failure -> outcome == unverified
        unver = await svc.tool_executor.execute(
            db,
            actor=actor,
            tool_name="safe_calculator",
            arguments={"expression": "2 + 2"},
            force_verify_failure=True,
        )
        assert unver.outcome == "unverified"

        # Create & expire an approval
        with pytest.raises(ApprovalRequiredError) as app_exc:
            await svc.tool_executor.execute(db, actor=actor, tool_name="task_mutate", arguments=args)
        exp_id = app_exc.value.details["approval_id"]
        row = (await db.execute(select(ApprovalRequest).where(ApprovalRequest.id == exp_id))).scalar_one()
        row.status = "approved"
        row.expires_at = utc_now() - timedelta(minutes=5)
        await db.flush()
        with pytest.raises(PolicyBlockedError):
            await svc.tool_executor.execute(
                db, actor=actor, tool_name="task_mutate", arguments=args, approval_id=exp_id
            )
        await db.commit()

    # Evidence hash chain verified intact
    ev = await client.get("/api/v1/evidence", headers=member_headers)
    assert ev.status_code == 200
    assert ev.json()["chain_valid"] is True
    assert ev.json()["chain_length"] >= 4


@pytest.mark.asyncio
async def test_dynamic_three_real_tools_loop_and_mcp_contracts(test_env):
    client = test_env["client"]
    member_headers, _ = await login_headers(client, "member@demo.local", "MemberPass123!")

    # Plain-language goal invokes >= 3 distinct real local tools dynamically
    loop_res = await client.post(
        "/api/v1/tools/loop",
        headers=member_headers,
        json={
            "goal_prompt": "Check hackathon requirements document, lookup my persisted tasks, and calculate budget 120 + 35 + 45."
        },
    )
    assert loop_res.status_code == 200
    data = loop_res.json()
    tool_names = {tc["tool_name"] for tc in data["tool_calls"]}
    assert {"document_search", "task_db_lookup", "safe_calculator"}.issubset(tool_names)

    # Verify real persisted invocation logs exist
    inv_res = await client.get("/api/v1/tools/invocations", headers=member_headers)
    assert inv_res.status_code == 200
    assert len(inv_res.json()) >= 3

    # Safe calculator blocks arbitrary code and division by zero
    with pytest.raises(VasError):
        safe_eval_arithmetic("__import__('os').system('echo hi')")
    with pytest.raises(VasError):
        safe_eval_arithmetic("10 / 0")

    # MCP least-privilege & untrusted server checks
    mcp = MCPClientRegistry()
    with pytest.raises(PolicyBlockedError):
        mcp.register_server(MCPServerConfig("bad", "in_memory_fixture", "mem://x", trusted=False))
    with pytest.raises(PolicyBlockedError):
        mcp.register_server(MCPServerConfig("bad_stdio", "trusted_stdio", "node server.js; rm -rf /", trusted=True))

    mcp.register_server(
        MCPServerConfig("ok_mcp", "in_memory_fixture", "mem://ok", allowed_tools={"ping"}, trusted=True),
        fixture_tools=[
            {"name": "ping", "parameters": {"type": "object"}},
            {"name": "secret_shell", "parameters": {"type": "object"}},
        ],
    )
    discovered = mcp.discover_tools("ok_mcp")
    assert [t["name"] for t in discovered] == ["ping"]

    # Allowlisted REST blocks unapproved hosts
    rest = AllowlistedRestAdapter()
    with pytest.raises(PolicyBlockedError):
        rest.register(RestOperationSpec("bad", "GET", "https://evil.example.com/a", allowed_hosts={"api.github.com"}))
