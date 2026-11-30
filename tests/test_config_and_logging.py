"""Tests for Pydantic BaseSettings, secret masking, and structured log redaction."""

from __future__ import annotations

import json

import pytest

from info_engine.config import REDACTED, Settings, mask_database_url
from info_engine.logging import redact_secrets_processor


def test_mask_database_url_redacts_password() -> None:
    raw = "postgresql+psycopg://admin:super_secret_pw@db.example.com:5432/info_engine"
    masked = mask_database_url(raw)
    assert "super_secret_pw" not in masked
    assert masked == f"postgresql+psycopg://admin:{REDACTED}@db.example.com:5432/info_engine"


def test_mask_database_url_preserves_sqlite_and_passwordless_urls() -> None:
    sqlite = "sqlite:///./data/info_engine.sqlite3"
    assert mask_database_url(sqlite) == sqlite

    passwordless = "postgresql+psycopg://admin@localhost:5432/info_engine"
    assert mask_database_url(passwordless) == passwordless


def test_settings_sanitized_snapshot_never_exposes_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:db-pass-123@localhost:5432/app")
    monkeypatch.setenv("LLM_API_KEY", "sk-llm-secret-999")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_FALLBACK_API_KEY", "sk-ant-secret-888")
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-emb-secret-777")
    monkeypatch.setenv("RERANK_API_KEY", "rk-secret-666")

    settings = Settings(_env_file=None)
    snapshot = settings.sanitized_snapshot()
    serialized = json.dumps(snapshot)

    for secret in (
        "db-pass-123",
        "sk-llm-secret-999",
        "sk-ant-secret-888",
        "sk-emb-secret-777",
        "rk-secret-666",
    ):
        assert secret not in serialized

    assert snapshot["llm"]["primary"]["api_key"] == REDACTED
    assert snapshot["llm"]["fallback"]["api_key"] == REDACTED
    assert snapshot["embedding"]["primary"]["api_key"] == REDACTED
    assert snapshot["rerank"]["api_key"] == REDACTED
    assert REDACTED in snapshot["database"]["url"]


def test_log_processor_redacts_secrets_but_preserves_token_counts() -> None:
    event = {
        "event": "llm_call_completed",
        "api_key": "sk-secret",
        "authorization": "Bearer xyz",
        "database_url": "postgresql+psycopg://user:pw99@localhost:5432/db",
        "nested": {"password": "hidden", "access_token": "tok_abc"},
        "input_tokens": 120,
        "output_tokens": 45,
        "total_tokens": 165,
    }
    scrubbed = redact_secrets_processor(None, "info", dict(event))

    assert scrubbed["api_key"] == REDACTED
    assert scrubbed["authorization"] == REDACTED
    assert "pw99" not in scrubbed["database_url"]
    assert scrubbed["nested"]["password"] == REDACTED
    assert scrubbed["nested"]["access_token"] == REDACTED
    assert scrubbed["input_tokens"] == 120
    assert scrubbed["output_tokens"] == 45
    assert scrubbed["total_tokens"] == 165
