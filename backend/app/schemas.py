import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator, model_validator

from app.db.models import DocumentStatus, MessageRole, OrganizationRole

AVATAR_IDS = frozenset({"fox", "panda", "frog", "lion", "tiger", "bear", "koala"})


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=128)
    avatar_id: str | None = Field(default=None, max_length=32)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Full name cannot be blank")
        return value

    @field_validator("avatar_id")
    @classmethod
    def validate_avatar_id(cls, value: str | None) -> str | None:
        if value is not None and value not in AVATAR_IDS:
            raise ValueError("Unsupported avatar")
        return value


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    avatar_id: str | None = Field(default=None, max_length=32)

    @field_validator("full_name", mode="before")
    @classmethod
    def trim_full_name(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("avatar_id")
    @classmethod
    def validate_avatar_id(cls, value: str | None) -> str | None:
        if value is not None and value not in AVATAR_IDS:
            raise ValueError("Unsupported avatar")
        return value


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    avatar_id: str | None
    is_active: bool


class TokenRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    avatar_id: str | None


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name cannot be blank")
        return value


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Organization name cannot be blank")
        return value


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    is_active: bool
    created_at: datetime


class OrganizationMembershipRead(BaseModel):
    organization: OrganizationRead
    role: OrganizationRole


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Knowledge base name cannot be blank")
        return value


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Knowledge base name cannot be blank")
        return value


class KnowledgeBaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_id: UUID
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class InsightTopic(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=1000)
    document_count: int = Field(ge=1)
    sample_documents: list[str] = Field(min_length=1, max_length=10)


class InsightFAQ(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=2000)
    source_documents: list[str] = Field(min_length=1, max_length=10)


class KnowledgeBaseInsightsContent(BaseModel):
    summary: str = Field(min_length=1, max_length=5000)
    topics: list[InsightTopic] = Field(min_length=4, max_length=6)
    faqs: list[InsightFAQ] = Field(min_length=5, max_length=6)
    document_count_snapshot: int
    latest_document_updated_at_snapshot: datetime | None
    generated_at: datetime


class KnowledgeBaseInsightsResponse(BaseModel):
    insights: KnowledgeBaseInsightsContent | None
    is_stale: bool
    completed_document_count: int


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    knowledge_base_id: UUID
    uploaded_by_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    checksum_sha256: str | None
    status: DocumentStatus
    page_count: int | None
    chunk_count: int
    error_code: str | None
    error_message: str | None
    external_provider: str | None = None
    external_resource_id: str | None = None
    external_url: str | None = None
    external_last_modified: datetime | None = None
    version_number: int = 1
    is_latest_version: bool = True
    created_at: datetime
    updated_at: datetime


class ExternalProviderStatus(BaseModel):
    provider: Literal["notion", "google_drive"]
    connection_id: UUID | None
    oauth_enabled: bool
    picker_enabled: bool = False
    status: Literal["connected", "disconnected", "error"]
    account_label: str | None
    last_synced_at: datetime | None


class IntegrationsRead(BaseModel):
    providers: list[ExternalProviderStatus]


class NotionConnectTokenRequest(BaseModel):
    token: SecretStr = Field(min_length=1, max_length=4096)


class ExternalConnectionRead(BaseModel):
    id: UUID
    provider: Literal["notion", "google_drive"]
    status: Literal["connected", "disconnected", "error"]
    account_label: str | None
    last_synced_at: datetime | None


class NotionOAuthStartRead(BaseModel):
    authorization_url: str


class NotionPageRead(BaseModel):
    id: str
    title: str
    url: str
    last_edited_time: datetime
    is_imported: bool = False
    needs_sync: bool = False
    document_id: UUID | None = None
    version_number: int | None = None
    status: DocumentStatus | None = None


class NotionPagesRead(BaseModel):
    pages: list[NotionPageRead]
    next_cursor: str | None


class NotionSyncRequest(BaseModel):
    knowledge_base_id: UUID
    page_ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("page_ids")
    @classmethod
    def normalize_page_ids(cls, value: list[str]) -> list[str]:
        from uuid import UUID as UUIDType

        try:
            normalized = [str(UUIDType(page_id)) for page_id in value]
        except ValueError as error:
            raise ValueError("Notion page IDs must be UUIDs") from error
        if len(normalized) != len(set(normalized)):
            raise ValueError("Notion page IDs must be unique")
        return normalized


class NotionSyncItem(BaseModel):
    page_id: str
    title: str
    document_id: UUID | None = None
    version_number: int | None = None
    reason: str | None = None


class NotionSyncResponse(BaseModel):
    synced: list[NotionSyncItem]
    skipped: list[NotionSyncItem]
    failed: list[NotionSyncItem]


class GoogleDriveOAuthStartRead(BaseModel):
    authorization_url: str


class GoogleDrivePickerTokenRead(BaseModel):
    access_token: str
    developer_key: str
    app_id: str


class GoogleDriveSyncRequest(BaseModel):
    knowledge_base_id: UUID
    file_ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("file_ids")
    @classmethod
    def validate_file_ids(cls, value: list[str]) -> list[str]:
        normalized = [file_id.strip() for file_id in value]
        if any(not file_id or len(file_id) > 1024 for file_id in normalized):
            raise ValueError("Google Drive file IDs must be non-empty and at most 1024 characters")
        if len(normalized) != len(set(normalized)):
            raise ValueError("Google Drive file IDs must be unique")
        return normalized


class GoogleDriveResyncRequest(BaseModel):
    knowledge_base_id: UUID


class GoogleDriveSyncItem(BaseModel):
    file_id: str
    title: str
    document_id: UUID | None = None
    version_number: int | None = None
    reason: str | None = None


class GoogleDriveSyncResponse(BaseModel):
    synced: list[GoogleDriveSyncItem]
    skipped: list[GoogleDriveSyncItem]
    failed: list[GoogleDriveSyncItem]


class DocumentStatusRead(BaseModel):
    id: UUID
    status: DocumentStatus
    page_count: int | None
    chunk_count: int
    error_code: str | None
    error_message: str | None


class DocumentUploadAccepted(BaseModel):
    documents: list[DocumentRead]


class ConversationCreate(BaseModel):
    knowledge_base_id: UUID
    title: str = Field(default="New conversation", min_length=1, max_length=300)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be blank")
        return value


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=300)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be blank")
        return value


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    knowledge_base_id: UUID
    user_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class CitationRead(BaseModel):
    citation_index: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None
    section_heading: str | None
    excerpt: str


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: MessageRole
    content: str
    token_count: int | None
    created_at: datetime
    citations: list[CitationRead] = Field(default_factory=list)


class ConversationDetail(ConversationRead):
    messages: list[MessageRead]


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    document_ids: list[UUID] | None = None
    mode: Literal["chat", "compare"] = "chat"

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value

    @field_validator("document_ids")
    @classmethod
    def validate_unique_document_ids(cls, value: list[UUID] | None) -> list[UUID] | None:
        if value is not None and len(value) != len(set(value)):
            raise ValueError("Document IDs must be unique")
        return value

    @model_validator(mode="after")
    def validate_comparison_documents(self) -> "ChatMessageCreate":
        if self.mode == "compare" and len(self.document_ids or []) < 2:
            raise ValueError("Select at least two documents to compare")
        return self


class ExtractionField(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    type: Literal["string", "number", "date", "boolean"]
    description: str = Field(min_length=1, max_length=1000)

    @field_validator("name", "description")
    @classmethod
    def validate_nonblank_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field names and descriptions cannot be blank")
        return value

    @field_validator("name")
    @classmethod
    def validate_field_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", value):
            raise ValueError("Field names must be valid JSON property identifiers")
        return value


class ExtractionRunRequest(BaseModel):
    knowledge_base_id: UUID
    document_ids: list[UUID] = Field(min_length=1, max_length=20)
    fields: list[ExtractionField] = Field(min_length=1, max_length=30)
    extraction_mode: Literal["single", "list"] = "single"

    @field_validator("document_ids")
    @classmethod
    def validate_unique_documents(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Document IDs must be unique")
        return value

    @model_validator(mode="after")
    def validate_unique_field_names(self) -> "ExtractionRunRequest":
        names = [field.name for field in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("Extraction field names must be unique")
        return self


class ExtractionResultRow(BaseModel):
    document_id: UUID
    document_name: str
    data: dict[str, Any]
    error: str | None = None
    extraction_status: Literal["complete", "partial", "empty_extraction", "failed"]
    fields_populated: str


class ExtractionRunResponse(BaseModel):
    columns: list[ExtractionField]
    rows: list[ExtractionResultRow]


class RecentConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    knowledge_base_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class AnalyticsDashboard(BaseModel):
    total_documents: int
    total_knowledge_bases: int
    total_storage_bytes: int
    total_questions: int
    recent_documents: list[DocumentRead]
    recent_conversations: list[RecentConversationRead]
    processing_status_breakdown: dict[str, int]
