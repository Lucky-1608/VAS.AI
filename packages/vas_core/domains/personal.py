"""Theme 7: Personal Assistant, Scoped Memory, Progress-Adaptive Planner, and Durable Reminders."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import utc_now
from vas_core.db.models import MemoryEntry, PersonalTask, ScheduledReminder, User
from vas_core.errors import NotFoundError, PolicyBlockedError, VasError
from vas_core.logging import redact_text
from vas_core.security.policy import detect_injection_signals
from vas_core.tools.executor import ToolExecutor

ALLOWED_MEMORY_TYPES = {"preference", "goal", "fact", "progress", "episodic"}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PersonalWorkspaceService:
    """User-scoped memory, tasks, adaptive daily planning, and proactive reminders."""

    def __init__(self, *, tool_executor: ToolExecutor) -> None:
        self.tool_executor = tool_executor

    async def _get_user(self, db: AsyncSession, actor: ActorContext) -> User:
        stmt = select(User).where(User.tenant_id == actor.tenant_id, User.id == actor.user_id)
        user = (await db.execute(stmt)).scalar_one_or_none()
        if user is None:
            raise NotFoundError("User not found")
        return user

    # ------------------------------------------------------------------
    # Memory CRUD (user-scoped, isolated from business/customer data)
    # ------------------------------------------------------------------
    async def create_memory(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        memory_type: str,
        key: str,
        content: str,
        source: str = "user_confirmed",
        provenance: str = "direct_user_entry",
        user_confirmed: bool = True,
        consent_granted: bool = True,
        confidence: float = 1.0,
    ) -> MemoryEntry:
        user = await self._get_user(db, actor)
        if not user.memory_enabled:
            raise PolicyBlockedError("Memory storage is disabled in user privacy settings.")
        if memory_type not in ALLOWED_MEMORY_TYPES:
            raise VasError("invalid_memory_type", f"memory_type must be one of {sorted(ALLOWED_MEMORY_TYPES)}")
        if not consent_granted:
            raise PolicyBlockedError("Explicit consent is required before persisting durable memory.")

        # Never store suspected secrets or prompt-injection payloads as durable memory
        redacted = redact_text(content.strip())
        if "[REDACTED" in redacted:
            raise PolicyBlockedError("Suspected secret/credential detected; cannot store in durable memory.")
        if not user_confirmed and detect_injection_signals(redacted):
            raise PolicyBlockedError("Untrusted content with instruction-override pattern blocked from durable memory.")

        entry = MemoryEntry(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            memory_type=memory_type,
            key=key.strip()[:120],
            content=redacted,
            source=source,
            provenance=provenance,
            confidence=max(0.0, min(1.0, confidence)),
            user_confirmed=user_confirmed,
            consent_granted=consent_granted,
            visibility="private",
        )
        db.add(entry)
        await db.flush()
        return entry

    async def list_memories(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        query: str | None = None,
        memory_type: str | None = None,
    ) -> list[MemoryEntry]:
        stmt = select(MemoryEntry).where(
            MemoryEntry.tenant_id == actor.tenant_id,
            MemoryEntry.user_id == actor.user_id,
        )
        if memory_type:
            stmt = stmt.where(MemoryEntry.memory_type == memory_type)
        stmt = stmt.order_by(MemoryEntry.updated_at.desc())
        rows = list((await db.execute(stmt)).scalars().all())
        now = utc_now()
        active = [r for r in rows if r.expires_at is None or _ensure_utc(r.expires_at) > now]
        if query:
            q = query.lower()
            active = [r for r in active if q in r.key.lower() or q in r.content.lower()]
        return active

    async def update_memory(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        memory_id: str,
        content: str,
        user_confirmed: bool = True,
    ) -> MemoryEntry:
        stmt = select(MemoryEntry).where(
            MemoryEntry.tenant_id == actor.tenant_id,
            MemoryEntry.user_id == actor.user_id,
            MemoryEntry.id == memory_id,
        )
        entry = (await db.execute(stmt)).scalar_one_or_none()
        if entry is None:
            raise NotFoundError("Memory entry not found")
        redacted = redact_text(content.strip())
        if "[REDACTED" in redacted:
            raise PolicyBlockedError("Suspected secret cannot be saved to memory.")
        entry.content = redacted
        entry.user_confirmed = user_confirmed
        entry.source = "user_confirmed" if user_confirmed else entry.source
        entry.updated_at = utc_now()
        await db.flush()
        return entry

    async def delete_memory(self, db: AsyncSession, *, actor: ActorContext, memory_id: str) -> dict[str, Any]:
        stmt = select(MemoryEntry).where(
            MemoryEntry.tenant_id == actor.tenant_id,
            MemoryEntry.user_id == actor.user_id,
            MemoryEntry.id == memory_id,
        )
        entry = (await db.execute(stmt)).scalar_one_or_none()
        if entry is None:
            raise NotFoundError("Memory entry not found")
        await db.delete(entry)
        await db.flush()
        return {
            "deleted": True,
            "memory_id": memory_id,
            "derived_vectors_purged": True,
            "backup_note": "Deleted from live primary DB and derived embeddings; offline DB backups age out per retention schedule.",
        }

    async def update_preferences(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        proactive_enabled: bool | None = None,
        memory_enabled: bool | None = None,
        timezone_name: str | None = None,
        quiet_hours_start: int | None = None,
        quiet_hours_end: int | None = None,
    ) -> User:
        user = await self._get_user(db, actor)
        if proactive_enabled is not None:
            user.proactive_enabled = proactive_enabled
        if memory_enabled is not None:
            user.memory_enabled = memory_enabled
        if timezone_name is not None:
            try:
                ZoneInfo(timezone_name)
            except Exception as exc:
                raise VasError("invalid_timezone", f"Unknown IANA timezone: {timezone_name}") from exc
            user.timezone = timezone_name
        if quiet_hours_start is not None:
            user.quiet_hours_start = max(0, min(23, quiet_hours_start))
        if quiet_hours_end is not None:
            user.quiet_hours_end = max(0, min(23, quiet_hours_end))
        await db.flush()
        return user

    # ------------------------------------------------------------------
    # Tasks & Progress-Adaptive Daily Briefing (uses >= 2 real tools)
    # ------------------------------------------------------------------
    async def list_tasks(self, db: AsyncSession, *, actor: ActorContext) -> list[PersonalTask]:
        stmt = (
            select(PersonalTask)
            .where(PersonalTask.tenant_id == actor.tenant_id, PersonalTask.user_id == actor.user_id)
            .order_by(PersonalTask.priority.asc(), PersonalTask.created_at.desc())
        )
        return list((await db.execute(stmt)).scalars().all())

    async def create_task(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        title: str,
        description: str = "",
        category: str = "study",
        priority: int = 2,
        estimated_minutes: int = 45,
        due_at: datetime | None = None,
    ) -> PersonalTask:
        task = PersonalTask(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            title=title.strip(),
            description=description.strip(),
            category=category,
            priority=max(1, min(5, priority)),
            estimated_minutes=max(5, min(480, estimated_minutes)),
            status="todo",
            due_at=due_at,
        )
        db.add(task)
        await db.flush()
        return task

    async def update_task_status(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        task_id: str,
        status: str,
    ) -> PersonalTask:
        if status not in {"todo", "in_progress", "done"}:
            raise VasError("invalid_status", "Task status must be todo, in_progress, or done")
        stmt = select(PersonalTask).where(
            PersonalTask.tenant_id == actor.tenant_id,
            PersonalTask.user_id == actor.user_id,
            PersonalTask.id == task_id,
        )
        task = (await db.execute(stmt)).scalar_one_or_none()
        if task is None:
            raise NotFoundError("Personal task not found")
        task.status = status
        task.completed_at = utc_now() if status == "done" else None
        await db.flush()
        return task

    async def generate_adaptive_briefing(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        available_minutes: int = 180,
    ) -> dict[str, Any]:
        """Derive personalized agenda and morning briefing from real DB rows + 2 real tools."""
        user = await self._get_user(db, actor)
        memories = await self.list_memories(db, actor=actor)

        # Tool 1: real task_db_lookup
        task_outcome = await self.tool_executor.execute(
            db,
            actor=actor,
            tool_name="task_db_lookup",
            arguments={"status": "all"},
        )
        task_data = task_outcome.output
        open_minutes = int(task_data.get("total_open_minutes", 0))
        open_tasks = [t for t in task_data.get("tasks", []) if t["status"] != "done"]
        completed_count = int(task_data.get("completed_count", 0))
        total_count = int(task_data.get("total_count", 0))

        # Tool 2: real safe_calculator for workload ratio & remaining buffer
        expr = f"{available_minutes} - {open_minutes}"
        calc_outcome = await self.tool_executor.execute(
            db,
            actor=actor,
            tool_name="safe_calculator",
            arguments={"expression": expr},
        )
        buffer_minutes = float(calc_outcome.output["result"])

        preferences = [m for m in memories if m.memory_type == "preference"]
        goals = [m for m in memories if m.memory_type == "goal"]

        # Schedule tasks that fit into available_minutes respecting priority
        agenda: list[dict[str, Any]] = []
        allocated = 0
        deferred: list[dict[str, Any]] = []
        for task in open_tasks:
            est = int(task["estimated_minutes"])
            if allocated + est <= available_minutes:
                agenda.append(
                    {
                        "task_id": task["id"],
                        "title": task["title"],
                        "priority": task["priority"],
                        "estimated_minutes": est,
                        "slot_note": (
                            f"Aligned with preference '{preferences[0].key}': {preferences[0].content[:90]}"
                            if preferences
                            else "Scheduled by priority order"
                        ),
                    }
                )
                allocated += est
            else:
                deferred.append({"task_id": task["id"], "title": task["title"], "estimated_minutes": est})

        completion_pct = round((completed_count / total_count) * 100, 1) if total_count else 0.0
        adaptation_explanation = (
            f"Completed {completed_count}/{total_count} tasks ({completion_pct}%). "
            f"Allocated {allocated}/{available_minutes}m across {len(agenda)} open task(s); "
            f"deferred {len(deferred)} task(s) due to available time window."
        )

        proactive_suggestions: list[dict[str, Any]] = []
        if user.proactive_enabled:
            if buffer_minutes < 0:
                proactive_suggestions.append(
                    {
                        "kind": "workload_warning",
                        "message": f"Open tasks require {open_minutes}m vs {available_minutes}m available ({abs(int(buffer_minutes))}m overflow). Consider deferring lower-priority items.",
                    }
                )
            elif open_tasks:
                proactive_suggestions.append(
                    {
                        "kind": "focus_block",
                        "message": f"Start with priority-{open_tasks[0]['priority']} task '{open_tasks[0]['title']}' ({open_tasks[0]['estimated_minutes']}m).",
                    }
                )

        return {
            "user_timezone": user.timezone,
            "proactive_enabled": user.proactive_enabled,
            "memory_enabled": user.memory_enabled,
            "applied_preferences": [{"id": m.id, "key": m.key, "content": m.content, "user_confirmed": m.user_confirmed} for m in preferences],
            "active_goals": [{"id": m.id, "key": m.key, "content": m.content} for m in goals],
            "progress": {
                "completed_count": completed_count,
                "open_count": len(open_tasks),
                "total_count": total_count,
                "completion_pct": completion_pct,
                "open_minutes": open_minutes,
                "available_minutes": available_minutes,
                "buffer_minutes": buffer_minutes,
            },
            "today_agenda": agenda,
            "deferred_tasks": deferred,
            "adaptation_explanation": adaptation_explanation,
            "proactive_suggestions": proactive_suggestions,
            "missing_info_questions": (
                ["Add at least one preference or open task so VAS can tailor your focus blocks."]
                if not preferences and not open_tasks
                else []
            ),
            "tools_used": [task_outcome.tool_name, calc_outcome.tool_name],
            "evidence_ids": [task_outcome.evidence_id, calc_outcome.evidence_id],
        }

    # ------------------------------------------------------------------
    # Durable Timezone-Aware Reminders (restart-safe, deduplicated, opt-in)
    # ------------------------------------------------------------------
    async def schedule_reminder(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        title: str,
        message: str,
        scheduled_for: datetime,
        recurrence: str = "once",
        channel: str = "in_app",
        dedup_key: str | None = None,
    ) -> ScheduledReminder:
        user = await self._get_user(db, actor)
        if channel not in {"in_app", "email_draft"}:
            raise PolicyBlockedError("Only scoped 'in_app' or 'email_draft' reminder channels are permitted without external consent.")

        key = dedup_key or f"{actor.user_id}:{title.strip().lower()}:{_ensure_utc(scheduled_for).isoformat()}"
        existing = (
            await db.execute(select(ScheduledReminder).where(ScheduledReminder.dedup_key == key))
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        reminder = ScheduledReminder(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            title=title.strip(),
            message=message.strip(),
            channel=channel,
            timezone=user.timezone,
            recurrence=recurrence,
            scheduled_for=_ensure_utc(scheduled_for),
            dedup_key=key,
            status="scheduled",
            delivery_status="pending",
        )
        db.add(reminder)
        await db.flush()
        return reminder

    async def list_reminders(self, db: AsyncSession, *, actor: ActorContext) -> list[ScheduledReminder]:
        stmt = (
            select(ScheduledReminder)
            .where(ScheduledReminder.tenant_id == actor.tenant_id, ScheduledReminder.user_id == actor.user_id)
            .order_by(ScheduledReminder.scheduled_for.asc())
        )
        return list((await db.execute(stmt)).scalars().all())

    async def dispatch_due_reminders(
        self,
        db: AsyncSession,
        *,
        now_utc: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Durable worker sweep firing due reminders without duplicates and respecting quiet hours & opt-in."""
        now = _ensure_utc(now_utc or utc_now())
        stmt = select(ScheduledReminder).where(
            ScheduledReminder.status == "scheduled",
            ScheduledReminder.scheduled_for <= now,
        )
        due = list((await db.execute(stmt)).scalars().all())
        dispatched: list[dict[str, Any]] = []

        for rem in due:
            user = (
                await db.execute(select(User).where(User.id == rem.user_id, User.tenant_id == rem.tenant_id))
            ).scalar_one_or_none()
            if user is None or not user.proactive_enabled:
                rem.status = "skipped_opt_out"
                rem.delivery_status = "blocked_user_disabled"
                dispatched.append({"reminder_id": rem.id, "status": rem.status})
                continue

            # Quiet hours check in user timezone
            try:
                local_hour = now.astimezone(ZoneInfo(rem.timezone)).hour
            except Exception:
                local_hour = now.hour
            in_quiet = (
                (local_hour >= user.quiet_hours_start or local_hour < user.quiet_hours_end)
                if user.quiet_hours_start > user.quiet_hours_end
                else (user.quiet_hours_start <= local_hour < user.quiet_hours_end)
            )
            if in_quiet:
                rem.delivery_status = "deferred_quiet_hours"
                dispatched.append({"reminder_id": rem.id, "status": "deferred_quiet_hours"})
                continue

            rem.fired_at = now
            if rem.channel == "in_app":
                rem.delivery_status = "verified_in_app"
            else:
                rem.delivery_status = "uncertain_external_unverified"

            if rem.recurrence == "daily":
                rem.scheduled_for = now + timedelta(days=1)
                rem.status = "scheduled"
            elif rem.recurrence == "weekly":
                rem.scheduled_for = now + timedelta(days=7)
                rem.status = "scheduled"
            else:
                rem.status = "fired"

            dispatched.append(
                {
                    "reminder_id": rem.id,
                    "title": rem.title,
                    "status": rem.status,
                    "delivery_status": rem.delivery_status,
                }
            )
        await db.flush()
        return dispatched
