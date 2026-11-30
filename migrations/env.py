"""Alembic migration environment supporting PostgreSQL (pgvector) and SQLite fallback."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from info_engine.config import Settings
from info_engine.db.engine import build_engine_from_url, create_db_engine, normalize_database_url
from info_engine.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_url() -> str:
    """Resolve the target SQLAlchemy URL from Alembic config or application `Settings`."""
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return normalize_database_url(configured)
    settings = Settings()
    return normalize_database_url(settings.database_url.get_secret_value())


def run_migrations_offline() -> None:
    """Run migrations in offline mode to emit SQL DDL without a live database connection."""
    url = _resolve_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in online mode against a live PostgreSQL or SQLite connection."""
    explicit_url = config.get_main_option("sqlalchemy.url")
    connectable = (
        build_engine_from_url(explicit_url) if explicit_url else create_db_engine(Settings())
    )

    try:
        with connectable.connect() as connection:
            # Batch mode allows SQLite schema alterations when running in local fallback mode.
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=connection.dialect.name == "sqlite",
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
