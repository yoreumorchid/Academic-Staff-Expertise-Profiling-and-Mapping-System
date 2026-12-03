"""UC-9/11/12 concurrent HTTP/worker writes against isolated PostgreSQL.

Run: .venv/Scripts/python -m pytest tests/api/test_profile_concurrency.py -q
Uses the adjacent synthetic fixtures; only model inference/broker are stubbed.
Events and PostgreSQL blocking PIDs force the competing transactions to overlap.
"""
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from sqlalchemy import func, select, text

from test_publication_nlp import ABSTRACT, flow, sessions
from app.api.dependencies import get_current_user
from app.api import routes_profile_expertise, routes_profile_publications
from app.db.models import ExpertiseTag, Publication, PublicationAbstract, SyncJob, SyncJobStatus, UserExpertiseTag, UserRole
from app.services import harvest
from app.services import sync_queue
from app.core.exceptions import ExternalServiceError
from app.db.session import get_session
from app.services.harvest import HarvestService
from app.services.llm_normalize import NormalizedTag


def wait_until(predicate):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Competing request did not reach the expected database state")


def blocked(flow, pid):
    async def check():
        async with flow.sessions() as session:
            return bool(await session.scalar(text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"), {"pid": pid}))
    return asyncio.run(check())


@pytest.fixture
def concurrent_flow(flow, monkeypatch):
    async def actor(request: Request):
        return SimpleNamespace(id=UUID(request.headers.get("X-Test-User", str(flow.user_id))),
                               role=UserRole.ACADEMIC_STAFF)
    flow.client.app.dependency_overrides[get_current_user] = actor
    flow.http_pids = {}

    async def dependency(request: Request):
        async with flow.sessions() as session:
            marker = request.headers.get("X-Test-Request")
            if marker:
                flow.http_pids[marker] = await session.scalar(text("SELECT pg_backend_pid()"))
            yield session
    flow.client.app.dependency_overrides[get_session] = dependency
    monkeypatch.setattr(routes_profile_publications, "extract_text_from_upload", AsyncMock(return_value=ABSTRACT))
    monkeypatch.setattr(routes_profile_expertise, "embed_texts", AsyncMock(side_effect=lambda labels: [[1.0, 0.0] for _ in labels]))
    second_paper = uuid4()

    async def seed():
        async with flow.sessions() as session:
            session.add(Publication(id=second_paper, user_id=flow.other_id,
                doi=f"10.test/{second_paper}", title="Other synthetic paper", abstract_missing=True))
            await session.commit()
    asyncio.run(seed())
    flow.second_paper = second_paper
    return flow


def refine(flow, user_id, labels):
    return flow.client.post("/api/v1/profile/expertise/refine",
        headers={"X-Test-User": str(user_id)}, json={"add_labels": labels})


def start_worker(flow, user_id, paper_id):
    headers = {"X-Test-User": str(user_id)}
    response = flow.client.post(f"/api/v1/profile/publications/{paper_id}/abstract",
        headers=headers, json={"abstract_text": ABSTRACT})
    assert response.status_code == 200, response.text
    response = flow.client.post("/api/v1/sync/me/nlp", headers=headers)
    assert response.status_code == 202, response.text
    return response.json()["id"]


@pytest.mark.parametrize("writers", [("manual", "manual"), ("worker", "manual"), ("worker", "worker"), ("manual", "worker")])
@pytest.mark.parametrize("case_variant", [False, True])
def test_two_users_share_one_canonical_tag_without_failed_save(concurrent_flow, monkeypatch, writers, case_variant):
    flow = concurrent_flow
    label = f"Concurrent topic {flow.user_id}"
    labels = [label, label.upper() if case_variant else label]
    flow.normalization.return_value = [NormalizedTag(canonical_label=label,
        parent_label="Synthetic parent", domain="Synthetic domain", confidence=0.8)]
    jobs = [start_worker(flow, uid, paper) if writer == "worker" else None
            for uid, paper, writer in zip((flow.user_id, flow.other_id), (flow.ids[0], flow.second_paper), writers)]
    first_embedding, release, second_embedding, second_entered = Event(), Event(), Event(), Event()
    pids = {}
    add = routes_profile_expertise._add_custom_tags
    persist = HarvestService._persist_tags

    async def entered(session, user_id):
        pids[user_id] = await session.scalar(text("SELECT pg_backend_pid()"))
        if user_id == flow.other_id:
            second_entered.set()

    async def custom(session, user_id, values):
        await entered(session, user_id)
        return await add(session, user_id, values)

    async def ai(service, user, values):
        await entered(service._session, user.id)
        # Exercise a second user's differently cased NLP result too.
        if user.id == flow.other_id and case_variant:
            values = [value.model_copy(update={"canonical_label": value.canonical_label.upper()}) for value in values]
        return await persist(service, user, values)

    async def embed(values):
        if not first_embedding.is_set():
            first_embedding.set()
            assert await asyncio.to_thread(release.wait, 10)
        else:
            second_embedding.set()
        return [[1.0, 0.0] for _ in values]

    monkeypatch.setattr(routes_profile_expertise, "_add_custom_tags", custom)
    monkeypatch.setattr(HarvestService, "_persist_tags", ai)
    monkeypatch.setattr(routes_profile_expertise, "embed_texts", embed)
    monkeypatch.setattr(harvest, "embed_texts", embed)

    def write(index):
        if writers[index] == "worker":
            flow.work(jobs[index])
            response = flow.client.get(f"/api/v1/sync/jobs/{jobs[index]}",
                headers={"X-Test-User": str((flow.user_id, flow.other_id)[index])})
            assert response.status_code == 200, response.text
            return response.json()
        return refine(flow, (flow.user_id, flow.other_id)[index], [labels[index]])

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(write, 0)
        try:
            assert first_embedding.wait(8)
            second = pool.submit(write, 1)
            assert second_entered.wait(8)
            # Old code reaches a second embedding after both absent lookups;
            # fixed code waits on the first writer's transaction instead.
            wait_until(lambda: second_embedding.is_set() or blocked(flow, pids[flow.other_id]))
        finally:
            release.set()
        results = [first.result(timeout=10), second.result(timeout=10)]
    for writer, result in zip(writers, results):
        if writer == "worker":
            assert result["status"] == "succeeded"
        else:
            assert result.status_code == 200, result.text

    async def state():
        async with flow.sessions() as session:
            tags = (await session.scalars(select(ExpertiseTag).where(func.lower(ExpertiseTag.canonical_label) == label.lower()))).all()
            links = (await session.scalars(select(UserExpertiseTag).where(UserExpertiseTag.user_id.in_([flow.user_id, flow.other_id])))).all()
            return tags, links
    tags, links = asyncio.run(state())
    assert len(tags) == 1
    assert len(links) == 2 and {link.tag_id for link in links} == {tags[0].id}
    assert tags[0].embedding == [1.0, 0.0]
    if writers[0] == "worker":
        assert tags[0].parent_label == "Synthetic parent" and tags[0].domain == "Synthetic domain"
    assert {link.source for link in links} == ({"ai", "user_added"} if writers[0] != writers[1]
                                             else {"ai" if writers[0] == "worker" else "user_added"})


def edit(flow, kind, *, paper_id=None):
    headers = {"X-Test-Request": "edit"}
    if kind == "tags":
        return flow.client.post("/api/v1/profile/expertise/refine", headers=headers,
            json={"add_labels": [f"Saved {flow.user_id}"]})
    url = f"/api/v1/profile/publications/{paper_id or flow.ids[0]}/abstract"
    if kind == "upload":
        return flow.client.post(url + "/upload", headers=headers,
            files={"file": ("synthetic.pdf", b"%PDF-synthetic", "application/pdf")})
    return flow.client.post(url, headers=headers, json={"abstract_text": ABSTRACT})


def install_guard(monkeypatch, guard):
    monkeypatch.setattr(sync_queue, "ensure_user_sync_inactive", guard)
    monkeypatch.setattr(routes_profile_expertise, "ensure_user_sync_inactive", guard)
    monkeypatch.setattr(routes_profile_publications, "ensure_user_sync_inactive", guard)


@pytest.mark.parametrize("kind", ["tags", "text", "upload"])
def test_edit_first_keeps_sync_out_until_saved_then_worker_reads_saved_input(concurrent_flow, monkeypatch, kind):
    flow = concurrent_flow
    checked, release = Event(), Event()
    guard = sync_queue.ensure_user_sync_inactive

    async def pause_after_check(session, user_id):
        await guard(session, user_id)
        if not checked.is_set():
            checked.set()
            assert await asyncio.to_thread(release.wait, 10)
    install_guard(monkeypatch, pause_after_check)
    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(edit, flow, kind)
        try:
            assert checked.wait(8)
            starting = pool.submit(flow.client.post, "/api/v1/sync/me/nlp", headers={"X-Test-Request": "sync"})
            wait_until(lambda: "sync" in flow.http_pids and blocked(flow, flow.http_pids["sync"]))
        finally:
            release.set()
        saved, started = saving.result(timeout=10), starting.result(timeout=10)
    assert saved.status_code == 200, saved.text
    assert started.status_code == 202, started.text
    job_id = started.json()["id"]
    flow.work(job_id)
    if kind == "tags":
        assert flow.job(job_id)["status"] == "no_new_data"
        assert flow.client.get("/api/v1/profile/expertise").json()[0]["source"] == "user_added"
    else:
        assert flow.job(job_id)["status"] == "succeeded"
        flow.embedding.assert_awaited_once_with(ABSTRACT)
        paper = next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))
        assert paper["abstract_text"] == ABSTRACT and paper["nlp_processed"] is True


@pytest.mark.parametrize("kind", ["tags", "text", "upload"])
def test_sync_submission_first_makes_waiting_edit_return_409_without_changes(concurrent_flow, monkeypatch, kind):
    flow = concurrent_flow
    locked, release = Event(), Event()
    load = HarvestService._load_sync_user

    async def pause_submission(service, user_id):
        user = await load(service, user_id)
        locked.set()
        assert await asyncio.to_thread(release.wait, 10)
        return user
    monkeypatch.setattr(HarvestService, "_load_sync_user", pause_submission)
    with ThreadPoolExecutor(max_workers=2) as pool:
        starting = pool.submit(flow.client.post, "/api/v1/sync/me/nlp")
        try:
            assert locked.wait(8)
            saving = pool.submit(edit, flow, kind)
            wait_until(lambda: "edit" in flow.http_pids and blocked(flow, flow.http_pids["edit"]))
        finally:
            release.set()
        started, saved = starting.result(timeout=10), saving.result(timeout=10)
    assert started.status_code == 202, started.text
    assert saved.status_code == 409, saved.text
    assert saved.json()["error"]["details"]["job_id"] == started.json()["id"]
    assert all(p["abstract_missing"] for p in flow.publications())
    assert flow.client.get("/api/v1/profile/expertise").json() == []


@pytest.mark.parametrize("kind", ["tags", "text", "upload"])
def test_running_worker_foreign_key_write_does_not_delay_conflict_response(concurrent_flow, kind):
    flow = concurrent_flow
    job_id = flow.start()
    holding_fk, release = Event(), Event()

    async def worker_transaction():
        async with flow.sessions() as session:
            job = await session.get(SyncJob, UUID(job_id))
            job.status = SyncJobStatus.RUNNING
            await session.commit()
            # A real uncommitted pipeline insert holds a KEY SHARE user lock.
            session.add(Publication(user_id=flow.user_id, doi=f"10.test/{uuid4()}", title="In flight"))
            await session.flush()
            holding_fk.set()
            assert await asyncio.to_thread(release.wait, 10)
            await session.rollback()

    with ThreadPoolExecutor(max_workers=2) as pool:
        working = pool.submit(asyncio.run, worker_transaction())
        try:
            assert holding_fk.wait(8)
            saving = pool.submit(edit, flow, kind)
            wait_until(lambda: saving.done() or ("edit" in flow.http_pids and blocked(flow, flow.http_pids["edit"])))
            completed_while_worker_writing = saving.done()
        finally:
            release.set()
        working.result(timeout=10)
        response = saving.result(timeout=10)
    assert completed_while_worker_writing, "The edit waited for pipeline writes instead of reporting active sync"
    assert response.status_code == 409, response.text
    assert response.json()["error"]["details"]["job_id"] == job_id


@pytest.mark.parametrize("kind", ["tags", "text", "upload"])
@pytest.mark.parametrize("status", list(SyncJobStatus))
def test_each_sync_state_allows_or_rejects_each_mutation(concurrent_flow, kind, status):
    flow = concurrent_flow
    job_id = flow.start()

    async def change():
        async with flow.sessions() as session:
            job = await session.get(SyncJob, UUID(job_id))
            job.status = status
            await session.commit()
    asyncio.run(change())
    response = edit(flow, kind)
    if status in (SyncJobStatus.QUEUED, SyncJobStatus.RUNNING):
        assert response.status_code == 409, response.text
        assert response.json()["error"]["details"]["job_id"] == job_id
        assert all(p["abstract_missing"] for p in flow.publications())
        assert flow.client.get("/api/v1/profile/expertise").json() == []
    else:
        assert response.status_code == 200, response.text


@pytest.mark.parametrize("failure", ["validation", "embedding", "upload"])
def test_failed_edit_rolls_back_and_releases_lock_for_next_sync(concurrent_flow, monkeypatch, failure):
    flow = concurrent_flow
    if failure == "validation":
        response = flow.client.post(f"/api/v1/profile/publications/{flow.ids[0]}/abstract",
            json={"abstract_text": "too short"})
        assert response.status_code == 422
    elif failure == "embedding":
        monkeypatch.setattr(routes_profile_expertise, "embed_texts", AsyncMock(return_value=[]))
        response = edit(flow, "tags")
        assert response.status_code == 503
        assert flow.client.get("/api/v1/profile/expertise").json() == []
    else:
        monkeypatch.setattr(routes_profile_publications, "extract_text_from_upload",
            AsyncMock(side_effect=ExternalServiceError("Synthetic extraction failure")))
        response = edit(flow, "upload")
        assert response.status_code == 503
    assert all(p["abstract_missing"] for p in flow.publications())
    job_id = flow.start()
    flow.work(job_id)
    assert flow.job(job_id)["status"] == "no_new_data"


def test_two_saves_by_same_user_reuse_tag_and_keep_one_link(concurrent_flow):
    flow = concurrent_flow
    label = f"One link {flow.user_id}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda labels: refine(flow, flow.user_id, labels), [[label], [label.upper(), label]]))
    assert all(r.status_code == 200 and len(r.json()) == 1 for r in responses)
    assert responses[0].json()[0]["tag"]["id"] == responses[1].json()[0]["tag"]["id"]


@pytest.mark.parametrize("scenario", ["rollback", "independent", "reverse"])
def test_label_locks_release_on_failure_allow_unrelated_writes_and_order_batches(concurrent_flow, monkeypatch, scenario):
    flow = concurrent_flow
    labels = [f"Batch A {flow.user_id}", f"Batch B {flow.user_id}"]
    first_labels = labels if scenario == "reverse" else labels[:1]
    second_labels = list(reversed(labels)) if scenario == "reverse" else [labels[scenario == "independent"]]
    entered, release, second_entered = Event(), Event(), Event()
    pids = {}
    add = routes_profile_expertise._add_custom_tags

    async def track(session, user_id, values):
        pids[user_id] = await session.scalar(text("SELECT pg_backend_pid()"))
        if user_id == flow.other_id:
            second_entered.set()
        return await add(session, user_id, values)

    async def embed(values):
        if not entered.is_set():
            entered.set()
            assert await asyncio.to_thread(release.wait, 10)
            if scenario == "rollback":
                raise ExternalServiceError("Synthetic first writer embedding failure")
        return [[1.0, 0.0] for _ in values]

    monkeypatch.setattr(routes_profile_expertise, "_add_custom_tags", track)
    embedding = AsyncMock(side_effect=embed)
    monkeypatch.setattr(routes_profile_expertise, "embed_texts", embedding)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(refine, flow, flow.user_id, first_labels)
        try:
            assert entered.wait(8)
            second = pool.submit(refine, flow, flow.other_id, second_labels)
            assert second_entered.wait(8)
            if scenario == "independent":
                # Different names must complete while the first writer is paused.
                assert second.result(timeout=8).status_code == 200
            else:
                wait_until(lambda: blocked(flow, pids[flow.other_id]))
        finally:
            release.set()
        first_response, second_response = first.result(timeout=10), second.result(timeout=10)
    assert first_response.status_code == (503 if scenario == "rollback" else 200)
    assert second_response.status_code == 200
    if scenario == "rollback":
        assert flow.client.get("/api/v1/profile/expertise").json() == []
        embedding.reset_mock()
        retry = refine(flow, flow.user_id, first_labels)
        assert retry.status_code == 200
        assert retry.json()[0]["tag"]["id"] == second_response.json()[0]["tag"]["id"]
        embedding.assert_not_awaited()
    elif scenario == "reverse":
        assert {tag["tag"]["id"] for tag in first_response.json()} == {tag["tag"]["id"] for tag in second_response.json()}


@pytest.mark.parametrize("action", ["validate_tag_ids", "remove_tag_ids"])
@pytest.mark.parametrize("status", [SyncJobStatus.QUEUED, SyncJobStatus.RUNNING])
def test_validation_and_removal_are_also_blocked_without_partial_writes(concurrent_flow, action, status):
    flow = concurrent_flow
    before = refine(flow, flow.user_id, [f"Keep {flow.user_id}", f"Edit {flow.user_id}"]).json()
    job_id = flow.start()

    async def set_status():
        async with flow.sessions() as session:
            job = await session.get(SyncJob, UUID(job_id))
            job.status = status
            await session.commit()
    asyncio.run(set_status())
    response = flow.client.post("/api/v1/profile/expertise/refine", json={action: [before[0]["tag"]["id"]]})
    assert response.status_code == 409, response.text
    assert response.json()["error"]["details"]["job_id"] == job_id
    after = flow.client.get("/api/v1/profile/expertise").json()
    assert sorted(after, key=lambda item: item["id"]) == sorted(before, key=lambda item: item["id"])
