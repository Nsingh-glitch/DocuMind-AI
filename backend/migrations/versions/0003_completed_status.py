"""Add a completed document status.

Revision ID: 0003_completed_status
Revises: 0002_document_indexing
"""
from alembic import op

revision = "0003_completed_status"
down_revision = "0002_document_indexing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE document_status ADD VALUE IF NOT EXISTS 'COMPLETED'")


def downgrade() -> None:
    # PostgreSQL does not support removing an enum label; the value is left unused.
    pass
