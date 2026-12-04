"""Add document indexing and organization quota fields.

Revision ID: 0002_document_indexing
Revises: 0001_initial_schema
"""
from alembic import op

revision = "0002_document_indexing"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS "
        "max_documents INTEGER NOT NULL DEFAULT 100"
    )
    op.execute(
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS "
        "chunk_count INTEGER NOT NULL DEFAULT 0"
    )
    op.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS error_code VARCHAR(64)")
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS section_heading TEXT"
    )
    op.create_index(
        "uq_document_org_kb_checksum",
        "documents",
        ["organization_id", "knowledge_base_id", "checksum_sha256"],
        unique=True,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("uq_document_org_kb_checksum", table_name="documents")
    op.drop_column("document_chunks", "section_heading")
    op.drop_column("documents", "error_code")
    op.drop_column("documents", "chunk_count")
    op.drop_column("organizations", "max_documents")
