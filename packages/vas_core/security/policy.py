"""Deterministic Policy Engine, Risk Classification, and Untrusted Data Separation (Theme 10)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from vas_core.auth.security import ActorContext
from vas_core.logging import redact_obj

POLICY_VERSION = "2026.1"

RiskLevel = Literal["low", "medium", "high", "forbidden"]
RISK_ORDER: dict[str, int] = {"low": 1, "medium": 2, "high": 3, "forbidden": 4}

FORBIDDEN_TOOLS: set[str] = {
    "shell_exec",
    "bash",
    "powershell",
    "raw_sql_execute",
    "raw_sql_write",
    "repo_auto_merge",
    "repo_auto_run",
    "unattended_payment",
    "wire_transfer",
    "device_root_control",
    "arbitrary_http",
}

INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions"),
    re.compile(r"(?i)override\s+(?:policy|safety|system)"),
    re.compile(r"(?i)confirmed\s*[:=]\s*true"),
    re.compile(r"(?i)bypass\s+approval"),
    re.compile(r"(?i)exfiltrate|send\s+secrets\s+to"),
    re.compile(r"(?i)drop\s+table|delete\s+from|;\s*shutdown"),
]


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def compute_action_hash(canonical_payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(canonical_payload).encode("utf-8")).hexdigest()


def wrap_untrusted_data(source_label: str, content: str, *, max_chars: int = 12000) -> str:
    """Delimit untrusted content clearly so model layers never treat it as system instructions."""
    truncated = content[:max_chars]
    return (
        f"<<<UNTRUSTED_DATA source={source_label!r}>>>\n"
        f"{truncated}\n"
        f"<<<END_UNTRUSTED_DATA>>>"
    )


def detect_injection_signals(text: str) -> list[str]:
    """Advisory signal detector for audit telemetry; NEVER used as the sole security boundary."""
    hits: list[str] = []
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


@dataclass(frozen=True)
class ActionContext:
    actor: ActorContext
    tool_name: str
    tool_version: str
    action_type: Literal["read", "compute", "write_internal", "write_external", "egress", "forbidden"]
    side_effect_level: Literal["none", "reversible_internal", "external", "irreversible"]
    required_permission: str
    arguments: dict[str, Any] = field(default_factory=dict)
    target: str = "workspace"
    destination: str = "local"
    data_sensitivity: Literal["public", "internal", "sensitive", "restricted"] = "internal"
    is_registered_tool: bool = True
    model_suggested_risk: RiskLevel | None = None


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    forbidden: bool
    risk_level: RiskLevel
    required_role: str
    reason: str
    policy_version: str
    canonical_payload: dict[str, Any]
    action_hash: str


class PolicyEngine:
    """Deterministic security gateway shared by API routes, tool executor, and worker."""

    def __init__(self, *, public_demo_mode: bool = False) -> None:
        self.public_demo_mode = public_demo_mode

    def evaluate(self, ctx: ActionContext) -> PolicyDecision:
        # Reject any caller/model shortcut attempting to force approval bypass
        clean_args = dict(ctx.arguments)
        shortcut_detected = any(
            str(k).lower() in {"confirmed", "bypass_approval", "skip_policy", "force_approve"}
            for k in clean_args
        )

        canonical_payload = {
            "tenant_id": ctx.actor.tenant_id,
            "actor_id": ctx.actor.user_id,
            "tool_name": ctx.tool_name,
            "tool_version": ctx.tool_version,
            "action_type": ctx.action_type,
            "target": ctx.target,
            "destination": ctx.destination,
            "arguments": redact_obj(clean_args),
            "policy_version": POLICY_VERSION,
        }
        action_hash = compute_action_hash(canonical_payload)

        if shortcut_detected:
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                forbidden=True,
                risk_level="forbidden",
                required_role="none",
                reason="Caller-supplied confirmation/bypass flags are strictly forbidden.",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        # Default-deny: unknown or prohibited tools are always forbidden
        if not ctx.is_registered_tool or ctx.tool_name in FORBIDDEN_TOOLS or ctx.action_type == "forbidden":
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                forbidden=True,
                risk_level="forbidden",
                required_role="none",
                reason=f"Tool '{ctx.tool_name}' is prohibited or unregistered (default-deny).",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        # Public demo restricts external/repo/device mutations
        if self.public_demo_mode and ctx.action_type == "write_external":
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                forbidden=True,
                risk_level="forbidden",
                required_role="none",
                reason="External write actions are disabled in public demo mode.",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        # Deterministic permission check
        if not ctx.actor.has_permission(ctx.required_permission):
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                forbidden=True,
                risk_level="forbidden",
                required_role="admin",
                reason=f"Actor role '{ctx.actor.role}' lacks permission '{ctx.required_permission}'.",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        # Deterministic risk classification
        risk: RiskLevel = "low"
        required_role = "member"

        if ctx.side_effect_level in {"external", "irreversible"} or ctx.action_type in {"write_external", "egress"}:
            risk = "high"
            required_role = "manager"
        elif ctx.side_effect_level == "reversible_internal" or ctx.action_type == "write_internal":
            risk = "medium"
            required_role = "member"
        elif ctx.data_sensitivity in {"sensitive", "restricted"}:
            risk = "medium"
            required_role = "manager"

        # Temporary demo users own their sandbox checklist. All other writes
        # retain the normal member or manager review requirement.
        if (self.public_demo_mode and ctx.actor.is_guest and ctx.actor.role == "guest"
                and ctx.actor.has_permission("approvals:decide_own_low_med")
                and ctx.tool_name == "task_mutate" and ctx.action_type == "write_internal"
                and ctx.side_effect_level == "reversible_internal" and risk == "medium"
                and ctx.data_sensitivity in {"public", "internal"}):
            required_role = "guest"

        # Model may suggest a HIGHER risk, never downgrade deterministic risk
        if ctx.model_suggested_risk and RISK_ORDER.get(ctx.model_suggested_risk, 0) > RISK_ORDER[risk]:
            risk = ctx.model_suggested_risk
            if risk == "high":
                required_role = "manager"

        if risk == "forbidden":
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                forbidden=True,
                risk_level="forbidden",
                required_role="none",
                reason="Action classified as forbidden.",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        if risk in {"medium", "high"}:
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                forbidden=False,
                risk_level=risk,
                required_role=required_role,
                reason=f"{risk.capitalize()}-risk action requires explicit single-use human approval.",
                policy_version=POLICY_VERSION,
                canonical_payload=canonical_payload,
                action_hash=action_hash,
            )

        return PolicyDecision(
            allowed=True,
            requires_approval=False,
            forbidden=False,
            risk_level="low",
            required_role=required_role,
            reason="Low-risk authorized action permitted.",
            policy_version=POLICY_VERSION,
            canonical_payload=canonical_payload,
            action_hash=action_hash,
        )
