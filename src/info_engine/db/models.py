"""SQLAlchemy ORM models for the Information Engine Knowledge Store."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from info_engine.db.types import JSONColumn, StringArrayColumn, TSVectorColumn, VectorColumn


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp for ORM column defaults."""
    return datetime.now(UTC)


def new_id() -> str:
    """Generate a new UUIDv4 string identifier for primary keys."""
    return str(uuid4())


class Base(DeclarativeBase):
    """Declarative base for all Knowledge Store models."""


class IngestionRun(Base):
    """Tracks every ELT execution, sanitized configuration snapshot, and token/cost totals."""

    __tablename__ = "ingestion_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    stage: Mapped[str] = mapped_column(String(64), nullable=False, default="full", index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running", index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Must only receive output from `Settings.sanitized_snapshot()` — never raw secrets.
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn(), nullable=False, default=dict
    )
    total_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_embedding_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    documents_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    documents_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    raw_documents: Mapped[list[RawDocument]] = relationship(back_populates="ingestion_run")


class RawDocument(Base):
    """Immutable raw & normalized source snapshots forming the ELT L-layer."""

    __tablename__ = "raw_documents"
    __table_args__ = (
        # Guarantees idempotent raw loads for identical source content snapshots.
        UniqueConstraint(
            "canonical_source_id",
            "content_hash",
            name="uq_raw_documents_source_content_hash",
        ),
    )

    doc_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    canonical_source_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    # Self-referential lineage pointer linking updated snapshots to the prior version.
    previous_doc_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("raw_documents.doc_id", ondelete="SET NULL"), nullable=True
    )
    run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("ingestion_runs.run_id", ondelete="SET NULL"), nullable=True
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn(), nullable=False, default=dict
    )
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    ingestion_run: Mapped[IngestionRun | None] = relationship(back_populates="raw_documents")
    chunks: Mapped[list[RagChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class RagChunk(Base):
    """Searchable hybrid RAG chunks (unconstrained pgvector + tsvector)."""

    __tablename__ = "rag_chunks"
    __table_args__ = (
        UniqueConstraint("doc_id", "chunk_index", name="uq_rag_chunks_doc_chunk_index"),
        # Supports embedding cache lookups by `(embedding_model, content_hash)`.
        Index("ix_rag_chunks_model_hash", "embedding_model", "content_hash"),
    )

    chunk_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    doc_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("raw_documents.doc_id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # Unconstrained vector + explicit model/dim metadata avoids provider dimension lock-in.
    embedding: Mapped[list[float] | None] = mapped_column(VectorColumn(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    embedding_dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tsv: Mapped[str | None] = mapped_column(TSVectorColumn(), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn(), nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    document: Mapped[RawDocument] = relationship(back_populates="chunks")


class Artifact(Base):
    """Logical identity of a sifted knowledge artifact across append-only versions."""

    __tablename__ = "artifacts"

    logical_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    artifact_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    domain: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    component: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    versions: Mapped[list[ArtifactVersion]] = relationship(
        back_populates="artifact",
        cascade="all, delete-orphan",
        order_by="ArtifactVersion.version_num",
    )


class ArtifactVersion(Base):
    """Append-only versioned history of a knowledge artifact with explicit weights."""

    __tablename__ = "artifact_versions"
    __table_args__ = (
        UniqueConstraint("logical_id", "version_num", name="uq_artifact_versions_logical_ver"),
    )

    version_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    logical_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("artifacts.logical_id", ondelete="CASCADE"), nullable=False
    )
    version_num: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)
    supersedes_version_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("artifact_versions.version_id", ondelete="SET NULL"), nullable=True
    )
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_authority: Mapped[float] = mapped_column(Float, nullable=False)
    status_factor: Mapped[float] = mapped_column(Float, nullable=False)
    reinforcement_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    computed_weight: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    advisory_note: Mapped[str] = mapped_column(Text, nullable=False)
    work_item_ids: Mapped[list[str]] = mapped_column(
        StringArrayColumn(), nullable=False, default=list
    )
    tags: Mapped[list[str]] = mapped_column(StringArrayColumn(), nullable=False, default=list)
    markdown_body: Mapped[str] = mapped_column(Text, nullable=False)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    artifact: Mapped[Artifact] = relationship(back_populates="versions")


class KagEntity(Base):
    """Normalized KAG graph node (service, component, work item, domain, concept, etc.)."""

    __tablename__ = "kag_entities"
    __table_args__ = (
        UniqueConstraint("canonical_name", "entity_type", name="uq_kag_entities_name_type"),
    )

    entity_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    aliases: Mapped[list[str]] = mapped_column(StringArrayColumn(), nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn(), nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class KagEdge(Base):
    """Typed KAG relationship linking entities with document & version provenance."""

    __tablename__ = "kag_edges"
    __table_args__ = (
        Index("ix_kag_edges_subject_pred_object", "subject_id", "predicate", "object_id"),
    )

    edge_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    subject_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("kag_entities.entity_id", ondelete="CASCADE"), nullable=False
    )
    predicate: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    object_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("kag_entities.entity_id", ondelete="CASCADE"), nullable=False
    )
    evidence_doc_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("raw_documents.doc_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    version_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("artifact_versions.version_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn(), nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
