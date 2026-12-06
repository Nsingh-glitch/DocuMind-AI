import logging
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ExternalConnection,
    KnowledgeBase,
)
from app.services.crypto import decrypt_secret
from app.services.integrations.sync import (
    get_external_document_versions,
    sync_external_document,
)

NOTION_API_BASE_URL = "https://api.notion.com"
NOTION_VERSION = "2026-03-11"
MAX_CHILD_DEPTH = 4
MAX_CHILD_PAGES = 20
MAX_CHILD_BLOCKS = 2_000
logger = logging.getLogger(__name__)


class NotionAPIError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(message)


def _plain_rich_text(rich_text: Any) -> str:
    if not isinstance(rich_text, list):
        return ""
    pieces: list[str] = []
    for item in rich_text:
        if not isinstance(item, dict):
            continue
        text = str(
            item.get("plain_text")
            or (item.get("text") or {}).get("content")
            or ""
        )
        annotations = item.get("annotations") or {}
        if annotations.get("code"):
            text = f"`{text}`"
        else:
            if annotations.get("bold"):
                text = f"**{text}**"
            if annotations.get("italic"):
                text = f"*{text}*"
            if annotations.get("strikethrough"):
                text = f"~~{text}~~"
        href = item.get("href") or (
            (item.get("text") or {}).get("link") or {}
        ).get("url")
        if href:
            text = f"[{text}]({href})"
        pieces.append(text)
    return "".join(pieces)


def _page_title(page: dict[str, Any]) -> str:
    direct_title = _plain_rich_text(page.get("title"))
    if direct_title:
        return direct_title
    properties = page.get("properties") or {}
    for property_value in properties.values():
        if not isinstance(property_value, dict):
            continue
        if property_value.get("type") == "title" or "title" in property_value:
            title = _plain_rich_text(property_value.get("title"))
            if title:
                return title
    return "Untitled Notion page"


def _parse_provider_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _page_payload(page: dict[str, Any]) -> dict[str, Any]:
    page_id = str(page.get("id") or "")
    edited = page.get("last_edited_time")
    if not page_id or not edited:
        raise ValueError("Notion returned a page without an ID or edit timestamp")
    return {
        "id": page_id,
        "title": _page_title(page),
        "url": str(page.get("url") or f"https://www.notion.so/{page_id.replace('-', '')}"),
        "last_edited_time": _parse_provider_datetime(str(edited)),
    }


class NotionClient:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client or httpx.AsyncClient(timeout=30.0)
        self._owns_client = client is None

    async def __aenter__(self) -> "NotionClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        access_token: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }
        response = await self.client.request(
            method,
            f"{NOTION_API_BASE_URL}{path}",
            headers=headers,
            **kwargs,
        )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            try:
                message = str(response.json().get("message") or "Notion request failed")
            except (ValueError, AttributeError):
                message = "Notion request failed"
            raise NotionAPIError(response.status_code, message) from error
        result = response.json()
        if not isinstance(result, dict):
            raise NotionAPIError(response.status_code, "Notion returned an invalid response")
        return result

    async def validate_token(self, access_token: str) -> dict[str, Any]:
        return await self._request("GET", "/v1/users/me", access_token)

    async def exchange_oauth_code(
        self,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> dict[str, Any]:
        import base64

        credentials = base64.b64encode(
            f"{client_id}:{client_secret}".encode("utf-8")
        ).decode("ascii")
        response = await self.client.post(
            f"{NOTION_API_BASE_URL}/v1/oauth/token",
            headers={
                "Authorization": f"Basic {credentials}",
                "Notion-Version": NOTION_VERSION,
                "Content-Type": "application/json",
            },
            json={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            try:
                message = str(response.json().get("message") or "Notion authorization failed")
            except (ValueError, AttributeError):
                message = "Notion authorization failed"
            raise NotionAPIError(response.status_code, message) from error
        result = response.json()
        if not isinstance(result, dict) or not result.get("access_token"):
            raise NotionAPIError(response.status_code, "Notion returned no access token")
        return result

    async def list_pages(
        self,
        access_token: str,
        query: str | None = None,
        start_cursor: str | None = None,
        page_size: int = 100,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "filter": {"property": "object", "value": "page"},
            "page_size": max(1, min(page_size, 100)),
        }
        if query:
            payload["query"] = query
        if start_cursor:
            payload["start_cursor"] = start_cursor
        result = await self._request(
            "POST",
            "/v1/search",
            access_token,
            json=payload,
        )
        pages = [
            _page_payload(item)
            for item in result.get("results") or []
            if isinstance(item, dict) and item.get("object") == "page"
        ]
        return {
            "pages": pages,
            "next_cursor": result.get("next_cursor") if result.get("has_more") else None,
        }

    async def get_page(self, access_token: str, page_id: str) -> dict[str, Any]:
        page = await self._request("GET", f"/v1/pages/{page_id}", access_token)
        return _page_payload(page)

    async def _list_children(self, access_token: str, block_id: str) -> list[dict[str, Any]]:
        cursor: str | None = None
        cursors: set[str] = set()
        blocks: list[dict[str, Any]] = []
        for _ in range(MAX_CHILD_PAGES):
            params: dict[str, Any] = {"page_size": 100}
            if cursor:
                params["start_cursor"] = cursor
            result = await self._request(
                "GET",
                f"/v1/blocks/{block_id}/children",
                access_token,
                params=params,
            )
            blocks.extend(
                item for item in result.get("results") or [] if isinstance(item, dict)
            )
            if len(blocks) > MAX_CHILD_BLOCKS:
                raise NotionAPIError(413, "Notion page contains too many blocks to export safely")
            if not result.get("has_more"):
                return blocks
            next_cursor = result.get("next_cursor")
            if not next_cursor or next_cursor in cursors:
                raise NotionAPIError(502, "Notion pagination returned an invalid cursor")
            cursors.add(next_cursor)
            cursor = next_cursor
        raise NotionAPIError(413, "Notion page has too many block pages to export safely")

    async def _render_blocks(
        self,
        access_token: str,
        blocks: list[dict[str, Any]],
        depth: int,
        list_depth: int = 0,
    ) -> str:
        rendered: list[str] = []
        for block in blocks:
            block_type = str(block.get("type") or "")
            body = block.get(block_type) or {}
            text = _plain_rich_text(body.get("rich_text"))
            line = ""
            if block_type == "paragraph":
                line = text
            elif block_type in {"heading_1", "heading_2", "heading_3"}:
                level = int(block_type[-1])
                line = f'{"#" * level} {text}'
            elif block_type == "bulleted_list_item":
                line = f'{"  " * list_depth}- {text}'
            elif block_type == "numbered_list_item":
                line = f'{"  " * list_depth}1. {text}'
            elif block_type == "quote":
                line = "\n".join(f"> {part}" for part in text.splitlines() or [""])
            elif block_type == "callout":
                icon = body.get("icon") or {}
                emoji = icon.get("emoji", "") if icon.get("type") == "emoji" else ""
                line = f"> {emoji} {text}".rstrip()
            elif block_type == "code":
                language = str(body.get("language") or "")
                line = f"```{language}\n{text}\n```"
            elif block_type == "divider":
                line = "---"
            elif block_type == "child_page":
                line = str(body.get("title") or "Untitled child page")
            elif block_type == "table":
                table_blocks = await self._list_children(access_token, str(block.get("id")))
                line = _table_to_markdown(table_blocks)
            elif block_type == "table_row":
                continue

            if block.get("has_children") and depth < MAX_CHILD_DEPTH and block_type != "table":
                children = await self._list_children(
                    access_token,
                    str(block.get("id")),
                )
                child_list_depth = (
                    list_depth + 1
                    if block_type in {"bulleted_list_item", "numbered_list_item"}
                    else list_depth
                )
                nested = await self._render_blocks(
                    access_token,
                    children,
                    depth + 1,
                    child_list_depth,
                )
                if nested:
                    line = f"{line}\n{nested}" if line else nested

            if line.strip():
                rendered.append(line)
        return "\n".join(rendered).rstrip()

    async def export_page_to_markdown(self, access_token: str, page_id: str) -> str:
        blocks = await self._list_children(access_token, page_id)
        return await self._render_blocks(access_token, blocks, depth=0)


def _table_to_markdown(blocks: list[dict[str, Any]]) -> str:
    rows = []
    for block in blocks:
        if block.get("type") != "table_row":
            continue
        cells = (block.get("table_row") or {}).get("cells") or []
        rows.append(
            [
                _plain_rich_text(cell).replace("|", r"\|").replace("\n", " / ")
                for cell in cells
            ]
        )
    if not rows:
        return ""
    width = max(len(row) for row in rows)

    def format_row(row: list[str]) -> str:
        values = row + [""] * (width - len(row))
        return "| " + " | ".join(values) + " |"

    return "\n".join(
        [
            format_row(rows[0]),
            "| " + " | ".join("---" for _ in range(width)) + " |",
            *(format_row(row) for row in rows[1:]),
        ]
    )


async def list_pages(
    access_token: str,
    query: str | None = None,
    start_cursor: str | None = None,
) -> dict[str, Any]:
    async with NotionClient() as notion:
        return await notion.list_pages(access_token, query, start_cursor)


async def export_page_to_markdown(access_token: str, page_id: str) -> str:
    async with NotionClient() as notion:
        return await notion.export_page_to_markdown(access_token, page_id)


def _markdown_filename(title: str) -> str:
    safe_title = re.sub(r"[^\w .()-]+", "_", title, flags=re.UNICODE).strip(" .")
    return f"{(safe_title or 'notion-page')[:220]}.md"


async def sync_pages_to_kb(
    db: AsyncSession,
    notion: NotionClient,
    connection: ExternalConnection,
    knowledge_base: KnowledgeBase,
    user_id: UUID,
    page_ids: list[str],
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, list[dict[str, Any]]]:
    if not connection.encrypted_access_token:
        raise NotionAPIError(409, "The Notion connection has no active access token")
    organization_id = connection.organization_id
    access_token = decrypt_secret(connection.encrypted_access_token)
    synced: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for page_id in page_ids:
        page_title = "Untitled Notion page"
        try:
            page = await notion.get_page(access_token, page_id)
            page_title = page["title"]
            last_modified = page["last_edited_time"]
            latest, _versions = await get_external_document_versions(
                db,
                organization_id=organization_id,
                knowledge_base_id=knowledge_base.id,
                provider="notion",
                resource_id=page_id,
            )
            if latest and latest.external_last_modified == last_modified:
                skipped.append(
                    {
                        "page_id": page_id,
                        "title": page_title,
                        "document_id": latest.id,
                        "version_number": latest.version_number,
                        "reason": "unchanged",
                    }
                )
                continue
            body = await notion.export_page_to_markdown(access_token, page_id)
            markdown = f"# {page_title}\n\n{body}".strip() + "\n"
            content = markdown.encode("utf-8")
            filename = _markdown_filename(page_title)
            result_type, result_item = await sync_external_document(
                db,
                organization_id=organization_id,
                knowledge_base=knowledge_base,
                user_id=user_id,
                provider="notion",
                resource_id=page_id,
                filename=filename,
                content_type="text/markdown; charset=utf-8",
                content=content,
                external_url=page["url"],
                last_modified=last_modified,
                background_tasks=background_tasks,
            )
            item = {"page_id": page_id, "title": page_title, **result_item}
            if result_type == "skipped":
                skipped.append(item)
            elif result_type == "failed":
                failed.append(item)
            else:
                synced.append(item)
        except Exception as error:
            await db.rollback()
            if isinstance(error, NotionAPIError) and error.status_code in {401, 403}:
                connection.status = "error"
            logger.exception("Notion page %s failed to sync", page_id)
            failed.append(
                {
                    "page_id": page_id,
                    "title": page_title,
                    "reason": str(error) or "The page could not be imported",
                }
            )

    connection.last_synced_at = datetime.now(timezone.utc)
    await db.commit()
    return {"synced": synced, "skipped": skipped, "failed": failed}
