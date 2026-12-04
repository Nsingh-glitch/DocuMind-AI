import asyncio
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException, UploadFile

from app.api import documents as document_api
from app.core.config import settings
from app.db.models import DocumentStatus


class FakeAsyncSession:
    def __init__(self, scalar_values=()):
        self.scalar_values = list(scalar_values)
        self.statements = []
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    async def scalar(self, statement):
        self.statements.append(statement)
        return self.scalar_values.pop(0)

    def add(self, instance):
        self.added.append(instance)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def refresh(self, instance):
        now = datetime.now(timezone.utc)
        instance.created_at = now
        instance.updated_at = now
        if instance.chunk_count is None:
            instance.chunk_count = 0


def make_upload(filename="policy.pdf", content=b"%PDF-1.7\nsource"):
    return UploadFile(filename=filename, file=BytesIO(content))


def test_upload_rejects_unsupported_extensions_before_storage(monkeypatch):
    session = FakeAsyncSession([SimpleNamespace(is_active=True)])
    monkeypatch.setattr(
        document_api.storage,
        "upload",
        lambda *_args: (_ for _ in ()).throw(AssertionError("storage must not be used")),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            document_api.upload_documents(
                session,
                SimpleNamespace(id=uuid4()),
                SimpleNamespace(organization_id=uuid4()),
                background_tasks=BackgroundTasks(),
                knowledge_base_id=uuid4(),
                files=[make_upload("malware.exe", b"not a document")],
            )
        )

    assert error.value.status_code == 415


def test_upload_checks_organization_document_limit(monkeypatch):
    organization_id = uuid4()
    session = FakeAsyncSession(
        [
            SimpleNamespace(is_active=True),
            None,
            SimpleNamespace(is_active=True, max_documents=1),
            1,
        ]
    )
    monkeypatch.setattr(
        document_api.storage,
        "upload",
        lambda *_args: (_ for _ in ()).throw(AssertionError("quota must be checked first")),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            document_api.upload_documents(
                session,
                SimpleNamespace(id=uuid4()),
                SimpleNamespace(organization_id=organization_id),
                background_tasks=BackgroundTasks(),
                knowledge_base_id=uuid4(),
                files=[make_upload()],
            )
        )

    assert error.value.status_code == 409
    assert "limit of 1" in error.value.detail


def test_upload_rejects_content_already_in_knowledge_base(monkeypatch):
    session = FakeAsyncSession([SimpleNamespace(is_active=True), uuid4()])
    monkeypatch.setattr(
        document_api.storage,
        "upload",
        lambda *_args: (_ for _ in ()).throw(AssertionError("duplicate must not upload")),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            document_api.upload_documents(
                session,
                SimpleNamespace(id=uuid4()),
                SimpleNamespace(organization_id=uuid4()),
                background_tasks=BackgroundTasks(),
                knowledge_base_id=uuid4(),
                files=[make_upload()],
            )
        )

    assert error.value.status_code == 409
    assert "matching content" in error.value.detail


def test_upload_stores_file_and_enqueues_indexing(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    session = FakeAsyncSession(
        [
            SimpleNamespace(is_active=True),
            None,
            SimpleNamespace(is_active=True, max_documents=5),
            0,
        ]
    )
    uploaded = []
    queued = []

    async def store(org_id, kb_id, document_id, upload):
        uploaded.append((org_id, kb_id, document_id, upload.file.tell()))
        return f"organizations/{org_id}/{document_id}"

    monkeypatch.setattr(document_api.storage, "upload", store)
    monkeypatch.setattr(
        document_api.process_document_task,
        "delay",
        lambda document_id: queued.append(document_id),
    )

    response = asyncio.run(
        document_api.upload_documents(
            session,
            SimpleNamespace(id=uuid4()),
            SimpleNamespace(organization_id=organization_id),
            background_tasks=BackgroundTasks(),
            knowledge_base_id=knowledge_base_id,
            files=[make_upload()],
        )
    )

    assert len(response.documents) == 1
    assert response.documents[0].status.value == "uploaded"
    assert response.documents[0].checksum_sha256 is not None
    assert uploaded[0][:2] == (organization_id, knowledge_base_id)
    assert queued == [str(response.documents[0].id)]
    assert session.commits == 1


def test_inline_upload_schedules_shared_indexer_as_background_task(monkeypatch):
    organization_id = uuid4()
    knowledge_base_id = uuid4()
    session = FakeAsyncSession(
        [
            SimpleNamespace(is_active=True),
            None,
            SimpleNamespace(is_active=True, max_documents=5),
            0,
        ]
    )
    scheduled = []
    background_tasks = BackgroundTasks()
    monkeypatch.setattr(settings, "task_execution_mode", "inline")
    async def store(org_id, _kb_id, document_id, _upload):
        return f"{org_id}/{document_id}"

    monkeypatch.setattr(document_api.storage, "upload", store)
    monkeypatch.setattr(
        document_api,
        "run_document_indexing",
        lambda document_id: scheduled.append(document_id),
    )
    monkeypatch.setattr(
        document_api.process_document_task,
        "delay",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Celery must not be used")),
    )

    response = asyncio.run(
        document_api.upload_documents(
            session,
            SimpleNamespace(id=uuid4()),
            SimpleNamespace(organization_id=organization_id),
            background_tasks=background_tasks,
            knowledge_base_id=knowledge_base_id,
            files=[make_upload()],
        )
    )
    assert len(background_tasks.tasks) == 1
    assert background_tasks.tasks[0].func is document_api.run_document_indexing
    asyncio.run(background_tasks())
    assert scheduled == [str(response.documents[0].id)]


def test_inline_retry_schedules_shared_indexer_as_background_task(monkeypatch):
    document = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        status=DocumentStatus.FAILED,
        error_code="INDEXING_FAILED",
        error_message="Temporary issue",
        page_count=None,
        chunk_count=0,
    )
    session = FakeAsyncSession([document])
    background_tasks = BackgroundTasks()
    scheduled = []
    monkeypatch.setattr(settings, "task_execution_mode", "inline")
    monkeypatch.setattr(
        document_api,
        "run_document_indexing",
        lambda document_id: scheduled.append(document_id),
    )
    monkeypatch.setattr(
        document_api.process_document_task,
        "delay",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Celery must not be used")),
    )

    response = asyncio.run(
        document_api.retry_document(
            document.id,
            session,
            SimpleNamespace(organization_id=document.organization_id),
            background_tasks,
        )
    )
    assert response.status == DocumentStatus.UPLOADED
    assert len(background_tasks.tasks) == 1
    asyncio.run(background_tasks())
    assert scheduled == [str(document.id)]


def test_document_lookup_is_scoped_to_the_active_organization():
    organization_id = uuid4()
    session = FakeAsyncSession([None])

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            document_api.get_document(
                uuid4(),
                session,
                SimpleNamespace(organization_id=organization_id),
            )
        )

    statement = session.statements[0]
    assert "documents.organization_id" in str(statement)
    assert organization_id in statement.compile().params.values()
    assert error.value.status_code == 404
