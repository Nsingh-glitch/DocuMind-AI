from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import Document, DocumentChunk, DocumentStatus

RetrievalMode = Literal["semantic", "keyword", "hybrid"]


@dataclass(frozen=True)
class RetrievedChunk:
    id: UUID
    document_id: UUID
    filename: str
    page_number: int | None
    section_heading: str | None
    content: str
    score: float


def build_retrieval_statement(
    organization_id: UUID,
    knowledge_base_id: UUID,
    query: str,
    query_embedding: list[float] | None,
    mode: RetrievalMode = "hybrid",
    limit: int = 8,
):
    if limit < 1:
        raise ValueError("limit must be positive")
    if mode not in {"semantic", "keyword", "hybrid"}:
        raise ValueError("mode must be semantic, keyword, or hybrid")
    if mode in {"semantic", "hybrid"} and query_embedding is None:
        raise ValueError("A query embedding is required for semantic or hybrid retrieval")
    candidate_limit = min(max(limit * 4, limit), 200)

    ranked_queries = []
    if mode in {"semantic", "hybrid"}:
        distance = DocumentChunk.embedding.cosine_distance(query_embedding)
        semantic_ranked = (
            select(
                DocumentChunk.id.label("chunk_id"),
                distance.label("distance"),
                func.row_number()
                .over(order_by=(distance.asc(), DocumentChunk.id.asc()))
                .label("rank"),
            )
            .select_from(DocumentChunk)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                Document.organization_id == organization_id,
                Document.knowledge_base_id == knowledge_base_id,
                Document.status == DocumentStatus.COMPLETED,
                DocumentChunk.embedding.is_not(None),
            )
            .order_by(distance.asc(), DocumentChunk.id.asc())
            .limit(candidate_limit)
            .cte("semantic_ranked")
        )
        semantic_score = (
            1.0 - semantic_ranked.c.distance
            if mode == "semantic"
            else 1.0 / (settings.retrieval_rrf_k + semantic_ranked.c.rank)
        )
        ranked_queries.append(
            select(semantic_ranked.c.chunk_id, semantic_score.label("score"))
        )

    if mode in {"keyword", "hybrid"}:
        ts_query = func.plainto_tsquery("english", query)
        keyword_score = func.ts_rank_cd(DocumentChunk.search_tsv, ts_query)
        keyword_ranked = (
            select(
                DocumentChunk.id.label("chunk_id"),
                keyword_score.label("search_score"),
                func.row_number()
                .over(order_by=(keyword_score.desc(), DocumentChunk.id.asc()))
                .label("rank"),
            )
            .select_from(DocumentChunk)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == organization_id,
                Document.organization_id == organization_id,
                Document.knowledge_base_id == knowledge_base_id,
                Document.status == DocumentStatus.COMPLETED,
                DocumentChunk.search_tsv.is_not(None),
                DocumentChunk.search_tsv.op("@@")(ts_query),
            )
            .order_by(keyword_score.desc(), DocumentChunk.id.asc())
            .limit(candidate_limit)
            .cte("keyword_ranked")
        )
        keyword_score_for_mode = (
            keyword_ranked.c.search_score
            if mode == "keyword"
            else 1.0 / (settings.retrieval_rrf_k + keyword_ranked.c.rank)
        )
        ranked_queries.append(
            select(keyword_ranked.c.chunk_id, keyword_score_for_mode.label("score"))
        )

    fused_scores = union_all(*ranked_queries).cte("retrieval_scores")
    fused_ranks = (
        select(
            fused_scores.c.chunk_id,
            func.sum(fused_scores.c.score).label("score"),
        )
        .group_by(fused_scores.c.chunk_id)
        .cte("fused_ranks")
    )
    return (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.filename,
            DocumentChunk.page_number,
            DocumentChunk.section_heading,
            DocumentChunk.content,
            fused_ranks.c.score,
        )
        .join(fused_ranks, fused_ranks.c.chunk_id == DocumentChunk.id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == organization_id,
            Document.organization_id == organization_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.status == DocumentStatus.COMPLETED,
        )
        .order_by(fused_ranks.c.score.desc(), DocumentChunk.id.asc())
        .limit(limit)
    )


async def retrieve_chunks(
    session: AsyncSession,
    organization_id: UUID,
    knowledge_base_id: UUID,
    query: str,
    query_embedding: list[float] | None,
    mode: RetrievalMode = "hybrid",
    limit: int = 8,
    min_score: float | None = None,
) -> list[RetrievedChunk]:
    statement = build_retrieval_statement(
        organization_id=organization_id,
        knowledge_base_id=knowledge_base_id,
        query=query,
        query_embedding=query_embedding,
        mode=mode,
        limit=limit,
    )
    result = await session.execute(statement)
    if min_score is not None:
        threshold = min_score
    elif mode == "semantic":
        threshold = settings.retrieval_semantic_min_similarity
    else:
        threshold = settings.retrieval_min_score
    chunks = [
        RetrievedChunk(
            id=row.id,
            document_id=row.document_id,
            filename=row.filename,
            page_number=row.page_number,
            section_heading=row.section_heading,
            content=row.content,
            score=float(row.score),
        )
        for row in result.all()
        if float(row.score) >= threshold
    ]
    return chunks
