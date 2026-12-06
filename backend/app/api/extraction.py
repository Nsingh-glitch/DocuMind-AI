import asyncio
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, status
from google.genai import errors
from sqlalchemy import select

from app.api.deps import CurrentMembership, DatabaseSession
from app.db.models import Document, DocumentChunk, DocumentStatus, KnowledgeBase
from app.schemas import (
    ExtractionField,
    ExtractionResultRow,
    ExtractionRunRequest,
    ExtractionRunResponse,
)
from app.services.extraction import (
    MAX_CONTEXT_CHUNKS,
    ExtractionDocumentError,
    StructuredExtractionService,
)

logger = logging.getLogger(__name__)
router = APIRouter()

_PAGE_WINDOW_SIZE = 5
_PAGE_WINDOW_OVERLAP = 1
_CHUNK_WINDOW_OVERLAP = 3
_WINDOW_INTERVAL_SECONDS = 2.0
ExtractionStatus = Literal["complete", "partial", "empty_extraction", "failed"]


async def _load_document_windows(
    db: DatabaseSession,
    document: Document,
    organization_id: UUID,
) -> list[list[DocumentChunk]]:
    statement = select(DocumentChunk).where(
        DocumentChunk.document_id == document.id,
        DocumentChunk.organization_id == organization_id,
    )
    page_count = document.page_count or 0
    if page_count > 8:
        page_windows: list[list[DocumentChunk]] = []
        stride = _PAGE_WINDOW_SIZE - _PAGE_WINDOW_OVERLAP
        for first_page in range(1, page_count + 1, stride):
            chunk_offset = 0
            while True:
                page_chunks = await db.scalars(
                    statement.where(
                        DocumentChunk.page_number >= first_page,
                        DocumentChunk.page_number < first_page + _PAGE_WINDOW_SIZE,
                    )
                    .order_by(DocumentChunk.chunk_index.asc())
                    .offset(chunk_offset)
                    .limit(MAX_CONTEXT_CHUNKS)
                )
                chunks = list(page_chunks.all())
                if chunks:
                    page_windows.append(chunks)
                if len(chunks) < MAX_CONTEXT_CHUNKS:
                    break
                chunk_offset += MAX_CONTEXT_CHUNKS - _CHUNK_WINDOW_OVERLAP
        return page_windows or [[]]

    chunk_count = getattr(document, "chunk_count", 0) or 0
    if chunk_count > MAX_CONTEXT_CHUNKS:
        windows: list[list[DocumentChunk]] = []
        stride = MAX_CONTEXT_CHUNKS - _CHUNK_WINDOW_OVERLAP
        for offset in range(0, chunk_count, stride):
            result = await db.scalars(
                statement.order_by(DocumentChunk.chunk_index.asc())
                .offset(offset)
                .limit(MAX_CONTEXT_CHUNKS)
            )
            chunks = list(result.all())
            if chunks:
                windows.append(chunks)
        return windows or [[]]

    result = await db.scalars(
        statement.order_by(DocumentChunk.chunk_index.asc()).limit(MAX_CONTEXT_CHUNKS)
    )
    return [list(result.all())]


def _populated_count(data: dict[str, Any]) -> int:
    return sum(value is not None and value != "" for value in data.values())


def _field_count_label(data: dict[str, Any], field_count: int) -> str:
    return f"{_populated_count(data)}/{field_count}"


def _merge_single_records(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for record in records:
        for field_name, value in record.items():
            if merged.get(field_name) is None and value is not None:
                merged[field_name] = value
    return merged


def _record_identity(
    record: dict[str, Any],
    fields: Sequence[ExtractionField],
) -> tuple[str, str] | tuple[str, tuple[tuple[str, str], ...]] | None:
    identifier = next(
        (
            field
            for field in fields
            if field.name.casefold() in {
                "id",
                "record_id",
                "identifier",
                "invoice_number",
                "course_code",
                "contract_number",
                "document_number",
            }
            or field.name.casefold().endswith(("_id", "_number", "_code"))
        ),
        None,
    )
    if identifier is not None and record.get(identifier.name) is not None:
        value = re.sub(r"\s+", " ", str(record[identifier.name]).strip()).casefold()
        return ("identifier", value)

    normalized = tuple(
        (field.name, re.sub(r"\s+", " ", str(record[field.name]).strip()).casefold())
        for field in fields
        if record.get(field.name) is not None
    )
    return ("values", normalized) if normalized else None


def _merge_list_records(
    records: Sequence[dict[str, Any]],
    fields: Sequence[ExtractionField],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    positions: dict[
        tuple[str, str] | tuple[str, tuple[tuple[str, str], ...]],
        int,
    ] = {}
    for record in records:
        identity = _record_identity(record, fields)
        if identity is None:
            continue
        index = positions.get(identity)
        if index is None:
            positions[identity] = len(merged)
            merged.append(record.copy())
            continue
        existing = merged[index]
        for field in fields:
            if existing.get(field.name) is None and record.get(field.name) is not None:
                existing[field.name] = record[field.name]
    return merged


def _summarize_errors(errors_found: Sequence[str]) -> str | None:
    unique_errors = list(dict.fromkeys(errors_found))
    if not unique_errors:
        return None
    if len(unique_errors) == 1:
        return unique_errors[0]
    return f"{len(unique_errors)} extraction windows failed. {unique_errors[0]}"


def _extraction_status(
    data: dict[str, Any],
    fields: Sequence[ExtractionField],
    successful_windows: int,
    error: str | None,
) -> ExtractionStatus:
    if successful_windows == 0:
        return "failed"
    populated = _populated_count(data)
    if populated == 0:
        return "empty_extraction"
    if error:
        return "partial"
    if populated < len(fields):
        return "partial"
    return "complete"


@router.post("/run", response_model=ExtractionRunResponse)
async def run_extraction(
    payload: ExtractionRunRequest,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> ExtractionRunResponse:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == payload.knowledge_base_id,
            KnowledgeBase.organization_id == membership.organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    documents_result = await db.scalars(
        select(Document).where(
            Document.id.in_(payload.document_ids),
            Document.organization_id == membership.organization_id,
            Document.knowledge_base_id == payload.knowledge_base_id,
            Document.status == DocumentStatus.COMPLETED,
        )
    )
    documents_by_id = {document.id: document for document in documents_result.all()}
    if len(documents_by_id) != len(payload.document_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Select 1 to 20 completed documents from this knowledge base.",
        )

    try:
        extraction_service = StructuredExtractionService()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    rows: list[ExtractionResultRow] = []
    try:
        for document_id in payload.document_ids:
            document = documents_by_id[document_id]
            windows = await _load_document_windows(db, document, membership.organization_id)
            successful_windows = 0
            window_errors: list[str] = []
            single_records: list[dict[str, Any]] = []
            list_records: list[dict[str, Any]] = []

            for window_index, chunks in enumerate(windows):
                if window_index:
                    await asyncio.sleep(_WINDOW_INTERVAL_SECONDS)
                try:
                    extracted = await extraction_service.extract_document(
                        document.filename,
                        chunks,
                        payload.fields,
                        payload.extraction_mode,
                    )
                    successful_windows += 1
                    if payload.extraction_mode == "list":
                        list_records.extend(extracted)
                    else:
                        single_records.append(extracted)
                except ExtractionDocumentError as cause:
                    logger.warning(
                        "Extraction window %s failed for document %s: %s",
                        window_index + 1,
                        document_id,
                        cause,
                    )
                    window_errors.append(str(cause))
                except errors.ClientError as cause:
                    logger.exception(
                        "Gemini rejected extraction window %s for document %s: %s",
                        window_index + 1,
                        document_id,
                        cause,
                    )
                    if cause.code == 400:
                        window_errors.append(
                            "Gemini rejected the extraction request "
                            "(400 INVALID_ARGUMENT). Check the requested fields and retry."
                        )
                        break
                    window_errors.append(
                        "Gemini could not process this document window. Please retry."
                    )
                except (
                    errors.APIError,
                    httpx.TransportError,
                    ConnectionError,
                    TimeoutError,
                ) as cause:
                    logger.exception(
                        "Structured extraction window %s failed for document %s: %s",
                        window_index + 1,
                        document_id,
                        cause,
                    )
                    window_errors.append(
                        "Gemini could not process this document window. Please retry."
                    )

            error = _summarize_errors(window_errors)
            if payload.extraction_mode == "single":
                data = _merge_single_records(single_records)
                if not data:
                    data = {field.name: None for field in payload.fields}
                rows.append(
                    ExtractionResultRow(
                        document_id=document.id,
                        document_name=document.filename,
                        data=data,
                        error=error,
                        extraction_status=_extraction_status(
                            data,
                            payload.fields,
                            successful_windows,
                            error,
                        ),
                        fields_populated=_field_count_label(data, len(payload.fields)),
                    )
                )
                continue

            merged_records = _merge_list_records(list_records, payload.fields)
            if not merged_records:
                empty_data = {field.name: None for field in payload.fields}
                rows.append(
                    ExtractionResultRow(
                        document_id=document.id,
                        document_name=document.filename,
                        data=empty_data,
                        error=error,
                        extraction_status=_extraction_status(
                            empty_data,
                            payload.fields,
                            successful_windows,
                            error,
                        ),
                        fields_populated=_field_count_label(
                            empty_data,
                            len(payload.fields),
                        ),
                    )
                )
                continue

            for record in merged_records:
                rows.append(
                    ExtractionResultRow(
                        document_id=document.id,
                        document_name=document.filename,
                        data=record,
                        error=error,
                        extraction_status=_extraction_status(
                            record,
                            payload.fields,
                            successful_windows,
                            error,
                        ),
                        fields_populated=_field_count_label(record, len(payload.fields)),
                    )
                )
    finally:
        await extraction_service.close()

    return ExtractionRunResponse(columns=payload.fields, rows=rows)
