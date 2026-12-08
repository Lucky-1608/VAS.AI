"""MCP client/server contract and allowlisted REST adapter registry (Theme 2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from vas_core.auth.security import ActorContext
from vas_core.errors import PolicyBlockedError
from vas_core.security.ssrf import validate_safe_url
from vas_core.tools.registry import ToolRegistry


@dataclass
class MCPServerConfig:
    server_id: str
    transport: Literal["in_memory_fixture", "trusted_stdio", "authenticated_http"]
    endpoint: str
    allowed_tools: set[str] = field(default_factory=set)
    trusted: bool = False
    auth_header_configured: bool = False


class MCPClientRegistry:
    """Explicit MCP server registration with least-privilege discovery (no arbitrary shell execution)."""

    def __init__(self) -> None:
        self._servers: dict[str, MCPServerConfig] = {}
        self._fixture_tools: dict[str, list[dict[str, Any]]] = {}

    def register_server(
        self,
        config: MCPServerConfig,
        *,
        fixture_tools: list[dict[str, Any]] | None = None,
    ) -> None:
        if not config.trusted:
            raise PolicyBlockedError("Untrusted MCP servers cannot be registered automatically.")
        if config.transport == "authenticated_http":
            validate_safe_url(config.endpoint, allow_http=False, resolve_dns=False)
            if not config.auth_header_configured:
                raise PolicyBlockedError("Remote MCP server requires configured authentication.")
        if config.transport == "trusted_stdio":
            # Disallow arbitrary shell metacharacters
            if any(ch in config.endpoint for ch in [";", "|", "&", "`", "$", "\n"]):
                raise PolicyBlockedError("Disallowed shell metacharacters in MCP stdio endpoint.")
        self._servers[config.server_id] = config
        if fixture_tools is not None:
            self._fixture_tools[config.server_id] = fixture_tools

    def discover_tools(self, server_id: str, *, max_tools: int = 20) -> list[dict[str, Any]]:
        cfg = self._servers.get(server_id)
        if cfg is None:
            raise PolicyBlockedError(f"MCP server '{server_id}' is not registered.")
        raw_tools = self._fixture_tools.get(server_id, [])
        filtered = [
            t
            for t in raw_tools
            if (not cfg.allowed_tools or t.get("name") in cfg.allowed_tools)
            and isinstance(t.get("name"), str)
            and isinstance(t.get("parameters"), dict)
        ]
        return filtered[:max_tools]

    def list_servers(self) -> list[dict[str, Any]]:
        return [
            {
                "server_id": c.server_id,
                "transport": c.transport,
                "endpoint": c.endpoint,
                "allowed_tools": sorted(c.allowed_tools),
                "trusted": c.trusted,
            }
            for c in self._servers.values()
        ]


class VasMCPServerFacade:
    """Exposes only authorized, policy-scoped VAS tools over an MCP-compatible JSON-RPC contract."""

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def list_tools(self, actor: ActorContext) -> list[dict[str, Any]]:
        specs = self.registry.list_for_actor(actor)
        return [
            {
                "name": s.name,
                "version": s.version,
                "description": s.description,
                "inputSchema": s.input_model.model_json_schema(),
            }
            for s in specs
        ]


@dataclass(frozen=True)
class RestOperationSpec:
    operation_id: str
    method: Literal["GET", "POST"]
    url: str
    allowed_hosts: set[str]
    timeout_seconds: float = 10.0


class AllowlistedRestAdapter:
    """Typed REST adapter enforcing explicit host allowlists & SSRF checks (never unrestricted HTTP)."""

    def __init__(self) -> None:
        self._operations: dict[str, RestOperationSpec] = {}

    def register(self, op: RestOperationSpec) -> None:
        validate_safe_url(op.url, allowed_hosts=op.allowed_hosts, allow_http=False, resolve_dns=False)
        self._operations[op.operation_id] = op

    def list_operations(self) -> list[dict[str, Any]]:
        return [
            {
                "operation_id": o.operation_id,
                "method": o.method,
                "url": o.url,
                "allowed_hosts": sorted(o.allowed_hosts),
            }
            for o in self._operations.values()
        ]

    async def call(
        self,
        operation_id: str,
        *,
        params: dict[str, Any] | None = None,
        resolve_dns: bool = True,
    ) -> dict[str, Any]:
        op = self._operations.get(operation_id)
        if op is None:
            raise PolicyBlockedError(f"REST operation '{operation_id}' is not allowlisted.")
        safe_url = validate_safe_url(op.url, allowed_hosts=op.allowed_hosts, allow_http=False, resolve_dns=resolve_dns)
        async with httpx.AsyncClient(timeout=op.timeout_seconds, follow_redirects=False) as client:
            res = await client.request(op.method, safe_url, params=params)
            if res.is_redirect:
                raise PolicyBlockedError("Redirects must be explicitly validated and are blocked on strict REST adapter.")
            return {"status_code": res.status_code, "body": res.text[:8000]}
