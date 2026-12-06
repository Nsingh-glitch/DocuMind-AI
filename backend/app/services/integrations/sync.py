import asyncio
import hashlib
import logging
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import Document, DocumentStatus, KnowledgeBase
from app.services.storage import storage
from app.workers.tasks import process_document_task, run_document_indexing

logger = logging.getLogger(__name__)


async def get_external_document_versions(
    db: AsyncSession,
    *,
    organization_id: UUID,
    knowledge_base_id: UUID,
    provider: str,
    resource_id: str,
    lock: bool = False,
) -> tuple[Document | None, list[Document]]:
    statement = (
        select(Document)
        .where(
            Document.organization_id == organization_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.external_provider == provider,
            Document.external_resource_id == resource_id,
        )
        .order_by(Document.version_number.desc())
    )
    if lock:
        statement = statement.with_for_update()
    versions_result = await db.scalars(statement)
    versions = list(versions_result.all())
    latest = next(
        (document for document in versions if document.is_latest_version),
        versions[0] if versions else None,
    )
    return latest, versions


async def sync_external_document(
    db: AsyncSession,
    *,
    organization_id: UUID,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    provider: str,
    resource_id: str,
    filename: str,
    content_type: str,
    content: bytes,
    external_url: str | None,
    last_modified: datetime,
    background_tasks: BackgroundTasks | None,
) -> tuple[str, dict[str, object]]:
    latest, versions = await get_external_document_versions(
        db,
        organization_id=organization_id,
        knowledge_base_id=knowledge_base.id,
        provider=provider,
        resource_id=resource_id,
        lock=True,
    )
    if latest and latest.external_last_modified == last_modified:
        return "skipped", {
            "document_id": latest.id,
            "version_number": latest.version_number,
            "reason": "unchanged",
        }

    document_id = uuid4()
    object_key: str | None = None
    try:
        object_key = await storage.upload_bytes(
            organization_id,
            knowledge_base.id,
            document_id,
            filename,
            content,
            content_type,
        )
        if latest is not None:
            latest.is_latest_version = False
        document = Document(
            id=document_id,
            organization_id=organization_id,
            knowledge_base_id=knowledge_base.id,
            uploaded_by_id=user_id,
            filename=filename,
            content_type=content_type,
            object_key=object_key,
            size_bytes=len(content),
            checksum_sha256=hashlib.sha256(content).hexdigest(),
            status=DocumentStatus.UPLOADED,
            external_provider=provider,
            external_resource_id=resource_id,
            external_url=external_url,
            external_last_modified=last_modified,
            version_number=max(
                (version.version_number for version in versions),
                default=0,
            ) + 1,
            is_latest_version=True,
        )
        db.add(document)
        await db.commit()
    except Exception:
        await db.rollback()
        if object_key:
            try:
                await asyncio.to_thread(storage.delete, object_key)
            except Exception:
                logger.exception("Could not clean up failed external import %s", resource_id)
        raise

    try:
        if settings.task_execution_mode == "inline":
            if background_tasks is not None:
                background_tasks.add_task(run_document_indexing, str(document.id))
            else:
                await asyncio.to_thread(run_document_indexing, str(document.id))
        else:
            process_document_task.delay(str(document.id))
    except Exception as error:
        logger.exception("Could not enqueue external document %s", document.id)
        document.status = DocumentStatus.FAILED
        document.error_code = "QUEUE_UNAVAILABLE"
        document.error_message = str(error)[:4000]
        await db.commit()
        return "failed", {
            "document_id": document.id,
            "version_number": document.version_number,
            "reason": "The document was imported but could not be queued for indexing",
        }

    return "synced", {
        "document_id": document.id,
        "version_number": document.version_number,
    }
