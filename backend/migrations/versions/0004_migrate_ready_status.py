"""Migrate indexed documents from ready to completed.

Revision ID: 0004_migrate_ready_status
Revises: 0003_completed_status
"""
from alembic import op

revision = "0004_migrate_ready_status"
down_revision = "0003_completed_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE documents SET status = 'COMPLETED' WHERE status = 'READY'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE documents SET status = 'READY' WHERE status = 'COMPLETED'"
    )
