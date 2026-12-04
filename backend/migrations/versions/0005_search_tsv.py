"""Rename the document chunk search vector column.

Revision ID: 0005_search_tsv
Revises: 0004_migrate_ready_status
"""
from alembic import op

revision = "0005_search_tsv"
down_revision = "0004_migrate_ready_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'document_chunks'
                  AND column_name = 'search_vector'
            ) AND NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'document_chunks'
                  AND column_name = 'search_tsv'
            ) THEN
                ALTER TABLE document_chunks RENAME COLUMN search_vector TO search_tsv;
            END IF;
        END
        $$;
        """
    )
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_search_vector")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_chunks_search_tsv "
        "ON document_chunks USING gin (search_tsv)"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION update_chunk_search_vector() RETURNS trigger AS $$
        BEGIN
            NEW.search_tsv :=
                to_tsvector('english', coalesce(NEW.content, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_search_tsv")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'document_chunks'
                  AND column_name = 'search_tsv'
            ) AND NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'document_chunks'
                  AND column_name = 'search_vector'
            ) THEN
                ALTER TABLE document_chunks RENAME COLUMN search_tsv TO search_vector;
            END IF;
        END
        $$;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_chunks_search_vector "
        "ON document_chunks USING gin (search_vector)"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION update_chunk_search_vector() RETURNS trigger AS $$
        BEGIN
            NEW.search_vector :=
                to_tsvector('english', coalesce(NEW.content, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
