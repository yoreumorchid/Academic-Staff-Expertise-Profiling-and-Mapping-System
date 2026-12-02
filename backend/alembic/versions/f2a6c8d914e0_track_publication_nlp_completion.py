"""Track per-abstract NLP completion and reuse sync jobs for supplementation.

Revision ID: f2a6c8d914e0
Revises: 91c7e4b2d5a0
"""
from alembic import op
import sqlalchemy as sa

revision = "f2a6c8d914e0"
down_revision = "91c7e4b2d5a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Legacy rows remain unverified: user-level tags cannot prove that an
    # individual abstract completed both embedding and tag generation.
    op.add_column("publication_abstracts", sa.Column(
        "nlp_processed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sync_jobs", sa.Column(
        "nlp_only", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("sync_jobs", "nlp_only", server_default=None)
    for name in ("abstracts_processed", "abstracts_pending"):
        op.add_column("sync_jobs", sa.Column(
            name, sa.Integer(), nullable=False, server_default="0"))
        op.alter_column("sync_jobs", name, server_default=None)


def downgrade() -> None:
    op.drop_column("sync_jobs", "abstracts_pending")
    op.drop_column("sync_jobs", "abstracts_processed")
    op.drop_column("sync_jobs", "nlp_only")
    op.drop_column("publication_abstracts", "nlp_processed_at")
