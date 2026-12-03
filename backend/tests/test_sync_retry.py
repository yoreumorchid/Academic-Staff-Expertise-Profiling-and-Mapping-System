"""Retry backoff must retain the active sync invariant until a terminal result."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from celery.exceptions import Retry

from app.core.exceptions import ExternalServiceError
from app.db.models import SyncJobStatus
from app.services.harvest import HarvestService
from app.services import harvest
from app.tasks import sync


def make_service(monkeypatch, *, status=SyncJobStatus.QUEUED, error=None):
    job = SimpleNamespace(
        id=uuid4(), user_id=uuid4(), status=status, started_at=None,
        finished_at=None, error_message=None, progress_stage="queued",
        nlp_only=False,
        external_retries=0,
    )
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: job)),
        get=AsyncMock(return_value=job), commit=AsyncMock(), rollback=AsyncMock(),
        refresh=AsyncMock(),
    )
    async def execute(statement):
        if statement.is_update:
            for name, value in statement.compile().params.items():
                if name in ("status", "progress_stage", "finished_at", "error_message"):
                    setattr(job, name, value)
        return SimpleNamespace(scalar_one_or_none=lambda: job)
    session.execute.side_effect = execute
    service = HarvestService(session)
    @asynccontextmanager
    async def lock(session, job_id):
        yield session
    monkeypatch.setattr(harvest, "locked_sync_session", lock)
    user = SimpleNamespace(id=job.user_id, orcid_profile=SimpleNamespace(last_sync_at=None))
    monkeypatch.setattr(service, "_load_user", AsyncMock(return_value=user))
    monkeypatch.setattr(service, "_harvest", AsyncMock(
        side_effect=error, return_value=(0, 0, True)))
    monkeypatch.setattr(service, "_set_progress", AsyncMock())
    return service, session, job, user


@pytest.mark.parametrize("retry_allowed,status_code,expected", [
    (True, None, SyncJobStatus.QUEUED),
    (True, 429, SyncJobStatus.QUEUED),
    (True, 503, SyncJobStatus.QUEUED),
    (True, 401, SyncJobStatus.FAILED),
    (True, 403, SyncJobStatus.FAILED),
    (True, 404, SyncJobStatus.FAILED),
    (False, 503, SyncJobStatus.FAILED),
])
def test_external_failure_state(monkeypatch, retry_allowed, status_code, expected):
    error = ExternalServiceError("Provider unavailable", details={"status_code": status_code})
    service, session, job, user = make_service(monkeypatch, error=error)
    with pytest.raises(ExternalServiceError):
        asyncio.run(service.run_job(job.id, retry_external_errors=retry_allowed))
    assert job.status == expected
    assert (job.finished_at is None) == (expected == SyncJobStatus.QUEUED)
    assert job.progress_stage == ("queued" if expected == SyncJobStatus.QUEUED else "failed")
    assert user.orcid_profile.last_sync_at is None
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize("status", [
    SyncJobStatus.SUCCEEDED, SyncJobStatus.NO_NEW_DATA, SyncJobStatus.FAILED,
    SyncJobStatus.RUNNING,
])
def test_duplicate_delivery_does_not_restart_terminal_or_recent_running_job(monkeypatch, status):
    service, session, job, _ = make_service(monkeypatch, status=status)
    job.started_at = datetime.now(timezone.utc)
    assert asyncio.run(service.run_job(job.id)) is job
    service._harvest.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_successful_retry_finishes_same_job(monkeypatch):
    service, _, job, user = make_service(monkeypatch)
    result = asyncio.run(service.run_job(job.id, retry_external_errors=True))
    assert result.id == job.id
    assert result.status == SyncJobStatus.NO_NEW_DATA
    assert result.finished_at == user.orcid_profile.last_sync_at
    assert result.progress_stage == "completed"


@pytest.mark.parametrize("retries,status_code,publish_failure", [
    (0, 503, False), (1, 503, False), (2, 503, False),
    (0, 401, False), (0, 503, True),
])
def test_task_retry_budget_and_publish_failure(monkeypatch, retries, status_code, publish_failure):
    error = ExternalServiceError("Provider unavailable", details={"status_code": status_code})
    service, session, job, _ = make_service(monkeypatch, error=error)

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(sync, "SessionLocal", SessionContext)
    monkeypatch.setattr(sync, "HarvestService", lambda session: service)
    dispose = AsyncMock()
    monkeypatch.setattr(sync, "_dispose_engine", dispose)
    retry = Mock(side_effect=ConnectionError("Broker down") if publish_failure else Retry())
    task = SimpleNamespace(request=SimpleNamespace(retries=retries), max_retries=2, retry=retry)
    expected = (ConnectionError if publish_failure else
                Retry if retries < 2 and status_code == 503 else ExternalServiceError)
    with pytest.raises(expected):
        asyncio.run(sync._run_job(str(job.id), task=task))
    if retries < 2 and status_code == 503:
        retry.assert_called_once_with(exc=error, countdown=30 * (retries + 1))
    else:
        retry.assert_not_called()
    assert job.status == (SyncJobStatus.QUEUED if expected is Retry else SyncJobStatus.FAILED)
    if publish_failure:
        assert job.error_message == "The profile update retry could not be started."
    dispose.assert_awaited_once()
