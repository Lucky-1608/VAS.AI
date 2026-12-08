"""Model Gateway typed contracts and ModelProvider protocol."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class ProviderCapabilities(BaseModel):
    chat: bool = True
    streaming: bool = True
    tool_calling: bool = False
    structured_output: bool = False
    vision: bool = False
    embeddings: bool = False
    embedding_dim: int | None = None
    is_local: bool = True
    is_fixture: bool = False
    max_context_tokens: int = 8192


class ToolCallRequest(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    untrusted_data: bool = False


class UsageMetadata(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: int = 0


class ModelRequest(BaseModel):
    task_type: str = "general"
    messages: list[ChatMessage]
    tools: list[dict[str, Any]] = Field(default_factory=list)
    json_schema: dict[str, Any] | None = None
    preferred_provider: str | None = None
    preferred_model: str | None = None
    require_tool_calling: bool = False
    require_structured: bool = False
    require_vision: bool = False
    contains_private_data: bool = False
    allow_remote: bool = False
    max_tokens: int = 1024
    temperature: float = 0.2
    timeout_seconds: float = 30.0
    token_budget: int | None = None


class ModelResponse(BaseModel):
    provider: str
    model: str
    content: str = ""
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    parsed_json: dict[str, Any] | None = None
    usage: UsageMetadata = Field(default_factory=UsageMetadata)
    route_rationale: str = ""
    is_fixture: bool = False
    finish_reason: str = "stop"


def response_provenance(response: ModelResponse, *, task_type: str) -> dict[str, Any]:
    """Public inference metadata; never includes messages or private model reasoning."""
    return {
        "provider": response.provider,
        "model": response.model,
        "is_fixture": response.is_fixture,
        "task_type": task_type,
    }


class EmbeddingResult(BaseModel):
    provider: str
    model: str
    dimension: int
    vectors: list[list[float]]
    is_fixture: bool = False


class ModelProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
        category: str = "provider_error",
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after = retry_after
        self.category = category


@dataclass
class ProviderHealth:
    name: str
    model: str
    enabled: bool
    healthy: bool
    is_local: bool
    is_fixture: bool
    capabilities: ProviderCapabilities
    circuit_state: str = "closed"
    blocker_reason: str = ""
    requests_last_minute: int = 0
    rpm_cap: int = 40
    total_requests: int = 0
    total_errors: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ModelProvider(Protocol):
    name: str
    default_model: str
    capabilities: ProviderCapabilities
    enabled: bool
    blocker_reason: str

    async def health_check(self) -> bool: ...

    async def chat(self, request: ModelRequest) -> ModelResponse: ...

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]: ...

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult: ...
