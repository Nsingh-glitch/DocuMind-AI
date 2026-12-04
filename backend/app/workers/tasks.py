import logging
from uuid import UUID

from botocore.exceptions import (
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)
from celery import Task
from sqlalchemy import delete, select
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as SQLAlchemyTimeoutError

from app.core.config import settings
from app.db.models import Document, DocumentChunk, DocumentStatus, UsageRecord
from app.db.session import SessionLocal
from app.services.chunker import chunk_document
from app.services.embeddings import EmbeddingClient
from app.services.embeddings import is_transient_gemini_error
from app.services.parser import (
    DocumentParseError,
    DocumentParseErrorCode,
    parse_document,
)
from app.services.storage import storage
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

_TRANSIENT_ERRORS = (
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
    InterfaceError,
    OperationalError,
    SQLAlchemyTimeoutError,
    ConnectionError,
    TimeoutError,
)


def _is_transient_error(error: Exception) -> bool:
    if is_transient_gemini_error(error) or isinstance(error, _TRANSIENT_ERRORS):
        return True
    response = getattr(error, "response", None)
    if not isinstance(response, dict):
        return False
    metadata = response.get("ResponseMetadata", {})
    status_code = metadata.get("HTTPStatusCode")
    error_code = response.get("Error", {}).get("Code")
    return status_code is not None and (
        status_code >= 500
        or error_code
        in {
            "RequestTimeout",
            "RequestTimeoutException",
            "SlowDown",
            "ServiceUnavailable",
            "InternalError",
            "Throttling",
            "ThrottlingException",
        }
    )


def _set_failed(document_id: UUID, error_code: str, message: str) -> None:
    with SessionLocal() as session:
        document = session.scalar(select(Document).where(Document.id == document_id))
        if document is None:
            return
        document.status = DocumentStatus.FAILED
        document.error_code = error_code
        document.error_message = message[:4000]
        session.add(
            UsageRecord(
                organization_id=document.organization_id,
                user_id=document.uploaded_by_id,
                event_type="document_indexing_failed",
                quantity=0,
                details={"document_id": str(document.id), "error_code": error_code},
            )
        )
        session.commit()


def _index_document(
    document_id: UUID,
    document_id_text: str,
    object_key: str,
    filename: str,
    organization_id: UUID,
    uploaded_by_id: UUID,
) -> dict[str, object]:
    content = storage.download(object_key)
    parsed = parse_document(content, filename)
    chunks = chunk_document(parsed)
    if not chunks:
        raise DocumentParseError(
            code=DocumentParseErrorCode.EMPTY_DOCUMENT,
            message="The document produced no searchable text chunks",
        )

    embedding_client = EmbeddingClient()
    try:
        embedding_result = embedding_client.embed_texts(
            [chunk.content for chunk in chunks]
        )
    finally:
        embedding_client.close()
    if len(embedding_result.vectors) != len(chunks):
        raise RuntimeError("Embedding response did not match the document chunk count")

    with SessionLocal() as session:
        document = session.scalar(
            select(Document).where(Document.id == document_id).with_for_update()
        )
        if document is None:
            return {"status": "deleted", "document_id": document_id_text}
        session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        session.add_all(
            [
                DocumentChunk(
                    organization_id=organization_id,
                    document_id=document_id,
                    chunk_index=index,
                    content=chunk.content,
                    page_number=chunk.page_number,
                    section_heading=chunk.section_heading,
                    embedding=embedding_result.vectors[index],
                )
                for index, chunk in enumerate(chunks)
            ]
        )
        document.status = DocumentStatus.COMPLETED
        document.page_count = parsed.page_count
        document.chunk_count = len(chunks)
        document.error_code = None
        document.error_message = None
        session.add(
            UsageRecord(
                organization_id=organization_id,
                user_id=uploaded_by_id,
                event_type="document_indexing",
                quantity=embedding_result.total_characters,
                details={
                    "document_id": document_id_text,
                    "chunk_count": len(chunks),
                    "page_count": parsed.page_count,
                    "embedding_tokens": embedding_result.total_tokens,
                    "embedding_characters": embedding_result.total_characters,
                    "embedding_model": settings.embedding_model,
                },
            )
        )
        session.commit()
    return {
        "status": "completed",
        "document_id": document_id_text,
        "chunk_count": len(chunks),
        "embedding_tokens": embedding_result.total_tokens,
        "embedding_characters": embedding_result.total_characters,
    }


def run_document_indexing(document_id: str) -> dict[str, object]:
    try:
        parsed_id = UUID(document_id)
    except ValueError:
        logger.error("Document indexing received invalid document id: %s", document_id)
        return {"status": "invalid_document_id"}

    try:
        with SessionLocal() as session:
            document = session.scalar(
                select(Document).where(Document.id == parsed_id).with_for_update()
            )
            if document is None:
                return {"status": "not_found", "document_id": document_id}
            if document.status in {DocumentStatus.READY, DocumentStatus.COMPLETED}:
                return {"status": "already_ready", "document_id": document_id}
            if document.status == DocumentStatus.PROCESSING:
                return {"status": "already_processing", "document_id": document_id}
            object_key = document.object_key
            filename = document.filename
            organization_id = document.organization_id
            uploaded_by_id = document.uploaded_by_id
            document.status = DocumentStatus.PROCESSING
            document.error_code = None
            document.error_message = None
            session.commit()

        return _index_document(
            parsed_id,
            document_id,
            object_key,
            filename,
            organization_id,
            uploaded_by_id,
        )
    except DocumentParseError as exc:
        _set_failed(parsed_id, str(exc.code), str(exc))
        logger.info("Document %s failed parsing with %s", document_id, exc.code)
        return {"status": "failed", "document_id": document_id, "error_code": str(exc.code)}
    except Exception as exc:
        if settings.task_execution_mode != "inline":
            raise
        error_code = "INDEXING_FAILED"
        _set_failed(parsed_id, error_code, str(exc))
        logger.exception("Inline document %s indexing failed", document_id)
        return {"status": "failed", "document_id": document_id, "error_code": error_code}


@celery_app.task(
    bind=True,
    name="app.workers.tasks.process_document_task",
    max_retries=3,
    acks_late=True,
)
def process_document_task(self: Task, document_id: str) -> dict[str, object]:
    is_redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    try:
        if self.request.retries > 0 or is_redelivered:
            parsed_id = UUID(document_id)
            with SessionLocal() as session:
                document = session.scalar(
                    select(Document).where(Document.id == parsed_id).with_for_update()
                )
                if document is not None and document.status == DocumentStatus.PROCESSING:
                    document.status = DocumentStatus.UPLOADED
                    session.commit()
        return run_document_indexing(document_id)
    except Exception as exc:
        try:
            parsed_id = UUID(document_id)
        except ValueError:
            logger.error("Document indexing received invalid document id: %s", document_id)
            return {"status": "invalid_document_id"}

        if _is_transient_error(exc) and self.request.retries < self.max_retries:
            raise self.retry(
                exc=exc,
                countdown=min(2 ** (self.request.retries + 1), 30),
            )

        error_code = "INDEXING_RETRY_EXHAUSTED" if _is_transient_error(exc) else "INDEXING_FAILED"
        _set_failed(parsed_id, error_code, str(exc))
        logger.exception("Document %s indexing failed", document_id)
        return {"status": "failed", "document_id": document_id, "error_code": error_code}
