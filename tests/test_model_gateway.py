"""Phase 02 acceptance tests: ModelGateway routing, resilience, privacy, rate caps, and repair."""

from __future__ import annotations

import asyncio

import pytest
from vas_core.models.gateway import ModelGateway
from vas_core.models.providers import DisabledOpenCodeProvider, FakeModelProvider
from vas_core.models.types import (
    ChatMessage,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
)


@pytest.mark.asyncio
async def test_gateway_success_repair_retry_fallback_and_privacy():
    # 1. Malformed JSON repaired in one bounded attempt
    repair_provider = FakeModelProvider(
        name="repair_fake",
        scripted_responses=[
            ModelResponse(provider="repair_fake", model="m1", content="NOT_VALID_JSON", is_fixture=True),
            ModelResponse(provider="repair_fake", model="m1", content='{"summary": "fixed", "ok": true}', is_fixture=True),
        ],
    )
    gw = ModelGateway(providers=[repair_provider], provider_order=["repair_fake"])
    res = await gw.complete(
        ModelRequest(
            messages=[ChatMessage(role="user", content="Return JSON")],
            json_schema={"type": "object", "required": ["summary"]},
            require_structured=True,
        )
    )
    assert res.parsed_json == {"summary": "fixed", "ok": True}

    # 2. 429 with Retry-After recovers on retry; non-retryable 400 fails immediately
    rate_provider = FakeModelProvider(
        name="rate_fake",
        scripted_responses=[
            ModelProviderError("Too many requests", provider="rate_fake", status_code=429, retryable=True, retry_after=0.05, category="rate_limit"),
            ModelResponse(provider="rate_fake", model="m1", content="recovered", is_fixture=True),
        ],
    )
    gw2 = ModelGateway(providers=[rate_provider], provider_order=["rate_fake"], max_retries=2)
    r2 = await gw2.complete(ModelRequest(messages=[ChatMessage(role="user", content="hi")]))
    assert r2.content == "recovered"

    bad_req_provider = FakeModelProvider(
        name="bad400",
        scripted_responses=[ModelProviderError("Bad request", provider="bad400", status_code=400, retryable=False)],
    )
    gw3 = ModelGateway(providers=[bad_req_provider], provider_order=["bad400"], max_retries=2)
    with pytest.raises(ModelProviderError) as exc_info:
        await gw3.complete(ModelRequest(messages=[ChatMessage(role="user", content="hi")]))
    assert exc_info.value.status_code == 400
    assert len(bad_req_provider.calls) == 1  # never retried 400

    # 3. Primary outage falls back cleanly to secondary healthy provider
    down = FakeModelProvider(name="primary")
    down.healthy = False
    backup = FakeModelProvider(name="backup")
    gw4 = ModelGateway(providers=[down, backup], provider_order=["primary", "backup"], max_retries=0)
    r4 = await gw4.complete(ModelRequest(messages=[ChatMessage(role="user", content="fallback test")]))
    assert r4.provider == "backup"

    # 4. Privacy local_only blocks remote cloud provider
    cloud_only = FakeModelProvider(name="cloud", is_local=False)
    gw5 = ModelGateway(providers=[cloud_only], provider_order=["cloud"], privacy_mode="local_only")
    with pytest.raises(ModelProviderError) as priv_err:
        await gw5.complete(ModelRequest(messages=[ChatMessage(role="user", content="private data")], contains_private_data=True))
    assert priv_err.value.category == "no_eligible_provider"


@pytest.mark.asyncio
async def test_gateway_rpm_cap_budget_cancel_stream_and_embeddings():
    # RPM cap enforcement
    p = FakeModelProvider(name="capped")
    gw = ModelGateway(providers=[p], provider_order=["capped"], rpm_cap=2, max_retries=0)
    req = ModelRequest(messages=[ChatMessage(role="user", content="ping")])
    await gw.complete(req)
    await gw.complete(req)
    with pytest.raises(ModelProviderError):
        await gw.complete(req)

    # Budget exhaustion
    gw_b = ModelGateway(providers=[FakeModelProvider(name="b")], provider_order=["b"])
    with pytest.raises(ModelProviderError) as b_err:
        await gw_b.complete(ModelRequest(messages=[ChatMessage(role="user", content="x" * 400)], token_budget=10))
    assert b_err.value.category == "budget_exhausted"

    # User cancellation
    ev = asyncio.Event()
    ev.set()
    with pytest.raises(ModelProviderError) as c_err:
        await gw_b.complete(req, cancel_event=ev)
    assert c_err.value.category == "canceled"

    # Stream interruption
    stream_fail = FakeModelProvider(name="sf", fail_stream_after_chunks=2)
    chunks = []
    with pytest.raises(ModelProviderError) as s_err:
        async for ch in stream_fail.stream(req):
            chunks.append(ch)
    assert s_err.value.category == "stream_interrupted"
    assert len(chunks) == 2

    # Unsupported capability (vision)
    with pytest.raises(ModelProviderError) as v_err:
        await gw_b.complete(ModelRequest(messages=[ChatMessage(role="user", content="see")], require_vision=True))
    assert v_err.value.category == "no_eligible_provider"

    # Embedding vector-space mismatch guard
    p1 = FakeModelProvider(
        name="emb1",
        default_model="m-dim16",
        capabilities=ProviderCapabilities(embeddings=True, embedding_dim=16, is_local=True, is_fixture=True),
    )
    p2 = FakeModelProvider(
        name="emb2",
        default_model="m-dim8",
        capabilities=ProviderCapabilities(embeddings=True, embedding_dim=8, is_local=True, is_fixture=True),
    )
    gw_e = ModelGateway(providers=[p1, p2], provider_order=["emb1", "emb2"])
    emb_res = await gw_e.embed(["hello"], namespace="ns1", preferred_provider="emb1")
    assert emb_res.dimension == 16
    with pytest.raises(ModelProviderError) as vm_err:
        await gw_e.embed(["hello"], namespace="ns1", preferred_provider="emb2")
    assert vm_err.value.category == "vector_space_mismatch"

    # OpenCode remains explicitly disabled with blocker
    oc = DisabledOpenCodeProvider()
    assert oc.enabled is False
    assert "not assumed" in oc.blocker_reason.lower()
