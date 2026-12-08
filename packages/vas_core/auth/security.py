"""Authentication, Argon2id password hashing, JWT tokens, credential encryption, and RBAC."""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

from vas_core.config import get_settings, utc_now
from vas_core.errors import AuthError, ForbiddenError

_password_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "guest": {
        "goals:read",
        "goals:write",
        "runs:read",
        "runs:write",
        "tools:read",
        "tools:execute_low",
        "approvals:read",
        "approvals:request",
        "approvals:decide_own_low_med",
        "research:read",
        "research:write",
        "developer:read",
        "developer:review",
        "automation:submit",
        "automation:read",
        "analytics:read",
        "analytics:query",
        "multimodal:upload",
        "multimodal:confirm",
    },
    "member": {
        "goals:read",
        "goals:write",
        "runs:read",
        "runs:write",
        "tools:read",
        "tools:execute_low",
        "approvals:read",
        "approvals:request",
        "approvals:decide_own_low_med",
        "memory:read",
        "memory:write",
        "research:read",
        "research:write",
        "developer:read",
        "developer:review",
        "automation:submit",
        "automation:read",
        "analytics:read",
        "analytics:query",
        "multimodal:upload",
        "multimodal:confirm",
        "models:read",
    },
    "manager": {
        "goals:read",
        "goals:write",
        "runs:read",
        "runs:write",
        "tools:read",
        "tools:execute_low",
        "approvals:read",
        "approvals:request",
        "approvals:decide_own_low_med",
        "approvals:decide_high",
        "audit:read",
        "memory:read",
        "memory:write",
        "research:read",
        "research:write",
        "developer:read",
        "developer:review",
        "automation:submit",
        "automation:read",
        "automation:approve",
        "analytics:read",
        "analytics:query",
        "multimodal:upload",
        "multimodal:confirm",
        "models:read",
        "models:diagnostics",
    },
    "admin": {
        "*",
    },
}


@dataclass(frozen=True)
class ActorContext:
    user_id: str
    tenant_id: str
    email: str
    role: str
    timezone: str = "UTC"
    session_id: str = ""
    customer_id: str | None = None
    is_guest: bool = False

    def has_permission(self, permission: str) -> bool:
        perms = ROLE_PERMISSIONS.get(self.role, set())
        return "*" in perms or permission in perms

    def require_permission(self, permission: str) -> None:
        if not self.has_permission(permission):
            raise ForbiddenError(
                f"Role '{self.role}' lacks required permission '{permission}'",
                details={"required_permission": permission},
            )


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    email: str,
    role: str,
    timezone: str = "UTC",
    session_id: str = "",
    customer_id: str | None = None,
    ttl_minutes: int | None = None,
) -> str:
    settings = get_settings()
    now = utc_now()
    exp = now + timedelta(minutes=ttl_minutes or settings.jwt_access_ttl_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "tid": tenant_id,
        "email": email,
        "role": role,
        "tz": timezone,
        "sid": session_id,
        "cid": customer_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> ActorContext:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "tid", "role", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Access token expired", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid access token", code="token_invalid") from exc

    if payload.get("type") != "access":
        raise AuthError("Invalid token type", code="token_invalid")

    return ActorContext(
        user_id=str(payload["sub"]),
        tenant_id=str(payload["tid"]),
        email=str(payload.get("email", "")),
        role=str(payload["role"]),
        timezone=str(payload.get("tz", "UTC")),
        session_id=str(payload.get("sid", "")),
        customer_id=payload.get("cid"),
    )


def _derive_fernet_key(raw_key: str) -> bytes:
    if raw_key:
        try:
            Fernet(raw_key.encode("utf-8"))
            return raw_key.encode("utf-8")
        except Exception:
            pass
    digest = hashlib.sha256(get_settings().jwt_secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_secret(plaintext: str) -> str:
    f = Fernet(_derive_fernet_key(get_settings().credential_encryption_key))
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    f = Fernet(_derive_fernet_key(get_settings().credential_encryption_key))
    return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
