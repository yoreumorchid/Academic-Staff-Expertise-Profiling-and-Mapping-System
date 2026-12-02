"""Persist publication-specific evidence and explicit tag dismissals.

Revision ID: 0c6f38e2a941
Revises: f2a6c8d914e0
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0c6f38e2a941"
down_revision = "f2a6c8d914e0"
branch_labels = None
depends_on = None


def _identity_columns():
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade():
    # Preserve old completion dates. Missing version means evidence has not yet
    # been collected; subsequent bounded updates catch up without inventing it.
    op.add_column("publication_abstracts", sa.Column("nlp_pipeline_version", sa.String(64)))
    op.create_table(
        "publication_tag_evidence", *_identity_columns(),
        sa.Column("publication_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("expertise_tags.id", ondelete="CASCADE"), nullable=False),
        sa.Column("abstract_fingerprint", sa.String(64), nullable=False),
        sa.Column("source_phrases", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("excerpts", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("processing_metadata", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("publication_id", "tag_id", name="uq_publication_tag_evidence"),
    )
    op.create_index("ix_publication_tag_evidence_tag_id", "publication_tag_evidence", ["tag_id"])
    op.create_table(
        "user_tag_dismissals", *_identity_columns(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("expertise_tags.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("user_id", "tag_id", name="uq_user_tag_dismissal"),
    )


def downgrade():
    op.drop_table("user_tag_dismissals")
    op.drop_table("publication_tag_evidence")
    op.drop_column("publication_abstracts", "nlp_pipeline_version")
