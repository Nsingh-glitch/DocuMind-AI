from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentMembership, DatabaseSession
from app.db.models import (
    Conversation,
    Document,
    DocumentStatus,
    KnowledgeBase,
    Message,
    MessageRole,
)
from app.schemas import (
    AnalyticsDashboard,
    DocumentRead,
    RecentConversationRead,
)

router = APIRouter()


@router.get("/dashboard", response_model=AnalyticsDashboard)
async def get_dashboard(
    db: DatabaseSession,
    membership: CurrentMembership,
) -> AnalyticsDashboard:
    organization_id = membership.organization_id
    document_count = await db.scalar(
        select(func.count(Document.id)).where(
            Document.organization_id == organization_id
        )
    )
    knowledge_base_count = await db.scalar(
        select(func.count(KnowledgeBase.id)).where(
            KnowledgeBase.organization_id == organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    storage_bytes = await db.scalar(
        select(func.coalesce(func.sum(Document.size_bytes), 0)).where(
            Document.organization_id == organization_id
        )
    )
    total_questions = await db.scalar(
        select(func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.organization_id == organization_id,
            Conversation.organization_id == organization_id,
            Message.role == MessageRole.USER,
        )
    )
    recent_documents = await db.scalars(
        select(Document)
        .where(Document.organization_id == organization_id)
        .order_by(Document.created_at.desc())
        .limit(5)
    )
    recent_conversations = await db.scalars(
        select(Conversation)
        .where(Conversation.organization_id == organization_id)
        .order_by(Conversation.updated_at.desc())
        .limit(5)
    )
    status_result = await db.execute(
        select(Document.status, func.count(Document.id))
        .where(Document.organization_id == organization_id)
        .group_by(Document.status)
    )
    status_breakdown = {document_status.value: 0 for document_status in DocumentStatus}
    status_breakdown.update(
        {document_status.value: count for document_status, count in status_result.all()}
    )

    return AnalyticsDashboard(
        total_documents=document_count or 0,
        total_knowledge_bases=knowledge_base_count or 0,
        total_storage_bytes=storage_bytes or 0,
        total_questions=total_questions or 0,
        recent_documents=[
            DocumentRead.model_validate(document)
            for document in recent_documents.all()
        ],
        recent_conversations=[
            RecentConversationRead.model_validate(conversation)
            for conversation in recent_conversations.all()
        ],
        processing_status_breakdown=status_breakdown,
    )
