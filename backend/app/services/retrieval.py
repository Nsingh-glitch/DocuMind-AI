from dataclasses import dataclass
from typing import Any, Literal, Protocol, Sequence
from uuid import UUID

from sqlalchemy import func, select, union_all

from app.core.config import settings
from app.db.models import Document, DocumentChunk, DocumentStatus

RetrievalMode = Literal["semantic", "keyword", "hybrid"]


class RetrievalSession(Protocol):
    async def execute(self, statement: Any) -> Any: ...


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
    document_id: UUID | None = None,
):
    if limit < 1:
        raise ValueError("limit must be positive")
    if mode not in {"semantic", "keyword", "hybrid"}:
        raise ValueError("mode must be semantic, keyword, or hybrid")
    if mode in {"semantic", "hybrid"} and query_embedding is None:
        raise ValueError("A query embedding is required for semantic or hybrid retrieval")
    candidate_limit = min(max(limit * 4, limit), 200)
    document_filter = [Document.id == document_id] if document_id is not None else []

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
                *document_filter,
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
        search_vector = func.to_tsvector("simple", DocumentChunk.content)
        ts_query = func.websearch_to_tsquery("simple", query)
        keyword_score = func.ts_rank_cd(search_vector, ts_query)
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
                search_vector.op("@@")(ts_query),
                *document_filter,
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
            *document_filter,
        )
        .order_by(fused_ranks.c.score.desc(), DocumentChunk.id.asc())
        .limit(limit)
    )


async def retrieve_chunks(
    session: RetrievalSession,
    organization_id: UUID,
    knowledge_base_id: UUID,
    query: str,
    query_embedding: list[float] | None,
    mode: RetrievalMode = "hybrid",
    limit: int = 8,
    min_score: float | None = None,
    document_ids: Sequence[UUID] | None = None,
    per_document_limit: int = 4,
) -> list[RetrievedChunk]:
    if per_document_limit < 1:
        raise ValueError("per_document_limit must be positive")

    if document_ids is None:
        statements = [
            build_retrieval_statement(
                organization_id=organization_id,
                knowledge_base_id=knowledge_base_id,
                query=query,
                query_embedding=query_embedding,
                mode=mode,
                limit=limit,
            )
        ]
    else:
        statements = [
            build_retrieval_statement(
                organization_id=organization_id,
                knowledge_base_id=knowledge_base_id,
                query=query,
                query_embedding=query_embedding,
                mode=mode,
                limit=per_document_limit,
                document_id=document_id,
            )
            for document_id in dict.fromkeys(document_ids)
        ]

    if min_score is not None:
        threshold = min_score
    elif mode == "semantic":
        threshold = -1.0
    else:
        threshold = settings.retrieval_min_score

    chunks: list[RetrievedChunk] = []
    for statement in statements:
        result = await session.execute(statement)
        chunks.extend(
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
        )
    return chunks


async def retrieve_chunks_for_queries(
    session: RetrievalSession,
    organization_id: UUID,
    knowledge_base_id: UUID,
    queries: Sequence[str],
    query_embeddings: Sequence[list[float] | None],
    mode: RetrievalMode = "hybrid",
    limit: int = 8,
    document_ids: Sequence[UUID] | None = None,
    per_document_limit: int = 4,
) -> list[RetrievedChunk]:
    if not queries or len(queries) != len(query_embeddings):
        raise ValueError("Each retrieval query must have a matching embedding")
    if limit < 1 or per_document_limit < 1:
        raise ValueError("Retrieval limits must be positive")

    combined: dict[UUID, tuple[RetrievedChunk, float]] = {}
    for query, embedding in zip(queries, query_embeddings, strict=True):
        query_chunks = await retrieve_chunks(
            session=session,
            organization_id=organization_id,
            knowledge_base_id=knowledge_base_id,
            query=query,
            query_embedding=embedding,
            mode=mode,
            limit=limit,
            document_ids=document_ids,
            per_document_limit=per_document_limit,
        )
        for rank, chunk in enumerate(query_chunks, start=1):
            previous = combined.get(chunk.id)
            combined[chunk.id] = (
                chunk,
                (previous[1] if previous else 0.0)
                + 1.0 / (settings.retrieval_rrf_k + rank),
            )

    if document_ids:
        grouped: dict[UUID, list[tuple[RetrievedChunk, float]]] = {}
        for item in combined.values():
            grouped.setdefault(item[0].document_id, []).append(item)
        balanced: list[RetrievedChunk] = []
        for document_id in dict.fromkeys(document_ids):
            ranked = sorted(
                grouped.get(document_id, []),
                key=lambda item: (-item[1], str(item[0].id)),
            )
            balanced.extend(chunk for chunk, _ in ranked[:per_document_limit])
        return balanced

    ranked = sorted(combined.values(), key=lambda item: (-item[1], str(item[0].id)))
    return [chunk for chunk, _ in ranked[:limit]]
