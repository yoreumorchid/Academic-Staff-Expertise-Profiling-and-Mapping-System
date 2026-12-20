"""UC-11 expertise-tag review and refinement routes."""
from __future__ import annotations

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user
from app.api.profile_responses import expertise_link_to_out
from app.core.exceptions import ValidationFailure
from app.db.models import ExpertiseTag, User, UserExpertiseTag, UserTagDismissal
from app.db.session import get_session
from app.schemas import RefineTagsRequest, UserExpertiseTagOut
from app.services.embeddings import embed_texts
from app.services.expertise_tags import lock_expertise_labels
from app.services.sync_queue import ensure_user_sync_inactive
from app.services.tag_evidence import load_tag_evidence

router = APIRouter(tags=["profile"])


@router.get(
    "/expertise",
    response_model=List[UserExpertiseTagOut],
    summary="UC-11 — List the actor's AI-generated expertise tags.",
)
async def list_expertise(
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> List[UserExpertiseTagOut]:
    stmt = (
        select(UserExpertiseTag)
        .where(UserExpertiseTag.user_id == actor.id)
        .options(selectinload(UserExpertiseTag.tag))
        .join(UserExpertiseTag.tag)
        .order_by(UserExpertiseTag.validated.desc(), func.lower(ExpertiseTag.canonical_label), UserExpertiseTag.id)
    )
    rows = (await session.execute(stmt)).scalars().all()
    evidence = await load_tag_evidence(session, actor.id)
    return [expertise_link_to_out(link, evidence.tags.get(link.tag_id)) for link in rows]


@router.post(
    "/expertise/refine",
    response_model=List[UserExpertiseTagOut],
    summary="UC-11 — Validate, remove, or add expertise tags.",
)
async def refine_expertise(
    payload: RefineTagsRequest,
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> List[UserExpertiseTagOut]:
    await ensure_user_sync_inactive(session, actor.id)

    if payload.remove_tag_ids:
        stmt = (
            select(UserExpertiseTag)
            .where(UserExpertiseTag.user_id == actor.id)
            .where(UserExpertiseTag.tag_id.in_(payload.remove_tag_ids))
        )
        for link in (await session.execute(stmt)).scalars().all():
            await session.execute(insert(UserTagDismissal).values(
                user_id=actor.id, tag_id=link.tag_id,
            ).on_conflict_do_nothing(constraint="uq_user_tag_dismissal"))
            await session.delete(link)

    if payload.validate_tag_ids:
        stmt = (
            select(UserExpertiseTag)
            .where(UserExpertiseTag.user_id == actor.id)
            .where(UserExpertiseTag.tag_id.in_(payload.validate_tag_ids))
        )
        for link in (await session.execute(stmt)).scalars().all():
            link.validated = True
            link.source = "user_validated"

    added_labels = [label.strip() for label in payload.add_labels if label.strip()]
    if added_labels:
        await _add_custom_tags(session, actor.id, added_labels)

    # Validate the resulting state before making any edits durable.
    await session.flush()

    remaining_stmt = (
        select(UserExpertiseTag)
        .where(UserExpertiseTag.user_id == actor.id)
        .options(selectinload(UserExpertiseTag.tag))
    )
    remaining = (await session.execute(remaining_stmt)).scalars().all()
    if not remaining:
        raise ValidationFailure(
            "A profile requires at least one expertise tag for institutional "
            "visibility. Add or restore a tag before saving.",
        )
    await session.commit()
    evidence = await load_tag_evidence(session, actor.id)
    return [expertise_link_to_out(link, evidence.tags.get(link.tag_id)) for link in remaining]


async def _add_custom_tags(
    session: AsyncSession, user_id: UUID, labels: List[str]
) -> None:
    await lock_expertise_labels(session, labels)
    existing_stmt = select(ExpertiseTag).where(
        func.lower(ExpertiseTag.canonical_label).in_([label.lower() for label in labels])
    )
    existing = {
        row.canonical_label.lower(): row
        for row in (await session.execute(existing_stmt)).scalars().all()
    }
    labels = list({label.lower(): label for label in labels}.values())
    labels_to_embed = [label for label in labels if label.lower() not in existing]
    new_tags: dict[str, ExpertiseTag] = {}
    for label in labels_to_embed:
        tag = ExpertiseTag(canonical_label=label)
        session.add(tag)
        new_tags[label.lower()] = tag

    if labels_to_embed:
        vectors = await embed_texts(labels_to_embed)
        if len(vectors) != len(labels_to_embed) or any(not vector for vector in vectors):
            from app.core.exceptions import ExternalServiceError
            raise ExternalServiceError("Custom tag embedding returned incomplete vectors.")
        for label, vector in zip(labels_to_embed, vectors):
            new_tags[label.lower()].embedding = vector
    await session.flush()

    link_stmt = select(UserExpertiseTag).where(
        UserExpertiseTag.user_id == user_id
    )
    owned = {row.tag_id: row for row in (await session.execute(link_stmt)).scalars().all()}

    for label in labels:
        tag = existing.get(label.lower()) or new_tags.get(label.lower())
        if tag is None:
            continue
        await session.execute(delete(UserTagDismissal).where(
            UserTagDismissal.user_id == user_id, UserTagDismissal.tag_id == tag.id))
        if tag.id in owned:
            owned[tag.id].source = "user_added"
            owned[tag.id].validated = True
            continue
        session.add(
            UserExpertiseTag(
                user_id=user_id,
                tag_id=tag.id,
                source="user_added",
                validated=True,
            )
        )
