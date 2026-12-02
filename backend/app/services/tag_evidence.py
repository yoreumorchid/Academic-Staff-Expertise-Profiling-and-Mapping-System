"""Publication provenance, scoped to its owner and independent of profile review."""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from uuid import UUID

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import (
    ExpertiseTag, Publication, PublicationAbstract, PublicationTagEvidence, UserExpertiseTag,
)
from app.schemas import ExpertiseTagOut, PublicationTagOut, TagPublicationOut
from app.services.llm_normalize import PUBLICATION_NLP_VERSION, PublicationNLPResult


def abstract_fingerprint(text: str) -> str:
    return sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def nlp_is_current(abstract: PublicationAbstract | None) -> bool:
    return bool(abstract and abstract.nlp_processed_at
                and abstract.nlp_pipeline_version == PUBLICATION_NLP_VERSION)


@dataclass
class EvidenceMaps:
    publications: dict[UUID, list[PublicationTagOut]] = field(default_factory=dict)
    tags: dict[UUID, list[TagPublicationOut]] = field(default_factory=dict)


async def load_tag_evidence(
    session: AsyncSession, user_id: UUID, *, publication_ids: list[UUID] | None = None,
) -> EvidenceMaps:
    """One bounded-by-owner query supports both directions, without N+1 loads."""
    stmt = (
        select(PublicationTagEvidence, Publication, PublicationAbstract, ExpertiseTag, UserExpertiseTag.id)
        .join(Publication, Publication.id == PublicationTagEvidence.publication_id)
        .join(PublicationAbstract, PublicationAbstract.publication_id == Publication.id)
        .join(ExpertiseTag, ExpertiseTag.id == PublicationTagEvidence.tag_id)
        .outerjoin(UserExpertiseTag, and_(UserExpertiseTag.tag_id == ExpertiseTag.id,
                                        UserExpertiseTag.user_id == Publication.user_id))
        .where(Publication.user_id == user_id)
        .order_by(Publication.publication_year.desc().nullslast(), Publication.id, ExpertiseTag.canonical_label)
    )
    if publication_ids is not None:
        if not publication_ids:
            return EvidenceMaps()
        stmt = stmt.where(Publication.id.in_(publication_ids))
    result = EvidenceMaps()
    for evidence, publication, abstract, tag, link_id in (await session.execute(stmt)).all():
        current = (nlp_is_current(abstract)
                   and evidence.abstract_fingerprint == abstract_fingerprint(abstract.abstract_text))
        common = dict(source_phrases=evidence.source_phrases, excerpts=evidence.excerpts,
                      confidence=evidence.confidence, is_current=current)
        result.publications.setdefault(publication.id, []).append(PublicationTagOut(
            tag=ExpertiseTagOut.model_validate(tag), in_profile=link_id is not None, **common,
        ))
        result.tags.setdefault(tag.id, []).append(TagPublicationOut(
            id=publication.id, doi=publication.doi, title=publication.title,
            publication_year=publication.publication_year, **common,
        ))
    return result


async def replace_publication_evidence(
    session: AsyncSession, user_id: UUID, publications: list[Publication],
    results: list[PublicationNLPResult],
) -> None:
    """Replace only processed papers; retire only previously evidenced AI links.

    Caller commits results and completion together. Old/legacy tags without
    provenance, manual tags and validated links are never inferred away.
    """
    ids = [paper.id for paper in publications]
    old_tag_ids = set((await session.scalars(select(PublicationTagEvidence.tag_id)
                                           .where(PublicationTagEvidence.publication_id.in_(ids)))).all())
    await session.execute(delete(PublicationTagEvidence).where(
        PublicationTagEvidence.publication_id.in_(ids)))
    labels = {tag.canonical_label.strip().lower() for paper in results for tag in paper.tags}
    tags = (await session.scalars(select(ExpertiseTag).where(
        func.lower(ExpertiseTag.canonical_label).in_(labels))
        .order_by(ExpertiseTag.created_at, ExpertiseTag.id))).all() if labels else []
    by_label = {tag.canonical_label.lower(): tag for tag in tags}
    by_id = {paper.id: paper for paper in publications}
    settings = get_settings()
    metadata = dict(pipeline_version=PUBLICATION_NLP_VERSION,
                    scibert_model=settings.scibert_model, embedding_model=settings.embedding_model,
                    llm_provider=settings.llm_provider, llm_model=settings.llm_model,
                    temperature=settings.llm_temperature, keyword_top_k=15,
                    abstract_context_chars=4000, normalization_phrase_budget=50)
    for result in results:
        merged: dict[UUID, PublicationTagEvidence] = {}
        for payload in result.tags:
            tag = by_label[payload.canonical_label.strip().lower()]
            evidence = merged.get(tag.id)
            if evidence is None:
                evidence = PublicationTagEvidence(
                    publication_id=result.publication_id, tag_id=tag.id,
                    abstract_fingerprint=abstract_fingerprint(by_id[result.publication_id].abstract.abstract_text),
                    source_phrases=[], excerpts=[], confidence=0.0,
                    processing_metadata=metadata,
                )
                merged[tag.id] = evidence
            evidence.source_phrases = list(dict.fromkeys(evidence.source_phrases + payload.source_phrases))
            evidence.excerpts = list(dict.fromkeys(evidence.excerpts + [payload.evidence_excerpt]))
            evidence.confidence = max(evidence.confidence, payload.confidence)
        session.add_all(merged.values())
    await session.flush()
    if old_tag_ids:
        still_supported = select(PublicationTagEvidence.tag_id).join(Publication).where(
            Publication.user_id == user_id)
        await session.execute(delete(UserExpertiseTag).where(
            UserExpertiseTag.user_id == user_id,
            UserExpertiseTag.tag_id.in_(old_tag_ids),
            UserExpertiseTag.tag_id.not_in(still_supported),
            UserExpertiseTag.source == "ai", UserExpertiseTag.validated.is_(False),
        ))
    touched = old_tag_ids | {tag.id for tag in by_label.values()}
    if touched:
        # Keep the existing max-confidence interpretation, now over all known
        # supporting papers rather than whichever normalization batch came first.
        maximum = (select(func.max(PublicationTagEvidence.confidence)).join(Publication)
                   .where(Publication.user_id == user_id)
                   .where(PublicationTagEvidence.tag_id == UserExpertiseTag.tag_id)
                   .correlate(UserExpertiseTag).scalar_subquery())
        await session.execute(update(UserExpertiseTag).where(
            UserExpertiseTag.user_id == user_id, UserExpertiseTag.tag_id.in_(touched),
            UserExpertiseTag.source == "ai", UserExpertiseTag.validated.is_(False),
            maximum.is_not(None),
        ).values(confidence=maximum))
