from types import SimpleNamespace
from uuid import uuid4

from app.db.models import DocumentStatus
from app.core.config import settings
from app.services.chunker import DocumentChunkData
from app.services.embeddings import EmbeddingBatch
from app.services.parser import DocumentParseError, DocumentParseErrorCode
from app.workers import tasks


class FakeSession:
    def __init__(self, document):
        self.document = document
        self.added = []
        self.added_many = []
        self.executed = []
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def scalar(self, _statement):
        return self.document

    def execute(self, statement):
        self.executed.append(statement)

    def add(self, instance):
        self.added.append(instance)

    def add_all(self, instances):
        self.added_many.extend(instances)

    def commit(self):
        self.commits += 1


class FakeSessionFactory:
    def __init__(self, document):
        self.document = document
        self.sessions = []

    def __call__(self):
        session = FakeSession(self.document)
        self.sessions.append(session)
        return session


def make_document(status=DocumentStatus.UPLOADED):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        uploaded_by_id=uuid4(),
        object_key="tenant/documents/source",
        filename="policy.pdf",
        status=status,
        error_code=None,
        error_message=None,
        page_count=None,
        chunk_count=0,
    )


def test_process_document_replaces_chunks_and_records_usage(monkeypatch):
    document = make_document()
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(tasks.storage, "download", lambda _key: b"pdf bytes")
    parsed_document = SimpleNamespace(page_count=2)
    monkeypatch.setattr(tasks, "parse_document", lambda *_args: parsed_document)
    chunks = [DocumentChunkData("indexed text", page_number=1, section_heading="Policy")]
    monkeypatch.setattr(tasks, "chunk_document", lambda _parsed: chunks)
    monkeypatch.setattr(
        tasks,
        "EmbeddingClient",
        lambda: SimpleNamespace(
            embed_texts=lambda _texts, **_kwargs: EmbeddingBatch(
                [[0.1] * 1536], 12, 21
            ),
            close=lambda: None,
        ),
    )

    result = tasks.process_document_task.run(str(document.id))

    assert result["status"] == "completed"
    assert document.status == DocumentStatus.COMPLETED
    assert document.page_count == 2
    assert document.chunk_count == 1
    assert len(session_factory.sessions[1].added_many) == 1
    chunk = session_factory.sessions[1].added_many[0]
    assert chunk.section_heading == "Policy"
    assert chunk.page_number == 1
    assert any(getattr(row, "event_type", None) == "document_indexing" for row in session_factory.sessions[1].added)


def test_process_document_is_idempotent_after_success(monkeypatch):
    document = make_document(status=DocumentStatus.READY)
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(
        tasks.storage,
        "download",
        lambda _key: (_ for _ in ()).throw(AssertionError("ready document was downloaded")),
    )

    result = tasks.process_document_task.run(str(document.id))

    assert result["status"] == "already_ready"
    assert len(session_factory.sessions) == 1
    assert session_factory.sessions[0].commits == 0


def test_duplicate_task_does_not_process_document_already_in_progress(monkeypatch):
    document = make_document(status=DocumentStatus.PROCESSING)
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(
        tasks.storage,
        "download",
        lambda _key: (_ for _ in ()).throw(AssertionError("duplicate task downloaded source")),
    )

    result = tasks.process_document_task.run(str(document.id))

    assert result["status"] == "already_processing"
    assert session_factory.sessions[0].commits == 0


def test_permanent_parse_error_marks_document_failed_without_embedding(monkeypatch):
    document = make_document()
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(tasks.storage, "download", lambda _key: b"bad pdf")

    def fail_parse(*_args):
        raise DocumentParseError(
            DocumentParseErrorCode.CORRUPTED_PDF,
            "The PDF is corrupt",
        )

    monkeypatch.setattr(tasks, "parse_document", fail_parse)
    monkeypatch.setattr(
        tasks,
        "EmbeddingClient",
        lambda: (_ for _ in ()).throw(AssertionError("embedding must not run")),
    )

    result = tasks.process_document_task.run(str(document.id))

    assert result["status"] == "failed"
    assert document.status == DocumentStatus.FAILED
    assert document.error_code == DocumentParseErrorCode.CORRUPTED_PDF
    assert any(
        getattr(row, "event_type", None) == "document_indexing_failed"
        for row in session_factory.sessions[1].added
    )


def test_transient_storage_error_schedules_task_retry(monkeypatch):
    document = make_document()
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(
        tasks.storage,
        "download",
        lambda _key: (_ for _ in ()).throw(TimeoutError("temporary storage timeout")),
    )
    scheduled = []

    class RetryScheduled(Exception):
        pass

    def retry(**kwargs):
        scheduled.append(kwargs)
        raise RetryScheduled

    monkeypatch.setattr(tasks.process_document_task, "retry", retry)

    try:
        tasks.process_document_task.run(str(document.id))
    except RetryScheduled:
        pass
    else:
        raise AssertionError("transient storage errors must schedule a retry")

    assert len(scheduled) == 1
    assert scheduled[0]["countdown"] == 2
    assert document.status == DocumentStatus.PROCESSING


def test_inline_indexer_marks_unexpected_failures_failed(monkeypatch):
    document = make_document()
    session_factory = FakeSessionFactory(document)
    monkeypatch.setattr(settings, "task_execution_mode", "inline")
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(
        tasks.storage,
        "download",
        lambda _key: (_ for _ in ()).throw(TimeoutError("temporary storage timeout")),
    )

    result = tasks.run_document_indexing(str(document.id))

    assert result == {
        "status": "failed",
        "document_id": str(document.id),
        "error_code": "INDEXING_FAILED",
    }
    assert document.status == DocumentStatus.FAILED
    assert document.error_code == "INDEXING_FAILED"
