"""SQLAlchemy engine creation, PostgreSQL/SQLite fallback handling, and health checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from info_engine.config import Settings, mask_database_url
from info_engine.logging import get_logger

logger = get_logger(__name__)


def normalize_database_url(raw_url: str) -> str:
    """Ensure generic PostgreSQL URLs default to the `psycopg` (v3) SQLAlchemy driver.

    Managed providers (e.g., Neon, Supabase, RDS) often emit `postgres://` or
    `postgresql://`; rewriting to `postgresql+psycopg://` ensures SQLAlchemy
    loads the installed psycopg v3 driver consistently.
    """
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://") :]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://") :]
    return raw_url


def _prepare_sqlite_path(url_str: str) -> None:
    """Create parent directories for file-backed SQLite URLs before opening connections."""
    parsed = make_url(url_str)
    if parsed.database and parsed.database != ":memory:":
        Path(parsed.database).expanduser().parent.mkdir(parents=True, exist_ok=True)


def _attach_sqlite_pragmas(engine: Engine, is_memory: bool) -> None:
    """Register a connection listener enabling foreign keys (and WAL mode on disk) for SQLite."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        """Apply SQLite session PRAGMAs on every new DBAPI connection."""
        cursor = dbapi_connection.cursor()
        try:
            # SQLite disables FK enforcement by default unless explicitly enabled per connection.
            cursor.execute("PRAGMA foreign_keys=ON")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()


def build_engine_from_url(
    url_str: str,
    *,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
) -> Engine:
    """Create a configured SQLAlchemy Engine for either PostgreSQL or SQLite."""
    normalized = normalize_database_url(url_str)
    parsed = make_url(normalized)

    if parsed.get_backend_name() == "sqlite":
        _prepare_sqlite_path(normalized)
        is_memory = parsed.database in (None, "", ":memory:")
        engine = create_engine(
            normalized,
            echo=echo,
            future=True,
            connect_args={"check_same_thread": False},
        )
        _attach_sqlite_pragmas(engine, is_memory=is_memory)
        return engine

    # Use pre-ping on PostgreSQL pools so stale/restarted DB connections recover automatically.
    return create_engine(
        normalized,
        echo=echo,
        future=True,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
    )


def create_db_engine(
    settings: Settings,
    *,
    allow_fallback: bool | None = None,
) -> Engine:
    """Create the Knowledge Store engine, optionally falling back to SQLite if Postgres is down."""
    use_fallback = settings.database_enable_fallback if allow_fallback is None else allow_fallback
    primary_url = settings.database_url.get_secret_value()
    engine = build_engine_from_url(
        primary_url,
        echo=settings.database_echo,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )

    # Skip probing when fallback is disabled or the primary URL is already SQLite.
    if not use_fallback or engine.dialect.name == "sqlite":
        return engine

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return engine
    except OperationalError as exc:
        engine.dispose()
        fallback_url = settings.database_fallback_url.get_secret_value()
        logger.warning(
            "primary_database_unavailable_using_fallback",
            primary_database_url=mask_database_url(primary_url),
            fallback_database_url=mask_database_url(fallback_url),
            error=str(exc),
        )
        return build_engine_from_url(fallback_url, echo=settings.database_echo)


@dataclass(slots=True)
class DatabaseHealth:
    """Structured database readiness report."""

    ok: bool
    dialect: str
    pgvector_installed: bool | None = None
    tables: list[str] = field(default_factory=list)
    error: str | None = None


def check_database_health(engine: Engine) -> DatabaseHealth:
    """Probe database connectivity, `pgvector` extension presence, and existing tables."""
    dialect = engine.dialect.name
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            pgvector_installed: bool | None = None
            if dialect == "postgresql":
                row = conn.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                ).fetchone()
                pgvector_installed = row is not None
            tables = sorted(inspect(conn).get_table_names())
        return DatabaseHealth(
            ok=True,
            dialect=dialect,
            pgvector_installed=pgvector_installed,
            tables=tables,
        )
    except SQLAlchemyError as exc:
        return DatabaseHealth(
            ok=False,
            dialect=dialect,
            pgvector_installed=None,
            tables=[],
            error=str(exc),
        )
