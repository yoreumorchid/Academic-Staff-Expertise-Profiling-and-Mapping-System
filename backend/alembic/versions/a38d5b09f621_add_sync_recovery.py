"""Persist sync recovery dispatch times and retry budgets.

Revision ID: a38d5b09f621
Revises: 0c6f38e2a941
"""
from alembic import op
import sqlalchemy as sa

revision = "a38d5b09f621"
down_revision = "0c6f38e2a941"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sync_jobs", sa.Column("dispatch_after", sa.DateTime(timezone=True)))
    for name in ("recovery_attempts", "external_retries"):
        op.add_column("sync_jobs", sa.Column(name, sa.Integer(), nullable=False, server_default="0"))
        op.alter_column("sync_jobs", name, server_default=None)


def downgrade():
    op.drop_column("sync_jobs", "external_retries")
    op.drop_column("sync_jobs", "recovery_attempts")
    op.drop_column("sync_jobs", "dispatch_after")
