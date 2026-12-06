"""Add cached knowledge-base insights.

Revision ID: 0006_kb_insights
Revises: 0005_search_tsv
"""
from alembic import op

revision = "0006_kb_insights"
down_revision = "0005_search_tsv"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_insights (
            id UUID NOT NULL PRIMARY KEY,
            knowledge_base_id UUID NOT NULL,
            organization_id UUID NOT NULL,
            summary TEXT NOT NULL,
            topics JSONB NOT NULL,
            faqs JSONB NOT NULL,
            document_count_snapshot INTEGER NOT NULL,
            latest_document_updated_at_snapshot TIMESTAMP WITH TIME ZONE,
            generated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            CONSTRAINT uq_kb_insights_knowledge_base_id
                UNIQUE (knowledge_base_id),
            CONSTRAINT fk_kb_insights_knowledge_base
                FOREIGN KEY (knowledge_base_id)
                REFERENCES knowledge_bases (id) ON DELETE CASCADE,
            CONSTRAINT fk_kb_insights_organization
                FOREIGN KEY (organization_id)
                REFERENCES organizations (id) ON DELETE CASCADE
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_kb_insights_organization_id "
        "ON kb_insights (organization_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS kb_insights")
