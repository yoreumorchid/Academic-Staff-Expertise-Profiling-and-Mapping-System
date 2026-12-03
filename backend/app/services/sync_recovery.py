"""Recover durable sync jobs using the same PostgreSQL lock as execution."""
from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SyncJob, SyncJobStatus

logger = logging.getLogger(__name__)
DISPATCH_GRACE = timedelta(minutes=2)
MAX_CRASH_RECOVERIES = 2
MAX_EXTERNAL_RETRIES = 2


@asynccontextmanager
async def locked_sync_session(session: AsyncSession, job_id: UUID):
    """Keep execution and its lock on one connection across commits.

    Never return a session-level advisory lock to the pool. A crashed process
    loses the connection and PostgreSQL releases its lock automatically.
    """
    key = int.from_bytes(hashlib.blake2b(b"sync-job:" + job_id.bytes, digest_size=8).digest(),
                         "big", signed=True)
    async with session.bind.connect() as connection:
        try:
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key})
            await connection.commit()
        except BaseException:
            # Cancellation can arrive after PostgreSQL acquired the lock but
            # before the client received the result. Discard that connection.
            await connection.invalidate()
            raise
        try:
            if acquired:
                async with AsyncSession(bind=connection, expire_on_commit=False) as locked:
                    yield locked
            else:
                yield None
        finally:
            if acquired and not connection.invalidated:
                try:
                    await connection.rollback()
                    await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                    await connection.commit()
                except BaseException:
                    # Discard rather than pool a connection that may still own a lock.
                    await connection.invalidate()
                    raise


async def _recovery_candidates(session: AsyncSession, now: datetime):
    """Page active jobs so healthy workers cannot hide later orphaned jobs."""
    last_id = None
    while True:
        statement = select(SyncJob.id).where(
            SyncJob.status.in_((SyncJobStatus.QUEUED, SyncJobStatus.RUNNING)),
            or_(SyncJob.dispatch_after <= now,
                (SyncJob.dispatch_after.is_(None)) & (SyncJob.created_at <= now - DISPATCH_GRACE)),
        ).order_by(SyncJob.id).limit(100)
        if last_id is not None:
            statement = statement.where(SyncJob.id > last_id)
        candidates = list(await session.scalars(statement))
        await session.rollback()
        for job_id in candidates:
            yield job_id
        if len(candidates) < 100:
            break
        last_id = candidates[-1]


async def recover_sync_jobs(session: AsyncSession) -> int:
    """Republish missing deliveries and restart orphaned executions, in batches."""
    from app.worker import celery_app

    now = datetime.now(timezone.utc)
    recovered = 0
    async for job_id in _recovery_candidates(session, now):
        try:
            async with locked_sync_session(session, job_id) as locked:
                if locked is None:
                    continue  # A live worker owns this job, irrespective of its age.
                job = await locked.get(SyncJob, job_id, with_for_update=True)
                if job is None or job.status not in (SyncJobStatus.QUEUED, SyncJobStatus.RUNNING):
                    continue
                # Another scanner may have republished after our candidate query.
                if job.dispatch_after is not None and job.dispatch_after > now:
                    continue
                if job.status == SyncJobStatus.RUNNING:
                    if job.recovery_attempts >= MAX_CRASH_RECOVERIES:
                        job.status = SyncJobStatus.FAILED
                        job.progress_stage = "failed"
                        job.finished_at = now
                        job.error_message = "The profile update stopped repeatedly. Please retry the update."
                        await locked.commit()
                        continue
                    job.recovery_attempts += 1
                job.status = SyncJobStatus.QUEUED
                job.progress_stage = "queued"
                job.started_at = None
                job.finished_at = None
                job.error_message = None
                # Commit before publishing: a crash on either side remains recoverable.
                job.dispatch_after = now + DISPATCH_GRACE
                await locked.commit()
            # Release before publication so a fast consumer can acquire the lock.
            await asyncio.to_thread(celery_app.send_task, "sync.run_job", args=[str(job_id)])
            recovered += 1
        except Exception:
            # Broker/DB failure for one job must not prevent recovery of others.
            logger.exception("Could not recover sync job %s", job_id)
    return recovered
