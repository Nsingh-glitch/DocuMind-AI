"""Add user avatar selection.

Revision ID: 0008_user_avatar
Revises: 0007_external_integrations
"""
from alembic import op

revision = "0008_user_avatar"
down_revision = "0007_external_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_id VARCHAR(32)")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS avatar_id")
