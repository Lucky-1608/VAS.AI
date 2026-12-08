"""Model provider adapters: Fake fixture, local Ollama, authenticated OpenAI-compatible, and disabled OpenCode."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from vas_core.models.types import (
    ChatMessage,
    EmbeddingResult,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    ToolCallRequest,
    UsageMetadata,
)
from vas_core.security.ssrf import validate_safe_url


def serialize_chat_messages(messages: list[ChatMessage], *, native_ollama: bool = False) -> list[dict[str, Any]]:
    """Preserve assistant calls and associate each result with the correct tool call."""
    serialized: list[dict[str, Any]] = []
    for message in messages:
        item: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            item["tool_calls"] = [
                {
                    **({} if native_ollama else {"id": call.id, "type": "function"}),
                    "function": {
                        "name": call.name,
                        "arguments": call.arguments if native_ollama else json.dumps(call.arguments),
                    },
                }
                for call in message.tool_calls
            ]
        if message.role == "tool":
            if native_ollama:
                if message.name:
                    item["tool_name"] = message.name
            elif message.tool_call_id:
                item["tool_call_id"] = message.tool_call_id
        elif message.name:
            item["name"] = message.name
        serialized.append(item)
    return serialized


class FakeModelProvider:
    """Explicit deterministic fixture provider for offline dev & CI testing."""

    def __init__(
        self,
        name: str = "fake",
        default_model: str = "vas-fixture-v1",
        *,
        is_local: bool = True,
        capabilities: ProviderCapabilities | None = None,
        scripted_responses: list[ModelResponse | Exception] | None = None,
        fail_stream_after_chunks: int | None = None,
    ) -> None:
        self.name = name
        self.default_model = default_model
        self.enabled = True
        self.blocker_reason = ""
        self.capabilities = capabilities or ProviderCapabilities(
            chat=True,
            streaming=True,
            tool_calling=True,
            structured_output=True,
            vision=False,
            embeddings=True,
            embedding_dim=16,
            is_local=is_local,
            is_fixture=True,
            max_context_tokens=16384,
        )
        self._scripted: list[ModelResponse | Exception] = list(scripted_responses or [])
        self._fail_stream_after_chunks = fail_stream_after_chunks
        self.healthy = True
        self.calls: list[ModelRequest] = []

    async def health_check(self) -> bool:
        return self.healthy

    async def chat(self, request: ModelRequest) -> ModelResponse:
        start = time.perf_counter()
        self.calls.append(request)

        if not self.healthy:
            raise ModelProviderError(
                "Fake provider marked unhealthy",
                provider=self.name,
                status_code=503,
                retryable=True,
                category="provider_outage",
            )

        if self._scripted:
            item = self._scripted.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        user_text = " ".join(m.content for m in request.messages if m.role == "user").strip()
        tool_messages = [m for m in request.messages if m.role == "tool"]

        # Dynamic tool selection based on available schemas + conversation state (not hardcoded 1-branch chatbot)
        if request.tools and self.capabilities.tool_calling:
            available_names = {t.get("name") for t in request.tools}
            already_called = {m.name for m in tool_messages if m.name}
            proposed: list[ToolCallRequest] = []

            lower = user_text.lower()
            if (
                "document_search" in available_names
                and "document_search" not in already_called
                and any(k in lower for k in ["requirement", "document", "brief", "hackathon", "spec", "budget", "deadline"])
            ):
                proposed.append(
                    ToolCallRequest(
                        id=f"call_doc_{len(already_called)+1}",
                        name="document_search",
                        arguments={"query": "hackathon budget deadline requirements"},
                    )
                )

            if (
                "task_db_lookup" in available_names
                and "task_db_lookup" not in already_called
                and any(k in lower for k in ["task", "todo", "prepare", "hackathon", "progress", "plan", "schedule"])
            ):
                proposed.append(
                    ToolCallRequest(
                        id=f"call_task_{len(already_called)+1}",
                        name="task_db_lookup",
                        arguments={"status": "all"},
                    )
                )

            if (
                "safe_calculator" in available_names
                and "safe_calculator" not in already_called
                and any(k in lower for k in ["budget", "calculate", "total", "sum", "hours", "cost", "120", "minutes"])
            ):
                expr_match = re.search(r"(\d+\s*[\+\-\*/]\s*\d+(?:\s*[\+\-\*/]\s*\d+)*)", user_text)
                expr = expr_match.group(1) if expr_match else "120 + 35 + 45"
                proposed.append(
                    ToolCallRequest(
                        id=f"call_calc_{len(already_called)+1}",
                        name="safe_calculator",
                        arguments={"expression": expr},
                    )
                )

            if (
                "task_mutate" in available_names
                and "task_mutate" not in already_called
                and any(k in lower for k in ["create task", "add task", "schedule task", "add a task"])
            ):
                proposed.append(
                    ToolCallRequest(
                        id=f"call_mut_{len(already_called)+1}",
                        name="task_mutate",
                        arguments={
                            "action": "create",
                            "title": "Finalize Hackathon Demo Checklist",
                            "priority": 1,
                            "estimated_minutes": 60,
                        },
                    )
                )

            if proposed:
                latency = int((time.perf_counter() - start) * 1000)
                return ModelResponse(
                    provider=self.name,
                    model=request.preferred_model or self.default_model,
                    content="Selecting schema-validated tools to gather evidence.",
                    tool_calls=proposed,
                    usage=UsageMetadata(
                        prompt_tokens=max(20, len(user_text) // 4),
                        completion_tokens=32,
                        total_tokens=max(52, len(user_text) // 4 + 32),
                        latency_ms=latency,
                    ),
                    is_fixture=True,
                    finish_reason="tool_calls",
                )

        # Structured JSON output response when schema is requested
        if request.json_schema is not None:
            payload = self._build_structured_fixture(request, user_text)
            latency = int((time.perf_counter() - start) * 1000)
            return ModelResponse(
                provider=self.name,
                model=request.preferred_model or self.default_model,
                content=json.dumps(payload),
                parsed_json=payload,
                usage=UsageMetadata(
                    prompt_tokens=max(24, len(user_text) // 4),
                    completion_tokens=64,
                    total_tokens=max(88, len(user_text) // 4 + 64),
                    latency_ms=latency,
                ),
                is_fixture=True,
            )

        # Synthesize grounded summary from tool observations if available
        if tool_messages:
            obs_summary = "; ".join(f"{m.name}: {m.content[:180]}" for m in tool_messages)
            content = (
                f"[Fixture:{self.default_model}] Offline scripted synthesis from {len(tool_messages)} tool observations. "
                f"This is not a verified goal answer. Observations: {obs_summary}"
            )
        else:
            content = f"[Fixture:{self.default_model}] Processed request: {user_text[:240]}"

        latency = int((time.perf_counter() - start) * 1000)
        return ModelResponse(
            provider=self.name,
            model=request.preferred_model or self.default_model,
            content=content,
            usage=UsageMetadata(
                prompt_tokens=max(16, len(user_text) // 4),
                completion_tokens=max(16, len(content) // 4),
                total_tokens=max(32, (len(user_text) + len(content)) // 4),
                latency_ms=latency,
            ),
            is_fixture=True,
        )

    def _build_structured_fixture(self, request: ModelRequest, user_text: str) -> dict[str, Any]:
        props = (request.json_schema or {}).get("properties", {})
        if "steps" in props:
            return {
                "summary": f"[Fixture:{self.default_model}] Example DAG; review every step for your goal: {user_text[:120]}",
                "clarifications_needed": [],
                "steps": [
                    {
                        "step_key": "step_docs",
                        "title": "Read uploaded requirements",
                        "description": "Search scoped local documents for requirements, deadlines, and budget figures.",
                        "expected_output": "Extracted requirement excerpts with document hashes",
                        "depends_on": [],
                        "agent_role": "specialist",
                        "tool_hint": "document_search",
                        "tool_args": {"query": "hackathon budget deadline"},
                        "risk_preview": "low",
                    },
                    {
                        "step_key": "step_tasks",
                        "title": "Inspect persisted tasks",
                        "description": "Query existing user tasks and completion status from PostgreSQL/DB.",
                        "expected_output": "Current task backlog and completed count",
                        "depends_on": [],
                        "agent_role": "specialist",
                        "tool_hint": "task_db_lookup",
                        "tool_args": {"status": "all"},
                        "risk_preview": "low",
                    },
                    {
                        "step_key": "step_calc",
                        "title": "Compute budget & workload totals",
                        "description": "Run deterministic safe AST calculator on budget figures.",
                        "expected_output": "Verified numeric total",
                        "depends_on": ["step_docs", "step_tasks"],
                        "agent_role": "specialist",
                        "tool_hint": "safe_calculator",
                        "tool_args": {"expression": "120 + 35 + 45"},
                        "risk_preview": "low",
                    },
                    {
                        "step_key": "step_review",
                        "title": "Review evidence & verify completeness",
                        "description": "Reviewer agent verifies all outputs against acceptance criteria and flags gaps.",
                        "expected_output": "Structured accept/revise verdict and final summary",
                        "depends_on": ["step_calc"],
                        "agent_role": "reviewer",
                        "tool_hint": None,
                        "tool_args": {},
                        "risk_preview": "low",
                    },
                ],
            }
        if "verdict" in props:
            return {
                "verdict": "accept",
                "summary": "All criteria verified against actual tool observations.",
                "issues": [],
            }
        return {"status": "ok", "summary": user_text[:160]}

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]:
        resp = await self.chat(request)
        words = resp.content.split(" ")
        for idx, word in enumerate(words):
            if self._fail_stream_after_chunks is not None and idx >= self._fail_stream_after_chunks:
                raise ModelProviderError(
                    "Stream interrupted mid-response",
                    provider=self.name,
                    retryable=True,
                    category="stream_interrupted",
                )
            yield (word + (" " if idx < len(words) - 1 else ""))
            await asyncio.sleep(0)

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult:
        dim = self.capabilities.embedding_dim or 16
        vectors: list[list[float]] = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            raw = [float(b) / 255.0 for b in digest[:dim]]
            norm = math.sqrt(sum(v * v for v in raw)) or 1.0
            vectors.append([round(v / norm, 6) for v in raw])
        return EmbeddingResult(
            provider=self.name,
            model=model or f"{self.default_model}-embed",
            dimension=dim,
            vectors=vectors,
            is_fixture=True,
        )


class OllamaModelProvider:
    """Local or authenticated remote Ollama adapter."""

    def __init__(
        self,
        *,
        base_url: str,
        default_model: str = "llama3.1:8b",
        api_key: str = "",
        name: str = "ollama",
        is_local: bool = True,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.api_key = api_key
        self.is_local = is_local
        self.enabled = bool(base_url)
        self.blocker_reason = ""
        if not is_local and self.enabled:
            # Remote Ollama MUST use HTTPS + authentication
            validate_safe_url(self.base_url, allow_http=False, resolve_dns=False)
            if not api_key:
                self.enabled = False
                self.blocker_reason = "Remote Ollama requires authenticated API key and TLS."

        self.capabilities = ProviderCapabilities(
            chat=True,
            streaming=True,
            tool_calling=True,
            structured_output=True,
            vision=False,
            embeddings=True,
            embedding_dim=768,
            is_local=is_local,
            is_fixture=False,
            max_context_tokens=8192,
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def health_check(self) -> bool:
        if not self.enabled:
            return False
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.base_url}/api/tags", headers=self._headers())
                return res.status_code == 200
        except Exception:
            return False

    async def chat(self, request: ModelRequest) -> ModelResponse:
        if not self.enabled:
            raise ModelProviderError(
                self.blocker_reason or "Ollama provider disabled",
                provider=self.name,
                retryable=False,
            )
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "model": request.preferred_model or self.default_model,
            "messages": serialize_chat_messages(request.messages, native_ollama=True),
            "stream": False,
            "options": {"temperature": request.temperature, "num_predict": request.max_tokens},
        }
        if request.json_schema is not None:
            payload["format"] = "json"
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {}),
                    },
                }
                for t in request.tools
            ]

        try:
            async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
                res = await client.post(f"{self.base_url}/api/chat", json=payload, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise ModelProviderError("Ollama request timed out", provider=self.name, retryable=True, category="timeout") from exc
        except httpx.HTTPError as exc:
            raise ModelProviderError(f"Ollama connection failed: {exc}", provider=self.name, retryable=True, category="network_error") from exc

        if res.status_code == 429:
            retry_after = float(res.headers.get("Retry-After", "2"))
            raise ModelProviderError("Ollama rate limited", provider=self.name, status_code=429, retryable=True, retry_after=retry_after, category="rate_limit")
        if res.status_code >= 500:
            raise ModelProviderError(f"Ollama server error {res.status_code}", provider=self.name, status_code=res.status_code, retryable=True)
        if res.status_code >= 400:
            raise ModelProviderError(f"Ollama client error {res.status_code}", provider=self.name, status_code=res.status_code, retryable=False)

        data = res.json()
        msg = data.get("message", {})
        tool_calls = [
            ToolCallRequest(
                id=f"ollama_tc_{idx}",
                name=tc.get("function", {}).get("name", ""),
                arguments=tc.get("function", {}).get("arguments", {}) or {},
            )
            for idx, tc in enumerate(msg.get("tool_calls", []) or [])
        ]
        latency = int((time.perf_counter() - start) * 1000)
        prompt_t = data.get("prompt_eval_count")
        comp_t = data.get("eval_count")
        total_t = (prompt_t + comp_t) if (prompt_t is not None and comp_t is not None) else None
        return ModelResponse(
            provider=self.name,
            model=payload["model"],
            content=str(msg.get("content", "")),
            tool_calls=tool_calls,
            usage=UsageMetadata(prompt_tokens=prompt_t, completion_tokens=comp_t, total_tokens=total_t, latency_ms=latency),
            is_fixture=False,
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]:
        resp = await self.chat(request)
        yield resp.content

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult:
        if not self.enabled:
            raise ModelProviderError("Ollama disabled", provider=self.name)
        vectors: list[list[float]] = []
        embed_model = model or self.default_model
        async with httpx.AsyncClient(timeout=20.0) as client:
            for text in texts:
                res = await client.post(
                    f"{self.base_url}/api/embeddings",
                    json={"model": embed_model, "prompt": text},
                    headers=self._headers(),
                )
                if res.status_code != 200:
                    raise ModelProviderError(f"Ollama embeddings failed ({res.status_code})", provider=self.name, status_code=res.status_code)
                vectors.append(res.json().get("embedding", []))
        dim = len(vectors[0]) if vectors else 0
        return EmbeddingResult(provider=self.name, model=embed_model, dimension=dim, vectors=vectors, is_fixture=False)


class OpenAICompatibleProvider:
    """Authenticated TLS OpenAI-compatible remote provider adapter (opt-in only)."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        default_model: str,
        supports_vision: bool = False,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model
        self.enabled = bool(base_url and api_key and default_model)
        self.blocker_reason = "" if self.enabled else f"Provider '{name}' not configured (missing base_url, api_key, or model)."
        if self.enabled:
            validate_safe_url(self.base_url, allow_http=False, resolve_dns=False)
        self.capabilities = ProviderCapabilities(
            chat=True,
            streaming=True,
            tool_calling=True,
            structured_output=True,
            vision=supports_vision,
            embeddings=False,
            is_local=False,
            is_fixture=False,
            max_context_tokens=32768,
        )

    async def health_check(self) -> bool:
        return self.enabled

    async def chat(self, request: ModelRequest) -> ModelResponse:
        if not self.enabled:
            raise ModelProviderError(self.blocker_reason, provider=self.name, retryable=False)
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "model": request.preferred_model or self.default_model,
            "messages": serialize_chat_messages(request.messages),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {}),
                    },
                }
                for t in request.tools
            ]

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
                res = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ModelProviderError("Remote provider timed out", provider=self.name, retryable=True, category="timeout") from exc
        except httpx.HTTPError as exc:
            raise ModelProviderError(f"Remote network error: {exc}", provider=self.name, retryable=True, category="network_error") from exc

        if res.status_code == 429:
            retry_after = float(res.headers.get("Retry-After", "2"))
            raise ModelProviderError("Rate limited by remote provider", provider=self.name, status_code=429, retryable=True, retry_after=retry_after, category="rate_limit")
        if res.status_code >= 500:
            raise ModelProviderError(f"Remote error {res.status_code}", provider=self.name, status_code=res.status_code, retryable=True)
        if res.status_code >= 400:
            raise ModelProviderError(f"Remote client error {res.status_code}", provider=self.name, status_code=res.status_code, retryable=False)

        data = res.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message", {})
        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            tool_calls.append(ToolCallRequest(id=str(tc.get("id", f"tc_{idx}")), name=str(fn.get("name", "")), arguments=parsed_args))

        usage_raw = data.get("usage") or {}
        latency = int((time.perf_counter() - start) * 1000)
        return ModelResponse(
            provider=self.name,
            model=str(data.get("model", payload["model"])),
            content=str(msg.get("content") or ""),
            tool_calls=tool_calls,
            usage=UsageMetadata(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
                latency_ms=latency,
            ),
            is_fixture=False,
            finish_reason=str(choice.get("finish_reason", "stop")),
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]:
        resp = await self.chat(request)
        yield resp.content

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult:
        raise ModelProviderError("Embeddings not enabled on this adapter", provider=self.name, retryable=False, category="unsupported_capability")


class OracleOllamaProvider:
    """Oracle Cloud self-hosted Ollama (OpenAI-compatible /v1/models & /v1/chat/completions).

    Inference endpoint ONLY — zero connection to external application DB, auth, or agents.
    Strict HTTPS TLS verification, server-side Bearer credentials, conservative CPU concurrency.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        configured_model: str = "",
        connect_timeout: float = 10.0,
        generation_timeout: float = 90.0,
        max_concurrency: int = 1,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = "oracle_ollama"
        self.display_name = "Oracle — Self-hosted Ollama"
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.default_model = configured_model.strip()
        self.connect_timeout = connect_timeout
        self.generation_timeout = generation_timeout
        self.max_concurrency = max(1, max_concurrency)
        self._transport = http_transport

        self.discovered_models: list[str] = []
        self.last_connected_at: str | None = None
        self.last_latency_ms: int | None = None
        self.last_error: str = ""
        self._healthy: bool = False

        self.enabled = bool(self.base_url and self.api_key)
        self.blocker_reason = ""
        if not self.base_url:
            self.blocker_reason = "ORACLE_OLLAMA_BASE_URL is not configured."
        elif not self.api_key:
            self.blocker_reason = "ORACLE_OLLAMA_API_KEY is not configured in backend environment."
        else:
            validate_safe_url(self.base_url, allow_http=False, resolve_dns=False)

        # Conservative capability declarations; vision/embeddings routed to dedicated fallbacks unless verified
        self.capabilities = ProviderCapabilities(
            chat=True,
            streaming=True,
            tool_calling=True,
            structured_output=True,
            vision=False,
            embeddings=False,
            is_local=True,  # User's own self-hosted private Oracle instance
            is_fixture=False,
            max_context_tokens=8192,
        )

    def _client(self, timeout_seconds: float | None = None) -> httpx.AsyncClient:
        timeout = httpx.Timeout(
            connect=self.connect_timeout,
            read=timeout_seconds or self.generation_timeout,
            write=15.0,
            pool=10.0,
        )
        return httpx.AsyncClient(
            timeout=timeout,
            verify=True,
            follow_redirects=False,
            transport=self._transport,
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    @property
    def endpoint_display(self) -> str:
        return self.base_url or "Not configured"

    async def discover_models(self) -> dict[str, Any]:
        """Discover hosted model identifiers from GET /v1/models without guessing."""
        if not self.enabled:
            self._healthy = False
            self.last_error = self.blocker_reason
            return {
                "status": "unconfigured",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": None,
                "error": self.blocker_reason,
            }

        start = time.perf_counter()
        try:
            async with self._client(timeout_seconds=self.connect_timeout) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._headers())
        except httpx.TimeoutException:
            self._healthy = False
            self.last_error = "Connection timed out while contacting Oracle Ollama /v1/models."
            return {
                "status": "timeout",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": int((time.perf_counter() - start) * 1000),
                "error": self.last_error,
            }
        except httpx.HTTPError as exc:
            self._healthy = False
            self.last_error = f"Unable to reach Oracle Ollama endpoint: {type(exc).__name__}"
            return {
                "status": "unreachable",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": int((time.perf_counter() - start) * 1000),
                "error": self.last_error,
            }

        latency_ms = int((time.perf_counter() - start) * 1000)
        if res.status_code in {401, 403}:
            self._healthy = False
            self.last_error = f"Authentication rejected by Oracle endpoint (HTTP {res.status_code}). Check ORACLE_OLLAMA_API_KEY."
            return {
                "status": "auth_failed",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": latency_ms,
                "error": self.last_error,
            }
        if res.status_code != 200:
            self._healthy = False
            self.last_error = f"Oracle /v1/models returned HTTP {res.status_code}."
            return {
                "status": "error",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": latency_ms,
                "error": self.last_error,
            }

        try:
            payload = res.json()
            raw_list = payload.get("data")
            if not isinstance(raw_list, list):
                raise ValueError("Missing 'data' list in /v1/models response")
            model_ids = [str(item["id"]).strip() for item in raw_list if isinstance(item, dict) and item.get("id")]
        except Exception as exc:
            self._healthy = False
            self.last_error = f"Invalid /v1/models response payload: {exc}"
            return {
                "status": "invalid_response",
                "connected": False,
                "models": [],
                "selected_model": self.default_model,
                "latency_ms": latency_ms,
                "error": self.last_error,
            }

        self.discovered_models = model_ids
        self.last_latency_ms = latency_ms
        from vas_core.config import utc_iso

        self.last_connected_at = utc_iso()

        # Model selection rules (Section 17)
        selection_note = ""
        if self.default_model:
            if self.default_model not in model_ids:
                self._healthy = False
                self.last_error = (
                    f"Configured model '{self.default_model}' was not found on Oracle endpoint. "
                    f"Available: {', '.join(model_ids) or 'none'}."
                )
                return {
                    "status": "model_not_found",
                    "connected": True,
                    "models": model_ids,
                    "selected_model": self.default_model,
                    "latency_ms": latency_ms,
                    "error": self.last_error,
                }
            selection_note = f"Confirmed configured model '{self.default_model}'."
        elif len(model_ids) == 1:
            self.default_model = model_ids[0]
            selection_note = f"Auto-selected sole hosted model '{self.default_model}'."
        elif len(model_ids) > 1:
            selection_note = f"Discovered {len(model_ids)} models; select one in Model Management."
        else:
            self._healthy = False
            self.last_error = "Connected to Oracle endpoint, but zero models are available."
            return {
                "status": "no_models",
                "connected": True,
                "models": [],
                "selected_model": "",
                "latency_ms": latency_ms,
                "error": self.last_error,
            }

        self._healthy = True
        self.last_error = ""
        return {
            "status": "connected",
            "connected": True,
            "models": model_ids,
            "selected_model": self.default_model,
            "latency_ms": latency_ms,
            "note": selection_note,
            "error": "",
        }

    async def health_check(self) -> bool:
        if not self.enabled:
            return False
        if self._healthy and self.default_model:
            return True
        res = await self.discover_models()
        return bool(res.get("connected") and self.default_model)

    async def chat(self, request: ModelRequest) -> ModelResponse:
        if not self.enabled:
            raise ModelProviderError(self.blocker_reason, provider=self.name, retryable=False, category="unconfigured")

        if not self.default_model:
            disc = await self.discover_models()
            if not self.default_model:
                raise ModelProviderError(
                    disc.get("error") or "No Oracle model selected. Run Discover Models and select one.",
                    provider=self.name,
                    retryable=False,
                    category="model_not_selected",
                )

        start = time.perf_counter()
        model_id = request.preferred_model or self.default_model
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": serialize_chat_messages(request.messages),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": False,
            # Disable hidden chain-of-thought monologue on Ollama thinking models (e.g. qwen3.6:35b)
            # so interactive chat and structured JSON return fast, non-empty content within token budgets.
            "reasoning_effort": "none",
        }
        if request.json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {}),
                    },
                }
                for t in request.tools
            ]

        try:
            async with self._client(timeout_seconds=max(request.timeout_seconds, self.generation_timeout)) as client:
                res = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers())
        except httpx.TimeoutException as exc:
            self._healthy = False
            self.last_error = "Oracle Ollama generation timed out."
            raise ModelProviderError(self.last_error, provider=self.name, retryable=True, category="timeout") from exc
        except httpx.HTTPError as exc:
            self._healthy = False
            self.last_error = f"Oracle Ollama network error: {type(exc).__name__}"
            raise ModelProviderError(self.last_error, provider=self.name, retryable=True, category="network_error") from exc

        if res.status_code == 429:
            retry_after = float(res.headers.get("Retry-After", "2"))
            raise ModelProviderError("Oracle endpoint rate limited", provider=self.name, status_code=429, retryable=True, retry_after=retry_after, category="rate_limit")
        if res.status_code in {401, 403}:
            self._healthy = False
            self.last_error = f"Oracle endpoint auth failed (HTTP {res.status_code})."
            raise ModelProviderError(self.last_error, provider=self.name, status_code=res.status_code, retryable=False, category="auth_failed")
        if res.status_code >= 500:
            self._healthy = False
            self.last_error = f"Oracle endpoint server error (HTTP {res.status_code})."
            raise ModelProviderError(self.last_error, provider=self.name, status_code=res.status_code, retryable=True)
        if res.status_code >= 400:
            raise ModelProviderError(f"Oracle endpoint rejected request (HTTP {res.status_code}).", provider=self.name, status_code=res.status_code, retryable=False)

        data = res.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            tool_calls.append(ToolCallRequest(id=str(tc.get("id", f"ora_tc_{idx}")), name=str(fn.get("name", "")), arguments=parsed_args))

        usage_raw = data.get("usage") or {}
        latency_ms = int((time.perf_counter() - start) * 1000)
        self.last_latency_ms = latency_ms
        self._healthy = True
        self.last_error = ""
        from vas_core.config import utc_iso

        self.last_connected_at = utc_iso()
        content_text = str(msg.get("content") or "").strip()
        if not content_text and msg.get("reasoning"):
            content_text = str(msg.get("reasoning") or "").strip()
        return ModelResponse(
            provider=self.name,
            model=str(data.get("model") or model_id),
            content=content_text,
            tool_calls=tool_calls,
            usage=UsageMetadata(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
                latency_ms=latency_ms,
            ),
            is_fixture=False,
            finish_reason=str(choice.get("finish_reason", "stop")),
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]:
        if not self.enabled or not self.default_model:
            resp = await self.chat(request)
            yield resp.content
            return
        payload: dict[str, Any] = {
            "model": request.preferred_model or self.default_model,
            "messages": serialize_chat_messages(request.messages),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": True,
            "reasoning_effort": "none",
        }
        async with self._client(timeout_seconds=max(request.timeout_seconds, self.generation_timeout)) as client:
            async with client.stream("POST", f"{self.base_url}/chat/completions", json=payload, headers=self._headers()) as res:
                if res.status_code != 200:
                    raise ModelProviderError(f"Oracle stream failed (HTTP {res.status_code})", provider=self.name, status_code=res.status_code)
                async for line in res.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    chunk = line[6:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                        delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content")
                        if delta:
                            yield str(delta)
                    except json.JSONDecodeError:
                        continue

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult:
        raise ModelProviderError(
            "Oracle chat model does not provide embeddings; route to dedicated embedding fallback.",
            provider=self.name,
            retryable=False,
            category="unsupported_capability",
        )


class DisabledOpenCodeProvider:
    """OpenCode adapter intentionally disabled until an official API contract is verified."""

    name = "opencode"
    default_model = "unverified"
    enabled = False
    blocker_reason = (
        "OpenCode CLI/service is not assumed to be an OpenAI-compatible provider; "
        "adapter remains disabled until a verified documented interface is configured."
    )
    capabilities = ProviderCapabilities(chat=False, streaming=False, tool_calling=False, structured_output=False, is_local=True, is_fixture=False)

    async def health_check(self) -> bool:
        return False

    async def chat(self, request: ModelRequest) -> ModelResponse:
        raise ModelProviderError(self.blocker_reason, provider=self.name, retryable=False, category="disabled_provider")

    async def stream(self, request: ModelRequest) -> AsyncIterator[str]:
        raise ModelProviderError(self.blocker_reason, provider=self.name, retryable=False, category="disabled_provider")
        yield ""  # pragma: no cover

    async def embed(self, texts: list[str], model: str | None = None) -> EmbeddingResult:
        raise ModelProviderError(self.blocker_reason, provider=self.name, retryable=False, category="disabled_provider")
