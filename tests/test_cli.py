"""Smoke tests for the `info-engine` CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from alembic import command
from typer.testing import CliRunner

from info_engine.cli import app
from tests.conftest import make_alembic_config

runner = CliRunner()


def test_cli_config_redacts_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-cli-secret-123")
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0
    assert "sk-cli-secret-123" not in result.stdout
    data = json.loads(result.stdout)
    assert data["llm"]["primary"]["api_key"] == "***REDACTED***"


def test_cli_providers_list() -> None:
    result = runner.invoke(app, ["providers", "list"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert "openai_compat" in data["llm"]
    assert "anthropic" in data["llm"]
    assert "gemini" in data["llm"]
    assert "local_fallback" in data["rerank"]


def test_cli_db_ensure_hnsw_dry_run() -> None:
    result = runner.invoke(
        app,
        ["db", "ensure-hnsw", "--model", "text-embedding-3-large", "--dim", "3072", "--dry-run"],
    )
    assert result.exit_code == 0
    assert "halfvec(3072)" in result.stdout


def test_cli_db_check_with_sqlite_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_url = f"sqlite:///{tmp_path / 'cli_test.sqlite3'}"
    command.upgrade(make_alembic_config(db_url), "head")
    monkeypatch.setenv("DATABASE_URL", db_url)

    result = runner.invoke(app, ["db", "check"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["dialect"] == "sqlite"
    assert "rag_chunks" in payload["tables"]
