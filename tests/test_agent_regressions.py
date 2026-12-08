"""Offline regressions for protocol correctness, provenance, context, and evidence relevance."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select
from vas_core.agents.roster import AGENT_ROSTER
from vas_core.auth.security import ActorContext
from vas_core.db.models import Artifact, ConversationMessage, User
from vas_core.models.gateway import ModelGateway
from vas_core.models.providers import (
    FakeModelProvider,
    OracleOllamaProvider,
    serialize_chat_messages,
)
from vas_core.models.types import (
    ChatMessage,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    ToolCallRequest,
)

from apps.api.deps import get_services


async def member_actor(db) -> ActorContext:
    user = (await db.execute(select(User).where(User.email == "member@demo.local"))).scalar_one()
    return ActorContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email, role=user.role)


@pytest.mark.asyncio
async def test_strict_oracle_tool_loop_preserves_call_and_result_identity(test_env):
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            return httpx.Response(200, json={"model": "test-model", "choices": [{"message": {
                "content": "", "tool_calls": [{"id": "calc-unique-7", "type": "function", "function": {
                    "name": "safe_calculator", "arguments": '{"expression":"7 + 5"}',
                }}],
            }, "finish_reason": "tool_calls"}]})
        assistant, result = payload["messages"][-2:]
        assert assistant["role"] == "assistant"
        assert assistant["tool_calls"][0]["id"] == "calc-unique-7"
        assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {"expression": "7 + 5"}
        assert result["role"] == "tool"
        assert result["tool_call_id"] == "calc-unique-7"
        assert '"result": 12.0' in result["content"]
        return httpx.Response(200, json={"model": "test-model", "choices": [{"message": {"content": "The result is 12."}}]})

    provider = OracleOllamaProvider(
        base_url="https://example.com/v1", api_key="synthetic-test-key", configured_model="test-model",
        http_transport=httpx.MockTransport(handler),
    )
    gateway = ModelGateway(providers=[provider], provider_order=[provider.name], max_retries=0)
    async with test_env["factory"]() as db:
        result = await get_services().tool_executor.run_tool_calling_loop(
            db, gateway=gateway, actor=await member_actor(db), goal_prompt="Calculate 7 + 5", allowlist={"safe_calculator"},
        )
    assert len(requests) == 2
    assert result.final_answer == "The result is 12."
    assert result.tool_calls[0].outcome == "verified"
    assert result.is_fixture is False
    assert len(result.model_provenance) == 2


def test_message_serialization_preserves_multiple_tool_calls_for_both_protocols():
    calls = [
        ToolCallRequest(id="a", name="safe_calculator", arguments={"expression": "1+2"}),
        ToolCallRequest(id="b", name="task_db_lookup", arguments={"status": "all"}),
    ]
    messages = [
        ChatMessage(role="assistant", content="", tool_calls=calls),
        ChatMessage(role="tool", name=calls[0].name, tool_call_id="a", content="3"),
        ChatMessage(role="tool", name=calls[1].name, tool_call_id="b", content="[]"),
    ]
    compatible = serialize_chat_messages(messages)
    assert [c["id"] for c in compatible[0]["tool_calls"]] == ["a", "b"]
    assert [m["tool_call_id"] for m in compatible[1:]] == ["a", "b"]
    native = serialize_chat_messages(messages, native_ollama=True)
    assert native[0]["tool_calls"][0]["function"]["arguments"] == {"expression": "1+2"}
    assert [m["tool_name"] for m in native[1:]] == ["safe_calculator", "task_db_lookup"]


@pytest.mark.asyncio
async def test_live_provider_never_silently_falls_back_to_fixture():
    live = FakeModelProvider(
        name="live-stub", capabilities=ProviderCapabilities(chat=True, is_fixture=False, is_local=True),
        scripted_responses=[ModelProviderError("Synthetic outage", provider="live-stub", retryable=False)],
    )
    fixture = FakeModelProvider()
    gateway = ModelGateway(providers=[live, fixture], provider_order=[live.name, fixture.name], max_retries=0)
    with pytest.raises(ModelProviderError, match="All candidate providers failed"):
        await gateway.complete(ModelRequest(messages=[ChatMessage(role="user", content="Hello")]))
    assert fixture.calls == []
    with pytest.raises(ModelProviderError, match="No embedding-capable provider"):
        await gateway.embed(["Hello"])
    explicit = await gateway.complete(ModelRequest(
        messages=[ChatMessage(role="user", content="Hello")], preferred_provider="fake",
    ))
    assert explicit.is_fixture is True
    assert (await gateway.embed(["Hello"], preferred_provider="fake")).is_fixture is True
    omitted_flag = FakeModelProvider(scripted_responses=[ModelResponse(provider="fake", model="script", content="Example")])
    explicit_gateway = ModelGateway(providers=[omitted_flag], provider_order=["fake"])
    assert (await explicit_gateway.complete(ModelRequest(messages=[ChatMessage(role="user", content="Hello")]))).is_fixture is True


@pytest.mark.asyncio
async def test_fixture_collaboration_propagates_provenance_without_invalidating_real_calculator(test_env):
    svc = get_services()
    async with test_env["factory"]() as db:
        actor = await member_actor(db)
        result = await svc.brain.interact(
            db, actor=actor, message="Prepare hackathon requirements and tasks with budget 120 + 35 + 45",
        )
        assert result["verification_status"] == "unverified"
        assert result["is_fixture"] is result["degraded"] is True
        assert result["provider"] == "fake"
        assert result["artifacts"]["model_provenance"] == result["model_provenance"]
        assert "fixture" in result["reply"].lower()
        calculator = next(t for t in result["tool_traces"] if t["tool_name"] == "safe_calculator")
        assert calculator["outcome"] == "verified" and calculator["output"]["result"] == 200
        assert all(p["task_type"] != "reviewer" for p in result["model_provenance"])
        assert AGENT_ROSTER["reviewer"].execution_kind == "deterministic_service"
        saved = (await db.execute(select(ConversationMessage).where(
            ConversationMessage.conversation_id == result["conversation_id"], ConversationMessage.role == "assistant",
        ))).scalar_one()
        assert saved.metadata_json["is_fixture"] is True
        direct = await svc.brain.interact(db, actor=actor, message="calculate 7 + 5")
        assert direct["verification_status"] == "verified"
        assert direct["is_fixture"] is False and direct["model_provenance"] == []
        natural = await svc.brain.interact(db, actor=actor, message="What is 7 + 5?")
        assert natural["tool_traces"][0]["output"]["result"] == 12


@pytest.mark.asyncio
async def test_brain_sends_bounded_prior_conversation_and_current_message_once(test_env):
    svc = get_services()
    provider = svc.gateway.get_provider("fake")
    async with test_env["factory"]() as db:
        actor = await member_actor(db)
        first = await svc.brain.interact(db, actor=actor, message="My project codename is Cedar.")
        await svc.brain.interact(db, actor=actor, conversation_id=first["conversation_id"], message="What is my project codename?")
        messages = provider.calls[-1].messages
        assert any(m.content == "My project codename is Cedar." for m in messages)
        assert sum(m.content == "What is my project codename?" for m in messages) == 1
        for index in range(12):
            db.add(ConversationMessage(
                tenant_id=actor.tenant_id, conversation_id=first["conversation_id"], role="user", content=f"History item {index}",
            ))
        await db.flush()
        await svc.brain.interact(db, actor=actor, conversation_id=first["conversation_id"], message="Hello again")
        assert len(provider.calls[-1].messages) <= 11  # system + workspace data + 8 prior messages + current
        assert not any(m.content == "My project codename is Cedar." for m in provider.calls[-1].messages)


@pytest.mark.asyncio
async def test_developer_intent_requires_source_then_uses_readonly_service(test_env):
    svc = get_services()
    provider = svc.gateway.get_provider("fake")
    async with test_env["factory"]() as db:
        actor = await member_actor(db)
        before = len(provider.calls)
        missing = await svc.brain.interact(db, actor=actor, message="Review this code for bugs")
        assert missing["artifacts"]["needs_input"] is True
        assert missing["verification_status"] == "unverified"
        review = await svc.brain.interact(db, actor=actor, message="Review this code:\n```python\ndef ratio():\n    return 100 / 0\n```")
        assert review["domain_hint"] == "developer"
        assert review["artifacts"]["code_review"]["analysis_method"] == "deterministic_static_patterns"
        assert any(f["category"] == "runtime_bug" for f in review["artifacts"]["code_review"]["findings"])
        assert len(provider.calls) == before


@pytest.mark.asyncio
async def test_research_rejects_unrelated_snapshots_and_generated_self_citations(test_env):
    svc = get_services()
    async with test_env["factory"]() as db:
        actor = await member_actor(db)
        db.add(Artifact(tenant_id=actor.tenant_id, owner_id=actor.user_id, domain="multi_agent",
                        kind="specialist_draft", title="Mango trees", content_text="Mango trees should be planted in a garden."))
        await db.flush()
        empty, sources = await svc.research.create_session(db, actor=actor, question="Where should I plant mango trees?")
        assert sources == []
        assert empty.status == "insufficient_evidence"
        assert empty.report_json["findings"] == []
        assert all(q["status"] == "unresolved" for q in empty.subquestions_json)
        relevant, sources = await svc.research.create_session(db, actor=actor, question="Compare Llama VRAM and context window limits")
        assert sources
        assert any(s.source_type == "curated_public_doc" for s in sources)
        assert relevant.report_json["answer_status"] == "unverified"
        assert all(q["status"] != "answered" for q in relevant.subquestions_json)
