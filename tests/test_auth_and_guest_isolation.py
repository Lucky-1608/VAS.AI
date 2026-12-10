"""Comprehensive verification for registration, JWT auth, user isolation, and guest sandbox."""

from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from vas_core.config import utc_now
from vas_core.db.models import AnalyticsDataset, Artifact, Goal, Tenant, User

from apps.api import deps


@pytest.mark.asyncio
async def test_registration_login_profile_and_logout_lifecycle(test_env: dict[str, object]):
    client: AsyncClient = test_env["client"]  # type: ignore[assignment]
    factory = test_env["factory"]

    # 1. Invalid registration inputs are rejected
    bad_short = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Alex",
            "email": "alex@example.com",
            "password": "short",
            "confirm_password": "short",
        },
    )
    assert bad_short.status_code in (400, 422)

    bad_mismatch = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Alex",
            "email": "alex@example.com",
            "password": "ValidPassword123!",
            "confirm_password": "DifferentPassword123!",
        },
    )
    assert bad_mismatch.status_code == 400

    # 2. Valid registration succeeds (201) with HttpOnly cookies and normalized email
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Alex Rivera",
            "email": "  Alex.Rivera@Example.COM ",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    reg_body = reg.json()
    assert reg_body["user"]["email"] == "alex.rivera@example.com"
    assert reg_body["user"]["display_name"] == "Alex Rivera"
    assert reg_body["user"]["role"] == "member"
    assert reg_body["user"]["is_guest"] is False
    assert "vas_access_token" in reg.cookies
    assert "vas_refresh_token" in reg.cookies

    # 3. Password is stored as Argon2id hash, never plaintext
    async with factory() as db:  # type: ignore[operator]
        db_user = (await db.execute(select(User).where(User.email == "alex.rivera@example.com"))).scalar_one_or_none()
        assert db_user is not None
        assert db_user.password_hash != "StrongPassword123!"
        assert db_user.password_hash.startswith("$argon2")

    # 4. Duplicate email registration (case-insensitive) is rejected with 409
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Another Alex",
            "email": "ALEX.RIVERA@example.com",
            "password": "AnotherPassword123!",
            "confirm_password": "AnotherPassword123!",
        },
    )
    assert dup.status_code == 409

    # 5. Email-only login succeeds & wrong password fails with 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alex.rivera@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alex.rivera@example.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    refresh = login.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 6. /me returns current profile and PATCH updates display_name & timezone
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alex.rivera@example.com"

    patched = await client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"display_name": "Alex R.", "timezone": "America/New_York"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["display_name"] == "Alex R."
    assert patched.json()["timezone"] == "America/New_York"

    # 7. Logout revokes refresh token
    logout = await client.post(
        "/api/v1/auth/logout",
        headers=headers,
        json={"refresh_token": refresh},
    )
    assert logout.status_code == 200
    revoked_refresh = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert revoked_refresh.status_code == 401


@pytest.mark.asyncio
async def test_unauthenticated_protection_and_cross_user_isolation(test_env: dict[str, object]):
    client: AsyncClient = test_env["client"]  # type: ignore[assignment]

    # Public session probe returns 200 authenticated=False without 401 console noise
    probe = await client.get("/api/v1/auth/session")
    assert probe.status_code == 200
    assert probe.json() == {"authenticated": False, "user": None}

    # Unauthenticated requests to protected routes fail with 401
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (await client.get("/api/v1/brain/conversations")).status_code == 401
    assert (await client.get("/api/v1/goals")).status_code == 401
    assert (await client.get("/api/v1/personal/memories")).status_code == 401
    assert (await client.get("/api/v1/runs/nonexistent/events")).status_code == 401

    # Register two distinct users (each gets an isolated personal tenant)
    u1 = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "User One",
            "email": "user.one@example.com",
            "password": "UserOnePass123!",
            "confirm_password": "UserOnePass123!",
        },
    )
    assert u1.status_code == 201
    h1 = {"Authorization": f"Bearer {u1.json()['access_token']}"}

    u2 = await client.post(
        "/api/v1/auth/register",
        json={
            "name": "User Two",
            "email": "user.two@example.com",
            "password": "UserTwoPass123!",
            "confirm_password": "UserTwoPass123!",
        },
    )
    assert u2.status_code == 201
    h2 = {"Authorization": f"Bearer {u2.json()['access_token']}"}
    client.cookies.clear()

    # User 1 creates a conversation and a memory
    conv_res = await client.post(
        "/api/v1/brain/interact",
        headers=h1,
        json={"message": "Calculate 144 / 12"},
    )
    assert conv_res.status_code == 200
    conv_id = conv_res.json()["conversation_id"]

    mem_res = await client.post(
        "/api/v1/personal/memories",
        headers=h1,
        json={
            "memory_type": "preference",
            "key": "u1_secret_pref",
            "content": "User One private note",
            "user_confirmed": True,
            "consent_granted": True,
        },
    )
    assert mem_res.status_code == 200

    # User 2 cannot read User 1's conversation messages or memories
    u2_convs = (await client.get("/api/v1/brain/conversations", headers=h2)).json()
    assert all(c["id"] != conv_id for c in u2_convs)

    assert (await client.get(f"/api/v1/brain/conversations/{conv_id}", headers=h1)).status_code == 200
    u2_conv_msgs = await client.get(f"/api/v1/brain/conversations/{conv_id}", headers=h2)
    assert u2_conv_msgs.status_code == 404

    u2_mems = (await client.get("/api/v1/personal/memories", headers=h2)).json()
    assert all(m["key"] != "u1_secret_pref" for m in u2_mems)


@pytest.mark.asyncio
async def test_isolated_guest_demo_sandbox_permissions_and_budget(test_env: dict[str, object]):
    client: AsyncClient = test_env["client"]  # type: ignore[assignment]

    # Create two isolated guest demo sessions
    g1 = await client.post("/api/v1/auth/demo-session")
    assert g1.status_code == 200, g1.text
    g1_data = g1.json()
    assert g1_data["user"]["role"] == "guest"
    assert g1_data["user"]["is_guest"] is True
    assert g1_data["user"]["expires_at"] is not None
    h_g1 = {"Authorization": f"Bearer {g1_data['access_token']}"}

    g2 = await client.post("/api/v1/auth/demo-session")
    assert g2.status_code == 200, g2.text
    g2_data = g2.json()
    assert g2_data["user"]["tenant_id"] != g1_data["user"]["tenant_id"]
    h_g2 = {"Authorization": f"Bearer {g2_data['access_token']}"}
    client.cookies.clear()

    # Guest cannot read/write private memories, cannot inspect model diagnostics, cannot edit profile
    assert (await client.get("/api/v1/personal/memories", headers=h_g1)).status_code == 403
    assert (
        await client.post(
            "/api/v1/personal/memories",
            headers=h_g1,
            json={
                "memory_type": "fact",
                "key": "blocked",
                "content": "should fail",
                "user_confirmed": True,
                "consent_granted": True,
            },
        )
    ).status_code == 403
    assert (await client.get("/api/v1/models/diagnostics", headers=h_g1)).status_code == 403
    assert (
        await client.patch("/api/v1/auth/me", headers=h_g1, json={"display_name": "Hacked"})
    ).status_code == 403

    # Guest 1 CAN execute VASBrain goals & tools, and Guest 2 CANNOT see Guest 1's conversation
    g1_chat = await client.post(
        "/api/v1/brain/interact",
        headers=h_g1,
        json={"message": "Calculate 25 * 4"},
    )
    assert g1_chat.status_code == 200
    g1_conv_id = g1_chat.json()["conversation_id"]

    g2_convs = (await client.get("/api/v1/brain/conversations", headers=h_g2)).json()
    assert all(c["id"] != g1_conv_id for c in g2_convs)

    # Guest execution budget enforces 429 once exhausted
    g1_user_id = g1_data["user"]["id"]
    deps._guest_request_counts[g1_user_id] = deps.GUEST_REQUEST_BUDGET
    # Passive history/progress polling must not consume or be blocked by the action budget.
    assert (await client.get("/api/v1/brain/conversations", headers=h_g1)).status_code == 200
    over_budget = await client.post("/api/v1/brain/interact", headers=h_g1, json={"message": "Calculate 17 * 19"})
    assert over_budget.status_code == 429


@pytest.mark.asyncio
async def test_demo_session_removes_expired_guest_workspace_with_seeded_data(test_env):
    client = test_env["client"]
    factory = test_env["factory"]
    active_guest = (await client.post("/api/v1/auth/demo-session")).json()["user"]
    expired_guest = (await client.post("/api/v1/auth/demo-session")).json()["user"]
    expired_tenant = expired_guest["tenant_id"]

    async with factory() as db:
        if db.get_bind().dialect.name == "sqlite":
            await db.execute(text("PRAGMA foreign_keys = ON"))
        guest = await db.get(User, expired_guest["id"])
        guest.expires_at = utc_now() - timedelta(minutes=1)
        db.add(Goal(tenant_id=expired_tenant, user_id=guest.id, title="Guest goal", prompt="Review tasks"))
        assert await db.scalar(select(AnalyticsDataset.id).where(AnalyticsDataset.tenant_id == expired_tenant))
        await db.commit()

    response = await client.post("/api/v1/auth/demo-session")
    assert response.status_code == 200, response.text

    async with factory() as db:
        assert await db.get(Tenant, expired_tenant) is None
        assert await db.get(User, expired_guest["id"]) is None
        assert await db.scalar(select(Goal.id).where(Goal.tenant_id == expired_tenant)) is None
        assert await db.scalar(select(AnalyticsDataset.id).where(AnalyticsDataset.tenant_id == expired_tenant)) is None
        assert not (await db.scalars(select(Artifact.id).where(Artifact.tenant_id == expired_tenant))).all()
        assert await db.get(User, active_guest["id"]) is not None
        assert await db.scalar(select(Tenant.id).where(Tenant.slug == "demo-alpha")) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("approve", [True, False])
async def test_guest_can_review_own_sandbox_task_and_read_saved_result(test_env, approve):
    client = test_env["client"]
    session = (await client.post("/api/v1/auth/demo-session")).json()
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    restored = await client.get("/api/v1/auth/session")
    assert restored.json()["user"]["id"] == session["user"]["id"]
    title = "Review drainage inspection notes"
    proposed = await client.post("/api/v1/tools/execute", headers=headers, json={
        "tool_name": "task_mutate", "arguments": {"action": "create", "title": title},
    })
    assert proposed.status_code == 202
    approval_id = proposed.json()["error"]["details"]["approval_id"]
    before = (await client.get("/api/v1/personal/tasks", headers=headers)).json()
    assert all(task["title"] != title for task in before)
    decision = await client.post(f"/api/v1/approvals/{approval_id}/decide", headers=headers,
                                 json={"approve": approve, "execute": True})
    assert decision.status_code == 200, decision.text
    if approve:
        assert decision.json()["execution"]["outcome"] == "verified"
    else:
        assert decision.json()["status"] == "rejected"
    after = (await client.get("/api/v1/personal/tasks", headers=headers)).json()
    assert sum(task["title"] == title for task in after) == int(approve)
