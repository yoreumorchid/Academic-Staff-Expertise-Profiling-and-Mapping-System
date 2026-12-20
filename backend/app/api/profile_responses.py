"""Response mappers shared by the profile route modules."""
from __future__ import annotations

from app.db.models import Publication, UserExpertiseTag
from app.schemas import ExpertiseTagOut, PublicationOut, PublicationTagOut, TagPublicationOut, UserExpertiseTagOut
from app.services.tag_evidence import nlp_is_current


def publication_to_out(publication: Publication, tags: list[PublicationTagOut] | None = None) -> PublicationOut:
    return PublicationOut(
        id=publication.id,
        doi=publication.doi,
        openalex_id=publication.openalex_id,
        title=publication.title,
        venue=publication.venue,
        publication_year=publication.publication_year,
        abstract_missing=publication.abstract_missing,
        nlp_processed=nlp_is_current(publication.abstract),
        tags=tags or [],
        abstract_text=(
            publication.abstract.abstract_text if publication.abstract else None
        ),
    )


def expertise_link_to_out(link: UserExpertiseTag, publications: list[TagPublicationOut] | None = None) -> UserExpertiseTagOut:
    return UserExpertiseTagOut(
        id=link.id,
        tag=ExpertiseTagOut.model_validate(link.tag),
        source=link.source,
        validated=link.validated,
        publications=publications or [],
    )
