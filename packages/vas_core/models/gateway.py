"""Universal Model Gateway with privacy-aware routing, rate caps, retries, circuit breakers, and fallback."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from dataclasses import dataclass
from typing import Any

from vas_core.config import get_settings, utc_iso
from vas_core.models.providers import (
    DisabledOpenCodeProvider,
    FakeModelProvider,
    OllamaModelProvider,
    OpenAICompatibleProvider,
    OracleOllamaProvider,
)
from vas_core.models.resilience import (
    CircuitBreaker,
    ProviderRateLimiter,
    compute_backoff_seconds,
)
from vas_core.models.types import (
    ChatMessage,
    EmbeddingResult,
    ModelProvider,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    ProviderHealth,
)


@dataclass
class UsageEvent:
    timestamp_utc: str
    provider: str
    model: str
    task_type: str
    status: str
    latency_ms: int
    total_tokens: int | None
    route_rationale: str
    is_fixture: bool
    error_category: str = ""


class ModelGateway:
    def __init__(
        self,
        *,
        providers: list[ModelProvider] | None = None,
        provider_order: list[str] | None = None,
        rpm_cap: int = 40,
        privacy_mode: str = "local_only",
        max_retries: int = 2,
    ) -> None:
        self._providers: dict[str, ModelProvider] = {}
        self._limiters: dict[str, ProviderRateLimiter] = {}
        self._breakers: dict[str, CircuitBreaker] = {}
        self.provider_order: list[str] = list(provider_order or [])
        self.rpm_cap = rpm_cap
        self.privacy_mode = privacy_mode
        self.fallback_enabled: bool = True
        self.max_retries = max_retries
        self.usage_log: deque[UsageEvent] = deque(maxlen=200)
        self.embedding_registry: dict[str, tuple[str, int]] = {}

        for p in providers or []:
            self.register_provider(p)

    def register_provider(self, provider: ModelProvider, *, rpm_cap: int | None = None, max_concurrency: int | None = None) -> None:
        self._providers[provider.name] = provider
        conc = max_concurrency or int(getattr(provider, "max_concurrency", 4))
        self._limiters[provider.name] = ProviderRateLimiter(rpm_cap=rpm_cap or self.rpm_cap, max_concurrency=conc)
        self._breakers[provider.name] = CircuitBreaker()
        if provider.name not in self.provider_order:
            self.provider_order.append(provider.name)

    def get_provider(self, name: str) -> ModelProvider | None:
        return self._providers.get(name)

    def update_config(
        self,
        *,
        primary_provider: str | None = None,
        oracle_model: str | None = None,
        fallback_enabled: bool | None = None,
        rpm_cap: int | None = None,
        oracle_max_concurrency: int | None = None,
    ) -> dict[str, Any]:
        if primary_provider and primary_provider in self._providers:
            self.provider_order = [primary_provider] + [p for p in self.provider_order if p != primary_provider]
        if fallback_enabled is not None:
            self.fallback_enabled = fallback_enabled
        if rpm_cap is not None:
            self.rpm_cap = max(1, min(600, rpm_cap))
            for lim in self._limiters.values():
                lim.rpm_cap = self.rpm_cap
        ora = self._providers.get("oracle_ollama")
        if isinstance(ora, OracleOllamaProvider):
            if oracle_model is not None:
                ora.default_model = oracle_model.strip()
            if oracle_max_concurrency is not None:
                ora.max_concurrency = max(1, min(8, oracle_max_concurrency))
                self._limiters["oracle_ollama"] = ProviderRateLimiter(
                    rpm_cap=self.rpm_cap, max_concurrency=ora.max_concurrency
                )
        return {
            "primary_provider": self.provider_order[0] if self.provider_order else "",
            "fallback_enabled": self.fallback_enabled,
            "rpm_cap": self.rpm_cap,
            "oracle_model": ora.default_model if isinstance(ora, OracleOllamaProvider) else "",
        }

    def _eligible_providers(self, request: ModelRequest) -> tuple[list[ModelProvider], list[str]]:
        order = list(self.provider_order)
        if request.preferred_provider and request.preferred_provider in self._providers:
            order = [request.preferred_provider] + [p for p in order if p != request.preferred_provider]

        eligible: list[ModelProvider] = []
        skipped_reasons: list[str] = []
        selected = self._providers.get(order[0]) if order else None
        explicitly_selected_fixture = bool(selected and selected.capabilities.is_fixture)

        for name in order:
            p = self._providers.get(name)
            if p is None:
                continue
            if not p.enabled:
                skipped_reasons.append(f"{name}:disabled")
                continue
            if p.capabilities.is_fixture and not explicitly_selected_fixture:
                skipped_reasons.append(f"{name}:fixture_requires_explicit_selection")
                continue
            if not p.capabilities.chat:
                skipped_reasons.append(f"{name}:no_chat")
                continue
            # Privacy enforcement: local_only or private data without explicit remote consent blocks cloud providers
            if not p.capabilities.is_local:
                if self.privacy_mode == "local_only":
                    skipped_reasons.append(f"{name}:privacy_local_only")
                    continue
                if request.contains_private_data and not request.allow_remote:
                    skipped_reasons.append(f"{name}:private_data_consent_required")
                    continue
            if request.require_tool_calling and not p.capabilities.tool_calling:
                skipped_reasons.append(f"{name}:no_tool_calling")
                continue
            if request.require_structured and not p.capabilities.structured_output:
                skipped_reasons.append(f"{name}:no_structured_output")
                continue
            if request.require_vision and not p.capabilities.vision:
                skipped_reasons.append(f"{name}:no_vision")
                continue
            if not self._breakers[name].allow_request():
                skipped_reasons.append(f"{name}:circuit_open")
                continue
            eligible.append(p)
        return eligible, skipped_reasons

    def _validate_structured_json(self, raw_text: str, schema: dict[str, Any]) -> dict[str, Any]:
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("Structured output must be a JSON object")
        required = schema.get("required") or []
        missing = [k for k in required if k not in parsed]
        if missing:
            raise ValueError(f"Structured output missing required fields: {missing}")
        return parsed

    async def complete(
        self,
        request: ModelRequest,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> ModelResponse:
        if cancel_event and cancel_event.is_set():
            raise ModelProviderError("Request canceled by user", provider="gateway", category="canceled")

        # Token budget pre-check
        approx_prompt_tokens = sum(len(m.content) for m in request.messages) // 4
        if request.token_budget is not None and approx_prompt_tokens > request.token_budget:
            raise ModelProviderError(
                f"Prompt exceeds token budget ({approx_prompt_tokens} > {request.token_budget})",
                provider="gateway",
                category="budget_exhausted",
            )

        eligible, skipped = self._eligible_providers(request)
        if not eligible:
            raise ModelProviderError(
                f"No eligible model provider available (skipped: {', '.join(skipped) or 'none'})",
                provider="gateway",
                category="no_eligible_provider",
            )

        errors: list[str] = []
        # Bounded cascade: if fallback is disabled, try only the primary eligible provider
        candidates = eligible[:3] if self.fallback_enabled else eligible[:1]
        for provider in candidates:
            limiter = self._limiters[provider.name]
            breaker = self._breakers[provider.name]

            for attempt in range(self.max_retries + 1):
                if cancel_event and cancel_event.is_set():
                    raise ModelProviderError("Request canceled during retry", provider=provider.name, category="canceled")

                allowed, retry_after = await limiter.acquire()
                if not allowed:
                    err = ModelProviderError(
                        f"Provider '{provider.name}' exceeded {limiter.rpm_cap} RPM cap",
                        provider=provider.name,
                        status_code=429,
                        retryable=False,
                        retry_after=retry_after,
                        category="rpm_cap_exceeded",
                    )
                    errors.append(str(err))
                    self._record_usage(provider.name, provider.default_model, request.task_type, "rate_limited", 0, None, "rpm_cap", provider.capabilities.is_fixture, err.category)
                    break

                try:
                    async with limiter.semaphore:
                        resp = await asyncio.wait_for(provider.chat(request), timeout=request.timeout_seconds)

                    # Validate structured output + bounded single repair attempt
                    if request.json_schema is not None:
                        try:
                            resp.parsed_json = self._validate_structured_json(resp.content, request.json_schema)
                        except Exception as parse_err:
                            repair_req = request.model_copy(
                                update={
                                    "messages": list(request.messages)
                                    + [
                                        ChatMessage(role="assistant", content=resp.content),
                                        ChatMessage(
                                            role="user",
                                            content=f"Your output failed JSON schema validation ({parse_err}). Return ONLY valid JSON matching the required keys.",
                                        ),
                                    ]
                                }
                            )
                            repaired = await asyncio.wait_for(provider.chat(repair_req), timeout=request.timeout_seconds)
                            repaired.parsed_json = self._validate_structured_json(repaired.content, request.json_schema)
                            resp = repaired

                    # Provider identity is authoritative even when a scripted response omitted its fixture flag.
                    resp.is_fixture = resp.is_fixture or provider.capabilities.is_fixture
                    if request.token_budget is not None and (resp.usage.total_tokens or 0) > request.token_budget:
                        raise ModelProviderError(
                            "Response exceeded token budget",
                            provider=provider.name,
                            retryable=False,
                            category="budget_exhausted",
                        )

                    breaker.record_success()
                    rationale = (
                        f"selected={provider.name} (local={provider.capabilities.is_local}, "
                        f"fixture={provider.capabilities.is_fixture}, skipped={len(skipped)})"
                    )
                    resp.route_rationale = rationale
                    self._record_usage(
                        provider.name,
                        resp.model,
                        request.task_type,
                        "ok",
                        resp.usage.latency_ms,
                        resp.usage.total_tokens,
                        rationale,
                        resp.is_fixture,
                    )
                    return resp

                except asyncio.TimeoutError:
                    breaker.record_failure("timeout")
                    errors.append(f"{provider.name}:timeout")
                    self._record_usage(provider.name, provider.default_model, request.task_type, "error", int(request.timeout_seconds * 1000), None, "timeout", provider.capabilities.is_fixture, "timeout")
                    if attempt < self.max_retries:
                        await asyncio.sleep(compute_backoff_seconds(attempt))
                        continue
                    break

                except ModelProviderError as exc:
                    breaker.record_failure(exc.category)
                    errors.append(f"{provider.name}:{exc.category}:{exc}")
                    self._record_usage(provider.name, provider.default_model, request.task_type, "error", 0, None, exc.category, provider.capabilities.is_fixture, exc.category)
                    # Do NOT retry non-retryable 4xx errors
                    if exc.retryable and attempt < self.max_retries:
                        await asyncio.sleep(compute_backoff_seconds(attempt, retry_after=exc.retry_after))
                        continue
                    if exc.status_code is not None and 400 <= exc.status_code < 500 and exc.status_code != 429:
                        raise
                    break

                except Exception as exc:
                    breaker.record_failure("validation_or_parse_error")
                    errors.append(f"{provider.name}:malformed_output:{exc}")
                    self._record_usage(provider.name, provider.default_model, request.task_type, "error", 0, None, "malformed_output", provider.capabilities.is_fixture, "malformed_output")
                    break

        raise ModelProviderError(
            f"All candidate providers failed: {'; '.join(errors)}",
            provider="gateway",
            category="all_providers_failed",
        )

    async def embed(self, texts: list[str], *, namespace: str = "default", preferred_provider: str | None = None) -> EmbeddingResult:
        candidates = [preferred_provider] if preferred_provider else list(self.provider_order)
        selected = self._providers.get(candidates[0]) if candidates else None
        explicitly_selected_fixture = bool(selected and selected.capabilities.is_fixture)
        for name in candidates:
            if not name or name not in self._providers:
                continue
            p = self._providers[name]
            if p.capabilities.is_fixture and not explicitly_selected_fixture:
                continue
            if not p.enabled or not p.capabilities.embeddings:
                continue
            result = await p.embed(texts)
            existing = self.embedding_registry.get(namespace)
            if existing is not None and existing != (result.model, result.dimension):
                raise ModelProviderError(
                    f"Vector space mismatch for namespace '{namespace}': expected {existing}, got {(result.model, result.dimension)}",
                    provider=p.name,
                    category="vector_space_mismatch",
                )
            self.embedding_registry[namespace] = (result.model, result.dimension)
            return result
        raise ModelProviderError("No embedding-capable provider available", provider="gateway", category="no_embedding_provider")

    def _record_usage(
        self,
        provider: str,
        model: str,
        task_type: str,
        status: str,
        latency_ms: int,
        total_tokens: int | None,
        route_rationale: str,
        is_fixture: bool,
        error_category: str = "",
    ) -> None:
        self.usage_log.append(
            UsageEvent(
                timestamp_utc=utc_iso(),
                provider=provider,
                model=model,
                task_type=task_type,
                status=status,
                latency_ms=latency_ms,
                total_tokens=total_tokens,
                route_rationale=route_rationale,
                is_fixture=is_fixture,
                error_category=error_category,
            )
        )

    async def diagnostics(self) -> dict[str, Any]:
        statuses: list[dict[str, Any]] = []
        active_provider = ""
        active_model = ""
        status_label = "Provider unavailable"
        eligible, _ = self._eligible_providers(ModelRequest(messages=[]))
        eligible_names = {p.name for p in (eligible if self.fallback_enabled else eligible[:1])}

        for name in self.provider_order:
            p = self._providers.get(name)
            if p is None:
                continue
            healthy = await p.health_check() if p.enabled else False
            limiter = self._limiters[name]
            breaker = self._breakers[name]
            display_name = str(getattr(p, "display_name", p.name))
            endpoint_display = str(getattr(p, "endpoint_display", getattr(p, "base_url", "local")))
            discovered_models = list(getattr(p, "discovered_models", []))
            last_latency_ms = getattr(p, "last_latency_ms", None)
            last_connected_at = getattr(p, "last_connected_at", None)
            last_error = str(getattr(p, "last_error", "") or breaker.last_error)
            max_conc = int(getattr(p, "max_concurrency", 4))

            if healthy and name in eligible_names and not active_provider:
                active_provider = p.name
                active_model = p.default_model
                if p.name == "oracle_ollama":
                    status_label = "Oracle connected"
                elif p.capabilities.is_fixture:
                    status_label = "Explicit offline fixture selected"
                else:
                    status_label = "Local inference available"

            base = ProviderHealth(
                name=p.name,
                model=p.default_model,
                enabled=p.enabled,
                healthy=healthy,
                is_local=p.capabilities.is_local,
                is_fixture=p.capabilities.is_fixture,
                capabilities=p.capabilities,
                circuit_state=breaker.state,
                blocker_reason=p.blocker_reason,
                requests_last_minute=limiter.current_rpm,
                rpm_cap=limiter.rpm_cap,
                total_requests=breaker.total_requests,
                total_errors=breaker.total_errors,
            ).__dict__
            base.update(
                {
                    "display_name": display_name,
                    "endpoint_display": endpoint_display,
                    "discovered_models": discovered_models,
                    "last_latency_ms": last_latency_ms,
                    "last_connected_at": last_connected_at,
                    "last_error": last_error,
                    "max_concurrency": max_conc,
                    "capabilities": p.capabilities.model_dump(),
                    "eligible_for_requests": name in eligible_names,
                }
            )
            statuses.append(base)

        return {
            "primary_provider": self.provider_order[0] if self.provider_order else "",
            "fallback_enabled": self.fallback_enabled,
            "active_provider": active_provider,
            "active_model": active_model,
            "status_label": status_label,
            "privacy_mode": self.privacy_mode,
            "provider_order": [n for n in self.provider_order if n in self._providers],
            "rpm_cap": self.rpm_cap,
            "providers": statuses,
            "recent_usage": [e.__dict__ for e in list(self.usage_log)[-25:]],
        }


_default_gateway: ModelGateway | None = None


def get_model_gateway() -> ModelGateway:
    global _default_gateway
    if _default_gateway is not None:
        return _default_gateway

    settings = get_settings()
    providers: list[ModelProvider] = [
        OracleOllamaProvider(
            base_url=settings.oracle_ollama_base_url,
            api_key=settings.oracle_ollama_api_key,
            configured_model=settings.oracle_ollama_model,
            connect_timeout=settings.oracle_connect_timeout_seconds,
            generation_timeout=settings.oracle_generation_timeout_seconds,
            max_concurrency=settings.oracle_max_concurrency,
        ),
        OllamaModelProvider(
            base_url=settings.ollama_base_url,
            default_model=settings.ollama_default_model,
            name="ollama",
            is_local=True,
        ),
        FakeModelProvider(name="fake", default_model="vas-fixture-v1", is_local=True),
        DisabledOpenCodeProvider(),
    ]
    if settings.remote_openai_base_url and settings.remote_openai_api_key:
        providers.append(
            OpenAICompatibleProvider(
                name="openai_compatible",
                base_url=settings.remote_openai_base_url,
                api_key=settings.remote_openai_api_key,
                default_model=settings.remote_openai_model or "gpt-4o-mini",
            )
        )

    registered_names = {p.name for p in providers}
    desired = [settings.primary_provider, "oracle_ollama", "ollama", "openai_compatible", settings.default_model_provider, "fake", "opencode"]
    seen: list[str] = []
    for item in desired:
        if item and item in registered_names and item not in seen:
            seen.append(item)

    gw = ModelGateway(
        providers=providers,
        provider_order=seen,
        rpm_cap=settings.provider_rpm_cap,
        privacy_mode=settings.privacy_mode,
    )
    gw.fallback_enabled = settings.fallback_enabled
    _default_gateway = gw
    return _default_gateway
