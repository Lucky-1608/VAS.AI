"""FastAPI dependencies, authentication, and shared core service wiring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone

from fastapi import Cookie, Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from vas_core.agents.orchestrator import MultiAgentOrchestrator
from vas_core.auth.security import ActorContext, decode_access_token
from vas_core.brain.central import VASBrain
from vas_core.config import get_settings, utc_now
from vas_core.db.base import get_db
from vas_core.db.models import RefreshToken, User
from vas_core.domains.analytics import AnalyticsStudioService
from vas_core.domains.automation import AutomationStudioService
from vas_core.domains.developer import DeveloperStudioService
from vas_core.domains.multimodal import MultimodalService
from vas_core.domains.personal import PersonalWorkspaceService
from vas_core.domains.research import ResearchLabService
from vas_core.errors import AuthError, RateLimitError
from vas_core.events.bus import EventBus
from vas_core.models.gateway import ModelGateway, get_model_gateway
from vas_core.runtime.executor import RunExecutor
from vas_core.runtime.planner import PlannerService
from vas_core.security.approvals import ApprovalService
from vas_core.security.policy import PolicyEngine
from vas_core.tools.executor import ToolExecutor, get_tool_registry
from vas_core.tools.mcp import (
    AllowlistedRestAdapter,
    MCPClientRegistry,
    MCPServerConfig,
    RestOperationSpec,
    VasMCPServerFacade,
)
from vas_core.tools.registry import ToolRegistry


@dataclass
class ServiceContainer:
    gateway: ModelGateway
    policy: PolicyEngine
    approvals: ApprovalService
    registry: ToolRegistry
    tool_executor: ToolExecutor
    planner: PlannerService
    run_executor: RunExecutor
    orchestrator: MultiAgentOrchestrator
    mcp_client: MCPClientRegistry
    mcp_server: VasMCPServerFacade
    rest_adapter: AllowlistedRestAdapter
    personal: PersonalWorkspaceService
    research: ResearchLabService
    developer: DeveloperStudioService
    automation: AutomationStudioService
    analytics: AnalyticsStudioService
    multimodal: MultimodalService
    event_bus: EventBus
    brain: VASBrain


_container: ServiceContainer | None = None


def get_services() -> ServiceContainer:
    global _container
    if _container is not None:
        return _container

    settings = get_settings()
    gateway = get_model_gateway()
    policy = PolicyEngine(public_demo_mode=settings.public_demo_mode)
    approvals = ApprovalService()
    registry = get_tool_registry()
    tool_executor = ToolExecutor(registry=registry, policy=policy, approvals=approvals)
    planner = PlannerService(gateway=gateway, registry=registry)
    run_executor = RunExecutor(gateway=gateway, tool_executor=tool_executor, approvals=approvals)
    automation = AutomationStudioService(policy=policy, approvals=approvals)
    orchestrator = MultiAgentOrchestrator(
        gateway=gateway,
        tool_executor=tool_executor,
        run_executor=run_executor,
        automation=automation,
    )

    mcp_client = MCPClientRegistry()
    mcp_client.register_server(
        MCPServerConfig(
            server_id="vas-local-fixture-mcp",
            transport="in_memory_fixture",
            endpoint="memory://vas-fixture",
            allowed_tools={"fixture_ping", "fixture_clock"},
            trusted=True,
        ),
        fixture_tools=[
            {"name": "fixture_ping", "description": "Local MCP fixture health ping", "parameters": {"type": "object", "properties": {}}},
            {"name": "fixture_clock", "description": "Local MCP fixture UTC timestamp", "parameters": {"type": "object", "properties": {}}},
            {"name": "blocked_shell", "description": "Filtered out by least-privilege allowlist", "parameters": {"type": "object", "properties": {}}},
        ],
    )
    mcp_server = VasMCPServerFacade(registry)
    rest_adapter = AllowlistedRestAdapter()
    rest_adapter.register(
        RestOperationSpec(
            operation_id="github_public_repo_meta",
            method="GET",
            url="https://api.github.com/repos/fastapi/fastapi",
            allowed_hosts={"api.github.com"},
        )
    )

    personal = PersonalWorkspaceService(tool_executor=tool_executor)
    research = ResearchLabService()
    developer = DeveloperStudioService(policy=policy, approvals=approvals)
    analytics = AnalyticsStudioService()
    multimodal = MultimodalService(tool_executor=tool_executor)
    event_bus = EventBus()
    brain = VASBrain(
        gateway=gateway,
        tool_executor=tool_executor,
        orchestrator=orchestrator,
        event_bus=event_bus,
        personal=personal,
        research=research,
        developer=developer,
        automation=automation,
        analytics=analytics,
    )

    _container = ServiceContainer(
        gateway=gateway,
        policy=policy,
        approvals=approvals,
        registry=registry,
        tool_executor=tool_executor,
        planner=planner,
        run_executor=run_executor,
        orchestrator=orchestrator,
        mcp_client=mcp_client,
        mcp_server=mcp_server,
        rest_adapter=rest_adapter,
        personal=personal,
        research=research,
        developer=developer,
        automation=automation,
        analytics=analytics,
        multimodal=multimodal,
        event_bus=event_bus,
        brain=brain,
    )
    return _container


GUEST_REQUEST_BUDGET = 60
_guest_request_counts: dict[str, int] = {}


def get_guest_requests_remaining(user_id: str) -> int:
    used = _guest_request_counts.get(user_id, 0)
    return max(0, GUEST_REQUEST_BUDGET - used)


async def load_session_user(db: AsyncSession, raw_token: str) -> tuple[ActorContext, User]:
    actor = decode_access_token(raw_token)
    # Re-verify user is still active in DB
    stmt = select(User).where(User.id == actor.user_id, User.tenant_id == actor.tenant_id)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthError("User session revoked or inactive")

    if actor.session_id:
        session = (await db.execute(select(RefreshToken).where(
            RefreshToken.id == actor.session_id,
            RefreshToken.user_id == actor.user_id,
            RefreshToken.tenant_id == actor.tenant_id,
        ))).scalar_one_or_none()
        if session is None or session.revoked_at is not None:
            raise AuthError("Session revoked or rotated", code="session_revoked")

    if user.expires_at is not None:
        exp = user.expires_at if user.expires_at.tzinfo else user.expires_at.replace(tzinfo=timezone.utc)
        if exp <= utc_now():
            raise AuthError("Guest demonstration session expired. Start a new demo or register an account.", code="session_expired")

    return actor, user


async def get_current_actor(
    request: Request,
    authorization: str | None = Header(default=None),
    token_param: str | None = Query(default=None, alias="access_token"),
    vas_access_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> ActorContext:
    raw_token = ""
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization[7:].strip()
    elif vas_access_token:
        raw_token = vas_access_token.strip()
    elif token_param and request.url.path.endswith("/events"):
        # Allowed ONLY for SSE EventSource endpoints where custom Authorization headers are restricted in browsers
        raw_token = token_param.strip()

    if not raw_token:
        raise AuthError("Missing Bearer access token")

    actor, user = await load_session_user(db, raw_token)

    # Enforce per-session execution/request budget for temporary guest accounts
    if user.is_guest and request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path not in {"/api/v1/auth/me", "/api/v1/auth/logout"}:
        used = _guest_request_counts.get(user.id, 0)
        if used >= GUEST_REQUEST_BUDGET:
            raise RateLimitError(
                f"Guest demo session limit reached ({GUEST_REQUEST_BUDGET} requests). Create a free account to continue.",
                retry_after=60.0,
            )
        _guest_request_counts[user.id] = used + 1

    return ActorContext(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        role=user.role,
        timezone=user.timezone,
        session_id=actor.session_id,
        customer_id=user.customer_id,
        is_guest=bool(user.is_guest),
    )
