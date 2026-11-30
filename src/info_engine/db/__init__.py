"""Knowledge Store database layer (PostgreSQL + pgvector primary, SQLite fallback)."""

from info_engine.db.engine import (
    DatabaseHealth,
    build_engine_from_url,
    check_database_health,
    create_db_engine,
    normalize_database_url,
)
from info_engine.db.indexes import (
    build_partial_hnsw_index_sql,
    ensure_partial_hnsw_index,
    partial_hnsw_index_name,
)
from info_engine.db.models import (
    Artifact,
    ArtifactVersion,
    Base,
    IngestionRun,
    KagEdge,
    KagEntity,
    RagChunk,
    RawDocument,
)
from info_engine.db.session import atomic_transaction, create_session_factory

__all__ = [
    "Artifact",
    "ArtifactVersion",
    "Base",
    "DatabaseHealth",
    "IngestionRun",
    "KagEdge",
    "KagEntity",
    "RagChunk",
    "RawDocument",
    "atomic_transaction",
    "build_engine_from_url",
    "build_partial_hnsw_index_sql",
    "check_database_health",
    "create_db_engine",
    "create_session_factory",
    "ensure_partial_hnsw_index",
    "normalize_database_url",
    "partial_hnsw_index_name",
]
