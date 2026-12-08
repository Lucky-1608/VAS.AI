"""Model Gateway package exports."""

from vas_core.models.gateway import ModelGateway, get_model_gateway
from vas_core.models.providers import (
    DisabledOpenCodeProvider,
    FakeModelProvider,
    OllamaModelProvider,
    OpenAICompatibleProvider,
)
from vas_core.models.types import (
    ChatMessage,
    EmbeddingResult,
    ModelProvider,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    ToolCallRequest,
    UsageMetadata,
)

__all__ = [
    "ModelGateway",
    "get_model_gateway",
    "FakeModelProvider",
    "OllamaModelProvider",
    "OpenAICompatibleProvider",
    "DisabledOpenCodeProvider",
    "ChatMessage",
    "EmbeddingResult",
    "ModelProvider",
    "ModelProviderError",
    "ModelRequest",
    "ModelResponse",
    "ProviderCapabilities",
    "ToolCallRequest",
    "UsageMetadata",
]
