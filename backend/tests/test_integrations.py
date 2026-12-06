import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import BackgroundTasks
from pydantic import SecretStr

from app.api import integrations as integrations_api
from app.core.config import settings
from app.db.models import Document, DocumentStatus
from app.services import crypto
from app.services.crypto import decrypt_secret, encrypt_secret
from app.services.integrations.notion import (
    NOTION_VERSION,
    NotionClient,
    _page_title,
    sync_pages_to_kb,
)


def test_fernet_secret_round_trip_uses_deterministic_jwt_fallback(monkeypatch):
    monkeypatch.setattr(settings, "integrations_encryption_key", None)
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("unit-test-jwt-secret-with-at-least-thirty-two-characters"),
    )
    plaintext = "secret-notion-token-with-unicode-✓"

    ciphertext = encrypt_secret(plaintext)

    assert ciphertext != plaintext
    assert decrypt_secret(ciphertext) == plaintext


def test_oauth_state_is_signed_and_tenant_bound():
    organization_id = uuid4()
    user_id = uuid4()

    state = integrations_api._sign_oauth_state(organization_id, user_id)

    assert integrations_api._verify_oauth_state(state) == (organization_id, user_id)
    with pytest.raises(ValueError):
        integrations_api._verify_oauth_state(state + "tampered")


def test_notion_export_converts_nested_blocks_and_tables_with_httpx_mock():
    async def run() -> str:
        page_id = "root-page"
        request_versions = []

        def block(block_id: str, kind: str, text: str, children: bool = False):
            return {
                "id": block_id,
                "type": kind,
                "has_children": children,
                kind: {
                    "rich_text": [{"plain_text": text}],
                },
            }

        def handler(request: httpx.Request) -> httpx.Response:
            request_versions.append(request.headers.get("Notion-Version"))
            path = request.url.path
            results = {
                f"/v1/blocks/{page_id}/children": [
                    block("heading", "heading_1", "Roadmap"),
                    block("list", "bulleted_list_item", "Owner", children=True),
                    block("quote", "quote", "Keep delivery predictable."),
                    {
                        "id": "callout",
                        "type": "callout",
                        "has_children": False,
                        "callout": {
                            "icon": {"type": "emoji", "emoji": "💡"},
                            "rich_text": [{"plain_text": "Review risks weekly."}],
                        },
                    },
                    {
                        "id": "code",
                        "type": "code",
                        "has_children": False,
                        "code": {
                            "language": "python",
                            "rich_text": [{"plain_text": "print('ready')"}],
                        },
                    },
                    {
                        "id": "table",
                        "type": "table",
                        "has_children": True,
                        "table": {},
                    },
                ],
                "/v1/blocks/list/children": [
                    block("nested", "numbered_list_item", "Review", children=True),
                ],
                "/v1/blocks/nested/children": [
                    block("nested-bullet", "bulleted_list_item", "Check owners"),
                ],
                "/v1/blocks/table/children": [
                    {
                        "id": "header-row",
                        "type": "table_row",
                        "table_row": {
                            "cells": [
                                [{"plain_text": "Milestone"}],
                                [{"plain_text": "Date"}],
                            ]
                        },
                    },
                    {
                        "id": "body-row",
                        "type": "table_row",
                        "table_row": {
                            "cells": [
                                [{"plain_text": "Launch"}],
                                [{"plain_text": "2026-06-01"}],
                            ]
                        },
                    },
                ],
            }.get(path)
            if results is None:
                return httpx.Response(404, json={"message": "unexpected path"})
            return httpx.Response(
                200,
                json={"results": results, "has_more": False, "next_cursor": None},
            )

        client = NotionClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        markdown = await client.export_page_to_markdown("token", page_id)
        await client.client.aclose()
        assert all(version == NOTION_VERSION for version in request_versions)
        return markdown

    markdown = asyncio.run(run())
    assert "# Roadmap" in markdown
    assert "- Owner\n  1. Review\n    - Check owners" in markdown
    assert "> Keep delivery predictable." in markdown
    assert "> 💡 Review risks weekly." in markdown
    assert "```python\nprint('ready')\n```" in markdown
    assert "| Milestone | Date |\n| --- | --- |\n| Launch | 2026-06-01 |" in markdown


def test_notion_null_rich_text_links_are_safe_for_titles_and_markdown():
    rich_text = [
        {
            "type": "text",
            "text": {"content": "Notes", "link": None},
            "plain_text": "Notes",
            "href": None,
        }
    ]
    page = {
        "properties": {
            "Name": {
                "type": "title",
                "title": rich_text,
            }
        }
    }

    async def run() -> str:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/v1/blocks/page-id/children"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "paragraph-id",
                            "type": "paragraph",
                            "has_children": False,
                            "paragraph": {"rich_text": rich_text},
                        }
                    ],
                    "has_more": False,
                    "next_cursor": None,
                },
            )

        client = NotionClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        markdown = await client.export_page_to_markdown("token", "page-id")
        await client.client.aclose()
        return markdown

    assert _page_title(page) == "Notes"
    assert asyncio.run(run()) == "Notes"


def test_notion_sync_versions_modified_pages_and_skips_unchanged(monkeypatch):
    async def run() -> None:
        organization_id = uuid4()
        knowledge_base_id = uuid4()
        user_id = uuid4()
        page_id = str(uuid4())
        old_modified = datetime(2026, 2, 1, tzinfo=timezone.utc)
        new_modified = datetime(2026, 3, 11, 12, tzinfo=timezone.utc)
        previous = SimpleNamespace(
            id=uuid4(),
            organization_id=organization_id,
            knowledge_base_id=knowledge_base_id,
            external_provider="notion",
            external_resource_id=page_id,
            external_last_modified=old_modified,
            version_number=1,
            is_latest_version=True,
        )

        class FakeResult:
            def __init__(self, values):
                self.values = values

            def all(self):
                return list(self.values)

        class FakeDB:
            def __init__(self):
                self.documents = [previous]
                self.commits = 0

            async def scalars(self, _statement):
                return FakeResult(self.documents)

            def add(self, document):
                self.documents.append(document)

            async def commit(self):
                self.commits += 1

            async def rollback(self):
                return None

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == f"/v1/pages/{page_id}":
                return httpx.Response(
                    200,
                    json={
                        "id": page_id,
                        "url": f"https://www.notion.so/{page_id}",
                        "last_edited_time": "2026-03-11T12:00:00Z",
                        "properties": {
                            "Name": {
                                "type": "title",
                                "title": [{"plain_text": "Team Notes"}],
                            }
                        },
                    },
                )
            if request.url.path == f"/v1/blocks/{page_id}/children":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "paragraph",
                                "type": "paragraph",
                                "has_children": False,
                                "paragraph": {
                                    "rich_text": [{"plain_text": "Current project notes."}]
                                },
                            }
                        ],
                        "has_more": False,
                    },
                )
            return httpx.Response(404, json={"message": "unexpected path"})

        db = FakeDB()
        connection = SimpleNamespace(
            organization_id=organization_id,
            encrypted_access_token=encrypt_secret("notion-token"),
            last_synced_at=None,
        )
        knowledge_base = SimpleNamespace(id=knowledge_base_id)
        upload_calls = []

        async def fake_upload(*args):
            upload_calls.append(args)
            return "notion-object-key"

        monkeypatch.setattr(settings, "task_execution_mode", "inline")
        monkeypatch.setattr(
            "app.services.integrations.sync.storage.upload_bytes",
            fake_upload,
        )
        notion = NotionClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        imported = await sync_pages_to_kb(
            db,
            notion,
            connection,
            knowledge_base,
            user_id,
            [page_id],
            BackgroundTasks(),
        )
        assert imported["synced"][0]["version_number"] == 2
        assert previous.is_latest_version is False
        current = db.documents[-1]
        assert isinstance(current, Document)
        assert current.version_number == 2
        assert current.is_latest_version is True
        assert current.status == DocumentStatus.UPLOADED
        assert current.external_last_modified == new_modified
        assert len(upload_calls) == 1
        assert connection.last_synced_at is not None

        skipped = await sync_pages_to_kb(
            db,
            notion,
            connection,
            knowledge_base,
            user_id,
            [page_id],
            BackgroundTasks(),
        )
        assert skipped["skipped"][0]["reason"] == "unchanged"
        assert not skipped["synced"]
        assert len(db.documents) == 2
        assert len(upload_calls) == 1
        await notion.client.aclose()

    asyncio.run(run())
