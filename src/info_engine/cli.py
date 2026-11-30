"""CLI entry point for Information Engine (`info-engine`)."""

from __future__ import annotations

import json

import typer

from info_engine.config import Settings
from info_engine.db.engine import check_database_health, create_db_engine
from info_engine.db.indexes import build_partial_hnsw_index_sql, ensure_partial_hnsw_index
from info_engine.logging import configure_logging
from info_engine.providers.factory import default_registry

app = typer.Typer(
    name="info-engine",
    help="Information Engine: ELT + RAG/KAG Knowledge Store CLI.",
    no_args_is_help=True,
)
db_app = typer.Typer(help="Database readiness and index management commands.")
providers_app = typer.Typer(help="Inspect configured and registered AI providers.")
app.add_typer(db_app, name="db")
app.add_typer(providers_app, name="providers")


@app.command("config")
def show_config() -> None:
    """Print the active sanitized configuration (all secrets redacted)."""
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format)
    typer.echo(json.dumps(settings.sanitized_snapshot(), indent=2))


@db_app.command("check")
def db_check(
    allow_fallback: bool = typer.Option(
        False,
        "--allow-fallback",
        help="Allow falling back to the configured SQLite URL if PostgreSQL is unreachable.",
    ),
) -> None:
    """Check Knowledge Store connectivity, pgvector extension, and migrated tables."""
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format)
    engine = create_db_engine(settings, allow_fallback=allow_fallback or None)
    try:
        health = check_database_health(engine)
    finally:
        engine.dispose()

    payload = {
        "ok": health.ok,
        "dialect": health.dialect,
        "pgvector_installed": health.pgvector_installed,
        "tables": health.tables,
        "error": health.error,
    }
    typer.echo(json.dumps(payload, indent=2))
    if not health.ok:
        raise typer.Exit(code=1)


@db_app.command("ensure-hnsw")
def db_ensure_hnsw(
    model: str = typer.Option(..., "--model", help="Embedding model identifier."),
    dim: int = typer.Option(..., "--dim", help="Embedding vector dimensionality."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the generated PostgreSQL DDL without executing it."
    ),
) -> None:
    """Generate or apply a model-scoped partial HNSW index on `rag_chunks`."""
    ddl = build_partial_hnsw_index_sql(model, dim)
    if dry_run:
        typer.echo(ddl)
        return

    settings = Settings()
    configure_logging(settings.log_level, settings.log_format)
    engine = create_db_engine(settings)
    try:
        with engine.begin() as conn:
            index_name = ensure_partial_hnsw_index(conn, model, dim)
    finally:
        engine.dispose()

    if index_name is None:
        typer.echo("Skipped HNSW creation (non-PostgreSQL dialect).")
    else:
        typer.echo(f"Ensured partial HNSW index: {index_name}")


@providers_app.command("list")
def list_providers() -> None:
    """List all registered provider adapter names by capability."""
    typer.echo(json.dumps(default_registry.registered_providers(), indent=2))
