"""Create the initial tenant-scoped application schema.

Revision ID: 0001_initial_schema
Revises:
"""
from alembic import op

from app.db.models import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=op.get_bind())
    op.execute(
        """
        CREATE FUNCTION update_chunk_search_vector() RETURNS trigger AS $$
        BEGIN
            NEW.search_tsv :=
                to_tsvector('english', coalesce(NEW.content, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER document_chunks_search_vector_update
        BEFORE INSERT OR UPDATE OF content ON document_chunks
        FOR EACH ROW EXECUTE FUNCTION update_chunk_search_vector()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS document_chunks_search_vector_update ON document_chunks;"
    )
    op.execute("DROP FUNCTION IF EXISTS update_chunk_search_vector();")
    Base.metadata.drop_all(bind=op.get_bind())
