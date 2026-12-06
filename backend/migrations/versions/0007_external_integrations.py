"""Add external integrations and document source versions.

Revision ID: 0007_external_integrations
Revises: 0006_kb_insights
"""
from alembic import op

revision = "0007_external_integrations"
down_revision = "0006_kb_insights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS external_connections (
            id UUID NOT NULL PRIMARY KEY,
            organization_id UUID NOT NULL,
            created_by_user_id UUID NOT NULL,
            provider VARCHAR(32) NOT NULL,
            status VARCHAR(32) NOT NULL,
            account_label VARCHAR(255),
            encrypted_access_token TEXT,
            encrypted_refresh_token TEXT,
            token_expires_at TIMESTAMP WITH TIME ZONE,
            provider_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            last_synced_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            CONSTRAINT ck_external_connection_provider
                CHECK (provider IN ('notion', 'google_drive')),
            CONSTRAINT ck_external_connection_status
                CHECK (status IN ('connected', 'disconnected', 'error')),
            CONSTRAINT uq_external_connection_org_provider
                UNIQUE (organization_id, provider),
            CONSTRAINT fk_external_connection_organization
                FOREIGN KEY (organization_id)
                REFERENCES organizations (id) ON DELETE CASCADE,
            CONSTRAINT fk_external_connection_created_by
                FOREIGN KEY (created_by_user_id)
                REFERENCES users (id) ON DELETE RESTRICT
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_external_connections_organization_id "
        "ON external_connections (organization_id)"
    )

    op.execute(
        """
        ALTER TABLE documents
            ADD COLUMN IF NOT EXISTS external_provider VARCHAR(32),
            ADD COLUMN IF NOT EXISTS external_resource_id VARCHAR(255),
            ADD COLUMN IF NOT EXISTS external_url TEXT,
            ADD COLUMN IF NOT EXISTS external_last_modified TIMESTAMP WITH TIME ZONE,
            ADD COLUMN IF NOT EXISTS version_number INTEGER NOT NULL DEFAULT 1,
            ADD COLUMN IF NOT EXISTS is_latest_version BOOLEAN NOT NULL DEFAULT TRUE
        """
    )
    op.execute("DROP INDEX IF EXISTS uq_document_org_kb_checksum")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_document_org_kb_checksum
        ON documents (organization_id, knowledge_base_id, checksum_sha256)
        WHERE external_provider IS NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_documents_external_source
        ON documents (
            organization_id,
            knowledge_base_id,
            external_provider,
            external_resource_id
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_external_version
        ON documents (
            organization_id,
            knowledge_base_id,
            external_provider,
            external_resource_id,
            version_number
        )
        WHERE external_provider IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_external_latest
        ON documents (
            organization_id,
            knowledge_base_id,
            external_provider,
            external_resource_id
        )
        WHERE external_provider IS NOT NULL AND is_latest_version
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_documents_external_latest")
    op.execute("DROP INDEX IF EXISTS uq_documents_external_version")
    op.execute("DROP INDEX IF EXISTS ix_documents_external_source")
    op.execute("DROP INDEX IF EXISTS uq_document_org_kb_checksum")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_document_org_kb_checksum
        ON documents (organization_id, knowledge_base_id, checksum_sha256)
        """
    )
    op.execute(
        """
        ALTER TABLE documents
            DROP COLUMN IF EXISTS is_latest_version,
            DROP COLUMN IF EXISTS version_number,
            DROP COLUMN IF EXISTS external_last_modified,
            DROP COLUMN IF EXISTS external_url,
            DROP COLUMN IF EXISTS external_resource_id,
            DROP COLUMN IF EXISTS external_provider
        """
    )
    op.execute("DROP TABLE IF EXISTS external_connections")
