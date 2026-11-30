"""Application configuration powered by Pydantic BaseSettings.

All credentials and API keys are loaded strictly from environment variables (or a
local, untracked `.env` file) using `SecretStr` and are never exposed in logs or
persisted `ingestion_runs.config_snapshot` records.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REDACTED = "***REDACTED***"


def mask_database_url(url: str) -> str:
    """Mask the password component of a SQLAlchemy database URL if present.

    Leaves SQLite URLs and passwordless URLs untouched while replacing any
    embedded password in `scheme://user:password@host/db` with `REDACTED`.
    """
    if not url or url.startswith("sqlite"):
        return url
    parts = urlsplit(url)
    if parts.password is None:
        return url
    # Rebuild netloc explicitly so username, host, and port remain inspectable.
    user = parts.username or ""
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port is not None else ""
    netloc = f"{user}:{REDACTED}@{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


class ProviderEndpointConfig(BaseModel):
    """Normalized configuration for a single AI provider endpoint."""

    provider: str
    model: str = ""
    base_url: str | None = None
    api_key: SecretStr | None = None
    timeout_seconds: float = 60.0
    max_retries: int = 3
    embedding_dim: int | None = None

    def sanitized(self) -> dict[str, Any]:
        """Return a JSON-safe dictionary with any configured API key redacted."""
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            # Preserve presence/absence of an API key without leaking its value.
            "api_key": REDACTED if self.api_key and self.api_key.get_secret_value() else None,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "embedding_dim": self.embedding_dim,
        }


class Settings(BaseSettings):
    """Root application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Runtime & Logging ---
    info_engine_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"

    # --- Database ---
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://info_engine:info_engine@localhost:5432/info_engine")
    )
    database_fallback_url: SecretStr = Field(
        default=SecretStr("sqlite:///./data/info_engine.sqlite3")
    )
    database_enable_fallback: bool = False
    database_echo: bool = False
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # --- Primary LLM Provider ---
    llm_provider: str = "openai_compat"
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str | None = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3

    # --- Optional Fallback LLM Provider ---
    llm_fallback_provider: str | None = None
    llm_fallback_model: str | None = None
    llm_fallback_base_url: str | None = None
    llm_fallback_api_key: SecretStr | None = None

    # --- Primary Embedding Provider ---
    embedding_provider: str = "openai_compat"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int | None = 1536
    embedding_base_url: str | None = "https://api.openai.com/v1"
    embedding_api_key: SecretStr | None = None
    embedding_timeout_seconds: float = 60.0
    embedding_max_retries: int = 3

    # --- Optional Fallback Embedding Provider ---
    embedding_fallback_provider: str | None = None
    embedding_fallback_model: str | None = None
    embedding_fallback_dim: int | None = None
    embedding_fallback_base_url: str | None = None
    embedding_fallback_api_key: SecretStr | None = None

    # --- Rerank Provider ---
    rerank_provider: str = "local_fallback"
    rerank_model: str = ""
    rerank_base_url: str | None = None
    rerank_api_key: SecretStr | None = None
    rerank_timeout_seconds: float = 30.0
    rerank_max_retries: int = 2

    @field_validator(
        "llm_fallback_provider",
        "llm_fallback_model",
        "llm_fallback_base_url",
        "embedding_fallback_provider",
        "embedding_fallback_model",
        "embedding_fallback_base_url",
        "rerank_base_url",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Any:
        """Convert blank environment variable strings (e.g., `KEY=`) into `None`."""
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("embedding_dim", "embedding_fallback_dim", mode="before")
    @classmethod
    def _empty_int_to_none(cls, value: Any) -> Any:
        """Convert blank optional integer env vars into `None` before int coercion."""
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        """Normalize log level names (e.g. `info` -> `INFO`) for stdlib logging."""
        return value.upper()

    @property
    def primary_llm_config(self) -> ProviderEndpointConfig:
        """Build the normalized endpoint config for the primary LLM provider."""
        return ProviderEndpointConfig(
            provider=self.llm_provider,
            model=self.llm_model,
            base_url=self.llm_base_url,
            api_key=self.llm_api_key,
            timeout_seconds=self.llm_timeout_seconds,
            max_retries=self.llm_max_retries,
        )

    @property
    def fallback_llm_config(self) -> ProviderEndpointConfig | None:
        """Build the secondary LLM endpoint config if `LLM_FALLBACK_PROVIDER` is set."""
        if not self.llm_fallback_provider:
            return None
        return ProviderEndpointConfig(
            provider=self.llm_fallback_provider,
            model=self.llm_fallback_model or self.llm_model,
            base_url=self.llm_fallback_base_url,
            api_key=self.llm_fallback_api_key,
            timeout_seconds=self.llm_timeout_seconds,
            max_retries=self.llm_max_retries,
        )

    @property
    def primary_embedding_config(self) -> ProviderEndpointConfig:
        """Build the normalized endpoint config for the primary embedding provider."""
        return ProviderEndpointConfig(
            provider=self.embedding_provider,
            model=self.embedding_model,
            base_url=self.embedding_base_url,
            api_key=self.embedding_api_key,
            timeout_seconds=self.embedding_timeout_seconds,
            max_retries=self.embedding_max_retries,
            embedding_dim=self.embedding_dim,
        )

    @property
    def fallback_embedding_config(self) -> ProviderEndpointConfig | None:
        """Build the secondary embedding endpoint config if configured."""
        if not self.embedding_fallback_provider:
            return None
        return ProviderEndpointConfig(
            provider=self.embedding_fallback_provider,
            model=self.embedding_fallback_model or self.embedding_model,
            base_url=self.embedding_fallback_base_url,
            api_key=self.embedding_fallback_api_key,
            timeout_seconds=self.embedding_timeout_seconds,
            max_retries=self.embedding_max_retries,
            embedding_dim=self.embedding_fallback_dim or self.embedding_dim,
        )

    @property
    def rerank_config(self) -> ProviderEndpointConfig:
        """Build the normalized endpoint config for the reranking provider."""
        return ProviderEndpointConfig(
            provider=self.rerank_provider,
            model=self.rerank_model,
            base_url=self.rerank_base_url,
            api_key=self.rerank_api_key,
            timeout_seconds=self.rerank_timeout_seconds,
            max_retries=self.rerank_max_retries,
        )

    def sanitized_snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable config snapshot safe for logs and `ingestion_runs`."""
        return {
            "info_engine_env": self.info_engine_env,
            "log_level": self.log_level,
            "log_format": self.log_format,
            "database": {
                "url": mask_database_url(self.database_url.get_secret_value()),
                "fallback_url": mask_database_url(self.database_fallback_url.get_secret_value()),
                "enable_fallback": self.database_enable_fallback,
                "pool_size": self.database_pool_size,
                "max_overflow": self.database_max_overflow,
            },
            "llm": {
                "primary": self.primary_llm_config.sanitized(),
                "fallback": (
                    self.fallback_llm_config.sanitized() if self.fallback_llm_config else None
                ),
            },
            "embedding": {
                "primary": self.primary_embedding_config.sanitized(),
                "fallback": (
                    self.fallback_embedding_config.sanitized()
                    if self.fallback_embedding_config
                    else None
                ),
            },
            "rerank": self.rerank_config.sanitized(),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide cached `Settings` instance."""
    return Settings()
