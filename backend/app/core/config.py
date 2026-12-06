from functools import cached_property
from typing import Any, Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://documind:documind@localhost:5432/documind"
    sync_database_url: str = "postgresql+psycopg://documind:documind@localhost:5432/documind"
    redis_url: str = "redis://localhost:6379/0"
    task_execution_mode: Literal["celery", "inline"] = "celery"
    jwt_secret_key: SecretStr = SecretStr(
        "local-development-secret-change-this-before-deploying-123456"
    )
    integrations_encryption_key: SecretStr | None = None
    notion_client_id: str | None = None
    notion_client_secret: SecretStr | None = None
    notion_redirect_uri: str | None = None
    google_drive_client_id: str | None = None
    google_drive_client_secret: SecretStr | None = None
    google_drive_redirect_uri: str | None = None
    google_drive_api_key: str | None = None
    google_drive_app_id: str | None = None
    frontend_base_url: str = "http://localhost:5173"
    access_token_expire_minutes: int = 60
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: SecretStr = SecretStr("minioadmin")
    s3_bucket_name: str = "documind"
    s3_region: str = "us-east-1"
    gemini_api_key: SecretStr | None = None
    embedding_model: str = "gemini-embedding-001"
    embedding_batch_size: int = 25
    embedding_max_chunks_per_minute: int = 80
    embedding_dimensions: int = 1536
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    chunk_size_tokens: int = 500
    chunk_overlap_tokens: int = 100
    max_upload_size_bytes: int = 25 * 1024 * 1024
    retrieval_min_score: float = 0.005
    retrieval_semantic_min_similarity: float = 0.25
    retrieval_rrf_k: int = 60

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        return value

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_access_token_expiry(cls, value: int) -> int:
        if value < 1:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive")
        return value

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def empty_gemini_key_is_unset(cls, value: Any) -> Any:
        return value or None

    @field_validator(
        "integrations_encryption_key",
        "notion_client_id",
        "notion_client_secret",
        "notion_redirect_uri",
        "google_drive_client_id",
        "google_drive_client_secret",
        "google_drive_redirect_uri",
        "google_drive_api_key",
        "google_drive_app_id",
        mode="before",
    )
    @classmethod
    def empty_integration_setting_is_unset(cls, value: Any) -> Any:
        return value or None

    @field_validator("google_drive_app_id")
    @classmethod
    def validate_google_drive_app_id(cls, value: str | None) -> str | None:
        if value is not None and (not value.isdigit() or int(value) < 1):
            raise ValueError("GOOGLE_DRIVE_APP_ID must be a positive Google Cloud project number")
        return value

    @property
    def notion_oauth_enabled(self) -> bool:
        return bool(
            self.notion_client_id
            and self.notion_client_secret
            and self.notion_redirect_uri
        )

    @property
    def google_drive_oauth_enabled(self) -> bool:
        return bool(
            self.google_drive_client_id
            and self.google_drive_client_secret
            and self.google_drive_redirect_uri
        )

    @property
    def google_drive_picker_enabled(self) -> bool:
        return bool(self.google_drive_api_key and self.google_drive_app_id)

    @model_validator(mode="after")
    def validate_indexing_settings(self) -> "Settings":
        if self.chunk_size_tokens < 1:
            raise ValueError("CHUNK_SIZE_TOKENS must be positive")
        if not 0 <= self.chunk_overlap_tokens < self.chunk_size_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_SIZE_TOKENS")
        if self.embedding_batch_size < 1:
            raise ValueError("EMBEDDING_BATCH_SIZE must be positive")
        if self.embedding_max_chunks_per_minute < 0:
            raise ValueError("EMBEDDING_MAX_CHUNKS_PER_MINUTE cannot be negative")
        if self.embedding_dimensions != 1536:
            raise ValueError("EMBEDDING_DIMENSIONS must remain 1536 for the pgvector schema")
        if (
            self.retrieval_min_score < 0
            or not -1 <= self.retrieval_semantic_min_similarity <= 1
            or self.retrieval_rrf_k < 1
        ):
            raise ValueError("Retrieval thresholds must be in range and RETRIEVAL_RRF_K positive")
        if self.max_upload_size_bytes < 1:
            raise ValueError("MAX_UPLOAD_SIZE_BYTES must be positive")
        return self

    @cached_property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
