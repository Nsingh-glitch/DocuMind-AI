import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import PurePath
from typing import Any
from urllib.parse import quote, urlencode
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import ExternalConnection
from app.services.crypto import decrypt_secret, encrypt_secret

GOOGLE_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_DRIVE_API_URL = "https://www.googleapis.com/drive/v3"
GOOGLE_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file openid email"
GOOGLE_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
GOOGLE_SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
MAX_OAUTH_STATE_AGE_SECONDS = 600
logger = logging.getLogger(__name__)


class GoogleDriveError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(message)


@dataclass(frozen=True)
class GoogleDriveFile:
    id: str
    title: str
    filename: str
    content_type: str
    content: bytes
    modified_time: datetime
    web_view_link: str | None


def parse_modified_time(metadata: dict[str, Any]) -> datetime:
    try:
        modified_time = datetime.fromisoformat(
            str(metadata["modifiedTime"]).replace("Z", "+00:00")
        )
    except (KeyError, ValueError) as error:
        raise GoogleDriveError(502, "Google returned no valid modifiedTime") from error
    return (
        modified_time
        if modified_time.tzinfo
        else modified_time.replace(tzinfo=timezone.utc)
    )


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def sign_oauth_state(organization_id: UUID, user_id: UUID) -> str:
    payload = json.dumps(
        {
            "organization_id": str(organization_id),
            "user_id": str(user_id),
            "expires_at": int(time.time()) + MAX_OAUTH_STATE_AGE_SECONDS,
            "nonce": secrets.token_urlsafe(18),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    encoded = _b64url_encode(payload)
    signature = hmac.new(
        settings.jwt_secret_key.get_secret_value().encode("utf-8"),
        f"google-drive-oauth:{encoded}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{_b64url_encode(signature)}"


def verify_oauth_state(state: str) -> tuple[UUID, UUID]:
    try:
        encoded, supplied_signature = state.split(".", maxsplit=1)
        expected = hmac.new(
            settings.jwt_secret_key.get_secret_value().encode("utf-8"),
            f"google-drive-oauth:{encoded}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        supplied = base64.urlsafe_b64decode(
            supplied_signature + "=" * (-len(supplied_signature) % 4)
        )
        if not hmac.compare_digest(expected, supplied):
            raise ValueError("Invalid OAuth state signature")
        payload = json.loads(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        if int(payload["expires_at"]) < int(time.time()):
            raise ValueError("OAuth state has expired")
        return UUID(payload["organization_id"]), UUID(payload["user_id"])
    except (
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
        binascii.Error,
    ) as error:
        raise ValueError("Invalid or expired Google Drive OAuth state") from error


def build_authorization_url(state: str) -> str:
    if not settings.google_drive_oauth_enabled:
        raise GoogleDriveError(503, "Google Drive OAuth is not configured")
    query = urlencode(
        {
            "client_id": settings.google_drive_client_id,
            "redirect_uri": settings.google_drive_redirect_uri,
            "response_type": "code",
            "scope": GOOGLE_DRIVE_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{GOOGLE_AUTHORIZATION_URL}?{query}"


class GoogleDriveClient:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client or httpx.AsyncClient(timeout=60.0)
        self._owns_client = client is None

    async def __aenter__(self) -> "GoogleDriveClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    @staticmethod
    def _raise_google_error(response: httpx.Response, message: str) -> None:
        try:
            payload = response.json()
            provider_message = (
                payload.get("error", {}).get("message")
                if isinstance(payload, dict)
                else None
            )
        except (ValueError, AttributeError):
            provider_message = None
        raise GoogleDriveError(
            response.status_code,
            str(provider_message or message),
        )

    async def _json_request(
        self,
        method: str,
        url: str,
        *,
        access_token: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        headers = dict(kwargs.pop("headers", {}))
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        response = await self.client.request(method, url, headers=headers, **kwargs)
        if not response.is_success:
            self._raise_google_error(response, "Google Drive request failed")
        try:
            result = response.json()
        except ValueError as error:
            raise GoogleDriveError(502, "Google returned invalid JSON") from error
        if not isinstance(result, dict):
            raise GoogleDriveError(502, "Google returned an invalid response")
        return result

    async def exchange_oauth_code(self, code: str) -> dict[str, Any]:
        response = await self.client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_drive_client_id or "",
                "client_secret": (
                    settings.google_drive_client_secret.get_secret_value()
                    if settings.google_drive_client_secret
                    else ""
                ),
                "redirect_uri": settings.google_drive_redirect_uri or "",
                "grant_type": "authorization_code",
            },
        )
        if not response.is_success:
            self._raise_google_error(response, "Google OAuth token exchange failed")
        try:
            result = response.json()
        except ValueError as error:
            raise GoogleDriveError(502, "Google returned invalid OAuth token data") from error
        if not isinstance(result, dict) or not result.get("access_token"):
            raise GoogleDriveError(502, "Google returned no access token")
        return result

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        response = await self.client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_drive_client_id or "",
                "client_secret": (
                    settings.google_drive_client_secret.get_secret_value()
                    if settings.google_drive_client_secret
                    else ""
                ),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if not response.is_success:
            self._raise_google_error(response, "Google OAuth token refresh failed")
        try:
            result = response.json()
        except ValueError as error:
            raise GoogleDriveError(502, "Google returned invalid refresh-token data") from error
        if not isinstance(result, dict) or not result.get("access_token"):
            raise GoogleDriveError(502, "Google returned no refreshed access token")
        return result

    async def get_user_email(self, access_token: str) -> str:
        result = await self._json_request(
            "GET",
            GOOGLE_USERINFO_URL,
            access_token=access_token,
        )
        email = result.get("email")
        if not isinstance(email, str) or not email.strip():
            raise GoogleDriveError(502, "Google did not return the connected account email")
        return email.strip()

    async def get_file_metadata(
        self,
        access_token: str,
        file_id: str,
    ) -> dict[str, Any]:
        return await self._json_request(
            "GET",
            f"{GOOGLE_DRIVE_API_URL}/files/{quote(file_id, safe='')}",
            access_token=access_token,
            params={
                "fields": "id,name,mimeType,modifiedTime,webViewLink,size",
            },
        )

    async def _download_response(
        self,
        access_token: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
    ) -> bytes:
        async with self.client.stream(
            "GET",
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            params=params,
        ) as response:
            if not response.is_success:
                await response.aread()
                self._raise_google_error(response, "Google Drive file download failed")
            content_length = response.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > settings.max_upload_size_bytes:
                        raise GoogleDriveError(
                            413,
                            f"The Google Drive file exceeds the {settings.max_upload_size_bytes}-byte limit",
                        )
                except ValueError as error:
                    raise GoogleDriveError(
                        502,
                        "Google returned an invalid Content-Length",
                    ) from error
            chunks: list[bytes] = []
            total_size = 0
            async for chunk in response.aiter_bytes():
                total_size += len(chunk)
                if total_size > settings.max_upload_size_bytes:
                    raise GoogleDriveError(
                        413,
                        f"The Google Drive file exceeds the {settings.max_upload_size_bytes}-byte limit",
                    )
                chunks.append(chunk)
            return b"".join(chunks)

    async def download_file(
        self,
        access_token: str,
        file_id: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> GoogleDriveFile:
        metadata = metadata or await self.get_file_metadata(access_token, file_id)
        returned_id = str(metadata.get("id") or file_id)
        title = str(metadata.get("name") or "Google Drive document")
        mime_type = str(metadata.get("mimeType") or "")
        size = metadata.get("size")
        if size is not None:
            try:
                if int(size) > settings.max_upload_size_bytes:
                    raise GoogleDriveError(
                        413,
                        f"The Google Drive file exceeds the {settings.max_upload_size_bytes}-byte limit",
                    )
            except (TypeError, ValueError) as error:
                raise GoogleDriveError(502, "Google returned an invalid file size") from error
        modified_time = parse_modified_time(metadata)

        if mime_type == "application/vnd.google-apps.document":
            content = await self._download_response(
                access_token,
                f"{GOOGLE_DRIVE_API_URL}/files/{quote(returned_id, safe='')}/export",
                params={"mimeType": GOOGLE_DOCX_MIME},
            )
            filename = _with_extension(title, ".docx")
            content_type = GOOGLE_DOCX_MIME
        elif mime_type == "application/vnd.google-apps.presentation":
            content = await self._download_response(
                access_token,
                f"{GOOGLE_DRIVE_API_URL}/files/{quote(returned_id, safe='')}/export",
                params={"mimeType": "application/pdf"},
            )
            filename = _with_extension(title, ".pdf")
            content_type = "application/pdf"
        elif mime_type == GOOGLE_SHEETS_MIME:
            csv_content = await self._download_response(
                access_token,
                f"{GOOGLE_DRIVE_API_URL}/files/{quote(returned_id, safe='')}/export",
                params={"mimeType": "text/csv"},
            )
            content = _csv_to_markdown(csv_content)
            if len(content) > settings.max_upload_size_bytes:
                raise GoogleDriveError(
                    413,
                    f"The exported Google Sheet exceeds the {settings.max_upload_size_bytes}-byte limit",
                )
            filename = _with_extension(title, ".md")
            content_type = "text/markdown; charset=utf-8"
        else:
            filename, content_type = _binary_file_type(title, mime_type)
            content = await self._download_response(
                access_token,
                f"{GOOGLE_DRIVE_API_URL}/files/{quote(returned_id, safe='')}",
                params={"alt": "media"},
            )

        return GoogleDriveFile(
            id=returned_id,
            title=title,
            filename=filename,
            content_type=content_type,
            content=content,
            modified_time=modified_time,
            web_view_link=(
                str(metadata["webViewLink"])
                if metadata.get("webViewLink")
                else None
            ),
        )


def _with_extension(name: str, extension: str) -> str:
    basename = PurePath(name).name.strip()
    stem = PurePath(basename).stem if PurePath(basename).suffix else basename
    stem = re.sub(r"[\x00-\x1f/\\]+", "_", stem).strip(" .")
    return f"{(stem or 'google-drive-document')[:220]}{extension}"


def _binary_file_type(name: str, mime_type: str) -> tuple[str, str]:
    extension = PurePath(name).suffix.lower()
    supported_by_extension = {
        ".pdf": ("application/pdf", ".pdf"),
        ".docx": (GOOGLE_DOCX_MIME, ".docx"),
        ".txt": ("text/plain; charset=utf-8", ".txt"),
        ".md": ("text/markdown; charset=utf-8", ".md"),
        ".markdown": ("text/markdown; charset=utf-8", ".md"),
    }
    supported_by_mime = {
        "application/pdf": ("application/pdf", ".pdf"),
        GOOGLE_DOCX_MIME: (GOOGLE_DOCX_MIME, ".docx"),
        "text/plain": ("text/plain; charset=utf-8", ".txt"),
        "text/markdown": ("text/markdown; charset=utf-8", ".md"),
    }
    match = supported_by_extension.get(extension) or supported_by_mime.get(mime_type)
    if match is None:
        raise GoogleDriveError(
            415,
            "Only PDF, DOCX, TXT, Markdown, Google Docs, Slides, and Sheets files are supported",
        )
    content_type, normalized_extension = match
    return _with_extension(name, normalized_extension), content_type


def _csv_to_markdown(content: bytes) -> bytes:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise GoogleDriveError(422, "Google Sheets export was not valid UTF-8 CSV") from error
    rows = csv.reader(io.StringIO(text))
    try:
        header = next(rows)
    except StopIteration as error:
        raise GoogleDriveError(422, "Google Sheets export contained no data") from error
    width = max(1, len(header))
    for row in rows:
        width = max(width, len(row))
    normalized_header = header + [""] * (width - len(header))
    rendered = [
        "| " + " | ".join(_escape_cell(cell) for cell in normalized_header) + " |"
    ]
    rendered.append("| " + " | ".join("---" for _ in range(width)) + " |")
    rows = csv.reader(io.StringIO(text))
    next(rows, None)
    for row in rows:
        cells = row + [""] * max(0, width - len(row))
        rendered.append("| " + " | ".join(_escape_cell(cell) for cell in cells) + " |")
    return "\n".join(rendered).encode("utf-8")


def _escape_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\r", " ").replace("\n", " ")


async def get_valid_access_token(
    db: AsyncSession,
    connection: ExternalConnection,
    *,
    client: GoogleDriveClient | None = None,
) -> str:
    if not connection.encrypted_access_token:
        raise GoogleDriveError(409, "Connect Google Drive before continuing")
    now = datetime.now(timezone.utc)
    expires_at = connection.token_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at is not None and expires_at > now + timedelta(seconds=60):
        return decrypt_secret(connection.encrypted_access_token)

    if not connection.encrypted_refresh_token:
        raise GoogleDriveError(409, "Reconnect Google Drive to refresh access")
    refresh_token = decrypt_secret(connection.encrypted_refresh_token)
    if client is not None:
        token_data = await client.refresh_access_token(refresh_token)
    else:
        async with GoogleDriveClient() as drive:
            token_data = await drive.refresh_access_token(refresh_token)
    access_token = str(token_data["access_token"])
    expires_in = int(token_data.get("expires_in", 3600))
    connection.encrypted_access_token = encrypt_secret(access_token)
    if token_data.get("refresh_token"):
        connection.encrypted_refresh_token = encrypt_secret(
            str(token_data["refresh_token"])
        )
    connection.token_expires_at = now + timedelta(seconds=max(1, expires_in))
    await db.commit()
    return access_token
