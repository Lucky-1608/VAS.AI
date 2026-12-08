"""Phase 01 acceptance tests: health, OpenAPI, JWT auth/refresh/logout, tenant isolation, SSRF, redaction."""

from __future__ import annotations

import pytest
from vas_core.auth.security import create_access_token
from vas_core.errors import PolicyBlockedError
from vas_core.logging import redact_obj, redact_text
from vas_core.security.ssrf import validate_safe_url

from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_health_readiness_and_openapi(test_env):
    client = test_env["client"]
    h = await client.get("/health")
    assert h.status_code == 200
    assert h.json() == {"status": "ok"}  # minimal, zero sensitive metadata

    r = await client.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready"}

    o = await client.get("/api/v1/openapi.json")
    assert o.status_code == 200
    assert o.json()["info"]["title"] == "VAS OS API"


@pytest.mark.asyncio
async def test_auth_login_refresh_rotation_logout_and_expired_rejection(test_env):
    client = test_env["client"]

    # Unauthorized request rejected
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401

    # Login
    headers, login_data = await login_headers(client, "member@demo.local", "MemberPass123!")
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "member@demo.local"
    assert me.json()["role"] == "member"

    # Refresh rotates token (single-use)
    old_refresh = login_data["refresh_token"]
    ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert ref.status_code == 200
    new_refresh = ref.json()["refresh_token"]
    assert new_refresh != old_refresh
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    headers = {"Authorization": f"Bearer {ref.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200

    # Reusing rotated old refresh token fails
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert replay.status_code == 401

    # Logout revokes active refresh token
    out = await client.post("/api/v1/auth/logout", headers=headers, json={"refresh_token": new_refresh})
    assert out.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    after_logout = await client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_logout.status_code == 401

    # Expired access token rejected
    expired_tok = create_access_token(
        user_id="u1", tenant_id="t1", email="x@demo.local", role="member", ttl_minutes=-5
    )
    exp_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert exp_res.status_code == 401


@pytest.mark.asyncio
async def test_strict_cross_tenant_isolation(test_env):
    client = test_env["client"]
    alpha_headers, _ = await login_headers(client, "admin@demo.local", "AdminPass123!", "demo-alpha")
    beta_headers, _ = await login_headers(client, "beta.member@demo.local", "BetaPass123!", "demo-beta")

    # Tenant Alpha creates a goal and starts a run
    created = await client.post(
        "/api/v1/goals",
        headers=alpha_headers,
        json={"title": "Alpha Secret Goal", "prompt": "Analyze alpha docs and calculate 10 + 20"},
    )
    assert created.status_code == 200
    goal_id = created.json()["goal"]["id"]

    started = await client.post(f"/api/v1/goals/{goal_id}/start", headers=alpha_headers, json={"execute_inline": True})
    assert started.status_code == 200
    run_id = started.json()["id"]

    # Tenant Beta CANNOT read, edit, or cancel Tenant Alpha's goal or run even with exact UUID
    assert (await client.get(f"/api/v1/runs/{run_id}", headers=beta_headers)).status_code == 404
    assert (await client.post(f"/api/v1/runs/{run_id}/cancel", headers=beta_headers)).status_code == 404
    assert (await client.get(f"/api/v1/runs/{run_id}/events", headers=beta_headers)).status_code == 404

    beta_goals = await client.get("/api/v1/goals", headers=beta_headers)
    assert all(g["id"] != goal_id for g in beta_goals.json())


def test_ssrf_and_secret_redaction_primitives():
    # SSRF checks
    for unsafe in [
        "http://127.0.0.1:8000/admin",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/internal",
        "file:///etc/passwd",
        "https://user:pass@example.com/resource",
        "https://10.0.0.5/secret",
    ]:
        with pytest.raises(PolicyBlockedError):
            validate_safe_url(unsafe, resolve_dns=False)

    assert validate_safe_url("https://api.github.com/repos/fastapi/fastapi", allowed_hosts={"api.github.com"}, resolve_dns=False)

    # Secret redaction checks
    sample = "Authorization: Bearer abc123secret sk-1234567890abcdefghij ghp_1234567890abcdefghijkl"
    redacted = redact_text(sample)
    assert "abc123secret" not in redacted
    assert "sk-1234567890" not in redacted
    assert "ghp_1234567890" not in redacted
    assert redact_obj({"api_key": "topsecret", "safe": "ok"})["api_key"] == "[REDACTED]"
