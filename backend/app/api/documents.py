import asyncio
import hashlib
import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentMembership, CurrentUser, DatabaseSession
from app.core.config import settings
from app.db.models import Document, DocumentStatus, KnowledgeBase, Organization
from app.schemas import DocumentRead, DocumentStatusRead, DocumentUploadAccepted
from app.services.storage import storage
from app.workers.tasks import process_document_task, run_document_indexing

logger = logging.getLogger(__name__)
router = APIRouter()

_SUPPORTED_EXTENSIONS = {".pdf", ".docx"}
_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_PRESIGNED_URL_EXPIRY_SECONDS = 900


async def _remove_objects(object_keys: list[str]) -> None:
    for object_key in object_keys:
        try:
            await asyncio.to_thread(storage.delete, object_key)
        except Exception:
            logger.exception("Could not clean up uploaded object %s", object_key)


@router.post(
    "/upload",
    response_model=DocumentUploadAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_documents(
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
    background_tasks: BackgroundTasks,
    knowledge_base_id: UUID = Form(...),
    files: list[UploadFile] = File(...),
) -> DocumentUploadAccepted:
    if not files:
        raise HTTPException(status_code=422, detail="At least one file is required")
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.organization_id == membership.organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    prepared: list[tuple[UploadFile, str, int, str]] = []
    seen_checksums: set[str] = set()
    for upload in files:
        filename = upload.filename or ""
        extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension not in _SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=415,
                detail=f"Unsupported file format for {filename or 'unnamed file'}; upload PDF or DOCX",
            )
        content = await upload.read(settings.max_upload_size_bytes + 1)
        if not content:
            raise HTTPException(status_code=422, detail=f"{filename} is empty")
        if len(content) > settings.max_upload_size_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{filename} exceeds the {settings.max_upload_size_bytes}-byte upload limit",
            )
        if extension == ".pdf" and not content.lstrip().startswith(b"%PDF-"):
            raise HTTPException(status_code=415, detail=f"{filename} is not a valid PDF file")
        if extension == ".docx" and not content.startswith(b"PK"):
            raise HTTPException(status_code=415, detail=f"{filename} is not a valid DOCX file")
        checksum = hashlib.sha256(content).hexdigest()
        if checksum in seen_checksums:
            raise HTTPException(
                status_code=409,
                detail=f"The upload contains duplicate content: {filename}",
            )
        seen_checksums.add(checksum)
        await upload.seek(0)
        prepared.append(
            (upload, _CONTENT_TYPES[extension], len(content), checksum)
        )

    duplicates = await db.scalar(
        select(Document.id).where(
            Document.organization_id == membership.organization_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.checksum_sha256.in_(seen_checksums),
        )
    )
    if duplicates is not None:
        raise HTTPException(
            status_code=409,
            detail="A document with matching content already exists in this knowledge base",
        )

    organization = await db.scalar(
        select(Organization)
        .where(Organization.id == membership.organization_id)
        .with_for_update()
    )
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    existing_count = await db.scalar(
        select(func.count(Document.id)).where(
            Document.organization_id == membership.organization_id
        )
    )
    if (existing_count or 0) + len(prepared) > organization.max_documents:
        raise HTTPException(
            status_code=409,
            detail=f"Organization document limit of {organization.max_documents} would be exceeded",
        )

    created: list[Document] = []
    uploaded_keys: list[str] = []
    try:
        for upload, content_type, size_bytes, checksum in prepared:
            document_id = uuid4()
            object_key = await storage.upload(
                membership.organization_id,
                knowledge_base_id,
                document_id,
                upload,
            )
            uploaded_keys.append(object_key)
            document = Document(
                id=document_id,
                organization_id=membership.organization_id,
                knowledge_base_id=knowledge_base_id,
                uploaded_by_id=user.id,
                filename=upload.filename or "document",
                content_type=content_type,
                object_key=object_key,
                size_bytes=size_bytes,
                checksum_sha256=checksum,
                status=DocumentStatus.UPLOADED,
                version_number=1,
                is_latest_version=True,
            )
            db.add(document)
            created.append(document)
        await db.commit()
        for document in created:
            await db.refresh(document)
    except IntegrityError as exc:
        await db.rollback()
        await _remove_objects(uploaded_keys)
        raise HTTPException(
            status_code=409,
            detail="A matching document was uploaded concurrently",
        ) from exc
    except Exception:
        await db.rollback()
        await _remove_objects(uploaded_keys)
        raise

    if settings.task_execution_mode == "inline":
        for document in created:
            background_tasks.add_task(run_document_indexing, str(document.id))
    else:
        try:
            for document in created:
                process_document_task.delay(str(document.id))
        except Exception as exc:
            logger.exception("Could not enqueue document processing")
            for document in created:
                await db.delete(document)
            await db.commit()
            await _remove_objects(uploaded_keys)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document processing queue is unavailable; uploaded files were rolled back",
            ) from exc

    return DocumentUploadAccepted(documents=created)


@router.get("", response_model=list[DocumentRead])
async def list_documents(
    db: DatabaseSession,
    membership: CurrentMembership,
    knowledge_base_id: UUID | None = None,
) -> list[Document]:
    statement = select(Document).where(
        Document.organization_id == membership.organization_id
    )
    if knowledge_base_id is not None:
        statement = statement.where(Document.knowledge_base_id == knowledge_base_id)
    result = await db.scalars(statement.order_by(Document.created_at.desc()))
    return list(result.all())


async def _get_document(
    document_id: UUID,
    organization_id: UUID,
    db: DatabaseSession,
) -> Document:
    document = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == organization_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> Document:
    return await _get_document(document_id, membership.organization_id, db)


@router.get("/{document_id}/status", response_model=DocumentStatusRead)
async def get_document_status(
    document_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> Document:
    return await _get_document(document_id, membership.organization_id, db)


@router.get("/{document_id}/download")
async def get_document_download(
    document_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> dict[str, str | int]:
    document = await _get_document(document_id, membership.organization_id, db)
    url = await asyncio.to_thread(
        storage.create_presigned_url,
        document.object_key,
        _PRESIGNED_URL_EXPIRY_SECONDS,
    )
    return {"url": url, "expires_in": _PRESIGNED_URL_EXPIRY_SECONDS}


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> Response:
    document = await _get_document(document_id, membership.organization_id, db)
    await asyncio.to_thread(storage.delete, document.object_key)
    await db.delete(document)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/retry",
    response_model=DocumentStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_document(
    document_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
    background_tasks: BackgroundTasks,
) -> Document:
    document = await _get_document(document_id, membership.organization_id, db)
    if document.status != DocumentStatus.FAILED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed documents can be retried",
        )
    document.status = DocumentStatus.UPLOADED
    document.error_code = None
    document.error_message = None
    await db.commit()
    await db.refresh(document)
    if settings.task_execution_mode == "inline":
        background_tasks.add_task(run_document_indexing, str(document.id))
    else:
        try:
            process_document_task.delay(str(document.id))
        except Exception as exc:
            logger.exception("Could not enqueue retry for document %s", document.id)
            document.status = DocumentStatus.FAILED
            document.error_code = "QUEUE_UNAVAILABLE"
            document.error_message = "The processing queue is unavailable; retry the request later"
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document retry could not be queued",
            ) from exc
    return document
