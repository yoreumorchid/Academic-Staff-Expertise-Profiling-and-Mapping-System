"""UC-8/12 recovery: real HTTP + PostgreSQL, optional real Redis/process death.

Run: .venv/Scripts/python -m pytest tests/api/test_sync_recovery.py -q
Set RUN_SYNC_REDIS=1 to include abrupt Celery worker termination and redelivery.
Only generated schemas, synthetic identities and a private broker queue are used.
"""
import asyncio
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from celery import Celery
from celery.contrib.testing.worker import start_worker
from celery.exceptions import Retry
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import routes_auth, routes_sync
from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError, register_exception_handlers
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import AccountStatus, OrcidProfile, Publication, SyncJob, SyncJobStatus, SyncTrigger, User, UserRole
from app.db.session import get_session
from app.services import harvest, sync_queue
from app.services.harvest import HarvestService
from app.services.sync_recovery import locked_sync_session, recover_sync_jobs
from app.tasks import sync

PASSWORD = "SyntheticSync1!"
PAST = datetime.now(timezone.utc) - timedelta(hours=2)


@pytest.fixture
def flow(monkeypatch):
    url = get_settings().database_url
    if make_url(url).host not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Recovery tests require local PostgreSQL and disposable schemas.")
    schema = "test_sync_recovery_" + uuid4().hex
    admin = create_async_engine(url, poolclass=NullPool)
    engine = create_async_engine(
        url, poolclass=NullPool,
        execution_options={"schema_translate_map": {None: schema}},
        connect_args={"server_settings": {"search_path": f"{schema},public",
                                          "statement_timeout": "15000", "lock_timeout": "5000"}},
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    user_id, other_id = uuid4(), uuid4()
    email = f"sync-{user_id.hex}@um.edu.my"

    async def setup():
        async with admin.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions() as session:
            for person_id in (user_id, other_id):
                session.add(User(
                    id=person_id, full_name="Synthetic sync recovery", email=email if person_id == user_id else f"other-{person_id}@um.edu.my",
                    password_hash=hash_password(PASSWORD), role=UserRole.ACADEMIC_STAFF,
                    status=AccountStatus.ACTIVE, first_login_completed=False,
                ))
            await session.flush()
            session.add(OrcidProfile(user_id=user_id, orcid_id="0000-0000-0000-0000", openalex_author_id="A_SYNTHETIC"))
            await session.commit()
    asyncio.run(setup())

    async def dependency():
        async with sessions() as session:
            try:
                yield session
            except BaseException:
                await session.rollback()
                raise

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(routes_sync.router, prefix="/api/v1")
    app.include_router(routes_auth.router, prefix="/api/v1")
    actor = SimpleNamespace(id=user_id, role=UserRole.ACADEMIC_STAFF)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_session] = dependency
    monkeypatch.setattr("app.db.session.SessionLocal", sessions)
    monkeypatch.setattr(sync, "SessionLocal", sessions)
    monkeypatch.setattr(sync, "_dispose_engine", AsyncMock())
    real_publish = sync_queue.celery_app.send_task
    publish = Mock()
    monkeypatch.setattr(sync_queue.celery_app, "send_task", publish)
    pipeline = AsyncMock(return_value=(0, 0, True))
    monkeypatch.setattr(HarvestService, "_harvest", pipeline)
    monkeypatch.setattr(HarvestService, "_process_pending_abstracts", AsyncMock(return_value=(0, 0)))

    async def state(job_id):
        async with sessions() as session:
            return await session.get(SyncJob, UUID(str(job_id)))

    async def change(job_id, **values):
        async with sessions() as session:
            await session.execute(update(SyncJob).where(SyncJob.id == UUID(str(job_id))).values(**values))
            await session.commit()

    async def recover():
        async with sessions() as session:
            return await recover_sync_jobs(session)

    def work(job_id, retries=0):
        task = SimpleNamespace(request=SimpleNamespace(retries=retries), max_retries=2, retry=Mock(side_effect=Retry()))
        asyncio.run(sync._run_job(str(job_id), task=task))
        return task

    try:
        with TestClient(app) as client:
            yield SimpleNamespace(
                client=client, sessions=sessions, schema=schema, actor=actor,
                user_id=user_id, other_id=other_id, email=email, pipeline=pipeline,
                publish=publish, real_publish=real_publish, work=work,
                state=lambda job_id: asyncio.run(state(job_id)),
                change=lambda job_id, **values: asyncio.run(change(job_id, **values)),
                recover=lambda: asyncio.run(recover()),
                start=lambda: client.post("/api/v1/sync/me").json()["id"],
                status=lambda: client.get("/api/v1/sync/status").json(),
            )
    finally:
        async def cleanup():
            await engine.dispose()
            assert re.fullmatch(r"test_sync_recovery_[0-9a-f]{32}", schema)
            async with admin.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
        asyncio.run(cleanup())


@pytest.mark.parametrize("source", ["manual", "first_login", "administrator", "quarterly", "nlp_only"])
def test_all_triggers_recover_commit_before_publish_crash(flow, source):
    # SystemExit mimics process death: ordinary broker-error handling cannot run.
    flow.publish.side_effect = SystemExit("synthetic process death before publication")
    if source == "quarterly":
        with pytest.raises(SystemExit):
            asyncio.run(sync._enqueue_quarterly_jobs())
    else:
        # TestClient cannot safely intercept BaseException raised on its portal;
        # crash the real shared enqueue boundary used by each trigger instead.
        async def crash():
            async with flow.sessions() as session:
                await sync_queue.enqueue_user_sync(
                    session, flow.user_id,
                    trigger=SyncTrigger.FIRST_LOGIN if source == "first_login" else SyncTrigger.MANUAL,
                    nlp_only=source == "nlp_only",
                )
        with pytest.raises(SystemExit):
            asyncio.run(crash())
    status = flow.status()
    job_id = status["job_id"]
    assert status["active"] and status["status"] == "queued"
    assert flow.client.post("/api/v1/sync/me").status_code == 409
    assert flow.recover() == 0  # Grace period avoids resending fresh jobs.
    flow.change(job_id, dispatch_after=PAST)
    flow.publish.side_effect = None
    flow.publish.reset_mock()
    assert flow.recover() == 1
    flow.publish.assert_called_once_with("sync.run_job", args=[job_id])
    assert flow.recover() == 0
    flow.work(job_id)
    assert flow.status()["active"] is False
    assert flow.status()["status"] == "no_new_data"
    assert flow.client.get(f"/api/v1/sync/jobs/{job_id}").json()["progress_stage"] == "completed"
    assert flow.state(job_id).nlp_only == (source == "nlp_only")


@pytest.mark.parametrize("source", ["manual", "first_login", "administrator", "quarterly", "nlp_only"])
def test_actual_trigger_contracts_share_durable_jobs(flow, source):
    if source == "first_login":
        response = flow.client.post("/api/v1/auth/login", json={"email": flow.email, "password": PASSWORD})
        assert response.status_code == 200, response.text
        job_id = response.json()["sync_job_id"]
        assert flow.client.post("/api/v1/auth/login", json={"email": flow.email, "password": PASSWORD}).json()["sync_job_id"] is None
    elif source == "quarterly":
        assert asyncio.run(sync._enqueue_quarterly_jobs()) == 1
        assert asyncio.run(sync._enqueue_quarterly_jobs()) == 0
        job_id = flow.status()["job_id"]
    else:
        path = "/api/v1/sync/me/nlp" if source == "nlp_only" else "/api/v1/sync/me"
        if source == "administrator":
            path = f"/api/v1/sync/users/{flow.user_id}"
            assert flow.client.post(path).status_code == 403
            flow.actor.role = UserRole.FACULTY_ADMINISTRATOR
        response = flow.client.post(path)
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]
    assert job_id
    flow.publish.assert_called_once_with("sync.run_job", args=[job_id])
    flow.work(job_id)
    assert flow.status()["status"] == "no_new_data"


@pytest.mark.parametrize("status", [SyncJobStatus.QUEUED, SyncJobStatus.RUNNING])
def test_live_worker_and_duplicate_delivery_are_never_stolen_even_after_hour(flow, status):
    job_id = flow.start()
    flow.change(job_id, status=status, started_at=PAST, dispatch_after=PAST)
    flow.publish.reset_mock()

    async def check():
        async with flow.sessions() as session:
            async with locked_sync_session(session, UUID(job_id)) as owner:
                assert owner is not None
                # In a separate connection, both scanning and duplicate delivery
                # must yield to the worker holding the connection-level lock.
                async with flow.sessions() as contender:
                    assert await recover_sync_jobs(contender) == 0
                    result = await HarvestService(contender).run_job(UUID(job_id))
                    assert result.status == status
        async with flow.sessions() as session:
            assert await recover_sync_jobs(session) == 1
    asyncio.run(check())
    flow.pipeline.assert_not_awaited()
    assert flow.state(job_id).status == SyncJobStatus.QUEUED
    assert flow.state(job_id).recovery_attempts == (status == SyncJobStatus.RUNNING)
    flow.work(job_id)
    assert flow.status()["active"] is False


def test_concurrent_scanners_only_dispatch_once(flow):
    job_id = flow.start()
    flow.change(job_id, status=SyncJobStatus.RUNNING, dispatch_after=PAST)
    flow.publish.reset_mock()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: flow.recover(), range(4)))
    assert sum(results) == 1
    assert flow.state(job_id).recovery_attempts == 1
    flow.publish.assert_called_once_with("sync.run_job", args=[job_id])


@pytest.mark.parametrize("terminal", [SyncJobStatus.SUCCEEDED, SyncJobStatus.NO_NEW_DATA, SyncJobStatus.FAILED])
def test_terminal_jobs_survive_redelivery_and_recovery(flow, terminal):
    job_id = flow.start()
    flow.change(job_id, status=terminal, finished_at=PAST, dispatch_after=PAST)
    flow.publish.reset_mock()
    assert flow.recover() == 0
    flow.work(job_id)
    assert flow.state(job_id).status == terminal
    assert flow.state(job_id).finished_at == PAST
    assert flow.status()["active"] is False
    flow.pipeline.assert_not_awaited()


def test_repeated_worker_crashes_have_durable_budget_and_unlock_user(flow):
    job_id = flow.start()
    for attempt in range(3):
        flow.change(job_id, status=SyncJobStatus.RUNNING, started_at=PAST, dispatch_after=PAST)
        assert flow.recover() == (1 if attempt < 2 else 0)
    result = flow.client.get(f"/api/v1/sync/jobs/{job_id}").json()
    assert result["status"] == "failed" and result["finished_at"]
    assert "stopped repeatedly" in result["error_message"]
    assert not flow.status()["active"]
    assert flow.client.post("/api/v1/sync/me").status_code == 202


def test_recovery_broker_failure_is_durable_and_later_recovers(flow):
    job_id = flow.start()
    flow.change(job_id, status=SyncJobStatus.RUNNING, started_at=PAST, dispatch_after=PAST)
    flow.publish.side_effect = ConnectionError("synthetic broker failure")
    assert flow.recover() == 0
    assert flow.state(job_id).status == SyncJobStatus.QUEUED
    assert flow.state(job_id).recovery_attempts == 1
    flow.change(job_id, dispatch_after=PAST)
    flow.publish.side_effect = None
    assert flow.recover() == 1
    assert flow.state(job_id).recovery_attempts == 1  # Broker downtime isn't a worker crash.
    flow.work(job_id)
    assert not flow.status()["active"]


def test_provider_retry_budget_survives_recovery_and_reset_celery_delivery(flow):
    job_id = flow.start()
    flow.pipeline.side_effect = ExternalServiceError("synthetic provider failure", details={"status_code": 503})
    for attempt in range(2):
        with pytest.raises(Retry):
            flow.work(job_id, retries=0)  # Recovery deliveries start with Celery retries=0.
        assert flow.state(job_id).external_retries == attempt + 1
        assert flow.recover() == 0  # Respect retry backoff and dispatch grace.
        flow.change(job_id, dispatch_after=PAST)
        assert flow.recover() == 1
    with pytest.raises(ExternalServiceError):
        flow.work(job_id, retries=0)
    assert flow.status()["status"] == "failed" and not flow.status()["active"]
    assert flow.pipeline.await_count == 3


@pytest.mark.parametrize("kind", ["success", "no_change", "permanent_failure", "unexpected_failure"])
def test_recovered_job_terminal_feedback_and_atomic_results(flow, kind):
    job_id = flow.start()
    flow.change(job_id, status=SyncJobStatus.RUNNING, started_at=PAST, dispatch_after=PAST)
    assert flow.recover() == 1
    if kind == "success":
        flow.pipeline.return_value = (2, 3, False)
    elif kind == "permanent_failure":
        flow.pipeline.side_effect = ExternalServiceError("synthetic unauthorized", details={"status_code": 401})
    elif kind == "unexpected_failure":
        flow.pipeline.side_effect = RuntimeError("synthetic failure")
    if "failure" in kind:
        with pytest.raises((ExternalServiceError, RuntimeError)):
            flow.work(job_id)
    else:
        flow.work(job_id)
    result = flow.client.get(f"/api/v1/sync/jobs/{job_id}").json()
    assert result["status"] == {"success": "succeeded", "no_change": "no_new_data"}.get(kind, "failed")
    assert result["finished_at"] and not flow.status()["active"]
    assert result["publications_added"] == (2 if kind == "success" else 0)
    assert result["tags_added"] == (3 if kind == "success" else 0)
    async def last_sync():
        async with flow.sessions() as session:
            return await session.scalar(select(OrcidProfile.last_sync_at).where(OrcidProfile.user_id == flow.user_id))
    assert (asyncio.run(last_sync()) is None) == ("failure" in kind)


def test_polling_authorization_is_preserved(flow):
    job_id = flow.start()
    flow.actor.id = flow.other_id
    assert flow.client.get(f"/api/v1/sync/jobs/{job_id}").status_code == 403
    assert flow.client.get("/api/v1/sync/jobs").json() == []
    assert flow.status()["active"] is False
    assert flow.client.get(f"/api/v1/sync/jobs/{uuid4()}").status_code == 404


def test_explicit_initial_broker_error_returns_503_with_terminal_job(flow):
    flow.publish.side_effect = ConnectionError("synthetic broker failure")
    assert flow.client.post("/api/v1/sync/me").status_code == 503
    assert flow.status()["status"] == "failed" and not flow.status()["active"]


def test_ambiguous_publish_error_cannot_overwrite_completed_worker(flow):
    def deliver_then_disconnect(name, *, args):
        flow.work(args[0])
        raise ConnectionError("synthetic lost broker acknowledgement")
    flow.publish.side_effect = deliver_then_disconnect
    assert flow.client.post("/api/v1/sync/me").status_code == 503
    assert flow.status()["status"] == "no_new_data"
    assert not flow.status()["active"]


@pytest.mark.parametrize("status", [SyncJobStatus.QUEUED, SyncJobStatus.RUNNING])
def test_legacy_rows_without_dispatch_timestamp_are_recoverable(flow, status):
    job_id = flow.start()
    flow.change(job_id, status=status, dispatch_after=None, created_at=PAST, started_at=None)
    assert flow.recover() == 1
    flow.work(job_id)
    assert not flow.status()["active"]


def test_cancelled_attempt_releases_lock_and_rolls_back_pending_data(flow):
    job_id = flow.start()
    async def check():
        async with flow.sessions() as session:
            with pytest.raises(asyncio.CancelledError):
                async with locked_sync_session(session, UUID(job_id)) as owner:
                    owner.add(Publication(user_id=flow.user_id, doi="10.synthetic/cancelled",
                                          title="Cancelled synthetic write", abstract_missing=True))
                    await owner.flush()
                    raise asyncio.CancelledError()
            async with locked_sync_session(session, UUID(job_id)) as next_owner:
                assert next_owner is not None
                assert await next_owner.scalar(select(func.count()).select_from(Publication)) == 0
    asyncio.run(check())


def test_recovery_pages_past_first_hundred_active_jobs(flow):
    async def seed():
        async with flow.sessions() as session:
            for number in range(1, 102):
                person_id = UUID(int=number)
                session.add(User(id=person_id, full_name="Synthetic paged recovery",
                                 email=f"page-{number}@example.invalid", password_hash="not-a-login",
                                 role=UserRole.ACADEMIC_STAFF, status=AccountStatus.ACTIVE))
            await session.flush()
            session.add_all([SyncJob(id=UUID(int=number), user_id=UUID(int=number),
                                     trigger=SyncTrigger.MANUAL, dispatch_after=PAST)
                             for number in range(1, 102)])
            await session.commit()
    asyncio.run(seed())
    assert flow.recover() == 101
    assert flow.publish.call_count == 101
    assert flow.recover() == 0


@pytest.mark.skipif(os.getenv("RUN_SYNC_REDIS") != "1", reason="Opt-in local Redis/worker process check")
def test_actual_worker_process_death_rolls_back_then_recovers_via_redis(flow, tmp_path):
    from urllib.parse import urlparse
    if urlparse(get_settings().redis_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Only a local broker is permitted.")
    queue = "test_sync_recovery_" + uuid4().hex
    # Isolate even Redis's unacknowledged-message bookkeeping from local services.
    test_app = Celery("sync_recovery_test", broker=get_settings().redis_url, set_as_current=False)
    test_app.conf.update(task_ignore_result=True, task_acks_late=True,
                         task_reject_on_worker_lost=True,
                         broker_transport_options={"global_keyprefix": queue + ":"})
    @test_app.task(bind=True, name="sync.run_job", max_retries=2)
    def execute(self, job_id):
        asyncio.run(sync._run_job(job_id, task=self))
    marker = tmp_path / "worker_started"
    flow.publish.side_effect = lambda *args, **kwargs: test_app.send_task(*args, **kwargs, queue=queue)
    helper = Path(__file__).parents[1] / "helpers" / "sync_crash_worker.py"
    process = subprocess.Popen([sys.executable, str(helper), flow.schema, queue, str(marker)],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def kill_worker():
        if os.name == "nt":
            # Windows venv launchers can have a child interpreter: kill the
            # exact test process tree so no live worker survives the launcher.
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           check=True, capture_output=True)
        else:
            process.kill()
        process.wait(timeout=10)

    def wait_for(predicate, message, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        pytest.fail(message)

    try:
        job_id = flow.start()
        wait_for(marker.exists, "Worker did not enter synthetic pipeline")
        assert flow.status()["status"] == "running"
        assert flow.client.post("/api/v1/sync/me").status_code == 409
        flow.change(job_id, dispatch_after=PAST)
        assert flow.recover() == 0  # Live process still owns the lock.
        kill_worker()  # No Python finally/rollback or Celery shutdown handlers.
        with start_worker(test_app, pool="solo", queues=[queue],
                          perform_ping_check=False, shutdown_timeout=10, loglevel="ERROR"):
            wait_for(lambda: flow.recover() == 1, "Dead worker lock was not released")
            wait_for(lambda: not flow.status()["active"], "Recovered Redis delivery never finished")
            assert flow.status()["status"] == "no_new_data"
        async def count():
            async with flow.sessions() as session:
                return await session.scalar(select(func.count()).select_from(Publication))
        assert asyncio.run(count()) == 0  # The killed worker's flushed insert rolled back.
        assert flow.state(job_id).recovery_attempts == 1
        assert flow.client.post("/api/v1/sync/me").status_code == 202
    finally:
        if process.poll() is None:
            kill_worker()
        process.communicate(timeout=5)
        test_app.close()
        import redis
        broker = redis.Redis.from_url(get_settings().redis_url)
        try:
            keys = list(broker.scan_iter(match=queue + ":*"))
            assert all(key.startswith((queue + ":").encode()) for key in keys)
            if keys:
                broker.delete(*keys)  # Only this test's private broker namespace.
        finally:
            broker.close()
