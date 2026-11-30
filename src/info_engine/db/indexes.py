"""Model-scoped partial HNSW index helpers for unconstrained `pgvector` columns.

Because `rag_chunks.embedding` is stored as an unconstrained `vector` column alongside
`embedding_model` and `embedding_dim`, switching embedding providers or dimensions never
requires a destructive `ALTER TABLE`. Each active `(embedding_model, embedding_dim)`
gets a dedicated partial HNSW expression index on PostgreSQL.
"""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

PGVECTOR_MAX_VECTOR_HNSW_DIM = 2000

DistanceMetric = Literal["cosine", "l2", "ip"]

_VECTOR_OPS: dict[DistanceMetric, str] = {
    "cosine": "vector_cosine_ops",
    "l2": "vector_l2_ops",
    "ip": "vector_ip_ops",
}

_HALFVEC_OPS: dict[DistanceMetric, str] = {
    "cosine": "halfvec_cosine_ops",
    "l2": "halfvec_l2_ops",
    "ip": "halfvec_ip_ops",
}


def partial_hnsw_index_name(
    embedding_model: str, embedding_dim: int, metric: DistanceMetric = "cosine"
) -> str:
    """Return a deterministic, valid PostgreSQL index identifier (<= 63 chars)."""
    slug = re.sub(r"[^a-z0-9]+", "_", embedding_model.lower()).strip("_")[:24] or "model"
    digest = hashlib.sha256(f"{embedding_model}:{embedding_dim}:{metric}".encode()).hexdigest()[:8]
    return f"ix_rag_chunks_hnsw_{slug}_{embedding_dim}_{digest}"


def build_partial_hnsw_index_sql(
    embedding_model: str,
    embedding_dim: int,
    *,
    metric: DistanceMetric = "cosine",
    m: int = 16,
    ef_construction: int = 64,
    concurrently: bool = False,
) -> str:
    """Build PostgreSQL DDL for a model-scoped partial HNSW index.

    Automatically uses `halfvec(dim)` when `embedding_dim > 2000` to stay within
    pgvector's HNSW dimension limits while remaining AI-provider agnostic.
    """
    if embedding_dim <= 0:
        raise ValueError("embedding_dim must be a positive integer")
    if not embedding_model.strip():
        raise ValueError("embedding_model must be non-empty")

    index_name = partial_hnsw_index_name(embedding_model, embedding_dim, metric)
    escaped_model = embedding_model.replace("'", "''")

    if embedding_dim <= PGVECTOR_MAX_VECTOR_HNSW_DIM:
        cast_expr = f"(embedding::vector({embedding_dim}))"
        ops = _VECTOR_OPS[metric]
    else:
        cast_expr = f"(embedding::halfvec({embedding_dim}))"
        ops = _HALFVEC_OPS[metric]

    concurrent_clause = "CONCURRENTLY " if concurrently else ""
    return (
        f"CREATE INDEX {concurrent_clause}IF NOT EXISTS {index_name} "
        f"ON rag_chunks USING hnsw ({cast_expr} {ops}) "
        f"WITH (m = {m}, ef_construction = {ef_construction}) "
        f"WHERE embedding_model = '{escaped_model}' AND embedding_dim = {embedding_dim}"
    )


def ensure_partial_hnsw_index(
    conn: Connection,
    embedding_model: str,
    embedding_dim: int,
    *,
    metric: DistanceMetric = "cosine",
) -> str | None:
    """Create the model-scoped partial HNSW index if connected to PostgreSQL.

    Returns the created index name on PostgreSQL, or `None` on non-PostgreSQL
    dialects (e.g., SQLite fallback).
    """
    if conn.dialect.name != "postgresql":
        return None
    ddl = build_partial_hnsw_index_sql(embedding_model, embedding_dim, metric=metric)
    conn.execute(text(ddl))
    return partial_hnsw_index_name(embedding_model, embedding_dim, metric)
