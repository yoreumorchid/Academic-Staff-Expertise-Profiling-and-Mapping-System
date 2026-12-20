"""Application configuration loaded from environment variables.

Centralizing settings here keeps secrets out of the source tree and lets
both the Alembic migration environment and the runtime service share a
single validated configuration object (Pydantic v2 ``BaseSettings``).
"""
from __future__ import annotations

from functools import lru_cache
from typing import List, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = "development"
    app_debug: bool = False
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_cors_origins: str = "http://localhost:5173"

    # Security
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    # Eight hours covers a normal pilot workday without leaving a bearer token
    # valid for the previous seven-day prototype window.
    jwt_access_ttl_minutes: int = Field(default=480, gt=0)
    password_reset_ttl_minutes: int = Field(default=30, gt=0)
    max_document_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_csv_upload_bytes: int = Field(default=2 * 1024 * 1024, gt=0)

    # Database
    database_url: str

    # Task queue
    redis_url: str = "redis://localhost:6379/0"

    # SMTP
    smtp_host: str
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str
    smtp_starttls: bool = True

    # External APIs
    orcid_api_base: str = "https://pub.orcid.org/v3.0"
    openalex_api_base: str = "https://api.openalex.org"
    openalex_mailto: str | None = None
    openalex_api_key: str | None = None

    # LLM (LangChain). ``llm_api_base`` is passed through to the
    # OpenAI-compatible client so the same code path can target official
    # OpenAI, DeepSeek, Azure-compatible gateways, or local llama.cpp
    # servers without code changes.
    llm_provider: str = "gemini"
    llm_api_key: str | None = None
    llm_api_base: str | None = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_model: str = "gemini-3.8-flash"
    llm_temperature: float = 0.1

    # NLP models
    scibert_model: str = "allenai/scibert_scivocab_uncased"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    nlp_models_local_only: bool = False
    document_chunk_max_tokens: int = Field(default=220, ge=64)
    document_chunk_overlap_tokens: int = Field(default=25, ge=0)
    mapping_document_max_source_tokens: int = Field(default=4500, gt=0)
    mapping_document_max_chunks: int = Field(default=24, gt=0)
    peer_document_max_source_tokens: int = Field(default=11000, gt=0)
    peer_document_max_chunks: int = Field(default=60, gt=0)
    peer_document_max_files: int = Field(default=8, gt=0)
    peer_document_max_total_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    embedding_batch_size: int = Field(default=32, gt=0)
    # Selected 30-paper evaluation profile. This limit applies per sync job.
    nlp_llm_concurrency: int = Field(default=8, ge=1, le=12)
    # Gemini also uses this effort for shared explanation/mapping calls.
    nlp_llm_thinking: Literal["provider_default", "off", "minimal", "low", "high"] = "low"
    nlp_llm_json_output: bool = True
    nlp_evidence_protocol: Literal["standard", "indexed"] = "indexed"
    global_benchmark_daily_limit: int = Field(default=5, gt=0)
    global_benchmark_daily_timezone: str = "Asia/Kuala_Lumpur"

    # Harvest limits — cap publications processed per sync to keep the
    # NLP pipeline bounded and avoid LLM provider rate-limits.  Most
    # recent N papers are kept; older ones are still downloaded as bare
    # rows but not fed into the NLP pipeline.
    max_publications_per_sync: int = 30

    # Frontend
    frontend_base_url: str = "http://localhost:5173"

    @field_validator("app_cors_origins")
    @classmethod
    def _strip_origins(cls, v: str) -> str:
        return v.strip()

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.app_cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached settings singleton."""
    return Settings()  # type: ignore[call-arg]
