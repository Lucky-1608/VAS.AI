"""Separate durable background worker process claiming ready DAG steps and due reminders."""

from __future__ import annotations

import asyncio
import signal
import uuid
from datetime import timedelta, timezone

from sqlalchemy import select, update
from vas_core.auth.security import ActorContext
from vas_core.config import get_settings, utc_now
from vas_core.db.base import create_all_tables, get_session_factory
from vas_core.db.models import Run, RunStep, User
from vas_core.logging import configure_logging, get_logger

from apps.api.deps import get_services

logger = get_logger("vas.worker")


async def _heartbeat_lease(*, factory, tenant_id: str, step_id: str, worker_id: str,
                           lease_seconds: int, stop: asyncio.Event) -> None:
    """Keep a live provider call from being claimed again by another worker."""
    interval = max(0.1, lease_seconds / 3)
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            pass
        try:
            async with factory() as db:
                result = await db.execute(update(RunStep).where(
                    RunStep.id == step_id, RunStep.tenant_id == tenant_id,
                    RunStep.status == "running", RunStep.lease_owner == worker_id,
                ).values(lease_expires_at=utc_now() + timedelta(seconds=lease_seconds)))
                await db.commit()
                if result.rowcount != 1:
                    return
        except Exception:
            logger.exception("Worker lease heartbeat failed", extra={"extra_data": {"step_id": step_id}})
            return


async def run_worker_tick(worker_id: str) -> dict[str, int]:
    """Execute one durable sweep of pending DAG steps and due reminders using shared policy/tools."""
    svc = get_services()
    factory = get_session_factory()
    settings = get_settings()
    # Do not keep a transaction open across the entire sweep. In particular,
    # requests must be able to persist Stop while inference is awaiting I/O.
    async with factory() as db:
        active_ids = list(
            (await db.execute(select(Run.id).where(Run.status == "running", Run.cancel_requested.is_(False)))).scalars()
        )

    semaphore = asyncio.Semaphore(max(1, settings.worker_max_concurrency))

    async def process_run(run_id: str) -> int:
        async with semaphore, factory() as db:
            run = await db.get(Run, run_id)
            if run is None or run.status != "running" or run.cancel_requested:
                return 0
            user = (
                await db.execute(select(User).where(User.id == run.user_id, User.tenant_id == run.tenant_id))
            ).scalar_one_or_none()
            if user is None or not user.is_active:
                return 0
            if user.expires_at is not None:
                expiry = user.expires_at if user.expires_at.tzinfo else user.expires_at.replace(tzinfo=timezone.utc)
                if expiry <= utc_now():
                    return 0
            actor = ActorContext(
                user_id=user.id,
                tenant_id=user.tenant_id,
                email=user.email,
                role=user.role,
                timezone=user.timezone,
                customer_id=user.customer_id,
                is_guest=bool(user.is_guest),
            )
            ready = await svc.run_executor.claim_ready_steps(
                db,
                tenant_id=actor.tenant_id,
                run_id=run.id,
                worker_id=worker_id,
                lease_seconds=settings.worker_lease_seconds,
                limit=1,
            )
            await db.commit()
            for step in ready:
                stop = asyncio.Event()
                heartbeat = asyncio.create_task(_heartbeat_lease(
                    factory=factory, tenant_id=actor.tenant_id, step_id=step.id,
                    worker_id=worker_id, lease_seconds=settings.worker_lease_seconds, stop=stop,
                ))
                try:
                    await svc.run_executor.execute_step(
                        db, actor=actor, run=run, step=step, worker_id=worker_id, commit_progress=True,
                    )
                    await svc.run_executor._finalize_run(db, run)
                    await db.commit()
                except Exception:
                    await db.rollback()
                    raise
                finally:
                    stop.set()
                    await heartbeat
            return len(ready)

    results = await asyncio.gather(*(process_run(run_id) for run_id in active_ids), return_exceptions=True)
    steps_processed = 0
    for result in results:
        if isinstance(result, BaseException):
            logger.error("Run processing failed", exc_info=(type(result), result, result.__traceback__))
        else:
            steps_processed += result
    async with factory() as db:
        dispatched = await svc.personal.dispatch_due_reminders(db)
        reminders_processed = len(dispatched)
        await db.commit()

    return {"steps_processed": steps_processed, "reminders_processed": reminders_processed}


async def worker_loop() -> None:
    settings = get_settings()
    configure_logging("DEBUG" if settings.debug else "INFO")
    if settings.env != "production":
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
