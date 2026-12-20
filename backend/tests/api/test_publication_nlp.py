"""Request/worker/database regressions for UC-9 and incremental NLP updates.

Run from backend: .venv/Scripts/python -m pytest tests/api/test_publication_nlp.py -q
Uses only synthetic records in a disposable local PostgreSQL schema. Redis,
scholarly APIs and model inference are replaced at their external boundaries.
"""
import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from celery.exceptions import Retry
from celery.contrib.testing.worker import start_worker
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_current_user
from app.api import routes_profile_publications, routes_profile_expertise, routes_profile, routes_sync
from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError, register_exception_handlers
from app.db.base import Base
from app.db.models import (
    AccountStatus, ExpertiseTag, OrcidProfile, Publication, PublicationAbstract,
    SyncJob, SyncJobStatus, User, UserExpertiseTag, UserRole,
    PublicationTagEvidence, UserTagDismissal,
    AcademicBackground,
)
from app.db.session import get_session
from app.services import harvest, sync_queue
from app.services.llm_normalize import EvidenceTag, NormalizedTag, PublicationNLPResult
from app.tasks import sync


ABSTRACT = "Research on machine learning and software testing with reproducible experiments. " * 5


@pytest.fixture(scope="module")
def sessions():
    url = get_settings().database_url
    if make_url(url).host not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("This test only creates isolated schemas on local PostgreSQL.")
    schema = "test_nlp_" + uuid4().hex
    admin = create_async_engine(url, poolclass=NullPool)
    engine = create_async_engine(
        url, poolclass=NullPool,
        execution_options={"schema_translate_map": {None: schema}},
        connect_args={"server_settings": {"search_path": f"{schema},public"}},
    )

    async def setup():
        async with admin.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        async with engine.begin() as connection:
            await connection.run_sync(lambda c: Base.metadata.create_all(c, tables=[
                User.__table__, OrcidProfile.__table__, Publication.__table__,
                PublicationAbstract.__table__, ExpertiseTag.__table__,
                UserExpertiseTag.__table__, SyncJob.__table__,
                PublicationTagEvidence.__table__, UserTagDismissal.__table__,
                AcademicBackground.__table__,
            ]))

    asyncio.run(setup())
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        async def cleanup():
            await engine.dispose()
            async with admin.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
        asyncio.run(cleanup())


@pytest.fixture
def flow(sessions, monkeypatch):
    user_id, other_id = uuid4(), uuid4()
    publication_ids = [uuid4() for _ in range(3)]

    async def seed():
        async with sessions() as session:
            for person_id in (user_id, other_id):
                session.add(User(
                    id=person_id, full_name="Synthetic NLP test",
                    email=f"nlp-{person_id}@example.com", password_hash="not-a-login",
                    role=UserRole.ACADEMIC_STAFF, status=AccountStatus.ACTIVE,
                ))
            await session.flush()
            # Every test gets a unique, correctly shaped synthetic ORCID.
            orcid = str(user_id.int % 10**15).zfill(15)
            session.add(OrcidProfile(user_id=user_id,
                orcid_id=f"{orcid[:4]}-{orcid[4:8]}-{orcid[8:12]}-{orcid[12:]}0",
                openalex_author_id="A_SYNTHETIC"))
            for index, publication_id in enumerate(publication_ids):
                session.add(Publication(
                    id=publication_id, user_id=user_id, doi=f"10.test/{publication_id}",
                    title=f"Synthetic paper {index}", publication_year=2024 + index,
                    abstract_missing=True,
                ))
            await session.commit()
    asyncio.run(seed())

    async def session_dependency():
        async with sessions() as session:
            yield session

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(routes_profile_publications.router, prefix="/api/v1/profile")
    app.include_router(routes_profile_expertise.router, prefix="/api/v1/profile")
    app.include_router(routes_profile.router, prefix="/api/v1")
    app.include_router(routes_sync.router, prefix="/api/v1")
    actor = SimpleNamespace(id=user_id, role=UserRole.ACADEMIC_STAFF)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_session] = session_dependency
    monkeypatch.setattr("app.db.session.SessionLocal", sessions)
    monkeypatch.setattr(sync, "SessionLocal", sessions)
    monkeypatch.setattr(sync, "_dispose_engine", AsyncMock())
    real_publish = sync_queue.celery_app.send_task
    publish = Mock()
    monkeypatch.setattr(sync_queue.celery_app, "send_task", publish)
    embedding = AsyncMock(return_value=[1.0, 0.0])
    extraction = AsyncMock(return_value=[("machine learning", 0.9)])
    normalization = AsyncMock(return_value=[NormalizedTag(
        canonical_label=f"Machine Learning {user_id.hex}")])
    async def embed_batch(values):
        return [await embedding(value) for value in values]
    abstract_embedding_batches = AsyncMock(side_effect=embed_batch)
    monkeypatch.setattr(harvest, "embed_abstract_texts", abstract_embedding_batches)
    monkeypatch.setattr(harvest, "embed_texts", AsyncMock(side_effect=lambda labels: [[1.0, 0.0] for _ in labels]))
    monkeypatch.setattr(harvest, "extract_keywords", extraction)
    monkeypatch.setattr(harvest, "normalize_keywords", normalization)
    async def normalize_papers(papers):
        tags = await normalization([phrase for paper in papers for phrase in paper.phrases],
                                   abstract="\n\n".join(paper.abstract for paper in papers))
        return [PublicationNLPResult(publication_id=paper.publication_id, tags=[
            EvidenceTag(**{**tag.model_dump(), "source_phrases": tag.source_phrases or paper.phrases[:1]},
                        evidence_excerpt=paper.abstract[:100])
            for tag in tags
        ]) for paper in papers]
    monkeypatch.setattr(harvest, "normalize_publication_batch", normalize_papers)
    fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(harvest.OpenAlexClient, "fetch_works_by_author", fetch)

    with TestClient(app) as client:
        def save(index=0, abstract=ABSTRACT):
            return client.post(f"/api/v1/profile/publications/{publication_ids[index]}/abstract",
                               json={"abstract_text": abstract})

        def start(nlp_only=True):
            response = client.post("/api/v1/sync/me/nlp" if nlp_only else "/api/v1/sync/me")
            assert response.status_code == 202, response.text
            return response.json()["id"]

        def work(job_id, retries=0):
            task = SimpleNamespace(request=SimpleNamespace(retries=retries), max_retries=2,
                                   retry=Mock(side_effect=Retry()))
            asyncio.run(sync._run_job(job_id, task=task))

        def job(job_id):
            response = client.get(f"/api/v1/sync/jobs/{job_id}")
            assert response.status_code == 200, response.text
            return response.json()

        def publications():
            response = client.get("/api/v1/profile/publications")
            assert response.status_code == 200, response.text
            return response.json()

        yield SimpleNamespace(
            client=client, actor=actor, user_id=user_id, other_id=other_id,
            ids=publication_ids, sessions=sessions, save=save, start=start,
            work=work, job=job, publications=publications, embedding=embedding,
            extraction=extraction, normalization=normalization, fetch=fetch, publish=publish,
            real_publish=real_publish,
            abstract_embedding_batches=abstract_embedding_batches,
        )


def test_save_many_then_one_batch_and_repeat_sync_skips_completed(flow):
    for index in range(3):
        response = flow.save(index, ABSTRACT + str(index))
        assert response.status_code == 200
        assert response.json()["nlp_processed"] is False
    flow.publish.assert_not_called()
    flow.embedding.assert_not_awaited()
    job_id = flow.start()
    assert flow.job(job_id)["status"] == "queued"
    flow.work(job_id)
    result = flow.job(job_id)
    assert result["status"] == "succeeded"
    assert result["abstracts_processed"] == 3
    assert result["abstracts_pending"] == 0
    assert all(p["nlp_processed"] for p in flow.publications())
    flow.fetch.assert_not_awaited()
    # Fixed order: descending publication year; same-year ties use UUID.
    assert [call.args[0] for call in flow.embedding.await_args_list] == [
        ABSTRACT + "2", ABSTRACT + "1", ABSTRACT + "0",
    ]
    flow.embedding.reset_mock()
    flow.extraction.reset_mock()
    flow.normalization.reset_mock()
    next_job = flow.start(nlp_only=False)
    flow.work(next_job)
    assert flow.job(next_job)["status"] == "no_new_data"
    flow.embedding.assert_not_awaited()
    flow.extraction.assert_not_awaited()
    flow.normalization.assert_not_awaited()


@pytest.mark.parametrize("stage", ["embedding", "extraction", "normalization", "tag_embedding"])
def test_failure_is_polled_as_failed_input_survives_and_sync_recovers(flow, monkeypatch, stage):
    assert flow.save().status_code == 200
    error = ExternalServiceError("Synthetic NLP provider unavailable")
    if stage == "tag_embedding":
        failed = AsyncMock(side_effect=error)
        monkeypatch.setattr(harvest, "embed_texts", failed)
    else:
        failed = getattr(flow, stage)
        failed.side_effect = error
    job_id = flow.start()
    with pytest.raises(ExternalServiceError):
        flow.work(job_id, retries=2)
    result = flow.job(job_id)
    assert result["status"] == "failed"
    assert result["progress_stage"] == "failed"
    assert result["finished_at"] is not None
    assert "unavailable" in result["error_message"]
    status = flow.client.get("/api/v1/sync/status").json()
    assert status["active"] is False and status["status"] == "failed"
    row = next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))
    assert row["abstract_text"] == ABSTRACT and row["nlp_processed"] is False
    async def state():
        async with flow.sessions() as session:
            publication = await session.get(Publication, flow.ids[0])
            profile = (await session.execute(select(OrcidProfile).where(
                OrcidProfile.user_id == flow.user_id))).scalar_one()
            links = (await session.execute(select(UserExpertiseTag).where(
                UserExpertiseTag.user_id == flow.user_id))).scalars().all()
            return publication.embedding, profile.last_sync_at, links
    assert asyncio.run(state()) == (None, None, [])
    failed.side_effect = None
    if stage == "tag_embedding":
        failed.side_effect = lambda labels: [[1.0, 0.0] for _ in labels]
    recovery = flow.start(nlp_only=False)
    flow.work(recovery)
    assert flow.job(recovery)["status"] == "succeeded"
    assert flow.job(recovery)["abstracts_processed"] == 1


def test_queued_job_blocks_mutations_and_duplicate_submissions(flow):
    assert flow.save().status_code == 200
    job_id = flow.start()
    duplicate = flow.client.post("/api/v1/sync/me")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["details"]["job_id"] == job_id
    assert flow.save(abstract=ABSTRACT + "changed").status_code == 409
    assert flow.save(1).status_code == 409
    assert flow.publications()[-1]["abstract_text"] == ABSTRACT
    flow.publish.assert_called_once()
    flow.work(job_id)


def test_same_input_and_title_changes_skip_but_changed_abstract_reprocesses_only_one(flow):
    assert flow.save().status_code == 200
    assert flow.save(1).status_code == 200
    flow.work(flow.start())
    flow.embedding.reset_mock()
    assert flow.save(abstract=ABSTRACT.replace(" ", "  ")).json()["nlp_processed"] is True
    async def rename():
        async with flow.sessions() as session:
            publication = await session.get(Publication, flow.ids[0])
            publication.title = "Corrected title"
            await session.commit()
    asyncio.run(rename())
    flow.work(flow.start())
    flow.embedding.assert_not_awaited()
    assert flow.save(abstract=ABSTRACT + "first draft").json()["nlp_processed"] is False
    assert flow.save(abstract=ABSTRACT + "latest draft").status_code == 200
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_awaited_once_with(ABSTRACT + "latest draft")


def test_zero_keywords_is_completed_and_missing_abstracts_never_enter_nlp(flow):
    flow.extraction.return_value = []
    assert flow.save().status_code == 200
    job_id = flow.start()
    flow.work(job_id)
    assert flow.job(job_id)["abstracts_processed"] == 1
    assert flow.job(job_id)["tags_added"] == 0
    flow.normalization.assert_not_awaited()
    flow.embedding.reset_mock()
    repeat = flow.start(nlp_only=False)
    flow.work(repeat)
    assert flow.job(repeat)["status"] == "no_new_data"
    flow.embedding.assert_not_awaited()


def test_cap_exposes_pending_then_only_remaining_rows_are_processed(flow, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "max_publications_per_sync", 2)
    for index in range(3):
        assert flow.save(index).status_code == 200
    first = flow.start()
    flow.work(first)
    assert flow.job(first)["abstracts_processed"] == 2
    assert flow.job(first)["abstracts_pending"] == 1
    flow.embedding.reset_mock()
    second = flow.start()
    flow.work(second)
    assert flow.job(second)["abstracts_processed"] == 1
    assert flow.job(second)["abstracts_pending"] == 0
    flow.embedding.assert_awaited_once()


def test_broker_failure_is_503_and_failed_job_is_discoverable(flow):
    assert flow.save().status_code == 200
    flow.publish.side_effect = ConnectionError("Synthetic broker offline")
    response = flow.client.post("/api/v1/sync/me/nlp")
    assert response.status_code == 503
    job_id = response.json()["error"]["details"]["job_id"]
    assert flow.job(job_id)["status"] == "failed"
    assert flow.job(job_id)["progress_stage"] == "failed"
    assert flow.publications()[-1]["abstract_text"] == ABSTRACT


def test_input_validation_ownership_and_job_authorization(flow):
    assert flow.save(abstract="too short").status_code == 422
    assert flow.save().status_code == 200
    job_id = flow.start()
    flow.actor.id = flow.other_id
    assert flow.save().status_code == 404
    assert flow.client.get(f"/api/v1/sync/jobs/{job_id}").status_code == 403
    flow.actor.id = flow.user_id
    flow.work(job_id)


def test_upload_saves_pending_without_running_nlp(flow, monkeypatch):
    monkeypatch.setattr(routes_profile_publications, "extract_text_from_upload",
                        AsyncMock(return_value=ABSTRACT))
    response = flow.client.post(
        f"/api/v1/profile/publications/{flow.ids[0]}/abstract/upload",
        files={"file": ("synthetic.pdf", b"%PDF-synthetic", "application/pdf")},
    )
    assert response.status_code == 200
    assert response.json()["nlp_processed"] is False
    flow.publish.assert_not_called()
    flow.embedding.assert_not_awaited()


def test_retry_backoff_remains_active_then_same_job_completes(flow):
    assert flow.save().status_code == 200
    job_id = flow.start()
    flow.normalization.side_effect = ExternalServiceError("Synthetic timeout")
    with pytest.raises(Retry):
        flow.work(job_id)
    assert flow.job(job_id)["status"] == "queued"
    assert flow.client.get("/api/v1/sync/status").json()["active"] is True
    assert flow.save(1).status_code == 409
    flow.normalization.side_effect = None
    flow.work(job_id, retries=1)
    assert flow.job(job_id)["status"] == "succeeded"


def test_simultaneous_submissions_create_one_active_job(flow):
    assert flow.save().status_code == 200
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: flow.client.post("/api/v1/sync/me/nlp"), range(4)))
    assert sorted(response.status_code for response in responses) == [202, 409, 409, 409]
    job_id = next(response.json()["id"] for response in responses if response.status_code == 202)
    assert all(response.json()["error"]["details"]["job_id"] == job_id
               for response in responses if response.status_code == 409)
    flow.publish.assert_called_once()
    flow.work(job_id)


def test_simultaneous_save_and_submission_do_not_mark_old_input_as_new(flow):
    assert flow.save().status_code == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(flow.save, 0, ABSTRACT + "new content")
        starting = pool.submit(flow.client.post, "/api/v1/sync/me/nlp")
        saved, started = saving.result(), starting.result()
    assert saved.status_code in (200, 409)
    assert started.status_code == 202
    flow.work(started.json()["id"])
    expected = ABSTRACT + "new content" if saved.status_code == 200 else ABSTRACT
    flow.embedding.assert_awaited_once_with(expected)
    row = next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))
    assert row["abstract_text"] == expected and row["nlp_processed"] is True


def test_later_llm_batch_failure_rolls_back_earlier_batch(flow):
    async def extra_paper():
        async with flow.sessions() as session:
            paper = Publication(id=uuid4(), user_id=flow.user_id, doi=f"10.test/{uuid4()}",
                                title="Fourth paper", abstract_missing=False)
            session.add(paper)
            await session.flush()
            session.add(PublicationAbstract(publication_id=paper.id, abstract_text=ABSTRACT, source="manual"))
            await session.commit()
    asyncio.run(extra_paper())
    for index in range(3):
        assert flow.save(index).status_code == 200
    flow.extraction.return_value = [(f"phrase {index}", 0.9) for index in range(15)]
    flow.normalization.side_effect = [flow.normalization.return_value,
                                    ExternalServiceError("Second batch failed")]
    job_id = flow.start()
    with pytest.raises(ExternalServiceError):
        flow.work(job_id, retries=2)
    assert flow.normalization.await_count == 2
    assert flow.job(job_id)["status"] == "failed"
    assert flow.job(job_id)["abstracts_processed"] == 0
    assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]


def test_result_commit_failure_is_failed_instead_of_false_success(flow, monkeypatch):
    assert flow.save().status_code == 200
    commit = AsyncSession.commit

    async def fail_result_commit(session):
        if any(isinstance(row, SyncJob) and row.status.value == "succeeded"
               for row in session.dirty):
            raise RuntimeError("Synthetic result commit failure")
        await commit(session)

    monkeypatch.setattr(AsyncSession, "commit", fail_result_commit)
    job_id = flow.start()
    with pytest.raises(RuntimeError, match="result commit failure"):
        flow.work(job_id)
    assert flow.job(job_id)["status"] == "failed"
    assert flow.job(job_id)["abstracts_processed"] == 0
    assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]


def test_edit_openalex_abstract_preserves_manual_version_on_sync(flow):
    async def seed_openalex_abstract():
        async with flow.sessions() as session:
            publication = await session.get(Publication, flow.ids[0])
            publication.abstract_missing = False
            session.add(PublicationAbstract(publication_id=publication.id,
                        abstract_text=ABSTRACT, source="openalex"))
            await session.commit()
    asyncio.run(seed_openalex_abstract())
    assert flow.save(abstract=ABSTRACT + "corrected manually").status_code == 200
    flow.fetch.return_value = [{"doi": f"10.test/{flow.ids[0]}", "title": "External title",
                              "abstract_inverted_index": {"external": [0]}}]
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_awaited_once_with(ABSTRACT + "corrected manually")
    async def read_source():
        async with flow.sessions() as session:
            return (await session.execute(select(PublicationAbstract).where(
                PublicationAbstract.publication_id == flow.ids[0]))).scalar_one().source
    assert asyncio.run(read_source()) == "manual"


def test_sync_ingests_new_dois_but_processes_only_nonempty_abstracts(flow):
    doi_with = f"10.test/{uuid4()}"
    doi_without = f"10.test/{uuid4()}"
    flow.fetch.return_value = [
        {"doi": doi_with, "title": "New paper", "publication_year": 2026,
         "abstract_inverted_index": {"machine": [0], "learning": [1]}},
        {"doi": doi_without, "title": "No abstract", "publication_year": 2026},
    ]
    job_id = flow.start(nlp_only=False)
    flow.work(job_id)
    assert flow.job(job_id)["publications_added"] == 2
    assert flow.job(job_id)["abstracts_processed"] == 1
    flow.embedding.assert_awaited_once_with("machine learning")


def test_no_pending_input_finishes_without_any_model_calls(flow):
    job_id = flow.start()
    flow.work(job_id)
    result = flow.job(job_id)
    assert result["status"] == "no_new_data"
    assert result["abstracts_processed"] == result["abstracts_pending"] == 0
    flow.embedding.assert_not_awaited()
    flow.extraction.assert_not_awaited()
    flow.normalization.assert_not_awaited()
    flow.fetch.assert_not_awaited()


def test_intermediate_progress_is_queryable_before_results_commit(flow, monkeypatch):
    assert flow.save().status_code == 200
    job_id = flow.start()
    observed = []

    def observe(expected):
        result = flow.job(job_id)
        assert result["status"] == "running"
        assert result["progress_stage"] == expected
        assert result["abstracts_processed"] == 0
        assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
        observed.append(expected)

    async def embed(abstract):
        observe("processing_abstracts")
        return [1.0, 0.0]

    async def extract(abstract, *, top_k):
        observe("extracting_keywords")
        return [("machine learning", 0.9)]

    async def normalize(phrases, *, abstract):
        observe("normalizing_tags")
        return flow.normalization.return_value

    async def label_vectors(labels):
        observe("saving_results")
        return [[1.0, 0.0] for _ in labels]

    flow.embedding.side_effect = embed
    monkeypatch.setattr(harvest, "extract_keywords", extract)
    flow.normalization.side_effect = normalize
    monkeypatch.setattr(harvest, "embed_texts", label_vectors)
    flow.work(job_id)
    assert observed == ["processing_abstracts", "extracting_keywords", "normalizing_tags", "saving_results"]
    assert flow.job(job_id)["status"] == "succeeded"


def test_whitespace_only_input_is_rejected_without_saving(flow):
    assert flow.save(abstract=" " * 250).status_code == 422
    assert all(p["abstract_missing"] for p in flow.publications())
    flow.publish.assert_not_called()


def test_valid_empty_normalization_completes_and_is_not_repeated(flow):
    assert flow.save().status_code == 200
    flow.normalization.return_value = []
    first = flow.start()
    flow.work(first)
    assert flow.job(first)["tags_added"] == 0
    assert flow.job(first)["abstracts_processed"] == 1
    flow.embedding.reset_mock()
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_not_awaited()


def test_running_job_also_blocks_edits_and_second_update(flow):
    assert flow.save().status_code == 200
    job_id = flow.start()
    async def mark_running():
        async with flow.sessions() as session:
            row = await session.get(SyncJob, UUID(job_id))
            row.status = SyncJobStatus.RUNNING
            row.started_at = datetime.now(timezone.utc)
            await session.commit()
    # UUID is imported locally to keep all identifiers in HTTP assertions strings.
    from uuid import UUID
    asyncio.run(mark_running())
    assert flow.save(abstract=ABSTRACT + "change").status_code == 409
    assert flow.client.post("/api/v1/sync/me/nlp").status_code == 409
    # A duplicate delivery also cannot execute a currently running job again.
    flow.work(job_id)
    flow.embedding.assert_not_awaited()
    assert flow.job(job_id)["status"] == "running"


def test_permanent_provider_failure_is_terminal_without_retry(flow):
    assert flow.save().status_code == 200
    flow.normalization.side_effect = ExternalServiceError(
        "Synthetic invalid provider credentials", details={"status_code": 401})
    job_id = flow.start()
    with pytest.raises(ExternalServiceError):
        flow.work(job_id, retries=0)
    assert flow.job(job_id)["status"] == "failed"
    flow.embedding.reset_mock()
    flow.work(job_id)  # Failed terminal jobs require a new job, not redelivery.
    flow.embedding.assert_not_awaited()


def test_invalid_publication_evidence_fails_without_repeating_paid_work(flow):
    from app.services.llm_normalize import PublicationEvidenceError

    assert flow.save().status_code == 200
    flow.normalization.side_effect = PublicationEvidenceError(
        "LLM returned invalid publication evidence. The update was not saved.",
        details={"validation_stage": "source_phrases"})
    job_id = flow.start()
    with pytest.raises(PublicationEvidenceError):
        flow.work(job_id, retries=0)
    assert flow.job(job_id)["status"] == "failed"
    assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
    flow.normalization.assert_awaited_once()


def test_opt_in_profile_change_marks_pending_and_concurrency_keeps_completion(flow, monkeypatch):
    from app.core.config import get_settings
    from app.services.llm_normalize import publication_pipeline_version

    assert flow.save().status_code == 200
    first = flow.start()
    flow.work(first)
    assert flow.job(first)["status"] == "succeeded"
    assert next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
    cfg = get_settings()
    old_version = publication_pipeline_version()
    monkeypatch.setattr(cfg, "nlp_evidence_protocol", "indexed")
    monkeypatch.setattr(cfg, "nlp_llm_thinking", "low")
    monkeypatch.setattr(cfg, "nlp_llm_json_output", True)
    monkeypatch.setattr(cfg, "llm_provider", "deepseek")
    assert publication_pipeline_version() != old_version
    assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
    second = flow.start()
    flow.work(second)
    assert flow.job(second)["abstracts_processed"] == 1
    assert flow.job(second)["abstracts_pending"] == 0
    monkeypatch.setattr(cfg, "nlp_llm_concurrency", 8)
    assert next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]


def test_legacy_embeddings_and_user_tags_do_not_prove_abstract_completion(flow):
    async def legacy_data():
        async with flow.sessions() as session:
            publication = await session.get(Publication, flow.ids[0])
            publication.abstract_missing = False
            publication.embedding = [0.0, 1.0]
            session.add(PublicationAbstract(publication_id=publication.id,
                        abstract_text=ABSTRACT, source="openalex"))
            tag = ExpertiseTag(canonical_label=f"Legacy {flow.user_id}", embedding=[0.0, 1.0])
            session.add(tag)
            await session.flush()
            session.add(UserExpertiseTag(user_id=flow.user_id, tag_id=tag.id,
                        source="ai", validated=False))
            await session.commit()
    asyncio.run(legacy_data())
    assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
    first = flow.start(nlp_only=False)
    flow.work(first)
    assert flow.job(first)["abstracts_processed"] == 1
    flow.embedding.reset_mock()
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_not_awaited()


def test_nlp_only_does_not_require_orcid_or_fetch_external_data(flow):
    assert flow.save().status_code == 200
    async def remove_synthetic_orcid():
        async with flow.sessions() as session:
            profile = (await session.execute(select(OrcidProfile).where(
                OrcidProfile.user_id == flow.user_id))).scalar_one()
            await session.delete(profile)
            await session.commit()
    asyncio.run(remove_synthetic_orcid())
    job_id = flow.start()
    flow.work(job_id)
    assert flow.job(job_id)["status"] == "succeeded"
    flow.fetch.assert_not_awaited()


@pytest.mark.parametrize("filename,body", [("invalid.txt", b"unsupported"), ("broken.pdf", b"broken")])
def test_invalid_upload_is_not_saved_or_queued(flow, filename, body):
    response = flow.client.post(
        f"/api/v1/profile/publications/{flow.ids[0]}/abstract/upload",
        files={"file": (filename, body, "application/octet-stream")},
    )
    assert response.status_code == 422
    assert all(p["abstract_missing"] for p in flow.publications())
    flow.publish.assert_not_called()


@pytest.mark.skipif(os.getenv("RUN_NLP_REDIS") != "1", reason="Opt-in local Redis delivery check")
def test_real_redis_delivery_success_and_failure_are_observable(flow):
    """Real isolated queue + solo worker; deterministic models, real HTTP/DB."""
    from urllib.parse import urlparse
    if urlparse(get_settings().redis_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Only a local Redis broker is permitted.")
    queue = "test_nlp_" + uuid4().hex
    flow.publish.side_effect = lambda *args, **kwargs: flow.real_publish(
        *args, **kwargs, queue=queue)

    def await_terminal(job_id):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            result = flow.job(job_id)
            if result["status"] in ("succeeded", "failed", "no_new_data"):
                return result
            time.sleep(0.05)
        pytest.fail("Real worker did not persist terminal state within 20 seconds")

    try:
        with start_worker(sync_queue.celery_app, pool="solo", queues=[queue],
                          perform_ping_check=False, shutdown_timeout=10, loglevel="ERROR"):
            assert flow.save().status_code == 200
            succeeded = await_terminal(flow.start())
            assert succeeded["status"] == "succeeded"
            assert succeeded["abstracts_processed"] == 1
            assert flow.save(abstract=ABSTRACT + "changed").status_code == 200
            flow.normalization.side_effect = ExternalServiceError(
                "Synthetic permanent LLM failure", details={"status_code": 401})
            failed = await_terminal(flow.start())
            assert failed["status"] == "failed"
            assert "permanent LLM failure" in failed["error_message"]
            assert not next(p for p in flow.publications() if p["id"] == str(flow.ids[0]))["nlp_processed"]
    finally:
        # Delete only this test's uniquely named queue, never purge shared work.
        with sync_queue.celery_app.connection_for_write() as connection:
            connection.channel().queue_delete(queue)
