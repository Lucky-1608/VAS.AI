"""Oracle-hosted Ollama provider & model management API tests (Section 17 & 23)."""

from __future__ import annotations

import json

import httpx
import pytest
from vas_core.models.gateway import ModelGateway
from vas_core.models.providers import FakeModelProvider, OracleOllamaProvider
from vas_core.models.types import ChatMessage, ModelRequest

from tests.conftest import login_headers


@pytest.mark.asyncio
async def test_oracle_model_discovery_chat_stream_and_error_handling():
    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer test-oracle-secret"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": "qwen2.5:7b-instruct"}]})
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "qwen2.5:7b-instruct"
            if body.get("stream"):
                sse = (
                    'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
                    'data: {"choices":[{"delta":{"content":"from Oracle"}}]}\n\n'
                    "data: [DONE]\n\n"
                )
                return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5:7b-instruct",
                    "choices": [{"message": {"content": "Verified Oracle response."}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    ora = OracleOllamaProvider(
        base_url="https://jarvis-ollama-in.duckdns.org/v1",
        api_key="test-oracle-secret",
        configured_model="",
        max_concurrency=1,
        http_transport=transport,
    )

    # 1. Auto-discovers single hosted model without guessing
    disc = await ora.discover_models()
    assert disc["connected"] is True
    assert disc["selected_model"] == "qwen2.5:7b-instruct"

    # 2. Chat completion uses discovered model ID
    gw = ModelGateway(providers=[ora, FakeModelProvider(name="fake")], provider_order=["oracle_ollama", "fake"])
    resp = await gw.complete(ModelRequest(messages=[ChatMessage(role="user", content="Ping Oracle")]))
    assert resp.provider == "oracle_ollama"
    assert resp.model == "qwen2.5:7b-instruct"
    assert resp.content == "Verified Oracle response."
    assert resp.is_fixture is False

    # 3. Streaming chunks work
    chunks: list[str] = []
    async for ch in ora.stream(ModelRequest(messages=[ChatMessage(role="user", content="Stream")])):
        chunks.append(ch)
    assert "".join(chunks) == "Hello from Oracle"

    # 4. 401 auth failure reported honestly (never fabricated success)
    auth_fail = OracleOllamaProvider(
        base_url="https://jarvis-ollama-in.duckdns.org/v1",
        api_key="bad-key",
        http_transport=httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": "unauthorized"})),
    )
    res_401 = await auth_fail.discover_models()
    assert res_401["status"] == "auth_failed"
    assert res_401["connected"] is False

    # 5. Fixture embeddings require explicit selection; live providers never silently substitute them.
    emb = await gw.embed(["hello world"], namespace="ora_test", preferred_provider="fake")
    assert emb.provider == "fake"

    # 6. Diagnostics never leak API key
    diag = await gw.diagnostics()
    assert "test-oracle-secret" not in json.dumps(diag)
    ora_card = next(p for p in diag["providers"] if p["name"] == "oracle_ollama")
    assert ora_card["display_name"] == "Oracle — Self-hosted Ollama"
    assert ora_card["max_concurrency"] == 1


@pytest.mark.asyncio
async def test_models_diagnostics_and_oracle_endpoints_no_500(test_env):
    client = test_env["client"]
    admin_h, _ = await login_headers(client, "admin@demo.local", "AdminPass123!")
    member_h, _ = await login_headers(client, "member@demo.local", "MemberPass123!")

    # Detailed diagnostics require the existing manager/admin permission.
    assert (await client.get("/api/v1/models/diagnostics", headers=member_h)).status_code == 403
    diag = await client.get("/api/v1/models/diagnostics", headers=admin_h)
    assert diag.status_code == 200
    data = diag.json()
    assert any(p["name"] == "oracle_ollama" and p["display_name"] == "Oracle — Self-hosted Ollama" for p in data["providers"])

    # Member blocked from admin/manager model config mutation
    assert (await client.post("/api/v1/models/oracle/test", headers=member_h)).status_code == 403

    # Admin can test Oracle connection (returns honest unconfigured status when key absent)
    t_res = await client.post("/api/v1/models/oracle/test", headers=admin_h)
    assert t_res.status_code == 200
    assert t_res.json()["status"] == "unconfigured"

    # Admin can update config cleanly
    upd = await client.put(
        "/api/v1/models/config",
        headers=admin_h,
        json={"primary_provider": "oracle_ollama", "fallback_enabled": True, "rpm_cap": 30},
    )
    assert upd.status_code == 200
    assert upd.json()["rpm_cap"] == 30
