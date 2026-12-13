"""Application configuration loaded from environment variables."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BASE_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App -----------------------------------------------------------------
    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "DocMind AI"
    debug: bool = True
    secret_key: str = ""
    api_v1_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000"

    # --- Database ------------------------------------------------------------
    database_url: str = "sqlite+aiosqlite:///./data/docmind.db"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # --- Cache / queue -------------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"
    cache_enabled: bool = True
    ingest_mode: Literal["inline", "celery"] = "inline"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    worker_concurrency: int = 2

    # --- Vector store --------------------------------------------------------
    vector_store: Literal["local", "qdrant"] = "local"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "docmind_documents"

    # --- LLM providers -------------------------------------------------------
    llm_provider: Literal["groq", "openai", "ollama", "extractive"] = "extractive"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: int = 90
    llm_max_retries: int = 2
    llm_temperature: float = 0.2
    llm_max_output_tokens: int = 1200

    # --- Embeddings / retrieval ---------------------------------------------
    embedding_backend: Literal["auto", "sentence-transformers", "hash"] = "auto"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    enable_reranker: bool = True
    reranker_backend: Literal["auto", "cross-encoder", "lexical"] = "auto"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    enable_ocr: bool = True
    chunk_size: int = 500
    chunk_overlap: int = 80
    retrieval_top_k: int = 20
    rerank_top_k: int = 5
    min_relevance_score: float = 0.15

    # --- Ingestion -----------------------------------------------------------
    parser_timeout_seconds: int = 180
    max_pages_per_document: int = 500
    max_chunks_per_document: int = 4000
    tesseract_cmd: str = ""

    # --- Storage -------------------------------------------------------------
    storage_provider: Literal["local", "s3"] = "local"
    storage_local_path: str = "./storage"
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "auto"
    s3_public_base_url: str = ""

    # --- Uploads -------------------------------------------------------------
    max_upload_size_mb: int = Field(default=10, ge=1)
    max_documents_per_user: int = Field(default=5, ge=1)
    max_storage_per_user_mb: int = Field(default=25, ge=1)
    max_total_storage_bytes: int = Field(default=8_000_000_000, ge=1)
    allowed_extensions: str = "pdf,docx,txt,csv,xlsx,png,jpg,jpeg"

    # --- Auth / security -----------------------------------------------------
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    password_min_length: int = 10
    cookie_secure: bool = False
    cookie_domain: str = ""
    require_email_verification: bool = False
    rate_limit_per_minute: int = 120
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"

    # --- Email ---------------------------------------------------------------
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    email_from: str = "DocMind AI <no-reply@docmind.local>"

    # --- Analytics / eval ----------------------------------------------------
    usage_retention_days: int = 365
    max_conversation_context_messages: int = 8

    @field_validator("cors_origins")
    @classmethod
    def _validate_origins(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_extension_set(self) -> set[str]:
        return {ext.strip().lower().lstrip(".") for ext in self.allowed_extensions.split(",") if ext.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"

    @property
    def storage_root(self) -> Path:
        path = Path(self.storage_local_path)
        return path if path.is_absolute() else (BASE_DIR / path)

    def resolved_secret_key(self) -> str:
        if self.secret_key:
            return self.secret_key
        # Deterministic fallback keeps dev servers restarted in the same shell usable,
        # but it is intentionally unusable in production.
        if self.is_production:
            raise RuntimeError("SECRET_KEY must be set in production")
        self.secret_key = secrets.token_urlsafe(48)
        return self.secret_key


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
