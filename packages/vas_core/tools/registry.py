"""Typed ToolSpec and actor/capability-aware ToolRegistry (Theme 2)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext


@dataclass
class ToolExecutionContext:
    db: AsyncSession
    actor: ActorContext
    run_id: str | None = None
    step_id: str | None = None


@dataclass
class ToolSpec:
    name: str
    version: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    action_type: Literal["read", "compute", "write_internal", "write_external", "egress", "forbidden"]
    side_effect_level: Literal["none", "reversible_internal", "external", "irreversible"]
    required_permission: str
    destination_scope: str = "local"
    data_sensitivity: Literal["public", "internal", "sensitive", "restricted"] = "internal"
    timeout_seconds: float = 15.0
    idempotent: bool = True
    capability_tags: list[str] = field(default_factory=list)
    handler: Callable[[ToolExecutionContext, BaseModel], Awaitable[BaseModel]] | None = None
    dry_run_preview: Callable[[BaseModel], str] | None = None
    verify_hook: Callable[[ToolExecutionContext, BaseModel, BaseModel], Awaitable[tuple[bool, dict[str, Any]]]] | None = None
    compensate_hook: Callable[[ToolExecutionContext, BaseModel, BaseModel], Awaitable[dict[str, Any]]] | None = None

    def to_model_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "parameters": self.input_model.model_json_schema(),
            "side_effect_level": self.side_effect_level,
            "action_type": self.action_type,
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list_all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def list_for_actor(
        self,
        actor: ActorContext,
        *,
        allowlist: set[str] | None = None,
        required_tags: set[str] | None = None,
    ) -> list[ToolSpec]:
        result: list[ToolSpec] = []
        for spec in self._tools.values():
            if allowlist is not None and spec.name not in allowlist:
                continue
            if not actor.has_permission(spec.required_permission):
                continue
            if required_tags and not required_tags.issubset(set(spec.capability_tags)):
                continue
            result.append(spec)
        return result
