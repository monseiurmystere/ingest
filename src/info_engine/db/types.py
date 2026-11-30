"""Dialect-aware SQLAlchemy column types for PostgreSQL (pgvector) and SQLite fallback."""

from __future__ import annotations

from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, String, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class VectorColumn(TypeDecorator[list[float] | None]):
    """Unconstrained pgvector `vector` on PostgreSQL; JSON list of floats on SQLite."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int | None = None) -> None:
        """Initialize the column type with an optional fixed dimension (`None` = unconstrained)."""
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        """Select native `pgvector.Vector` on PostgreSQL and JSON storage on SQLite."""
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        """Normalize incoming numeric sequences to plain Python floats prior to DB binding."""
        if value is None:
            return None
        return [float(x) for x in value]

    def process_result_value(self, value: Any, dialect: Dialect) -> list[float] | None:
        """Convert database vector values back into a Python `list[float]`."""
        if value is None:
            return None
        return [float(x) for x in value]


class TSVectorColumn(TypeDecorator[str | None]):
    """PostgreSQL `tsvector` column; plain `TEXT` fallback on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        """Select native PostgreSQL `TSVECTOR` or fallback `TEXT` for non-Postgres dialects."""
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.TSVECTOR())
        return dialect.type_descriptor(Text())


class JSONColumn(TypeDecorator[dict[str, Any]]):
    """PostgreSQL `JSONB` column; standard `JSON` fallback on SQLite."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        """Select `JSONB` on PostgreSQL for indexing efficiency and `JSON` elsewhere."""
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.JSONB(astext_type=Text()))
        return dialect.type_descriptor(JSON())


class StringArrayColumn(TypeDecorator[list[str]]):
    """PostgreSQL `TEXT[]` array column; JSON list fallback on SQLite."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        """Select PostgreSQL `ARRAY(String)` for GIN indexing and JSON lists on SQLite."""
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.ARRAY(String()))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: Any, dialect: Dialect) -> list[str]:
        """Coerce `None` to an empty list and ensure all array elements are strings."""
        if value is None:
            return []
        return [str(v) for v in value]

    def process_result_value(self, value: Any, dialect: Dialect) -> list[str]:
        """Return stored array elements as a `list[str]`, defaulting `None` to `[]`."""
        if value is None:
            return []
        return [str(v) for v in value]
