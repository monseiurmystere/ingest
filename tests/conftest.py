"""Shared pytest fixtures for Phase 1 Foundation & Knowledge Store tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from info_engine.db.engine import build_engine_from_url
from info_engine.db.session import create_session_factory

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def make_alembic_config(database_url: str) -> Config:
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


@pytest.fixture()
def sqlite_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test_store.sqlite3'}"


@pytest.fixture()
def migrated_engine(sqlite_url: str) -> Iterator[Engine]:
    cfg = make_alembic_config(sqlite_url)
    command.upgrade(cfg, "head")
    engine = build_engine_from_url(sqlite_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def session_factory(migrated_engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(migrated_engine)
