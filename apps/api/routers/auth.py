"""Authentication endpoints: register, login, isolated guest demo, rotating refresh, logout, and profile."""

from __future__ import annotations

import re
import time
import uuid
from collections import deque
from datetime import timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from vas_core.auth.security import (
    ActorContext,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from vas_core.config import get_settings, utc_now
from vas_core.db.base import Base, get_db
from vas_core.db.models import RefreshToken, Tenant, User
from vas_core.db.seed import seed_isolated_workspace
from vas_core.errors import AuthError, ConflictError, ForbiddenError, RateLimitError, VasError

from apps.api.deps import (
    GUEST_REQUEST_BUDGET,
    get_current_actor,
    get_guest_requests_remaining,
    load_session_user,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_auth_attempts: dict[str, deque[float]] = {}
AUTH_RATE_LIMIT_MAX = 20
AUTH_RATE_LIMIT_WINDOW_S = 60.0


def _check_auth_rate_limit(client_key: str) -> None:
    if get_settings().env == "test":
        return
    now = time.monotonic()
    q = _auth_attempts.setdefault(client_key, deque())
    while q and (now - q[0]) > AUTH_RATE_LIMIT_WINDOW_S:
        q.popleft()
    if len(q) >= AUTH_RATE_LIMIT_MAX:
        raise RateLimitError("Too many authentication attempts. Please wait a minute and try again.", retry_after=60.0)
    q.append(now)


def _normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if not _EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    return email


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str | None = Field(default=None, max_length=128)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        return _normalize_email(v)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=255)
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=64)


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str | None = Field(default=None, min_length=2, max_length=64)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


def _set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    access_max_age: int,
    refresh_max_age: int,
) -> None:
    settings = get_settings()
    response.set_cookie(
        key="vas_access_token",
        value=access_token,
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.secure_cookies,
        max_age=access_max_age,
        path="/",
    )
    response.set_cookie(
        key="vas_refresh_token",
        value=refresh_token,
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.secure_cookies,
        max_age=refresh_max_age,
        path="/api/v1/auth",
    )


def _serialize_user(user: User, tenant: Tenant) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": user.id,
        "tenant_id": tenant.id,
        "tenant_slug": tenant.slug,
        "tenant_name": tenant.name,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "timezone": user.timezone,
        "proactive_enabled": user.proactive_enabled,
        "memory_enabled": user.memory_enabled,
        "quiet_hours_start": user.quiet_hours_start,
        "quiet_hours_end": user.quiet_hours_end,
        "is_guest": bool(user.is_guest),
        "expires_at": user.expires_at.isoformat() if user.expires_at else None,
    }
    if user.is_guest:
        payload["guest_request_limit"] = GUEST_REQUEST_BUDGET
        payload["guest_requests_remaining"] = get_guest_requests_remaining(user.id)
    return payload


async def _issue_session(
    db: AsyncSession,
    response: Response,
    *,
    user: User,
    tenant: Tenant,
    ttl_minutes: int | None = None,
) -> dict[str, object]:
    settings = get_settings()
    access_ttl = ttl_minutes or settings.jwt_access_ttl_minutes
    refresh_days = 1 if user.is_guest else settings.jwt_refresh_ttl_days

    raw_refresh = generate_refresh_token()
    refresh_row = RefreshToken(
        tenant_id=tenant.id,
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        expires_at=utc_now() + timedelta(days=refresh_days),
    )
    db.add(refresh_row)
    await db.flush()

    access_token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
        email=user.email,
        role=user.role,
        timezone=user.timezone,
        session_id=refresh_row.id,
        customer_id=user.customer_id,
        ttl_minutes=access_ttl,
    )
    await db.commit()
    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=raw_refresh,
        access_max_age=access_ttl * 60,
        refresh_max_age=refresh_days * 86400,
    )
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": access_ttl * 60,
        "user": _serialize_user(user, tenant),
    }


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    client_host = request.client.host if request.client else "unknown"
    _check_auth_rate_limit(f"reg:{client_host}")

    if body.confirm_password is not None and body.confirm_password != body.password:
        raise VasError("password_mismatch", "Passwords do not match.", status_code=400)

    normalized_email = body.email.lower().strip()
    existing = (
        await db.execute(select(User).where(User.email == normalized_email, User.is_guest.is_(False)))
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    slug = f"ws-{uuid.uuid4().hex[:10]}"
    tenant = Tenant(slug=slug, name=f"{body.name}'s Workspace", is_demo=False)
    db.add(tenant)
    await db.flush()

    user = User(
        tenant_id=tenant.id,
        email=normalized_email,
        display_name=body.name,
        password_hash=hash_password(body.password),
        role="member",
        timezone="UTC",
        is_active=True,
        proactive_enabled=True,
        memory_enabled=True,
        is_guest=False,
    )
    db.add(user)
    await db.flush()

    await seed_isolated_workspace(db, tenant_id=tenant.id, user_id=user.id, is_guest=False)
    return await _issue_session(db, response, user=user, tenant=tenant)


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    client_host = request.client.host if request.client else "unknown"
    email_norm = body.email.lower().strip()
    _check_auth_rate_limit(f"login:{client_host}:{email_norm}")

    tenant: Tenant | None = None
    user: User | None = None

    if body.tenant_slug:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == body.tenant_slug))).scalar_one_or_none()
        if tenant is None:
            raise AuthError("Invalid email or password.")
        user = (
            await db.execute(select(User).where(User.tenant_id == tenant.id, User.email == email_norm))
        ).scalar_one_or_none()
    else:
        user = (
            await db.execute(
                select(User)
                .where(User.email == email_norm, User.is_guest.is_(False))
                .order_by(User.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if user is not None:
            tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))).scalar_one_or_none()

    if user is None or tenant is None or not user.is_active or not verify_password(user.password_hash, body.password):
        raise AuthError("Invalid email or password.")

    return await _issue_session(db, response, user=user, tenant=tenant)


@router.post("/demo-session")
async def create_demo_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create an isolated temporary guest evaluation session (no shared admin credentials)."""
    settings = get_settings()
    if not settings.public_demo_mode:
        raise AuthError("Guest demonstration mode is disabled.")

    client_host = request.client.host if request.client else "unknown"
    _check_auth_rate_limit(f"demo:{client_host}")

    now = utc_now()
    expired_guests = select(User.tenant_id).where(User.is_guest.is_(True), User.expires_at < now)
    retained_users = select(User.tenant_id).where(
        or_(User.is_guest.is_(False), User.expires_at.is_(None), User.expires_at >= now)
    )
    expired_tenants = (
        select(Tenant.id)
        .where(
            Tenant.is_demo.is_(True),
            Tenant.slug.like("guest-%"),
            Tenant.id.in_(expired_guests),
            Tenant.id.not_in(retained_users),
        )
        .with_for_update(skip_locked=True)
    )
    expired_tenant_ids = (await db.scalars(expired_tenants)).all()
    if expired_tenant_ids:
        # Delete tenant data in foreign key order before removing the workspace.
        for table in reversed(Base.metadata.sorted_tables):
            if "tenant_id" in table.c:
                await db.execute(delete(table).where(table.c.tenant_id.in_(expired_tenant_ids)))
        await db.execute(delete(Tenant).where(Tenant.id.in_(expired_tenant_ids)))

    guest_tag = uuid.uuid4().hex[:10]
    tenant = Tenant(slug=f"guest-{guest_tag}", name="VAS Guest Demo Sandbox", is_demo=True)
    db.add(tenant)
    await db.flush()

    guest_user = User(
        tenant_id=tenant.id,
        email=f"guest-{guest_tag}@demo.vas.local",
        display_name="Guest Evaluator",
        password_hash=hash_password(uuid.uuid4().hex),
        role="guest",
        timezone="UTC",
        is_active=True,
        proactive_enabled=False,
        memory_enabled=False,
        is_guest=True,
        expires_at=now + timedelta(hours=2),
    )
    db.add(guest_user)
    await db.flush()

    await seed_isolated_workspace(db, tenant_id=tenant.id, user_id=guest_user.id, is_guest=True)
    return await _issue_session(db, response, user=guest_user, tenant=tenant, ttl_minutes=120)


@router.post("/refresh")
async def refresh_session(
    response: Response,
    body: RefreshRequest | None = None,
    vas_refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    raw_ref = (body.refresh_token if body and body.refresh_token else None) or vas_refresh_token
    if not raw_ref:
        raise AuthError("Missing refresh token", code="refresh_invalid")
    token_hash = hash_token(raw_ref)
    row = (await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))).scalar_one_or_none()
    now = utc_now()
    if row is None or row.revoked_at is not None:
        raise AuthError("Refresh token revoked or invalid", code="refresh_invalid")
    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise AuthError("Refresh token expired", code="refresh_expired")

    user = (await db.execute(select(User).where(User.id == row.user_id, User.tenant_id == row.tenant_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthError("Account inactive")
    if user.expires_at is not None:
        uexp = user.expires_at if user.expires_at.tzinfo else user.expires_at.replace(tzinfo=timezone.utc)
        if uexp <= now:
            raise AuthError("Guest session expired", code="session_expired")

    settings = get_settings()
    new_raw = generate_refresh_token()
    new_row = RefreshToken(
        id=str(uuid.uuid4()),
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        token_hash=hash_token(new_raw),
        expires_at=now + timedelta(days=1 if user.is_guest else settings.jwt_refresh_ttl_days),
    )
    rotated = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.id, RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now)
        .values(revoked_at=now, replaced_by_id=new_row.id)
        .execution_options(synchronize_session=False)
    )
    if rotated.rowcount != 1:
        raise AuthError("Refresh token was already rotated", code="refresh_invalid")
    db.add(new_row)
    await db.flush()

    access_token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        role=user.role,
        timezone=user.timezone,
        session_id=new_row.id,
        customer_id=user.customer_id,
    )
    await db.commit()
    _set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=new_raw,
        access_max_age=settings.jwt_access_ttl_minutes * 60,
        refresh_max_age=(1 if user.is_guest else settings.jwt_refresh_ttl_days) * 86400,
    )
    return {
        "access_token": access_token,
        "refresh_token": new_raw,
        "token_type": "bearer",
        "expires_in": settings.jwt_access_ttl_minutes * 60,
    }


@router.post("/logout")
async def logout(
    response: Response,
    body: LogoutRequest | None = None,
    vas_refresh_token: str | None = Cookie(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    now = utc_now()
    raw_ref = (body.refresh_token if body and body.refresh_token else None) or vas_refresh_token
    if raw_ref:
        token_hash = hash_token(raw_ref)
        row = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.token_hash == token_hash,
                    RefreshToken.tenant_id == actor.tenant_id,
                    RefreshToken.user_id == actor.user_id,
                )
            )
        ).scalar_one_or_none()
        if row and row.revoked_at is None:
            row.revoked_at = now
    elif actor.session_id:
        row = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.id == actor.session_id,
                    RefreshToken.tenant_id == actor.tenant_id,
                )
            )
        ).scalar_one_or_none()
        if row and row.revoked_at is None:
            row.revoked_at = now
    await db.commit()
    response.delete_cookie("vas_access_token", path="/")
    response.delete_cookie("vas_refresh_token", path="/api/v1/auth")
    return {"status": "logged_out"}


@router.get("/session")
async def session_status(
    authorization: str | None = Header(default=None),
    vas_access_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Non-throwing session probe for public routes (prevents 401 console noise on landing page)."""
    raw_token = ""
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization[7:].strip()
    elif vas_access_token:
        raw_token = vas_access_token.strip()
    if not raw_token:
        return {"authenticated": False, "user": None}
    try:
        _, user = await load_session_user(db, raw_token)
    except AuthError:
        return {"authenticated": False, "user": None}
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": _serialize_user(user, tenant)}


@router.get("/me")
async def me(actor: ActorContext = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    user = (await db.execute(select(User).where(User.id == actor.user_id, User.tenant_id == actor.tenant_id))).scalar_one()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == actor.tenant_id))).scalar_one()
    return _serialize_user(user, tenant)


@router.patch("/me")
async def update_profile(
    body: ProfileUpdateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    if actor.is_guest:
        raise ForbiddenError("Guest demonstration sessions cannot modify permanent profile settings.")
    user = (await db.execute(select(User).where(User.id == actor.user_id, User.tenant_id == actor.tenant_id))).scalar_one()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == actor.tenant_id))).scalar_one()
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.timezone is not None:
        user.timezone = body.timezone.strip()
    await db.commit()
    return _serialize_user(user, tenant)
