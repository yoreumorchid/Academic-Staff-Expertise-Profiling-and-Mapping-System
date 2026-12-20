"""End-to-end expertise harvesting pipeline (UC-8 and UC-12).

This service orchestrates the full data flow specified in
instructions.md §3.1:

    ORCID -> OpenAlex -> SciBERT -> LLM normalization -> PostgreSQL

API routes and the quarterly scheduler create durable ``QUEUED`` rows;
Celery workers invoke this service to execute the actual pipeline.

All blocking model inference is dispatched through the per-service async
helpers (``embed_texts``, ``extract_keywords``, ``normalize_keywords``).
Failures bubble up as :class:`ExternalServiceError` (HTTP 503) or are
captured in the ``sync_jobs`` row when the harvest can be partially
completed.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from time import perf_counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, ExternalServiceError, NotFoundError, ValidationFailure
from app.db.models import (
    AccountStatus,
    ExpertiseTag,
    OrcidProfile,
    Publication,
    PublicationAbstract,
    SyncJob,
    SyncJobStatus,
    SyncTrigger,
    User,
    UserExpertiseTag,
    UserTagDismissal,
)
from app.services.embeddings import embed_texts
from app.services.embeddings import embed_texts as embed_abstract_texts
from app.services.expertise_tags import lock_expertise_labels
from app.services.external_apis import OpenAlexClient, OrcidClient
from app.services.llm_normalize import (
    PUBLICATION_NLP_VERSION, NormalizedTag, PublicationNLPInput, PublicationNLPResult,
    normalize_keywords, normalize_publication_batch, publication_batches, publication_pipeline_version,
)
from app.services.nlp_pipeline import extract_keywords
from app.services.tag_evidence import replace_publication_evidence
from app.services.sync_recovery import DISPATCH_GRACE, MAX_EXTERNAL_RETRIES, locked_sync_session

logger = logging.getLogger(__name__)


@contextmanager
def _timed_stage(job_id: UUID, stage: str, items: int = 0):
    started = perf_counter()
    succeeded = False
    try:
        yield
        succeeded = True
    finally:
        logger.info("sync_stage job_id=%s stage=%s seconds=%.3f items=%d succeeded=%s",
                    job_id, stage, perf_counter() - started, items, succeeded)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_doi(doi: str) -> str:
    """Return a lowercase bare DOI, stripping any URL prefix.

    OpenAlex returns full URLs (``https://doi.org/10.xxx``); ORCID returns
    bare strings (``10.xxx``). Normalising both sides prevents duplicate
    publication rows caused purely by formatting differences.
    """
    return (
        doi.strip()
        .lower()
        .removeprefix("https://doi.org/")
        .removeprefix("http://doi.org/")
        .removeprefix("doi:")
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class HarvestService:
    """Coordinates external data ingestion and tag generation."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._orcid = OrcidClient()
        self._openalex = OpenAlexClient()

    # ------------------------------------------------------------------ UC-12
    async def create_job(
        self, user_id: UUID, *, trigger: SyncTrigger, nlp_only: bool = False
    ) -> SyncJob:
        """Create a durable queued job, rejecting duplicate active jobs."""
        user = await self._load_sync_user(user_id)
        if not nlp_only and user.orcid_profile is None:
            raise NotFoundError(
                "This user does not have an ORCID identifier configured.",
                details={"user_id": str(user_id)},
            )

        active_stmt = (
            select(SyncJob)
            .where(SyncJob.user_id == user_id)
            .where(
                SyncJob.status.in_(
                    (SyncJobStatus.QUEUED, SyncJobStatus.RUNNING)
                )
            )
            .order_by(SyncJob.created_at.desc())
            .limit(1)
        )
        active_job: Optional[SyncJob] = (
            await self._session.execute(active_stmt)
        ).scalar_one_or_none()
        if active_job is not None:
            raise ConflictError(
                "This expertise profile is already being updated.",
                details={"job_id": str(active_job.id)},
            )

        job = SyncJob(
            user_id=user.id,
            trigger=trigger,
            status=SyncJobStatus.QUEUED,
            nlp_only=nlp_only,
            dispatch_after=datetime.now(timezone.utc) + DISPATCH_GRACE,
        )
        self._session.add(job)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError(
                "This expertise profile is already being updated."
            ) from exc
        await self._session.refresh(job)
        return job

    async def run_job(
        self, job_id: UUID, *, retry_external_errors: bool = False
    ) -> SyncJob:
        """Execute only while holding the job's database execution lock."""
        async with locked_sync_session(self._session, job_id) as locked:
            if locked is None:
                job = await self._session.get(SyncJob, job_id)
                if job is None:
                    raise NotFoundError("Sync job not found.")
                return job
            service = self if locked is self._session else HarvestService(locked)
            return await service._run_locked_job(job_id, retry_external_errors=retry_external_errors)

    async def _run_locked_job(
        self, job_id: UUID, *, retry_external_errors: bool = False
    ) -> SyncJob:
        """The caller must hold the execution lock for this entire attempt."""
        # Serialize delivery claims until RUNNING is committed. A plain get()
        # lets two workers both observe QUEUED and start the same pipeline.
        job = (await self._session.execute(
            select(SyncJob).where(SyncJob.id == job_id).with_for_update()
            .execution_options(populate_existing=True)
        )).scalar_one_or_none()
        if job is None:
            raise NotFoundError("Sync job not found.")
        if job.status in (
            SyncJobStatus.SUCCEEDED, SyncJobStatus.NO_NEW_DATA, SyncJobStatus.FAILED
        ):
            return job
        if job.status == SyncJobStatus.RUNNING:
            # Only the recovery scanner may requeue an orphan and charge its
            # persisted crash budget. Message age never proves worker death.
            return job

        job.status = SyncJobStatus.RUNNING
        job.progress_stage = "resolving_profile"
        job.started_at = datetime.now(timezone.utc)
        job.finished_at = None
        job.error_message = None
        await self._session.commit()

        _user_id_str = str(job.user_id)
        try:
            with _timed_stage(job.id, "load_profile"):
                user = await self._load_user(job.user_id)
            if not job.nlp_only and user.orcid_profile is None:
                raise NotFoundError("This user does not have an ORCID identifier configured.")
            if job.nlp_only:
                processed, tags_added = await self._process_pending_abstracts(
                    user, job.id
                )
                publications_added, no_new_data = 0, processed == 0
            else:
                with _timed_stage(job.id, "harvest_total"):
                    publications_added, tags_added, no_new_data = await self._harvest(
                        user, user.orcid_profile, job.id
                    )
            await self._set_progress(job.id, "finalizing")
            job.publications_added = publications_added
            job.tags_added = tags_added
            job.status = (
                SyncJobStatus.NO_NEW_DATA if no_new_data else SyncJobStatus.SUCCEEDED
            )
            job.progress_stage = "completed"
            job.finished_at = datetime.now(timezone.utc)
            if not job.nlp_only:
                user.orcid_profile.last_sync_at = job.finished_at
            # Results, completion markers and terminal status are one transaction.
            with _timed_stage(job.id, "commit_results"):
                await self._session.commit()
        except ExternalServiceError as exc:
            await self._session.rollback()
            job = await self._session.get(SyncJob, job_id)
            if retry_external_errors and exc.retryable and job.external_retries < MAX_EXTERNAL_RETRIES:
                # Keep the active-job invariant and UI guard during backoff.
                job.external_retries += 1
                job.status = SyncJobStatus.QUEUED
                job.progress_stage = "queued"
                job.finished_at = None
                job.error_message = None
                job.dispatch_after = (datetime.now(timezone.utc) + DISPATCH_GRACE
                                      + timedelta(seconds=30 * job.external_retries))
                await self._session.commit()
            else:
                await self._mark_failed(job_id, exc.message)
            raise
        except Exception as exc:  # noqa: BLE001
            await self._session.rollback()
            await self._mark_failed(
                job_id, "The profile update failed. Please retry the update."
            )
            logger.exception("Harvest pipeline failed for user %s", _user_id_str)
            raise

        return job

    async def run_for_user(
        self, user_id: UUID, *, trigger: SyncTrigger
    ) -> SyncJob:
        """Compatibility helper used by scripts: create then execute a job."""
        job = await self.create_job(user_id, trigger=trigger)
        return await self.run_job(job.id)

    async def _mark_failed(self, job_id: UUID, message: str) -> None:
        job = await self._session.get(SyncJob, job_id)
        if job is None:
            return
        job.status = SyncJobStatus.FAILED
        job.progress_stage = "failed"
        job.error_message = message[:4000]
        job.finished_at = datetime.now(timezone.utc)
        await self._session.commit()

    # ------------------------------------------------------------------ Helpers
    async def _set_progress(self, job_id: UUID, stage: str) -> None:
        """Publish progress without committing the pipeline transaction."""
        from app.db.session import SessionLocal

        async with SessionLocal() as progress_session:
            await progress_session.execute(
                update(SyncJob)
                .where(SyncJob.id == job_id)
                .values(progress_stage=stage)
            )
            await progress_session.commit()

    async def _load_sync_user(self, user_id: UUID) -> User:
        stmt = (
            select(User)
            .where(User.id == user_id)
            .options(selectinload(User.orcid_profile))
            # Serialize submissions without blocking on foreign-key KEY SHARE
            # locks held by a running pipeline's uncommitted publication inserts.
            .with_for_update(key_share=True)
        )
        user = (await self._session.execute(stmt)).scalar_one_or_none()
        if user is None:
            raise NotFoundError("User not found.")
        return user

    async def _load_user(self, user_id: UUID) -> User:
        stmt = (
            select(User)
            .where(User.id == user_id)
            .options(
                selectinload(User.orcid_profile),
                selectinload(User.publications).selectinload(Publication.abstract),
                selectinload(User.expertise_links).selectinload(
                    UserExpertiseTag.tag
                ),
            )
        )
        user = (await self._session.execute(stmt)).scalar_one_or_none()
        if user is None:
            raise NotFoundError("User not found.")
        return user

    async def _harvest(
        self, user: User, orcid: OrcidProfile, job_id: UUID
    ) -> Tuple[int, int, bool]:
        """Execute the UC-8 pipeline; returns (pub_added, tag_added, no_new)."""
        fetch_started = perf_counter()
        # Step 1: Resolve OpenAlex author ID from ORCID (cached after first sync).
        if not orcid.openalex_author_id:
            author_id = await self._openalex.fetch_author_by_orcid(orcid.orcid_id)
            if author_id:
                orcid.openalex_author_id = author_id
                await self._session.flush()
        else:
            author_id = orcid.openalex_author_id

        # Step 2: Fetch publication payloads.
        await self._set_progress(job_id, "fetching_publications")
        # Primary path: OpenAlex author works (comprehensive — picks up papers
        # the author didn't register on ORCID themselves).
        # Fallback: ORCID DOI list → individual OpenAlex DOI lookups.
        from app.core.config import get_settings

        max_pubs = get_settings().max_publications_per_sync

        payloads: Dict[str, Any]
        if author_id:
            works = await self._openalex.fetch_works_by_author(author_id)
            # Sort by publication_year descending so the most recent
            # publications are processed by the NLP pipeline first.
            # Missing year sorts to the bottom.
            works.sort(
                key=lambda w: (w.get("publication_year") or 0),
                reverse=True,
            )
            logger.info(
                "Author %s has %d total works; NLP will process at most %d",
                author_id,
                len(works),
                max_pubs,
            )
            payloads = {}
            for w in works:
                raw_doi = (w.get("doi") or "").strip()
                if not raw_doi:
                    continue
                # OpenAlex returns full URLs like "https://doi.org/10.xxx".
                doi_key = _normalize_doi(raw_doi)
                payloads[doi_key] = w
        else:
            # ORCID fallback: fetch DOIs then look up each one individually.
            dois = await self._orcid.fetch_doi_list(orcid.orcid_id)
            logger.info(
                "ORCID %s has %d DOIs; NLP will process at most %d",
                orcid.orcid_id,
                len(dois),
                max_pubs,
            )
            payloads = {}
            for doi in dois:
                doi_key = _normalize_doi(doi)
                try:
                    payloads[doi_key] = await self._openalex.fetch_work_by_doi(doi)
                except ExternalServiceError as exc:
                    logger.warning(
                        "OpenAlex lookup failed for %s: %s", doi, exc.message
                    )
                    payloads[doi_key] = {}

        logger.info("sync_stage job_id=%s stage=fetch_publications seconds=%.3f items=%d succeeded=True",
                    job_id, perf_counter() - fetch_started, len(payloads))
        persistence_started = perf_counter()
        existing_dois = {_normalize_doi(p.doi) for p in user.publications}
        new_items = {
            doi: payload for doi, payload in payloads.items()
            if doi not in existing_dois
        }
        # Store every new publication. The NLP limit applies only to pending
        # abstracts, which remain discoverable for the next sync when deferred.
        publications_added = 0
        # Track DOIs we've already flushed during this run to prevent
        # duplicate-key violations from payloads that share a DOI.
        _flushed_dois: set[str] = set()

        await self._set_progress(job_id, "processing_abstracts")
        for doi_key, payload in new_items.items():
            if doi_key in _flushed_dois:
                continue
            title = payload.get("title")
            year = payload.get("publication_year")
            openalex_id = (payload.get("id") or "").split("/")[-1] or None
            primary_location = payload.get("primary_location") or {}
            host_venue = payload.get("host_venue") or {}
            primary_source = primary_location.get("source") or {}
            venue = (
                host_venue.get("display_name")
                or primary_source.get("display_name")
            )
            abstract_text = self._openalex.reconstruct_abstract(
                payload.get("abstract_inverted_index")
            )

            publication = Publication(
                user_id=user.id,
                doi=doi_key,
                title=title,
                venue=venue,
                publication_year=year,
                openalex_id=openalex_id,
                abstract_missing=not bool(abstract_text),
            )
            self._session.add(publication)
            await self._session.flush()
            _flushed_dois.add(doi_key)
            publications_added += 1

            if abstract_text:
                self._session.add(
                    PublicationAbstract(
                        publication_id=publication.id,
                        abstract_text=abstract_text,
                        source="openalex",
                    )
                )

        await self._session.flush()

        logger.info("sync_stage job_id=%s stage=persist_publications seconds=%.3f items=%d succeeded=True",
                    job_id, perf_counter() - persistence_started, publications_added)
        processed, tags_added = await self._process_pending_abstracts(user, job_id)
        return publications_added, tags_added, publications_added == 0 and processed == 0

    async def _process_pending_abstracts(
        self, user: User, job_id: UUID
    ) -> Tuple[int, int]:
        """Commit completion only with embeddings and all NLP/tag batches."""
        from app.core.config import get_settings

        pending = (
            select(Publication)
            .join(Publication.abstract)
            .where(Publication.user_id == user.id)
            .where(or_(PublicationAbstract.nlp_processed_at.is_(None),
                       PublicationAbstract.nlp_pipeline_version.is_(None),
                       PublicationAbstract.nlp_pipeline_version != publication_pipeline_version()))
            .where(func.length(func.trim(PublicationAbstract.abstract_text)) > 0)
        )
        publications = (await self._session.execute(
            pending.options(selectinload(Publication.abstract))
            .order_by(Publication.publication_year.desc().nullslast(), Publication.id)
            .limit(get_settings().max_publications_per_sync)
        )).scalars().all()
        if publications:
            await self._set_progress(job_id, "processing_abstracts")
            with _timed_stage(job_id, "abstract_embeddings", len(publications)):
                vectors = await embed_abstract_texts([p.abstract.abstract_text for p in publications])
                if len(vectors) != len(publications) or any(not vector for vector in vectors):
                    raise ExternalServiceError("Publication embedding generation returned incomplete vectors.")
                for publication, vector in zip(publications, vectors):
                    publication.embedding = vector
            await self._set_progress(job_id, "extracting_keywords")
            with _timed_stage(job_id, "keyword_extraction", len(publications)):
                inputs = await self._extract_publication_candidates(publications)
            normalized = [PublicationNLPResult(publication_id=p.publication_id, tags=[])
                          for p in inputs if not p.phrases]
            if any(p.phrases for p in inputs):
                await self._set_progress(job_id, "normalizing_tags")
                with _timed_stage(job_id, "llm_normalization", len(publications)):
                    normalized.extend(await self._normalize_publications(inputs))
            await self._set_progress(job_id, "saving_results")
            with _timed_stage(job_id, "save_tags_and_evidence", len(publications)):
                tags_added = await self._persist_tags(user, [tag for p in normalized for tag in p.tags])
                await replace_publication_evidence(self._session, user.id, publications, normalized)
            for publication in publications:
                publication.abstract.nlp_processed_at = datetime.now(timezone.utc)
                publication.abstract.nlp_pipeline_version = publication_pipeline_version()
            await self._session.flush()
        else:
            tags_added = 0

        # A capped run must not imply the whole corpus is done.
        remaining = await self._session.scalar(
            select(func.count()).select_from(PublicationAbstract)
            .join(Publication)
            .where(Publication.user_id == user.id)
            .where(or_(PublicationAbstract.nlp_processed_at.is_(None),
                       PublicationAbstract.nlp_pipeline_version.is_(None),
                       PublicationAbstract.nlp_pipeline_version != publication_pipeline_version()))
            .where(func.length(func.trim(PublicationAbstract.abstract_text)) > 0)
        )
        job = await self._session.get(SyncJob, job_id)
        job.abstracts_processed = len(publications)
        job.abstracts_pending = remaining
        return len(publications), tags_added

    async def _extract_publication_candidates(
        self, publications: List[Publication],
    ) -> List[PublicationNLPInput]:
        inputs = []
        for publication in publications:
            text = publication.abstract.abstract_text
            keywords = await extract_keywords(text, top_k=15)
            inputs.append(PublicationNLPInput(
                publication_id=publication.id, abstract=text[:4000],
                phrases=list(dict.fromkeys(phrase for phrase, _ in keywords))[:15],
            ))
        return inputs

    async def _normalize_publications(
        self, papers: List[PublicationNLPInput],
    ) -> List[PublicationNLPResult]:
        """Pack whole papers and overlap a bounded wave of independent calls."""
        from app.core.config import get_settings

        results = []
        batches = publication_batches(papers)
        concurrency = get_settings().nlp_llm_concurrency
        for offset in range(0, len(batches), concurrency):
            # Finish the current wave before surfacing a failure: no background
            # calls survive a rollback, and later waves are never started after
            # an error. Preserve input ordering and the original exception type.
            wave = await asyncio.gather(*[
                normalize_publication_batch(group)
                for group in batches[offset:offset + concurrency]
            ], return_exceptions=True)
            for value in wave:
                if isinstance(value, BaseException):
                    raise value
            for value in wave:
                results.extend(value)
        return results

    async def _normalize_in_batches(
        self,
        phrases: List[str],
        abstracts: List[str],
        batch_size: int = 50,
    ) -> List[NormalizedTag]:
        """Legacy pooled evaluation path; production uses _normalize_publications.

        For prolific researchers (50+ abstracts → 200+ candidate phrases) a
        single LLM call risks truncation, timeouts, or unparseable JSON.
        Batching keeps each call small while still giving the LLM enough
        abstract context to make accurate domain decisions.
        """
        from app.services.llm_normalize import NormalizedTag

        # Use a rotating window of abstracts as context: chunk N of the
        # phrase list gets abstracts[N*5 : N*5+10] for variety.
        all_tags: List[NormalizedTag] = []
        seen_labels: set[str] = set()
        for batch_idx in range(0, len(phrases), batch_size):
            chunk = phrases[batch_idx : batch_idx + batch_size]
            ctx_start = (batch_idx // batch_size) * 5
            ctx = "\n\n".join(abstracts[ctx_start : ctx_start + 10]) or "\n\n".join(
                abstracts[:10]
            )
            batch_tags = await normalize_keywords(chunk, abstract=ctx)
            for tag in batch_tags:
                key = tag.canonical_label.strip().lower()
                if key and key not in seen_labels:
                    seen_labels.add(key)
                    all_tags.append(tag)
        return all_tags

    async def _extract_candidate_phrases(self, abstracts: List[str]) -> List[str]:
        """Run SciBERT on every abstract and merge the keyword sets."""
        merged: Dict[str, float] = {}
        for abstract in abstracts:
            keywords = await extract_keywords(abstract, top_k=15)
            for phrase, score in keywords:
                merged[phrase] = max(merged.get(phrase, 0.0), score)
        # Sort by score; let downstream batching control LLM prompt size.
        # For 100-abstract corpora this is typically ~200–400 unique phrases.
        ordered = sorted(merged.items(), key=lambda kv: kv[1], reverse=True)
        return [phrase for phrase, _ in ordered[:300]]

    async def _persist_tags(
        self, user: User, tags: Iterable[NormalizedTag]
    ) -> int:
        """Upsert canonical tags and attach them to the user."""
        tags = list(tags)
        labels = [t.canonical_label.strip() for t in tags if t.canonical_label.strip()]
        if not labels:
            return 0

        await lock_expertise_labels(self._session, labels)
        existing_stmt = select(ExpertiseTag).where(
            func.lower(ExpertiseTag.canonical_label).in_([label.lower() for label in labels])
        ).order_by(ExpertiseTag.created_at, ExpertiseTag.id)
        existing_rows = (await self._session.execute(existing_stmt)).scalars().all()
        existing_map: Dict[str, ExpertiseTag] = {
            row.canonical_label.lower(): row for row in existing_rows
        }

        # Create missing canonical tags and assign embeddings in one batch.
        to_embed: List[str] = []
        new_tags_by_label: Dict[str, ExpertiseTag] = {}
        for tag_payload in tags:
            label = tag_payload.canonical_label.strip()
            key = label.lower()
            if not label or key in existing_map or key in new_tags_by_label:
                continue
            tag = ExpertiseTag(
                canonical_label=label,
                parent_label=(tag_payload.parent_label or "").strip() or None,
                domain=tag_payload.domain,
            )
            self._session.add(tag)
            new_tags_by_label[key] = tag
            to_embed.append(label)

        if to_embed:
            vectors = await embed_texts(to_embed)
            if len(vectors) != len(to_embed) or any(not vector for vector in vectors):
                raise ExternalServiceError("Expertise embedding generation returned incomplete vectors.")
            for label, vector in zip(to_embed, vectors):
                new_tags_by_label[label.lower()].embedding = vector
        await self._session.flush()

        # Attach to user (avoid duplicate links).
        link_stmt = select(UserExpertiseTag).where(
            UserExpertiseTag.user_id == user.id
        )
        existing_links = {
            link.tag_id for link in (await self._session.execute(link_stmt)).scalars()
        }
        dismissed = set((await self._session.scalars(select(UserTagDismissal.tag_id).where(
            UserTagDismissal.user_id == user.id))).all())

        added = 0
        for tag_payload in tags:
            label = tag_payload.canonical_label.strip()
            tag = existing_map.get(label.lower()) or new_tags_by_label.get(label.lower())
            if tag is None or tag.id in existing_links or tag.id in dismissed:
                continue
            self._session.add(
                UserExpertiseTag(
                    user_id=user.id,
                    tag_id=tag.id,
                    source="ai",
                    validated=False,
                )
            )
            existing_links.add(tag.id)
            added += 1
        await self._session.flush()
        return added

    # ------------------------------------------------------------------ UC-9
    async def supplement_abstract(
        self, user_id: UUID, publication_id: UUID, text: str
    ) -> Publication:
        """Save input without expensive NLP; batch updates consume pending rows."""
        from app.services.sync_queue import ensure_user_sync_inactive

        await ensure_user_sync_inactive(self._session, user_id)
        publication = (await self._session.execute(
            select(Publication).where(Publication.id == publication_id)
            .where(Publication.user_id == user_id)
            .options(selectinload(Publication.abstract))
        )).scalar_one_or_none()
        if publication is None:
            raise NotFoundError("Publication not found.")
        if len(text.strip()) < 200:
            raise ValidationFailure("Provide a more comprehensive abstract (minimum 200 characters).")
        previous_text = publication.abstract.abstract_text if publication.abstract else ""
        changed = " ".join(previous_text.split()) != " ".join(text.split())
        if publication.abstract is None:
            publication.abstract = PublicationAbstract(publication_id=publication.id)
        publication.abstract.abstract_text = text
        publication.abstract.source = "manual"
        publication.abstract.supplemented_by_user_id = user_id
        publication.abstract_missing = False
        if changed:
            publication.abstract.nlp_processed_at = None
            publication.abstract.nlp_pipeline_version = None
            publication.embedding = None
        await self._session.commit()
        return publication


# ---------------------------------------------------------------------------
# Quarterly auto-sync helper (UC-12 alt flow)
# ---------------------------------------------------------------------------


async def list_users_for_quarterly_sync(session: AsyncSession) -> List[User]:
    """Return every Active user that owns an ORCID profile."""
    stmt = (
        select(User)
        .join(OrcidProfile, OrcidProfile.user_id == User.id)
        .where(User.status == AccountStatus.ACTIVE)
        .options(selectinload(User.orcid_profile))
    )
    return list((await session.execute(stmt)).scalars().all())
