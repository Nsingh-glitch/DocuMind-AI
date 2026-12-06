import logging
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, status
from google.genai import errors
from sqlalchemy import and_, func, or_, select

from app.api.deps import CurrentMembership, DatabaseSession
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    KnowledgeBase,
    KnowledgeBaseInsight,
)
from app.schemas import KnowledgeBaseInsightsContent, KnowledgeBaseInsightsResponse
from app.services.insights import (
    InsightExcerpt,
    InsightsGenerationError,
    KnowledgeBaseInsightsService,
)

logger = logging.getLogger(__name__)
router = APIRouter()


async def _get_knowledge_base(
    db: DatabaseSession,
    knowledge_base_id: UUID,
    organization_id: UUID,
) -> KnowledgeBase:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.organization_id == organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return knowledge_base


async def _completed_snapshot(
    db: DatabaseSession,
    knowledge_base_id: UUID,
    organization_id: UUID,
) -> tuple[int, datetime | None]:
    result = await db.execute(
        select(func.count(Document.id), func.max(Document.updated_at))
        .where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.organization_id == organization_id,
            Document.status == DocumentStatus.COMPLETED,
        )
    )
    completed_count, latest_updated_at = result.one()
    return completed_count, latest_updated_at


def _insights_content(insight: KnowledgeBaseInsight) -> KnowledgeBaseInsightsContent:
    return KnowledgeBaseInsightsContent(
        summary=insight.summary,
        topics=insight.topics,
        faqs=insight.faqs,
        document_count_snapshot=insight.document_count_snapshot,
        latest_document_updated_at_snapshot=insight.latest_document_updated_at_snapshot,
        generated_at=insight.generated_at,
    )


async def _load_representative_excerpts(
    db: DatabaseSession,
    documents: list[Document],
    organization_id: UUID,
) -> list[InsightExcerpt]:
    predicates = []
    for document in documents:
        chunk_count = max(document.chunk_count, 0)
        if chunk_count == 0:
            continue
        indexes = sorted({0, min(1, chunk_count - 1), chunk_count // 2})
        predicates.append(
            and_(
                DocumentChunk.document_id == document.id,
                DocumentChunk.chunk_index.in_(indexes),
            )
        )
    if not predicates:
        return []

    result = await db.execute(
        select(
            DocumentChunk.document_id,
            DocumentChunk.page_number,
            DocumentChunk.section_heading,
            DocumentChunk.content,
        )
        .where(
            DocumentChunk.organization_id == organization_id,
            or_(*predicates),
        )
        .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
    )
    documents_by_id = {document.id: document for document in documents}
    return [
        InsightExcerpt(
            document_id=str(row.document_id),
            filename=documents_by_id[row.document_id].filename,
            page_number=row.page_number,
            section_heading=row.section_heading,
            content=row.content,
        )
        for row in result.all()
        if row.document_id in documents_by_id
    ]


@router.get(
    "/{knowledge_base_id}/insights",
    response_model=KnowledgeBaseInsightsResponse,
)
async def get_knowledge_base_insights(
    knowledge_base_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> KnowledgeBaseInsightsResponse:
    await _get_knowledge_base(db, knowledge_base_id, membership.organization_id)
    completed_count, latest_updated_at = await _completed_snapshot(
        db,
        knowledge_base_id,
        membership.organization_id,
    )
    insight = await db.scalar(
        select(KnowledgeBaseInsight).where(
            KnowledgeBaseInsight.knowledge_base_id == knowledge_base_id,
            KnowledgeBaseInsight.organization_id == membership.organization_id,
        )
    )
    if insight is None:
        return KnowledgeBaseInsightsResponse(
            insights=None,
            is_stale=False,
            completed_document_count=completed_count,
        )

    is_stale = (
        insight.document_count_snapshot != completed_count
        or insight.latest_document_updated_at_snapshot != latest_updated_at
    )
    return KnowledgeBaseInsightsResponse(
        insights=_insights_content(insight),
        is_stale=is_stale,
        completed_document_count=completed_count,
    )


@router.post(
    "/{knowledge_base_id}/insights/generate",
    response_model=KnowledgeBaseInsightsResponse,
)
async def generate_knowledge_base_insights(
    knowledge_base_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> KnowledgeBaseInsightsResponse:
    await _get_knowledge_base(db, knowledge_base_id, membership.organization_id)
    documents_result = await db.scalars(
        select(Document)
        .where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.organization_id == membership.organization_id,
            Document.status == DocumentStatus.COMPLETED,
        )
        .order_by(Document.filename)
    )
    documents = list(documents_result.all())
    if not documents:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Add and finish indexing at least one document before generating insights.",
        )

    excerpts = await _load_representative_excerpts(
        db,
        documents,
        membership.organization_id,
    )
    if not excerpts:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The knowledge base has no indexed text to summarize.",
        )

    try:
        insights_service = KnowledgeBaseInsightsService()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    try:
        generated = await insights_service.generate(excerpts, len(documents))
    except InsightsGenerationError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except (errors.APIError, httpx.TransportError, ConnectionError, TimeoutError) as error:
        logger.exception("Knowledge-base insights generation failed for %s", knowledge_base_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini could not generate insights. Please try again.",
        ) from error
    finally:
        await insights_service.close()

    document_count = len(documents)
    latest_updated_at = max(document.updated_at for document in documents)
    now = datetime.now(timezone.utc)
    insight = await db.scalar(
        select(KnowledgeBaseInsight).where(
            KnowledgeBaseInsight.knowledge_base_id == knowledge_base_id,
            KnowledgeBaseInsight.organization_id == membership.organization_id,
        )
    )
    if insight is None:
        insight = KnowledgeBaseInsight(
            knowledge_base_id=knowledge_base_id,
            organization_id=membership.organization_id,
            summary=generated.summary,
            topics=[topic.model_dump() for topic in generated.topics],
            faqs=[faq.model_dump() for faq in generated.faqs],
            document_count_snapshot=document_count,
            latest_document_updated_at_snapshot=latest_updated_at,
            generated_at=now,
        )
        db.add(insight)
    else:
        insight.organization_id = membership.organization_id
        insight.summary = generated.summary
        insight.topics = [topic.model_dump() for topic in generated.topics]
        insight.faqs = [faq.model_dump() for faq in generated.faqs]
        insight.document_count_snapshot = document_count
        insight.latest_document_updated_at_snapshot = latest_updated_at
        insight.generated_at = now

    await db.commit()
    return KnowledgeBaseInsightsResponse(
        insights=_insights_content(insight),
        is_stale=False,
        completed_document_count=document_count,
    )
