# VAS Universal Model Gateway (`docs/MODEL_GATEWAY.md`)

Implemented in [packages/vas_core/models/](../packages/vas_core/models/gateway.py).

## Supported Adapters
1. **Local / Authenticated Remote Ollama (`OllamaModelProvider`)**: Local `http://localhost:11434` by default; remote URLs strictly require HTTPS + Bearer API key + SSRF validation.
2. **OpenAI-Compatible Remote Endpoints (`OpenAICompatibleProvider`)**: Supports Gemini, Groq, OpenRouter, NVIDIA, or custom OpenAI-compatible endpoints when explicitly configured via `.env` and `VAS_PRIVACY_MODE=remote_permitted`.
3. **Deterministic Local Fixture (`FakeModelProvider`)**: Clearly marked `is_fixture=True`; used for offline development, CI tests, and zero-cost deterministic demos.
4. **OpenCode (`DisabledOpenCodeProvider`)**: Intentionally disabled with explicit blocker explanation until a verified API specification is configured.

## Resilience & Governance Controls
- **Privacy Routing**: `VAS_PRIVACY_MODE=local_only` blocks cloud providers; private data requests require explicit `allow_remote=True`.
- **Rate Caps**: Sliding-window per-provider RPM cap (`VAS_PROVIDER_RPM_CAP=40`) + concurrency semaphore. No credential rotation to evade provider quotas.
- **Retry & Circuit Breaker**: Exponential backoff with jitter + `Retry-After` handling for 429/5xx; immediate fail-fast on non-retryable 4xx; circuit opens after 3 consecutive failures with timed half-open recovery.
- **Structured JSON Repair**: Validates JSON schema and performs at most 1 bounded repair prompt on malformed output.
- **Embedding Space Isolation**: Tracks `(model, dimension)` per namespace and rejects mixing incompatible vector spaces.
