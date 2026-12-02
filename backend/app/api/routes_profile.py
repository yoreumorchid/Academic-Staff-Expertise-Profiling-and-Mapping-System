"""UC-7 staff directory and comprehensive profile routes."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.profile_responses import expertise_link_to_out, publication_to_out
from app.api.dependencies import get_current_user
from app.core.exceptions import ForbiddenError, NotFoundError
from app.db.models import Publication, User, UserExpertiseTag, UserRole
from app.db.session import get_session
from app.schemas import (
    StaffDirectoryEntry,
    StaffDirectoryPage,
    StaffProfileDetail,
    StaffSearchQuery,
)
from app.services.staff_search import search_staff as search_staff_service
from app.services.tag_evidence import load_tag_evidence

router = APIRouter(prefix="/profile", tags=["profile"])


def _ordered_expertise_links(user: User) -> list[UserExpertiseTag]:
    """Put validated, high-confidence expertise first across every profile view."""
    return sorted(
        user.expertise_links,
        key=lambda link: (
            not link.validated,
            -link.confidence,
            link.tag.canonical_label.lower(),
        ),
    )


@router.get(
    "/staff",
    response_model=StaffDirectoryPage,
    summary="UC-7 — Faculty Administrator browses or searches staff profiles.",
)
async def search_staff(
    query: StaffSearchQuery = Depends(),
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> StaffDirectoryPage:
    if actor.role != UserRole.FACULTY_ADMINISTRATOR:
        raise ForbiddenError("Only administrators may browse the staff directory.")

    result = await search_staff_service(session, query)
    items = []
    for user in result.users:
        ordered_links = _ordered_expertise_links(user)
        items.append(
            StaffDirectoryEntry(
                id=user.id,
                full_name=user.full_name,
                email=user.email,
                department=user.department,
                phone_number=user.phone_number,
                tag_labels=[link.tag.canonical_label for link in ordered_links],
                has_exportable_data=bool(
                    user.expertise_links
                    or user.publications
                    or user.academic_background
                ),
            )
        )
    return StaffDirectoryPage(
        items=items,
        total=result.total,
        department_count=result.department_count,
        tagged_count=result.tagged_count,
        page=query.page,
        page_size=query.page_size,
        total_pages=(result.total + query.page_size - 1) // query.page_size,
    )


@router.get(
    "/staff/{user_id}",
    response_model=StaffProfileDetail,
    summary="UC-7 — Render the comprehensive staff expertise profile.",
)
async def get_staff_profile(
    user_id: UUID,
    session: AsyncSession = Depends(get_session),
    actor: User = Depends(get_current_user),
) -> StaffProfileDetail:
    if actor.role != UserRole.FACULTY_ADMINISTRATOR and actor.id != user_id:
        raise ForbiddenError("You may only view your own profile.")
    user = await _load_full_profile(session, user_id)
    ordered_links = _ordered_expertise_links(user)
    evidence = await load_tag_evidence(session, user_id)
    return StaffProfileDetail(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        department=user.department,
        phone_number=user.phone_number,
        tag_labels=[link.tag.canonical_label for link in ordered_links],
        publications=[publication_to_out(item, evidence.publications.get(item.id)) for item in user.publications],
        expertise=[expertise_link_to_out(link, evidence.tags.get(link.tag_id)) for link in ordered_links],
        has_exportable_data=bool(
            user.expertise_links or user.publications or user.academic_background
        ),
    )


async def _load_full_profile(session: AsyncSession, user_id: UUID) -> User:
    stmt = (
        select(User)
        .where(
            User.id == user_id,
            or_(User.role == UserRole.ACADEMIC_STAFF, User.is_dual_role.is_(True)),
        )
        .options(
            selectinload(User.expertise_links).selectinload(UserExpertiseTag.tag),
            selectinload(User.publications).selectinload(Publication.abstract),
            selectinload(User.academic_background),
        )
    )
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise NotFoundError("Academic staff profile not found.")
    return user
