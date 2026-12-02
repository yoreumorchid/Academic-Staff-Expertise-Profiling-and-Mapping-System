"""UC-9 publication listing and abstract-supplementation routes."""
from __future__ import annotations

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user
from app.api.profile_responses import publication_to_out
from app.core.config import get_settings
from app.db.models import Publication, User
from app.db.session import get_session
from app.schemas import PublicationOut, SupplementAbstractRequest
from app.services.document_extract import extract_text_from_upload
from app.services.harvest import HarvestService
from app.services.sync_queue import ensure_user_sync_inactive
from app.services.tag_evidence import load_tag_evidence
from app.services.upload_validation import read_upload_limited

router = APIRouter(tags=["profile"])


@router.get(
    "/publications",
    response_model=List[PublicationOut],
    summary="UC-9 — List harvested publications and flag missing abstracts.",
)
async def list_my_publications(
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> List[PublicationOut]:
    stmt = (
        select(Publication)
        .where(Publication.user_id == actor.id)
        .options(selectinload(Publication.abstract))
        .order_by(Publication.publication_year.desc().nullslast())
    )
    rows = (await session.execute(stmt)).scalars().all()
    evidence = await load_tag_evidence(session, actor.id, publication_ids=[row.id for row in rows])
    return [publication_to_out(row, evidence.publications.get(row.id)) for row in rows]


@router.post(
    "/publications/{publication_id}/abstract",
    response_model=PublicationOut,
    status_code=status.HTTP_200_OK,
    summary="UC-9 — Supplement a missing abstract via pasted text.",
)
async def supplement_abstract_text(
    publication_id: UUID,
    payload: SupplementAbstractRequest,
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> PublicationOut:
    publication = await HarvestService(session).supplement_abstract(
        actor.id, publication_id, payload.abstract_text
    )
    evidence = await load_tag_evidence(session, actor.id, publication_ids=[publication.id])
    return publication_to_out(publication, evidence.publications.get(publication.id))


@router.post(
    "/publications/{publication_id}/abstract/upload",
    response_model=PublicationOut,
    status_code=status.HTTP_200_OK,
    summary="UC-9 alt — Supplement a missing abstract via PDF/DOCX upload.",
)
async def supplement_abstract_file(
    publication_id: UUID,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> PublicationOut:
    await ensure_user_sync_inactive(session, actor.id)
    buffer = await read_upload_limited(
        file, get_settings().max_document_upload_bytes
    )
    text = await extract_text_from_upload(
        file.filename or "upload", buffer, file.content_type
    )
    publication = await HarvestService(session).supplement_abstract(actor.id, publication_id, text)
    evidence = await load_tag_evidence(session, actor.id, publication_ids=[publication.id])
    return publication_to_out(publication, evidence.publications.get(publication.id))
