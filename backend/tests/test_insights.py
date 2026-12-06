import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

from app.api import insights as insights_api
from app.schemas import InsightFAQ, InsightTopic
from app.services.insights import (
    MAX_INSIGHT_CONTEXT_CHARS,
    GeneratedKnowledgeBaseInsights,
    InsightExcerpt,
    _response_schema,
    build_insight_context,
)


class FakeResult:
    def __init__(self, values=()):
        self.values = list(values)

    def all(self):
        return self.values

    def one(self):
        return self.values[0]


class FakeInsightsSession:
    def __init__(self, knowledge_base, documents, chunks):
        self.knowledge_base = knowledge_base
        self.documents = documents
        self.chunks = chunks
        self.insight = None
        self.commits = 0
        self.statements = []

    async def scalar(self, statement):
        self.statements.append(statement)
        statement_text = str(statement)
        if "FROM knowledge_bases" in statement_text:
            return self.knowledge_base
        if "FROM kb_insights" in statement_text:
            return self.insight
        raise AssertionError(f"Unexpected scalar query: {statement_text}")

    async def scalars(self, statement):
        self.statements.append(statement)
        assert "FROM documents" in str(statement)
        return FakeResult(self.documents)

    async def execute(self, statement):
        self.statements.append(statement)
        statement_text = str(statement)
        if "document_chunks" in statement_text:
            return FakeResult(self.chunks)
        if "count(documents.id)" in statement_text:
            latest = max(
                (document.updated_at for document in self.documents),
                default=None,
            )
            return FakeResult([(len(self.documents), latest)])
        raise AssertionError(f"Unexpected query: {statement_text}")

    def add(self, insight):
        self.insight = insight

    async def commit(self):
        self.commits += 1


def _generated_insights(filename: str) -> GeneratedKnowledgeBaseInsights:
    return GeneratedKnowledgeBaseInsights(
        summary="The collection covers policies, timelines, responsibilities, and outcomes.",
        topics=[
            InsightTopic(
                title=f"Topic {index}",
                description="A recurring supported topic.",
                document_count=1,
                sample_documents=[filename],
            )
            for index in range(4)
        ],
        faqs=[
            InsightFAQ(
                question=f"Question {index}?",
                answer="A concise answer supported by the source.",
                source_documents=[filename],
            )
            for index in range(5)
        ],
    )


def test_insights_generation_is_cached_and_stale_when_latest_document_changes(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    document_id = uuid4()
    updated_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    knowledge_base = SimpleNamespace(
        id=knowledge_base_id,
        organization_id=organization_id,
        is_active=True,
    )
    documents = [
        SimpleNamespace(
            id=document_id,
            filename="handbook.pdf",
            chunk_count=3,
            updated_at=updated_at,
        )
    ]
    chunks = [
        SimpleNamespace(
            document_id=document_id,
            page_number=1,
            section_heading="Overview",
            content="The organization sets annual priorities.",
        )
    ]
    db = FakeInsightsSession(knowledge_base, documents, chunks)

    class FakeInsightsService:
        calls = 0

        async def generate(self, excerpts, document_count):
            type(self).calls += 1
            assert document_count == 1
            assert excerpts[0].filename == "handbook.pdf"
            return _generated_insights("handbook.pdf")

        async def close(self):
            return None

    monkeypatch.setattr(
        insights_api,
        "KnowledgeBaseInsightsService",
        FakeInsightsService,
    )
    membership = SimpleNamespace(organization_id=organization_id)

    empty = asyncio.run(
        insights_api.get_knowledge_base_insights(knowledge_base_id, db, membership)
    )
    assert empty.insights is None
    assert empty.completed_document_count == 1

    generated = asyncio.run(
        insights_api.generate_knowledge_base_insights(knowledge_base_id, db, membership)
    )
    assert generated.insights is not None
    assert generated.insights.summary.startswith("The collection")
    assert generated.is_stale is False
    assert db.commits == 1
    assert FakeInsightsService.calls == 1

    cached = asyncio.run(
        insights_api.get_knowledge_base_insights(knowledge_base_id, db, membership)
    )
    assert cached.insights is not None
    assert cached.insights.generated_at == generated.insights.generated_at
    assert cached.is_stale is False
    assert all(
        "organization_id" in str(statement)
        for statement in db.statements
        if "FROM knowledge_bases" in str(statement)
        or "FROM documents" in str(statement)
        or "FROM document_chunks" in str(statement)
        or "FROM kb_insights" in str(statement)
    )

    documents[0].updated_at = updated_at + timedelta(minutes=1)
    stale = asyncio.run(
        insights_api.get_knowledge_base_insights(knowledge_base_id, db, membership)
    )
    assert stale.is_stale is True
    assert stale.completed_document_count == 1

    documents.append(
        SimpleNamespace(
            id=uuid4(),
            filename="appendix.pdf",
            chunk_count=0,
            updated_at=updated_at + timedelta(minutes=2),
        )
    )
    count_stale = asyncio.run(
        insights_api.get_knowledge_base_insights(knowledge_base_id, db, membership)
    )
    assert count_stale.is_stale is True
    assert count_stale.completed_document_count == 2


def test_insights_context_is_bounded_and_samples_across_documents():
    excerpts = [
        InsightExcerpt(
            document_id=f"doc-{document_index}",
            filename=f"source-{document_index}.pdf",
            page_number=page,
            section_heading="Details",
            content="Evidence " * 1200,
        )
        for document_index in range(4)
        for page in (1, 3, 5)
    ]

    context = build_insight_context(excerpts, document_count=4)

    assert len(context) <= MAX_INSIGHT_CONTEXT_CHARS
    for document_index in range(4):
        assert f"source-{document_index}.pdf" in context
    assert context.count("<source ") <= 12


def test_insights_gemini_schema_uses_only_simple_types():
    schema = _response_schema().model_dump(exclude_none=True, by_alias=True)
    forbidden = {
        "format",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
    }

    def assert_simple(value):
        if isinstance(value, dict):
            assert forbidden.isdisjoint(value)
            assert not isinstance(value.get("description"), str)
            for child in value.values():
                assert_simple(child)
        elif isinstance(value, list):
            for child in value:
                assert_simple(child)

    assert_simple(schema)
