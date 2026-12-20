"""Remove LLM self-scores from expertise and publication evidence.

Revision ID: e12c8b4a9f60
Revises: a38d5b09f621
"""
from alembic import op
import sqlalchemy as sa

revision = "e12c8b4a9f60"
down_revision = "a38d5b09f621"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("user_expertise_tags", "confidence")
    op.drop_column("publication_tag_evidence", "confidence")


def downgrade():
    # Removed self-scores cannot be reconstructed; restored columns use zero.
    for table in ("user_expertise_tags", "publication_tag_evidence"):
        op.add_column(table, sa.Column("confidence", sa.Float(), nullable=False, server_default="0"))
        op.alter_column(table, "confidence", server_default=None)
