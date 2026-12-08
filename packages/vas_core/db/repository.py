"""Tenant-scoped SQLAlchemy repository helpers to prevent cross-tenant IDOR."""

from __future__ import annotations

from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.db.base import Base
from vas_core.errors import NotFoundError

ModelT = TypeVar("ModelT", bound=Base)


async def get_scoped_or_404(
    db: AsyncSession,
    model: type[ModelT],
    *,
    tenant_id: str,
    record_id: str,
    user_id: str | None = None,
) -> ModelT:
    stmt = select(model).where(model.tenant_id == tenant_id, model.id == record_id)  # type: ignore[attr-defined]
    if user_id is not None and hasattr(model, "user_id"):
        stmt = stmt.where(model.user_id == user_id)  # type: ignore[attr-defined]
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        raise NotFoundError(f"{model.__name__} not found")
    return row


async def list_scoped(
    db: AsyncSession,
    model: type[ModelT],
    *,
    tenant_id: str,
    user_id: str | None = None,
    limit: int = 100,
) -> list[ModelT]:
    stmt = select(model).where(model.tenant_id == tenant_id)  # type: ignore[attr-defined]
    if user_id is not None and hasattr(model, "user_id"):
        stmt = stmt.where(model.user_id == user_id)  # type: ignore[attr-defined]
    if hasattr(model, "created_at"):
        stmt = stmt.order_by(model.created_at.desc())  # type: ignore[attr-defined]
    stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())
