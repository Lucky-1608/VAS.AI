"""Unified typed persistent EventBus for VAS OS lifecycle events (Section 24)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.db.models import SystemEvent
from vas_core.logging import correlation_id_var, redact_obj

CANONICAL_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "goal.received",
        "intent.resolved",
        "plan.created",
        "plan.updated",
        "agent.assigned",
        "agent.started",
        "agent.completed",
        "agent.failed",
        "artifact.created",
        "tool.requested",
        "tool.completed",
        "approval.required",
        "approval.granted",
        "approval.rejected",
        "workflow.replanned",
        "workflow.completed",
        "workflow.cancelled",
        "verification.completed",
        "memory.updated",
        "reminder.triggered",
        "provider.failed",
    }
)


class EventBus:
    """Transactional database-backed event bus with schema versioning, redaction, and deduplication."""

    async def publish(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        event_type: str,
        payload: dict[str, Any],
        actor_id: str = "",
        actor_role: str = "vas_brain",
        dedup_key: str | None = None,
    ) -> SystemEvent:
        if dedup_key:
            existing = (
                await db.execute(select(SystemEvent).where(SystemEvent.dedup_key == dedup_key))
            ).scalar_one_or_none()
            if existing is not None:
                return existing

        event = SystemEvent(
            tenant_id=tenant_id,
            correlation_id=correlation_id_var.get(),
            event_type=event_type,
            schema_version="1.0",
            actor_id=actor_id,
            actor_role=actor_role,
            dedup_key=dedup_key,
            payload_json=redact_obj(payload),
        )
        db.add(event)
        await db.flush()
        return event

    async def list_recent(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        event_type: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        stmt = select(SystemEvent).where(SystemEvent.tenant_id == tenant_id)
        if event_type:
            stmt = stmt.where(SystemEvent.event_type == event_type)
        stmt = stmt.order_by(SystemEvent.created_at.desc()).limit(limit)
        rows = list((await db.execute(stmt)).scalars().all())
        return [
            {
                "event_id": r.id,
                "correlation_id": r.correlation_id,
                "event_type": r.event_type,
                "schema_version": r.schema_version,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "payload": r.payload_json,
                "timestamp_utc": r.created_at.isoformat(),
            }
            for r in rows
        ]
