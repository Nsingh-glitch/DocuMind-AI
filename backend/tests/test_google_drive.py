import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
from fastapi import BackgroundTasks
from pydantic import SecretStr

from app.core.config import settings
from app.db.models import Document
from app.services.crypto import decrypt_secret, encrypt_secret
from app.services.integrations.google_drive import (
    GOOGLE_DRIVE_SCOPE,
    GOOGLE_DOCX_MIME,
    GoogleDriveClient,
    build_authorization_url,
    get_valid_access_token,
)
from app.services.integrations.google_drive_sync import resync_google_drive_files


class FakeResult:
    def __init__(self, values):
        self.values = values

    def all(self):
        return list(self.values)


class FakeAsyncSession:
    def __init__(self, documents=None):
        self.documents = list(documents or [])
        self.commits = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None

    async def scalars(self, _statement):
        return FakeResult(self.documents)

    async def scalar(self, _statement):
        return next(
            (document for document in self.documents if document.is_latest_version),
            None,
        )

    def add(self, document):
        self.documents.append(document)


def test_google_drive_authorization_requests_only_picker_safe_scopes(monkeypatch):
    monkeypatch.setattr(settings, "google_drive_client_id", "client-id")
    monkeypatch.setattr(settings, "google_drive_client_secret", SecretStr("client-secret"))
    monkeypatch.setattr(settings, "google_drive_redirect_uri", "https://app.test/callback")

    query = parse_qs(urlparse(build_authorization_url("signed-state")).query)

    assert query["scope"] == [GOOGLE_DRIVE_SCOPE]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["state"] == ["signed-state"]
    assert "drive.readonly" not in query["scope"][0]
    assert query["scope"][0].split() == [
        "https://www.googleapis.com/auth/drive.file",
        "openid",
        "email",
    ]


def test_get_valid_access_token_refreshes_and_reencrypts_expired_token(monkeypatch):
    async def run() -> None:
        monkeypatch.setattr(settings, "google_drive_client_id", "client-id")
        monkeypatch.setattr(settings, "google_drive_client_secret", SecretStr("client-secret"))
        connection = SimpleNamespace(
            encrypted_access_token=encrypt_secret("expired-access"),
            encrypted_refresh_token=encrypt_secret("refresh-secret"),
            token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        db = FakeAsyncSession()
        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            assert request.url == "https://oauth2.googleapis.com/token"
            body = parse_qs(request.content.decode("ascii"))
            assert body["grant_type"] == ["refresh_token"]
            assert body["refresh_token"] == ["refresh-secret"]
            return httpx.Response(
                200,
                json={"access_token": "fresh-access", "expires_in": 3600},
            )

        client = GoogleDriveClient(
            httpx.AsyncClient(transport=httpx.MockTransport(handler))
        )
        token = await get_valid_access_token(db, connection, client=client)
        assert token == "fresh-access"
        assert decrypt_secret(connection.encrypted_access_token) == "fresh-access"
        assert decrypt_secret(connection.encrypted_refresh_token) == "refresh-secret"
        assert connection.token_expires_at > datetime.now(timezone.utc)
        assert db.commits == 1
        assert len(requests) == 1
        await client.client.aclose()

    asyncio.run(run())


def test_google_drive_download_exports_native_docs_and_downloads_binary_pdf():
    async def run() -> None:
        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/drive/v3/files/doc-id":
                return httpx.Response(
                    200,
                    json={
                        "id": "doc-id",
                        "name": "Project Brief",
                        "mimeType": "application/vnd.google-apps.document",
                        "modifiedTime": "2026-03-11T12:00:00Z",
                        "webViewLink": "https://drive.google.com/doc-id",
                    },
                )
            if request.url.path == "/drive/v3/files/doc-id/export":
                assert request.url.params["mimeType"] == GOOGLE_DOCX_MIME
                return httpx.Response(200, content=b"docx-bytes")
            if request.url.path == "/drive/v3/files/pdf-id" and request.url.params.get("alt") != "media":
                return httpx.Response(
                    200,
                    json={
                        "id": "pdf-id",
                        "name": "Pilot Report.pdf",
                        "mimeType": "application/pdf",
                        "modifiedTime": "2026-03-12T12:00:00Z",
                        "size": "9",
                    },
                )
            if request.url.params.get("alt") == "media":
                return httpx.Response(200, content=b"%PDF-data")
            return httpx.Response(404, json={"error": {"message": "unexpected request"}})

        drive = GoogleDriveClient(
            httpx.AsyncClient(transport=httpx.MockTransport(handler))
        )
        native_doc = await drive.download_file("token", "doc-id")
        pdf = await drive.download_file("token", "pdf-id")
        assert native_doc.filename == "Project Brief.docx"
        assert native_doc.content_type == GOOGLE_DOCX_MIME
        assert native_doc.content == b"docx-bytes"
        assert native_doc.web_view_link == "https://drive.google.com/doc-id"
        assert pdf.filename == "Pilot Report.pdf"
        assert pdf.content == b"%PDF-data"
        assert any(
            request.url.path.endswith("/doc-id/export")
            and request.url.params.get("mimeType") == GOOGLE_DOCX_MIME
            for request in requests
        )
        await drive.client.aclose()

    asyncio.run(run())


def test_google_drive_resync_creates_new_version_for_modified_file(monkeypatch):
    async def run() -> None:
        organization_id = uuid4()
        knowledge_base_id = uuid4()
        user_id = uuid4()
        modified_time = datetime(2026, 3, 12, 12, tzinfo=timezone.utc)
        previous = SimpleNamespace(
            id=uuid4(),
            organization_id=organization_id,
            knowledge_base_id=knowledge_base_id,
            external_provider="google_drive",
            external_resource_id="drive-file-id",
            external_last_modified=datetime(2026, 3, 1, tzinfo=timezone.utc),
            version_number=1,
            is_latest_version=True,
        )
        db = FakeAsyncSession([previous])
        connection = SimpleNamespace(
            organization_id=organization_id,
            encrypted_access_token=encrypt_secret("drive-access"),
            encrypted_refresh_token=encrypt_secret("drive-refresh"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            last_synced_at=None,
        )
        knowledge_base = SimpleNamespace(id=knowledge_base_id)
        uploads = []

        async def fake_upload(*args):
            uploads.append(args)
            return "google-drive-object-key"

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/drive/v3/files/drive-file-id":
                if request.url.params.get("alt") == "media":
                    return httpx.Response(200, content=b"%PDF-new")
                return httpx.Response(
                    200,
                    json={
                        "id": "drive-file-id",
                        "name": "Roadmap.pdf",
                        "mimeType": "application/pdf",
                        "modifiedTime": modified_time.isoformat().replace("+00:00", "Z"),
                        "webViewLink": "https://drive.google.com/drive-file-id",
                        "size": "8",
                    },
                )
            return httpx.Response(404, json={"error": {"message": "unexpected request"}})

        monkeypatch.setattr(settings, "task_execution_mode", "inline")
        monkeypatch.setattr(
            "app.services.integrations.sync.storage.upload_bytes",
            fake_upload,
        )
        drive = GoogleDriveClient(
            httpx.AsyncClient(transport=httpx.MockTransport(handler))
        )
        result = await resync_google_drive_files(
            db,
            drive,
            connection,
            knowledge_base,
            user_id,
            BackgroundTasks(),
        )
        assert len(result["synced"]) == 1
        assert result["synced"][0]["version_number"] == 2
        assert not result["skipped"]
        assert previous.is_latest_version is False
        current = db.documents[-1]
        assert isinstance(current, Document)
        assert current.version_number == 2
        assert current.is_latest_version is True
        assert current.external_provider == "google_drive"
        assert current.external_last_modified == modified_time
        assert len(uploads) == 1
        assert connection.last_synced_at is not None
        await drive.client.aclose()

    asyncio.run(run())
