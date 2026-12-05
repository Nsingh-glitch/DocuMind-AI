import asyncio
import json
import math
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.api import chat as chat_api
from app.core.config import settings
from app.db.models import Citation, Message, MessageRole
from app.services.embeddings import EmbeddingClient
from app.services.rag import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    GeminiRAG,
    RAGEvent,
)
from app.services.retrieval import (
    RetrievedChunk,
    build_retrieval_statement,
)


class FakeEmbeddingModels:
    def __init__(self):
        self.calls = []

    def embed_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            embeddings=[
                SimpleNamespace(
                    values=[3.0, 4.0, 0.0],
                    statistics=SimpleNamespace(token_count=6),
                )
            ],
            metadata=SimpleNamespace(billable_character_count=12),
        )


def test_gemini_embeddings_normalize_and_keep_task_type(monkeypatch):
    models = FakeEmbeddingModels()
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(settings, "embedding_batch_size", 4)
    monkeypatch.setattr(settings, "embedding_model", "gemini-embedding-001")

    result = EmbeddingClient(client=SimpleNamespace(models=models)).embed_texts(
        ["query"],
        task_type="RETRIEVAL_QUERY",
    )

    vector = result.vectors[0]
    assert math.isclose(sum(component**2 for component in vector), 1.0)
    assert vector == [0.6, 0.8, 0.0]
    assert models.calls[0]["config"].task_type == "RETRIEVAL_QUERY"
    assert models.calls[0]["config"].output_dimensionality == 3
    assert result.total_tokens == 6
    assert result.total_characters == 12


def test_retrieval_modes_use_expected_search_and_tenant_filters():
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    statements = {
        mode: build_retrieval_statement(
            organization_id,
            knowledge_base_id,
            "travel reimbursement",
            [0.1] * 1536,
            mode=mode,
        )
        .compile(dialect=postgresql.dialect())
        for mode in ("semantic", "keyword", "hybrid")
    }

    semantic_sql = str(statements["semantic"])
    keyword_sql = str(statements["keyword"])
    hybrid_sql = str(statements["hybrid"])
    assert "<=>" in semantic_sql
    assert "ts_rank_cd" not in semantic_sql
    assert "ts_rank_cd" in keyword_sql
    assert "@@" in keyword_sql
    assert "<=>" not in keyword_sql
    assert "<=>" in hybrid_sql and "ts_rank_cd" in hybrid_sql
    for compiled in statements.values():
        params = compiled.params
        assert organization_id in params.values()
        assert knowledge_base_id in params.values()
        assert "COMPLETED" in str(params.values())
        assert "document_chunks.organization_id" in str(compiled)
        assert "documents.organization_id" in str(compiled)


class FakeRAGModels:
    def __init__(self, fragments):
        self.fragments = fragments
        self.calls = []

    async def generate_content(self, **kwargs):
        self.calls.append(("generate_content", kwargs))
        return SimpleNamespace(text="standalone query", usage_metadata=None)

    async def generate_content_stream(self, **kwargs):
        self.calls.append(("generate_content_stream", kwargs))

        async def responses():
            for text in self.fragments:
                yield SimpleNamespace(
                    text=text,
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=14,
                        candidates_token_count=8,
                        total_token_count=22,
                    ),
                )

        return responses()


def make_rag(models):
    return GeminiRAG(client=SimpleNamespace(aio=SimpleNamespace(models=models)))


def make_chunk(index=1):
    return RetrievedChunk(
        id=uuid4(),
        document_id=uuid4(),
        filename=f"Policy-{index}.pdf",
        page_number=index + 2,
        section_heading=f"Heading {index}",
        content=f"Relevant source {index}",
        score=0.02,
    )


def test_rag_citations_are_bound_only_to_provided_backend_chunks():
    models = FakeRAGModels(["Grounded statement [2]", " and invented [8]."])
    chunks = [make_chunk(1), make_chunk(2)]

    async def collect():
        return [event async for event in make_rag(models).stream_grounded_answer("Question", chunks)]

    events = asyncio.run(collect())
    token_text = "".join(event.data["text"] for event in events if event.event == "token")
    citations = next(event.data["citations"] for event in events if event.event == "citations")

    assert token_text == "Grounded statement [2] and invented ."
    assert len(citations) == 1
    assert citations[0]["chunk_id"] == str(chunks[1].id)
    assert citations[0]["document_id"] == str(chunks[1].document_id)
    assert citations[0]["filename"] == chunks[1].filename
    assert citations[0]["page_number"] == chunks[1].page_number


def test_query_contextualization_uses_only_the_last_six_turns():
    models = FakeRAGModels([])
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"message-{index}"}
        for index in range(14)
    ]

    rewritten = asyncio.run(
        make_rag(models).contextualize_query("What about its limit?", history)
    )

    prompt = models.calls[0][1]["contents"]
    assert rewritten == "standalone query"
    assert "message-0" not in prompt
    assert ">message-1</message>" not in prompt
    assert "message-2" in prompt
    assert "message-13" in prompt


def test_rag_returns_explicit_insufficient_evidence_without_calling_gemini():
    models = FakeRAGModels([])

    async def collect():
        return [event async for event in make_rag(models).stream_grounded_answer("Question", [])]

    events = asyncio.run(collect())

    assert events[0] == RAGEvent("token", {"text": INSUFFICIENT_EVIDENCE_ANSWER})
    assert events[1] == RAGEvent("citations", {"citations": []})
    assert models.calls == []


def test_conversation_title_from_prompt_truncates_at_a_word_boundary():
    assert chat_api._conversation_title_from_prompt(
        "Alpha beta gamma delta",
        max_length=15,
    ) == "Alpha beta…"


def test_listing_conversations_backfills_titles_from_first_user_message():
    organization_id = uuid4()
    user_id = uuid4()
    conversation = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        user_id=user_id,
        title="New conversation",
    )
    first_prompt = "How does the annual leave policy work?"
    db = FakeAsyncSession(conversation, [conversation], [(conversation.id, first_prompt)])

    conversations = asyncio.run(
        chat_api.list_conversations(
            db,
            SimpleNamespace(id=user_id),
            SimpleNamespace(organization_id=organization_id),
        )
    )

    assert conversations[0].title == first_prompt
    assert db.commits == 1
    statement = db.statements[0]
    assert "messages.organization_id" in str(statement)
    assert "messages.conversation_id" in str(statement)
    assert organization_id in statement.compile().params.values()


class FakeResult:
    def __init__(self, values=()):
        self.values = list(values)

    def all(self):
        return self.values


class FakeAsyncSession:
    def __init__(self, conversation, messages=(), citation_rows=()):
        self.conversation = conversation
        self.messages = list(messages)
        self.citation_rows = list(citation_rows)
        self.statements = []
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    async def scalar(self, _statement):
        return self.conversation

    async def scalars(self, _statement):
        return FakeResult(self.messages)

    async def execute(self, statement):
        self.statements.append(statement)
        return FakeResult(self.citation_rows)

    def add(self, instance):
        if getattr(instance, "id", None) is None:
            instance.id = uuid4()
        self.added.append(instance)

    async def commit(self):
        self.commits += 1

    async def flush(self):
        for instance in self.added:
            if getattr(instance, "id", None) is None:
                instance.id = uuid4()

    async def refresh(self, instance):
        if instance.id is None:
            instance.id = uuid4()
        instance.created_at = datetime.now(timezone.utc)

    async def rollback(self):
        self.rollbacks += 1


def test_chat_sse_stream_persists_messages_citations_and_usage(monkeypatch):
    user_id = uuid4()
    organization_id = uuid4()
    conversation = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        knowledge_base_id=uuid4(),
        user_id=user_id,
        title="New conversation",
    )
    db = FakeAsyncSession(conversation)
    models = FakeRAGModels(["Employees can claim approved costs [1]."])
    chunk = make_chunk(1)
    rag = make_rag(models)
    monkeypatch.setattr(chat_api, "GeminiRAG", lambda: rag)
    monkeypatch.setattr(
        chat_api,
        "EmbeddingClient",
        lambda: SimpleNamespace(
            embed_texts=lambda *_args, **_kwargs: SimpleNamespace(
                vectors=[[0.1] * 1536],
                total_tokens=3,
                total_characters=20,
            ),
            close=lambda: None,
        ),
    )
    retrieve_calls = []

    async def retrieve(**kwargs):
        retrieve_calls.append(kwargs)
        return [chunk]

    monkeypatch.setattr(chat_api, "retrieve_chunks", retrieve)

    response = asyncio.run(
        chat_api.send_message(
            conversation.id,
            chat_api.ChatMessageCreate(content="What can I claim?"),
            db,
            SimpleNamespace(id=user_id),
            SimpleNamespace(organization_id=organization_id),
        )
    )
    assert db.commits == 1
    assert any(
        isinstance(instance, Message) and instance.role == MessageRole.USER
        for instance in db.added
    )

    async def consume():
        return [chunk async for chunk in response.body_iterator]

    sse = "".join(asyncio.run(consume()))
    assert "event: token" in sse
    assert "event: citations" in sse
    assert "event: done" in sse
    assert "event: error" not in sse
    assert db.commits == 2
    assert conversation.title == "What can I claim?"
    user_message = next(
        instance
        for instance in db.added
        if isinstance(instance, Message) and instance.role == MessageRole.USER
    )
    assert str(user_message.id) in sse
    assert sum(isinstance(instance, Citation) for instance in db.added) == 1
    assistant_messages = [
        instance
        for instance in db.added
        if isinstance(instance, Message) and instance.role == MessageRole.ASSISTANT
    ]
    assert assistant_messages[0].content == "Employees can claim approved costs [1]."
    assert retrieve_calls[0]["mode"] == "hybrid"
    assert retrieve_calls[0]["organization_id"] == organization_id
    assert retrieve_calls[0]["knowledge_base_id"] == conversation.knowledge_base_id
    assert models.calls[-1][1]["model"] == settings.gemini_chat_model


def test_conversation_detail_includes_persisted_citation_sources():
    user_id = uuid4()
    organization_id = uuid4()
    conversation = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        knowledge_base_id=uuid4(),
        user_id=user_id,
        title="Travel policy",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    message = SimpleNamespace(
        id=uuid4(),
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content="Claim approved costs [1].",
        token_count=12,
        created_at=datetime.now(timezone.utc),
    )
    citation = SimpleNamespace(
        message_id=message.id,
        citation_index=1,
        chunk_id=uuid4(),
    )
    chunk = SimpleNamespace(
        id=citation.chunk_id,
        document_id=uuid4(),
        page_number=4,
        section_heading="Reimbursement",
        content="Approved expenses are reimbursable.",
    )
    document = SimpleNamespace(id=chunk.document_id, filename="policy.pdf")
    db = FakeAsyncSession(conversation, [message], [(citation, chunk, document)])

    result = asyncio.run(
        chat_api.get_conversation(
            conversation.id,
            db,
            SimpleNamespace(id=user_id),
            SimpleNamespace(organization_id=organization_id),
        )
    )

    assert len(result.messages[0].citations) == 1
    persisted = result.messages[0].citations[0]
    assert persisted.citation_index == 1
    assert persisted.chunk_id == chunk.id
    assert persisted.document_id == document.id
    assert persisted.filename == "policy.pdf"
    assert persisted.page_number == 4
    assert persisted.section_heading == "Reimbursement"
    assert persisted.excerpt == chunk.content
    statement = db.statements[0]
    assert "citations.organization_id" in str(statement)
    assert "document_chunks.organization_id" in str(statement)
    assert "documents.organization_id" in str(statement)
    assert organization_id in statement.compile().params.values()
