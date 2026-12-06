import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.api.deps import CurrentMembership, CurrentUser, DatabaseSession
from app.core.config import settings
from app.db.models import (
    Document,
    ExternalConnection,
    KnowledgeBase,
    Organization,
    OrganizationMember,
    User,
)
from app.schemas import (
    ExternalConnectionRead,
    ExternalProviderStatus,
    GoogleDriveOAuthStartRead,
    GoogleDrivePickerTokenRead,
    GoogleDriveResyncRequest,
    GoogleDriveSyncRequest,
    GoogleDriveSyncResponse,
    IntegrationsRead,
    NotionConnectTokenRequest,
    NotionOAuthStartRead,
    NotionPageRead,
    NotionPagesRead,
    NotionSyncRequest,
    NotionSyncResponse,
)
from app.services.crypto import decrypt_secret, encrypt_secret
from app.services.integrations.notion import (
    NOTION_API_BASE_URL,
    NotionAPIError,
    NotionClient,
    sync_pages_to_kb,
)
from app.services.integrations.google_drive import (
    GoogleDriveClient,
    GoogleDriveError,
    build_authorization_url as build_google_drive_authorization_url,
    get_valid_access_token,
    sign_oauth_state as sign_google_drive_oauth_state,
    verify_oauth_state as verify_google_drive_oauth_state,
)
from app.services.integrations.google_drive_sync import (
    resync_google_drive_files,
    sync_google_drive_files,
)

logger = logging.getLogger(__name__)
router = APIRouter()
_OAUTH_STATE_TTL_SECONDS = 600


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _sign_oauth_state(organization_id: UUID, user_id: UUID) -> str:
    payload = json.dumps(
        {
            "organization_id": str(organization_id),
            "user_id": str(user_id),
            "expires_at": int(time.time()) + _OAUTH_STATE_TTL_SECONDS,
            "nonce": secrets.token_urlsafe(18),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    encoded = _b64url_encode(payload)
    signature = hmac.new(
        settings.jwt_secret_key.get_secret_value().encode("utf-8"),
        f"notion-oauth:{encoded}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{_b64url_encode(signature)}"


def _verify_oauth_state(state: str) -> tuple[UUID, UUID]:
    try:
        encoded, supplied_signature = state.split(".", maxsplit=1)
        expected = hmac.new(
            settings.jwt_secret_key.get_secret_value().encode("utf-8"),
            f"notion-oauth:{encoded}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(
            expected,
            base64.urlsafe_b64decode(supplied_signature + "=" * (-len(supplied_signature) % 4)),
        ):
            raise ValueError("Invalid OAuth state signature")
        payload = json.loads(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        if int(payload["expires_at"]) < int(time.time()):
            raise ValueError("OAuth state has expired")
        return UUID(payload["organization_id"]), UUID(payload["user_id"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid or expired Notion OAuth state") from error


async def _find_connection(
    db: DatabaseSession,
    organization_id: UUID,
    *,
    provider: str = "notion",
) -> ExternalConnection | None:
    return await db.scalar(
        select(ExternalConnection).where(
            ExternalConnection.organization_id == organization_id,
            ExternalConnection.provider == provider,
        )
    )


async def _require_notion_connection(
    db: DatabaseSession,
    organization_id: UUID,
) -> ExternalConnection:
    connection = await _find_connection(db, organization_id)
    if (
        connection is None
        or connection.status != "connected"
        or not connection.encrypted_access_token
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Connect a Notion workspace before browsing or syncing pages.",
        )
    return connection


async def _require_google_drive_connection(
    db: DatabaseSession,
    organization_id: UUID,
) -> ExternalConnection:
    connection = await _find_connection(
        db,
        organization_id,
        provider="google_drive",
    )
    if (
        connection is None
        or connection.status != "connected"
        or not connection.encrypted_access_token
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Connect Google Drive before continuing.",
        )
    return connection


async def _save_notion_connection(
    db: DatabaseSession,
    organization_id: UUID,
    user_id: UUID,
    *,
    access_token: str,
    refresh_token: str | None,
    account_label: str | None,
    expires_at: datetime | None = None,
    provider_metadata: dict | None = None,
) -> ExternalConnection:
    connection = await db.scalar(
        select(ExternalConnection)
        .where(
            ExternalConnection.organization_id == organization_id,
            ExternalConnection.provider == "notion",
        )
        .with_for_update()
    )
    if connection is None:
        connection = ExternalConnection(
            organization_id=organization_id,
            created_by_user_id=user_id,
            provider="notion",
            status="connected",
            account_label=account_label,
            encrypted_access_token=encrypt_secret(access_token),
            encrypted_refresh_token=(
                encrypt_secret(refresh_token) if refresh_token else None
            ),
            token_expires_at=expires_at,
            provider_metadata=provider_metadata or {},
        )
        db.add(connection)
    else:
        connection.created_by_user_id = user_id
        connection.status = "connected"
        connection.account_label = account_label
        connection.encrypted_access_token = encrypt_secret(access_token)
        connection.encrypted_refresh_token = (
            encrypt_secret(refresh_token) if refresh_token else None
        )
        connection.token_expires_at = expires_at
        connection.provider_metadata = provider_metadata or {}
    await db.commit()
    await db.refresh(connection)
    return connection


async def _save_google_drive_connection(
    db: DatabaseSession,
    organization_id: UUID,
    user_id: UUID,
    *,
    access_token: str,
    refresh_token: str | None,
    account_label: str,
    expires_at: datetime,
    provider_metadata: dict | None = None,
) -> ExternalConnection:
    connection = await db.scalar(
        select(ExternalConnection)
        .where(
            ExternalConnection.organization_id == organization_id,
            ExternalConnection.provider == "google_drive",
        )
        .with_for_update()
    )
    if connection is None:
        connection = ExternalConnection(
            organization_id=organization_id,
            created_by_user_id=user_id,
            provider="google_drive",
            status="connected",
            account_label=account_label,
            encrypted_access_token=encrypt_secret(access_token),
            encrypted_refresh_token=(
                encrypt_secret(refresh_token) if refresh_token else None
            ),
            token_expires_at=expires_at,
            provider_metadata=provider_metadata or {},
        )
        db.add(connection)
    else:
        connection.created_by_user_id = user_id
        connection.status = "connected"
        connection.account_label = account_label
        connection.encrypted_access_token = encrypt_secret(access_token)
        if refresh_token:
            connection.encrypted_refresh_token = encrypt_secret(refresh_token)
        connection.token_expires_at = expires_at
        connection.provider_metadata = provider_metadata or {}
    await db.commit()
    await db.refresh(connection)
    return connection


def _notion_error(error: NotionAPIError) -> HTTPException:
    if error.status_code in {401, 403}:
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Notion did not authorize this request. Reconnect the workspace token.",
        )
    if error.status_code == 409:
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="The Notion API request failed. Please try again.",
    )


def _google_drive_error(error: GoogleDriveError) -> HTTPException:
    if error.status_code in {401, 403}:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Google Drive did not authorize this request. Reconnect the account.",
        )
    if error.status_code in {409, 413, 415, 422}:
        return HTTPException(status_code=error.status_code, detail=str(error))
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="The Google Drive API request failed. Please try again.",
    )


@router.get("", response_model=IntegrationsRead)
async def list_integrations(
    db: DatabaseSession,
    membership: CurrentMembership,
) -> IntegrationsRead:
    result = await db.scalars(
        select(ExternalConnection).where(
            ExternalConnection.organization_id == membership.organization_id
        )
    )
    connections = {connection.provider: connection for connection in result.all()}
    notion = connections.get("notion")
    google_drive = connections.get("google_drive")
    return IntegrationsRead(
        providers=[
            ExternalProviderStatus(
                provider="notion",
                connection_id=notion.id if notion else None,
                oauth_enabled=settings.notion_oauth_enabled,
                picker_enabled=False,
                status=notion.status if notion else "disconnected",
                account_label=notion.account_label if notion else None,
                last_synced_at=notion.last_synced_at if notion else None,
            ),
            ExternalProviderStatus(
                provider="google_drive",
                connection_id=google_drive.id if google_drive else None,
                oauth_enabled=settings.google_drive_oauth_enabled,
                picker_enabled=settings.google_drive_picker_enabled,
                status=google_drive.status if google_drive else "disconnected",
                account_label=google_drive.account_label if google_drive else None,
                last_synced_at=google_drive.last_synced_at if google_drive else None,
            ),
        ]
    )


@router.get("/notion/oauth/start", response_model=NotionOAuthStartRead)
async def start_notion_oauth(
    user: CurrentUser,
    membership: CurrentMembership,
) -> NotionOAuthStartRead:
    if not settings.notion_oauth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion OAuth is not configured; use an Integration Token instead.",
        )
    state = _sign_oauth_state(membership.organization_id, user.id)
    query = urlencode(
        {
            "client_id": settings.notion_client_id,
            "response_type": "code",
            "owner": "user",
            "redirect_uri": settings.notion_redirect_uri,
            "state": state,
        }
    )
    return NotionOAuthStartRead(
        authorization_url=f"{NOTION_API_BASE_URL}/v1/oauth/authorize?{query}"
    )


@router.get("/notion/oauth/callback")
async def notion_oauth_callback(
    db: DatabaseSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    frontend_url = settings.frontend_base_url.rstrip("/")
    if error or not code or not state or not settings.notion_oauth_enabled:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=notion_authorization",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        organization_id, user_id = _verify_oauth_state(state)
    except ValueError:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=notion_state",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    member = await db.scalar(
        select(OrganizationMember)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
            Organization.is_active.is_(True),
            User.is_active.is_(True),
        )
    )
    if member is None:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=notion_membership",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        async with NotionClient() as notion:
            token_response = await notion.exchange_oauth_code(
                code,
                settings.notion_client_id or "",
                (
                    settings.notion_client_secret.get_secret_value()
                    if settings.notion_client_secret
                    else ""
                ),
                settings.notion_redirect_uri or "",
            )
        expires_in = token_response.get("expires_in")
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
            if expires_in
            else None
        )
        await _save_notion_connection(
            db,
            organization_id,
            user_id,
            access_token=token_response["access_token"],
            refresh_token=token_response.get("refresh_token"),
            account_label=token_response.get("workspace_name") or "Notion Workspace",
            expires_at=expires_at,
            provider_metadata={
                key: token_response[key]
                for key in ("workspace_id", "bot_id")
                if token_response.get(key)
            },
        )
    except (NotionAPIError, httpx.TransportError, ValueError):
        logger.exception("Notion OAuth callback failed for organization %s", organization_id)
        return RedirectResponse(
            f"{frontend_url}/integrations?error=notion_exchange",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        f"{frontend_url}/integrations?connected=notion",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post(
    "/notion/connect-token",
    response_model=ExternalConnectionRead,
    status_code=status.HTTP_201_CREATED,
)
async def connect_notion_token(
    payload: NotionConnectTokenRequest,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
) -> ExternalConnection:
    token = payload.token.get_secret_value().strip()
    if not token:
        raise HTTPException(status_code=422, detail="A Notion Integration Token is required")
    try:
        async with NotionClient() as notion:
            identity = await notion.validate_token(token)
    except NotionAPIError as error:
        if error.status_code in {401, 403}:
            raise HTTPException(
                status_code=400,
                detail="Notion rejected this Integration Token. Check the token and page access.",
            ) from error
        raise _notion_error(error) from error
    except httpx.TransportError as error:
        logger.exception("Could not validate a Notion Integration Token")
        raise HTTPException(
            status_code=502,
            detail="Could not reach Notion to validate the Integration Token.",
        ) from error

    bot = identity.get("bot") or {}
    owner = bot.get("owner") or {}
    account_label = (
        bot.get("workspace_name")
        or owner.get("workspace_name")
        or identity.get("name")
        or "Notion Integration"
    )
    return await _save_notion_connection(
        db,
        membership.organization_id,
        user.id,
        access_token=token,
        refresh_token=None,
        account_label=str(account_label),
        provider_metadata={
            key: value
            for key, value in {
                "bot_id": identity.get("id"),
                "workspace_id": bot.get("workspace_id"),
            }.items()
            if value
        },
    )


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_integration(
    connection_id: UUID,
    db: DatabaseSession,
    membership: CurrentMembership,
) -> None:
    connection = await db.scalar(
        select(ExternalConnection).where(
            ExternalConnection.id == connection_id,
            ExternalConnection.organization_id == membership.organization_id,
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    connection.status = "disconnected"
    connection.account_label = None
    connection.encrypted_access_token = None
    connection.encrypted_refresh_token = None
    connection.token_expires_at = None
    connection.provider_metadata = {}
    await db.commit()


@router.get("/notion/pages", response_model=NotionPagesRead)
async def get_notion_pages(
    db: DatabaseSession,
    membership: CurrentMembership,
    query: str | None = Query(default=None, max_length=200),
    start_cursor: str | None = Query(default=None, max_length=200),
    knowledge_base_id: UUID | None = None,
) -> NotionPagesRead:
    connection = await _require_notion_connection(db, membership.organization_id)
    try:
        async with NotionClient() as notion:
            result = await notion.list_pages(
                decrypt_secret(connection.encrypted_access_token or ""),
                query=query,
                start_cursor=start_cursor,
            )
    except NotionAPIError as error:
        if error.status_code in {401, 403}:
            connection.status = "error"
            await db.commit()
        raise _notion_error(error) from error
    except httpx.TransportError as error:
        logger.exception("Could not list Notion pages for organization %s", membership.organization_id)
        raise HTTPException(status_code=502, detail="Could not reach Notion.") from error

    imported: dict[str, Document] = {}
    if knowledge_base_id is not None and result["pages"]:
        knowledge_base = await db.scalar(
            select(KnowledgeBase).where(
                KnowledgeBase.id == knowledge_base_id,
                KnowledgeBase.organization_id == membership.organization_id,
                KnowledgeBase.is_active.is_(True),
            )
        )
        if knowledge_base is None:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
        page_ids = [page["id"] for page in result["pages"]]
        documents_result = await db.scalars(
            select(Document)
            .where(
                Document.organization_id == membership.organization_id,
                Document.knowledge_base_id == knowledge_base_id,
                Document.external_provider == "notion",
                Document.external_resource_id.in_(page_ids),
                Document.is_latest_version.is_(True),
            )
            .order_by(Document.version_number.desc())
        )
        imported = {
            document.external_resource_id: document
            for document in documents_result.all()
            if document.external_resource_id is not None
        }

    pages = []
    for page in result["pages"]:
        document = imported.get(page["id"])
        pages.append(
            NotionPageRead(
                **page,
                is_imported=document is not None,
                needs_sync=(
                    document is not None
                    and document.external_last_modified != page["last_edited_time"]
                ),
                document_id=document.id if document else None,
                version_number=document.version_number if document else None,
                status=document.status if document else None,
            )
        )
    return NotionPagesRead(pages=pages, next_cursor=result["next_cursor"])


@router.post("/notion/sync", response_model=NotionSyncResponse)
async def sync_notion_pages(
    payload: NotionSyncRequest,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
    background_tasks: BackgroundTasks,
) -> NotionSyncResponse:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == payload.knowledge_base_id,
            KnowledgeBase.organization_id == membership.organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    connection = await _require_notion_connection(db, membership.organization_id)
    try:
        async with NotionClient() as notion:
            result = await sync_pages_to_kb(
                db,
                notion,
                connection,
                knowledge_base,
                user.id,
                payload.page_ids,
                background_tasks,
            )
    except NotionAPIError as error:
        raise _notion_error(error) from error
    return NotionSyncResponse(**result)


@router.get(
    "/google-drive/oauth/start",
    response_model=GoogleDriveOAuthStartRead,
)
async def start_google_drive_oauth(
    user: CurrentUser,
    membership: CurrentMembership,
) -> GoogleDriveOAuthStartRead:
    if not settings.google_drive_oauth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Drive OAuth is not configured.",
        )
    state = sign_google_drive_oauth_state(membership.organization_id, user.id)
    try:
        authorization_url = build_google_drive_authorization_url(state)
    except GoogleDriveError as error:
        raise _google_drive_error(error) from error
    return GoogleDriveOAuthStartRead(authorization_url=authorization_url)


@router.get("/google-drive/oauth/callback")
async def google_drive_oauth_callback(
    db: DatabaseSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    frontend_url = settings.frontend_base_url.rstrip("/")
    if error or not code or not state or not settings.google_drive_oauth_enabled:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=google_drive_authorization",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        organization_id, user_id = verify_google_drive_oauth_state(state)
    except ValueError:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=google_drive_state",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    member = await db.scalar(
        select(OrganizationMember)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
            Organization.is_active.is_(True),
            User.is_active.is_(True),
        )
    )
    if member is None:
        return RedirectResponse(
            f"{frontend_url}/integrations?error=google_drive_membership",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        async with GoogleDriveClient() as drive:
            token_response = await drive.exchange_oauth_code(code)
            access_token = str(token_response["access_token"])
            account_email = await drive.get_user_email(access_token)
        expires_in = max(1, int(token_response.get("expires_in", 3600)))
        await _save_google_drive_connection(
            db,
            organization_id,
            user_id,
            access_token=access_token,
            refresh_token=(
                str(token_response["refresh_token"])
                if token_response.get("refresh_token")
                else None
            ),
            account_label=account_email,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
            provider_metadata={"email": account_email},
        )
    except (GoogleDriveError, httpx.TransportError, ValueError) as error:
        logger.exception(
            "Google Drive OAuth callback failed for organization %s",
            organization_id,
        )
        return RedirectResponse(
            f"{frontend_url}/integrations?error=google_drive_exchange",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        f"{frontend_url}/integrations?connected=google_drive",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get(
    "/google-drive/picker-token",
    response_model=GoogleDrivePickerTokenRead,
)
async def google_drive_picker_token(
    db: DatabaseSession,
    membership: CurrentMembership,
) -> GoogleDrivePickerTokenRead:
    if not settings.google_drive_picker_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Picker is not configured. Set GOOGLE_DRIVE_API_KEY and GOOGLE_DRIVE_APP_ID.",
        )
    connection = await _require_google_drive_connection(db, membership.organization_id)
    try:
        access_token = await get_valid_access_token(db, connection)
    except GoogleDriveError as error:
        if error.status_code in {400, 401, 403, 409}:
            connection.status = "error"
            await db.commit()
        raise _google_drive_error(error) from error
    except httpx.TransportError as error:
        logger.exception(
            "Could not refresh Google Drive access token for organization %s",
            membership.organization_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not refresh the Google Drive connection.",
        ) from error
    return GoogleDrivePickerTokenRead(
        access_token=access_token,
        developer_key=settings.google_drive_api_key or "",
        app_id=settings.google_drive_app_id or "",
    )


async def _validated_google_drive_knowledge_base(
    db: DatabaseSession,
    organization_id: UUID,
    knowledge_base_id: UUID,
) -> KnowledgeBase:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.organization_id == organization_id,
            KnowledgeBase.is_active.is_(True),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return knowledge_base


@router.post(
    "/google-drive/sync",
    response_model=GoogleDriveSyncResponse,
)
async def sync_google_drive(
    payload: GoogleDriveSyncRequest,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
    background_tasks: BackgroundTasks,
) -> GoogleDriveSyncResponse:
    knowledge_base = await _validated_google_drive_knowledge_base(
        db,
        membership.organization_id,
        payload.knowledge_base_id,
    )
    connection = await _require_google_drive_connection(db, membership.organization_id)
    try:
        async with GoogleDriveClient() as drive:
            result = await sync_google_drive_files(
                db,
                drive,
                connection,
                knowledge_base,
                user.id,
                payload.file_ids,
                background_tasks,
            )
    except GoogleDriveError as error:
        if error.status_code in {400, 401, 409}:
            connection.status = "error"
            await db.commit()
        raise _google_drive_error(error) from error
    except httpx.TransportError as error:
        logger.exception(
            "Could not contact Google Drive for organization %s",
            membership.organization_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Google Drive.",
        ) from error
    return GoogleDriveSyncResponse(**result)


@router.post(
    "/google-drive/resync",
    response_model=GoogleDriveSyncResponse,
)
async def resync_google_drive(
    payload: GoogleDriveResyncRequest,
    db: DatabaseSession,
    user: CurrentUser,
    membership: CurrentMembership,
    background_tasks: BackgroundTasks,
) -> GoogleDriveSyncResponse:
    knowledge_base = await _validated_google_drive_knowledge_base(
        db,
        membership.organization_id,
        payload.knowledge_base_id,
    )
    connection = await _require_google_drive_connection(db, membership.organization_id)
    try:
        async with GoogleDriveClient() as drive:
            result = await resync_google_drive_files(
                db,
                drive,
                connection,
                knowledge_base,
                user.id,
                background_tasks,
            )
    except GoogleDriveError as error:
        if error.status_code in {400, 401, 409}:
            connection.status = "error"
            await db.commit()
        raise _google_drive_error(error) from error
    except httpx.TransportError as error:
        logger.exception(
            "Could not contact Google Drive for organization %s",
            membership.organization_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Google Drive.",
        ) from error
    return GoogleDriveSyncResponse(**result)
