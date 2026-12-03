"""Application service that persists and publishes synchronization jobs."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from app.core.exceptions import ConflictError, ExternalServiceError
from app.db.models import SyncJob, SyncJobStatus, SyncTrigger, User
from app.services.harvest import HarvestService
from app.worker import celery_app


async def mark_dispatch_failed(session: AsyncSession, job_id: UUID, message: str) -> None:
    """Fail a missing delivery without overwriting an already claimed job."""
    await session.execute(update(SyncJob).where(
        SyncJob.id == job_id, SyncJob.status == SyncJobStatus.QUEUED,
    ).values(
        status=SyncJobStatus.FAILED, progress_stage="failed",
        finished_at=datetime.now(timezone.utc), error_message=message,
    ))
    await session.commit()


async def ensure_user_sync_inactive(
    session: AsyncSession,
    user_id: UUID,
) -> None:
    """Serialize edits with job submission, then reject active synchronization.

    Keep the same NO KEY UPDATE user lock as HarvestService._load_sync_user
    until the mutation commits/rolls back. This closes check-then-save windows,
    including upload extraction, without waiting on a worker's FK KEY SHARE.
    """
    await session.execute(
        select(User.id).where(User.id == user_id).with_for_update(key_share=True)
    )
    stmt = (
        select(SyncJob.id)
        .where(SyncJob.user_id == user_id)
        .where(SyncJob.status.in_((SyncJobStatus.QUEUED, SyncJobStatus.RUNNING)))
        .limit(1)
    )
    active_job_id = (await session.execute(stmt)).scalar_one_or_none()
    if active_job_id is not None:
        raise ConflictError(
            "Your expertise profile is currently being updated. "
            "Please wait until it finishes before editing publications or tags.",
            details={"job_id": str(active_job_id)},
        )


async def enqueue_user_sync(
    session: AsyncSession,
    user_id: UUID,
    *,
    trigger: SyncTrigger,
    nlp_only: bool = False,
) -> SyncJob:
    """Persist a queued job, then publish its identifier to Redis."""
    options = {"nlp_only": True} if nlp_only else {}
    job = await HarvestService(session).create_job(user_id, trigger=trigger, **options)
    try:
        await asyncio.to_thread(
            celery_app.send_task,
            "sync.run_job",
            args=[str(job.id)],
        )
    except Exception as exc:  # Broker unavailable: retain an auditable failed row.
        # A publish error can be ambiguous: the broker may already have delivered
        # the message. Never overwrite a worker's RUNNING or terminal result.
        await mark_dispatch_failed(session, job.id, "The profile update could not be started.")
        await session.refresh(job)
        raise ExternalServiceError(
            "Profile updates are temporarily unavailable. Please try again later.",
            details={"job_id": str(job.id)},
        ) from exc
    return job
