import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, ExternalConnection, KnowledgeBase
from app.services.integrations.google_drive import (
    GoogleDriveClient,
    GoogleDriveError,
    GoogleDriveFile,
    get_valid_access_token,
    parse_modified_time,
)
from app.services.integrations.sync import (
    get_external_document_versions,
    sync_external_document,
)

logger = logging.getLogger(__name__)


def _sync_item(file_id: str, title: str, details: dict[str, Any]) -> dict[str, Any]:
    return {"file_id": file_id, "title": title, **details}


async def _store_downloaded_file(
    db: AsyncSession,
    drive_file: GoogleDriveFile,
    *,
    connection: ExternalConnection,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    background_tasks: BackgroundTasks | None,
) -> tuple[str, dict[str, Any]]:
    return await sync_external_document(
        db,
        organization_id=connection.organization_id,
        knowledge_base=knowledge_base,
        user_id=user_id,
        provider="google_drive",
        resource_id=drive_file.id,
        filename=drive_file.filename,
        content_type=drive_file.content_type,
        content=drive_file.content,
        external_url=drive_file.web_view_link,
        last_modified=drive_file.modified_time,
        background_tasks=background_tasks,
    )


async def sync_google_drive_files(
    db: AsyncSession,
    drive: GoogleDriveClient,
    connection: ExternalConnection,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    file_ids: list[str],
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, list[dict[str, Any]]]:
    access_token = await get_valid_access_token(db, connection, client=drive)
    return await _sync_file_ids(
        db,
        drive,
        connection,
        knowledge_base,
        user_id,
        file_ids,
        access_token,
        background_tasks,
    )


async def resync_google_drive_files(
    db: AsyncSession,
    drive: GoogleDriveClient,
    connection: ExternalConnection,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, list[dict[str, Any]]]:
    access_token = await get_valid_access_token(db, connection, client=drive)
    documents_result = await db.scalars(
        select(Document)
        .where(
            Document.organization_id == connection.organization_id,
            Document.knowledge_base_id == knowledge_base.id,
            Document.external_provider == "google_drive",
            Document.is_latest_version.is_(True),
        )
        .order_by(Document.created_at.asc())
    )
    file_ids = [
        document.external_resource_id
        for document in documents_result.all()
        if document.external_resource_id
    ]
    return await _sync_file_ids(
        db,
        drive,
        connection,
        knowledge_base,
        user_id,
        file_ids,
        access_token,
        background_tasks,
    )


async def _sync_file_ids(
    db: AsyncSession,
    drive: GoogleDriveClient,
    connection: ExternalConnection,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    file_ids: list[str],
    access_token: str,
    background_tasks: BackgroundTasks | None,
) -> dict[str, list[dict[str, Any]]]:
    synced: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for file_id in file_ids:
        title = "Google Drive document"
        try:
            metadata = await drive.get_file_metadata(access_token, file_id)
            title = str(metadata.get("name") or title)
            modified_time = parse_modified_time(metadata)
            latest, _versions = await get_external_document_versions(
                db,
                organization_id=connection.organization_id,
                knowledge_base_id=knowledge_base.id,
                provider="google_drive",
                resource_id=file_id,
            )
            if latest and latest.external_last_modified == modified_time:
                skipped.append(
                    _sync_item(
                        file_id,
                        title,
                        {
                            "document_id": latest.id,
                            "version_number": latest.version_number,
                            "reason": "unchanged",
                        },
                    )
                )
                continue

            drive_file = await drive.download_file(
                access_token,
                file_id,
                metadata=metadata,
            )
            result_type, result_item = await _store_downloaded_file(
                db,
                drive_file,
                connection=connection,
                knowledge_base=knowledge_base,
                user_id=user_id,
                background_tasks=background_tasks,
            )
            item = _sync_item(file_id, drive_file.title, result_item)
            if result_type == "skipped":
                skipped.append(item)
            elif result_type == "failed":
                failed.append(item)
            else:
                synced.append(item)
        except Exception as error:
            await db.rollback()
            if isinstance(error, GoogleDriveError) and error.status_code in {401, 403}:
                connection.status = "error"
            logger.exception("Google Drive file %s failed to sync", file_id)
            failed.append(
                _sync_item(
                    file_id,
                    title,
                    {"reason": str(error) or "The file could not be imported"},
                )
            )

    connection.last_synced_at = datetime.now(timezone.utc)
    await db.commit()
    return {"synced": synced, "skipped": skipped, "failed": failed}
