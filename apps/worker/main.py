"""Separate durable background worker process claiming ready DAG steps and due reminders."""

from __future__ import annotations

import asyncio
import signal
import uuid

from sqlalchemy import select
from vas_core.auth.security import ActorContext
from vas_core.config import get_settings
from vas_core.db.base import create_all_tables, get_session_factory
from vas_core.db.models import Run, User
from vas_core.logging import configure_logging, get_logger

from apps.api.deps import get_services

logger = get_logger("vas.worker")


async def run_worker_tick(worker_id: str) -> dict[str, int]:
    """Execute one durable sweep of pending DAG steps and due reminders using shared policy/tools."""
    svc = get_services()
    factory = get_session_factory()
    steps_processed = 0
    reminders_processed = 0

    async with factory() as db:
        active_runs = list(
            (await db.execute(select(Run).where(Run.status == "running", Run.cancel_requested.is_(False)))).scalars().all()
        )
        for run in active_runs:
            user = (
                await db.execute(select(User).where(User.id == run.user_id, User.tenant_id == run.tenant_id))
            ).scalar_one_or_none()
            if user is None or not user.is_active:
                continue
            actor = ActorContext(
                user_id=user.id,
                tenant_id=user.tenant_id,
                email=user.email,
                role=user.role,
                timezone=user.timezone,
                customer_id=user.customer_id,
            )
            ready = await svc.run_executor.claim_ready_steps(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                worker_id=worker_id,
                lease_seconds=get_settings().worker_lease_seconds,
                limit=get_settings().worker_max_concurrency,
            )
            for step in ready:
                await svc.run_executor.execute_step(db, actor=actor, run=run, step=step, worker_id=worker_id)
                steps_processed += 1
            if ready:
                await svc.run_executor._finalize_run(db, run)

        dispatched = await svc.personal.dispatch_due_reminders(db)
        reminders_processed = len(dispatched)
        await db.commit()

    return {"steps_processed": steps_processed, "reminders_processed": reminders_processed}


async def worker_loop() -> None:
    settings = get_settings()
    configure_logging("DEBUG" if settings.debug else "INFO")
    await create_all_tables()
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"
    stop_event = asyncio.Event()

    def _handle_stop(*_args: object) -> None:
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_stop)
        except Exception:
            pass

    logger.info("VAS durable worker started", extra={"extra_data": {"worker_id": worker_id}})
    while not stop_event.is_set():
        try:
            stats = await run_worker_tick(worker_id)
            if stats["steps_processed"] or stats["reminders_processed"]:
                logger.info("Worker tick completed", extra={"extra_data": stats})
        except Exception:
            logger.exception("Worker tick failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.worker_poll_interval_seconds)
        except asyncio.TimeoutError:
            pass


if __name__ == "__main__":
    asyncio.run(worker_loop())
