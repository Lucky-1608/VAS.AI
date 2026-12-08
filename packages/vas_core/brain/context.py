"""GlobalContextEngine retrieving strictly permission-scoped user/tenant context (Section 12)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.db.models import (
    AnalyticsDataset,
    Artifact,
    CalendarEvent,
    ConversationMessage,
    MemoryEntry,
    PersonalTask,
)


class GlobalContextEngine:
    """Retrieves selective, permission-scoped context without leaking cross-user or cross-tenant records."""

    async def build_context(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        conversation_id: str | None = None,
        limit_items: int = 5,
    ) -> dict[str, Any]:
        memories = list(
            (
                await db.execute(
                    select(MemoryEntry)
                    .where(MemoryEntry.tenant_id == actor.tenant_id, MemoryEntry.user_id == actor.user_id)
                    .order_by(MemoryEntry.updated_at.desc())
                    .limit(limit_items)
                )
            ).scalars().all()
        )
        tasks = list(
            (
                await db.execute(
                    select(PersonalTask)
                    .where(
                        PersonalTask.tenant_id == actor.tenant_id,
                        PersonalTask.user_id == actor.user_id,
                        PersonalTask.status != "done",
                    )
                    .order_by(PersonalTask.priority.asc())
                    .limit(limit_items)
                )
            ).scalars().all()
        )
        calendar = list(
            (
                await db.execute(
                    select(CalendarEvent)
                    .where(CalendarEvent.tenant_id == actor.tenant_id, CalendarEvent.user_id == actor.user_id)
                    .order_by(CalendarEvent.start_at.asc())
                    .limit(limit_items)
                )
            ).scalars().all()
        )
        docs = list(
            (
                await db.execute(
                    select(Artifact)
                    .where(Artifact.tenant_id == actor.tenant_id)
                    .order_by(Artifact.created_at.desc())
                    .limit(limit_items)
                )
            ).scalars().all()
        )
        datasets = list(
            (
                await db.execute(
                    select(AnalyticsDataset)
                    .where(AnalyticsDataset.tenant_id == actor.tenant_id)
                    .order_by(AnalyticsDataset.created_at.desc())
                    .limit(3)
                )
            ).scalars().all()
        )
        recent_messages: list[dict[str, str]] = []
        if conversation_id:
            msgs = list(
                (
                    await db.execute(
                        select(ConversationMessage)
                        .where(
                            ConversationMessage.tenant_id == actor.tenant_id,
                            ConversationMessage.conversation_id == conversation_id,
                        )
                        .order_by(ConversationMessage.created_at.desc())
                        .limit(8)
                    )
                ).scalars().all()
            )
            recent_messages = [{"role": m.role, "content": m.content[:400]} for m in reversed(msgs)]

        return {
            "actor_email": actor.email,
            "actor_role": actor.role,
            "timezone": actor.timezone,
            "memories": [{"key": m.key, "type": m.memory_type, "content": m.content} for m in memories],
            "open_tasks": [{"id": t.id, "title": t.title, "priority": t.priority, "minutes": t.estimated_minutes} for t in tasks],
            "upcoming_calendar": [{"title": c.title, "start_at": c.start_at.isoformat()} for c in calendar],
            "documents": [{"id": d.id, "title": d.title} for d in docs],
            "datasets": [{"id": ds.id, "name": ds.name, "rows": ds.row_count} for ds in datasets],
            "recent_messages": recent_messages,
        }
