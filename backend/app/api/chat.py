import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import CurrentMembership, CurrentUser, DatabaseSession
from app.db.models import (
    Citation,
    Conversation,
    Document,
    DocumentChunk,
    KnowledgeBase,
    Message,
    MessageRole,
    UsageRecord,
)
from app.schemas import (
    ChatMessageCreate,
    CitationRead,
    ConversationCreate,
    ConversationDetail,
    ConversationRead,
    ConversationUpdate,
    MessageRead,
)
from app.services.embeddings import EmbeddingBatch, EmbeddingClient
from app.services.rag import GeminiRAG
from app.services.retrieval import retrieve_chunks_for_queries

logger = logging.getLogger(__name__)
router = APIRouter()


def _conversation_title_from_prompt(prompt: str, max_length: int = 60) -> str:
    normalized = " ".join(prompt.split())
    if len(normalized) <= max_length:
        return normalized
    prefix = normalized[: max_length - 1]
    boundary = prefix.rfind(" ")
    if boundary > 0:
        prefix = prefix[:boundary]
    return f"{prefix.rstrip()}…"


def _needs_auto_title(conversation: Conversation) -> bool:
    return conversation.title.strip().casefold() in {"", "new conversation"}


async def _auto_title_conversations(
    conversations: list[Conversation],
    organization_id: UUID,
    db: DatabaseSession,
) -> None:
    untitled = [conversation for conversation in conversations if _needs_auto_title(conversation)]
    if not untitled:
        return

    conversation_ids = [conversation.id for conversation in untitled]
    rows = await db.execute(
        select(Message.conversation_id, Message.content)
        .where(
            Message.organization_id == organization_id,
            Message.conversation_id.in_(conversation_ids),
            Message.role == MessageRole.USER,
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    first_prompts: dict[UUID, str] = {}
    for conversation_id, content in rows.all():
        first_prompts.setdefault(conversation_id, content)

    changed = False
    for conversation in untitled:
        prompt = first_prompts.get(conversation.id)
        if prompt and prompt.strip():
            conversation.title = _conversation_title_from_prompt(prompt)
            changed = True
    if changed:
        await db.commit()


async def _get_conversation(
    conversation_id: UUID,
    organization_id: UUID,
    user_id: UUID,
    db: DatabaseSession,
) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
            Conversation.user_id == user_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@router.post(
    "/conversations",
    response_model=ConversationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreate,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> Conversation:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == payload.knowledge_base_id,
            KnowledgeBase.organization_id == membership.organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    conversation = Conversation(
        organization_id=membership.organization_id,
        knowledge_base_id=knowledge_base.id,
        user_id=user.id,
        title=payload.title,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
    knowledge_base_id: UUID | None = None,
) -> list[Conversation]:
    statement = select(Conversation).where(
        Conversation.organization_id == membership.organization_id,
        Conversation.user_id == user.id,
    )
    if knowledge_base_id is not None:
        statement = statement.where(Conversation.knowledge_base_id == knowledge_base_id)
    result = await db.scalars(statement.order_by(Conversation.updated_at.desc()).limit(100))
    conversations = list(result.all())
    await _auto_title_conversations(conversations, membership.organization_id, db)
    return conversations


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> ConversationDetail:
    conversation = await _get_conversation(
        conversation_id,
        membership.organization_id,
        user.id,
        db,
    )
    messages = await db.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.organization_id == membership.organization_id,
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    message_rows = list(messages.all())
    if _needs_auto_title(conversation):
        first_user_message = next(
            (message for message in message_rows if message.role == MessageRole.USER),
            None,
        )
        if first_user_message and first_user_message.content.strip():
            conversation.title = _conversation_title_from_prompt(first_user_message.content)
            await db.commit()
    citations_by_message: dict[UUID, list[CitationRead]] = {
        message.id: [] for message in message_rows
    }
    if message_rows:
        citations = await db.execute(
            select(Citation, DocumentChunk, Document)
            .join(DocumentChunk, Citation.chunk_id == DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Citation.message_id.in_(citations_by_message),
                Citation.organization_id == membership.organization_id,
                DocumentChunk.organization_id == membership.organization_id,
                Document.organization_id == membership.organization_id,
            )
            .order_by(Citation.citation_index.asc())
        )
        for citation, chunk, document in citations.all():
            citations_by_message[citation.message_id].append(
                CitationRead(
                    citation_index=citation.citation_index,
                    chunk_id=chunk.id,
                    document_id=document.id,
                    filename=document.filename,
                    page_number=chunk.page_number,
                    section_heading=chunk.section_heading,
                    excerpt=chunk.content,
                )
            )
    return ConversationDetail(
        **ConversationRead.model_validate(conversation).model_dump(),
        messages=[
            MessageRead.model_validate(message).model_copy(
                update={"citations": citations_by_message[message.id]}
            )
            for message in message_rows
        ],
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationRead)
async def rename_conversation(
    conversation_id: UUID,
    payload: ConversationUpdate,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> Conversation:
    conversation = await _get_conversation(
        conversation_id,
        membership.organization_id,
        user.id,
        db,
    )
    conversation.title = payload.title
    await db.commit()
    await db.refresh(conversation)
    return conversation


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conversation(
    conversation_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> Response:
    conversation = await _get_conversation(
        conversation_id,
        membership.organization_id,
        user.id,
        db,
    )
    await db.delete(conversation)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _embed_query(texts: Sequence[str]) -> EmbeddingBatch:
    embedding_client = EmbeddingClient()
    try:
        return embedding_client.embed_texts(
            list(texts),
            task_type="RETRIEVAL_QUERY",
        )
    finally:
        embedding_client.close()


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=status.HTTP_200_OK,
)
async def send_message(
    conversation_id: UUID,
    payload: ChatMessageCreate,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> StreamingResponse:
    conversation = await _get_conversation(
        conversation_id,
        membership.organization_id,
        user.id,
        db,
    )
    selected_document_ids = payload.document_ids or []
    if selected_document_ids:
        matching_document_ids = set(
            (
                await db.scalars(
                    select(Document.id).where(
                        Document.id.in_(selected_document_ids),
                        Document.organization_id == membership.organization_id,
                        Document.knowledge_base_id == conversation.knowledge_base_id,
                    )
                )
            ).all()
        )
        if matching_document_ids != set(selected_document_ids):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Every selected document must belong to this conversation's knowledge base.",
            )
    comparison_mode = payload.mode == "compare" or len(selected_document_ids) >= 2
    previous_messages = await db.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.organization_id == membership.organization_id,
        )
        .order_by(Message.created_at.desc())
        .limit(12)
    )
    history = list(reversed(previous_messages.all()))
    user_message = Message(
        organization_id=membership.organization_id,
        conversation_id=conversation.id,
        role=MessageRole.USER,
        content=payload.content,
    )
    if not history and _needs_auto_title(conversation):
        conversation.title = _conversation_title_from_prompt(payload.content)
    elif history and _needs_auto_title(conversation):
        await _auto_title_conversations([conversation], membership.organization_id, db)
    db.add(user_message)
    await db.commit()
    await db.refresh(user_message)

    async def stream_events():
        rag: GeminiRAG | None = None
        answer_parts: list[str] = []
        citations: list[dict] = []
        usage = {"prompt_tokens": 0, "candidates_tokens": 0, "total_tokens": 0}
        embedding_usage = {"tokens": 0, "characters": 0}
        try:
            rag = GeminiRAG()
            standalone_query = await rag.contextualize_query(payload.content, history)
            retrieval_queries = await rag.decompose_query(
                standalone_query,
                comparison=comparison_mode,
            )
            query_embeddings = await asyncio.to_thread(_embed_query, retrieval_queries)
            embedding_usage = {
                "tokens": query_embeddings.total_tokens,
                "characters": query_embeddings.total_characters,
            }
            chunks = await retrieve_chunks_for_queries(
                session=db,
                organization_id=membership.organization_id,
                knowledge_base_id=conversation.knowledge_base_id,
                queries=retrieval_queries,
                query_embeddings=query_embeddings.vectors,
                mode="hybrid",
                document_ids=selected_document_ids or None,
                per_document_limit=4,
            )
            async for rag_event in rag.stream_grounded_answer(
                payload.content,
                chunks,
                comparison=comparison_mode,
            ):
                if rag_event.event == "token":
                    text = str(rag_event.data["text"])
                    answer_parts.append(text)
                    yield _sse("token", {"text": text})
                elif rag_event.event == "citations":
                    citations = rag_event.data["citations"]
                elif rag_event.event == "usage":
                    usage = {
                        "prompt_tokens": int(rag_event.data["prompt_tokens"]),
                        "candidates_tokens": int(rag_event.data["candidates_tokens"]),
                        "total_tokens": int(rag_event.data["total_tokens"]),
                    }

            assistant_message = Message(
                organization_id=membership.organization_id,
                conversation_id=conversation.id,
                role=MessageRole.ASSISTANT,
                content="".join(answer_parts),
                token_count=usage["candidates_tokens"],
            )
            db.add(assistant_message)
            await db.flush()
            for citation in citations:
                db.add(
                    Citation(
                        organization_id=membership.organization_id,
                        message_id=assistant_message.id,
                        chunk_id=UUID(citation["chunk_id"]),
                        citation_index=citation["citation_index"],
                    )
                )
            db.add(
                UsageRecord(
                    organization_id=membership.organization_id,
                    user_id=user.id,
                    event_type="chat_question",
                    quantity=usage["total_tokens"],
                    details={
                        "conversation_id": str(conversation.id),
                        "user_message_id": str(user_message.id),
                        "assistant_message_id": str(assistant_message.id),
                        "llm_prompt_tokens": usage["prompt_tokens"],
                        "llm_candidate_tokens": usage["candidates_tokens"],
                        "embedding_tokens": embedding_usage["tokens"],
                        "embedding_characters": embedding_usage["characters"],
                        "citation_count": len(citations),
                    },
                )
            )
            conversation.updated_at = datetime.now(timezone.utc)
            await db.commit()
            yield _sse("citations", {"citations": citations})
            yield _sse(
                "done",
                {
                    "message_id": str(assistant_message.id),
                    "user_message_id": str(user_message.id),
                    "usage": usage,
                    "embedding_usage": embedding_usage,
                },
            )
        except Exception:
            await db.rollback()
            logger.exception(
                "Chat response failed for conversation %s",
                conversation.id,
            )
            yield _sse(
                "error",
                {
                    "detail": "The answer could not be completed. Please retry the question.",
                    "user_message_id": str(user_message.id),
                },
            )
        finally:
            if rag is not None:
                await rag.close()

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
