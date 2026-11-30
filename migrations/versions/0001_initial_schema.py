"""Initial Knowledge Store schema (ELT raw, RAG hybrid chunks, KAG graph, artifact versions).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-30 20:35:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _is_postgres() -> bool:
    """Return True when the active Alembic migration connection targets PostgreSQL."""
    return op.get_bind().dialect.name == "postgresql"


def _json_type() -> sa.types.TypeEngine:
    """Return `JSONB` on PostgreSQL and standard `JSON` on SQLite fallback."""
    return postgresql.JSONB(astext_type=sa.Text()) if _is_postgres() else sa.JSON()


def _string_array_type() -> sa.types.TypeEngine:
    """Return `TEXT[]` on PostgreSQL and JSON arrays on SQLite fallback."""
    return postgresql.ARRAY(sa.String()) if _is_postgres() else sa.JSON()


def _vector_type() -> sa.types.TypeEngine:
    """Return unconstrained `pgvector.Vector` on PostgreSQL and `JSON` on SQLite fallback."""
    return Vector() if _is_postgres() else sa.JSON()


def _tsvector_type() -> sa.types.TypeEngine:
    """Return `TSVECTOR` on PostgreSQL and `TEXT` on SQLite fallback."""
    return postgresql.TSVECTOR() if _is_postgres() else sa.Text()


def upgrade() -> None:
    """Create the `vector` extension (Postgres) and all seven Knowledge Store tables & indexes."""
    is_pg = _is_postgres()
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 1. ingestion_runs
    op.create_table(
        "ingestion_runs",
        sa.Column("run_id", sa.String(length=64), primary_key=True),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="full"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("config_snapshot", _json_type(), nullable=False),
        sa.Column("total_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_embedding_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("documents_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("documents_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_summary", sa.Text(), nullable=True),
    )
    op.create_index("ix_ingestion_runs_stage", "ingestion_runs", ["stage"])
    op.create_index("ix_ingestion_runs_status", "ingestion_runs", ["status"])

    # 2. raw_documents
    op.create_table(
        "raw_documents",
        sa.Column("doc_id", sa.String(length=64), primary_key=True),
        sa.Column("canonical_source_id", sa.String(length=255), nullable=False),
        sa.Column(
            "previous_doc_id",
            sa.String(length=64),
            sa.ForeignKey("raw_documents.doc_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("ingestion_runs.run_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("parsed_markdown", sa.Text(), nullable=False),
        sa.Column("metadata_json", _json_type(), nullable=False),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "canonical_source_id",
            "content_hash",
            name="uq_raw_documents_source_content_hash",
        ),
    )
    op.create_index(
        "ix_raw_documents_canonical_source_id", "raw_documents", ["canonical_source_id"]
    )
    op.create_index("ix_raw_documents_source_type", "raw_documents", ["source_type"])
    op.create_index("ix_raw_documents_content_hash", "raw_documents", ["content_hash"])
    op.create_index("ix_raw_documents_is_latest", "raw_documents", ["is_latest"])
    op.create_index("ix_raw_documents_ingested_at", "raw_documents", ["ingested_at"])

    # 3. rag_chunks (unconstrained vector + embedding_model/dim + tsvector)
    op.create_table(
        "rag_chunks",
        sa.Column("chunk_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "doc_id",
            sa.String(length=64),
            sa.ForeignKey("raw_documents.doc_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("embedding", _vector_type(), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
        sa.Column("embedding_dim", sa.Integer(), nullable=True),
        sa.Column("tsv", _tsvector_type(), nullable=True),
        sa.Column("metadata_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("doc_id", "chunk_index", name="uq_rag_chunks_doc_chunk_index"),
    )
    op.create_index("ix_rag_chunks_content_hash", "rag_chunks", ["content_hash"])
    op.create_index("ix_rag_chunks_embedding_model", "rag_chunks", ["embedding_model"])
    op.create_index(
        "ix_rag_chunks_model_hash",
        "rag_chunks",
        ["embedding_model", "content_hash"],
    )
    if is_pg:
        op.create_index("ix_rag_chunks_tsv_gin", "rag_chunks", ["tsv"], postgresql_using="gin")

    # 4. artifacts
    op.create_table(
        "artifacts",
        sa.Column("logical_id", sa.String(length=128), primary_key=True),
        sa.Column("artifact_type", sa.String(length=64), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("domain", sa.String(length=128), nullable=False),
        sa.Column("component", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_artifacts_artifact_type", "artifacts", ["artifact_type"])
    op.create_index("ix_artifacts_domain", "artifacts", ["domain"])
    op.create_index("ix_artifacts_component", "artifacts", ["component"])

    # 5. artifact_versions
    op.create_table(
        "artifact_versions",
        sa.Column("version_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "logical_id",
            sa.String(length=128),
            sa.ForeignKey("artifacts.logical_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_num", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "supersedes_version_id",
            sa.String(length=64),
            sa.ForeignKey("artifact_versions.version_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("source_authority", sa.Float(), nullable=False),
        sa.Column("status_factor", sa.Float(), nullable=False),
        sa.Column("reinforcement_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("computed_weight", sa.Float(), nullable=False),
        sa.Column("advisory_note", sa.Text(), nullable=False),
        sa.Column("work_item_ids", _string_array_type(), nullable=False),
        sa.Column("tags", _string_array_type(), nullable=False),
        sa.Column("markdown_body", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("logical_id", "version_num", name="uq_artifact_versions_logical_ver"),
    )
    op.create_index("ix_artifact_versions_status", "artifact_versions", ["status"])
    op.create_index(
        "ix_artifact_versions_computed_weight", "artifact_versions", ["computed_weight"]
    )
    op.create_index("ix_artifact_versions_created_at", "artifact_versions", ["created_at"])
    if is_pg:
        op.create_index(
            "ix_artifact_versions_work_item_ids_gin",
            "artifact_versions",
            ["work_item_ids"],
            postgresql_using="gin",
        )
        op.create_index(
            "ix_artifact_versions_tags_gin",
            "artifact_versions",
            ["tags"],
            postgresql_using="gin",
        )

    # 6. kag_entities
    op.create_table(
        "kag_entities",
        sa.Column("entity_id", sa.String(length=64), primary_key=True),
        sa.Column("canonical_name", sa.String(length=255), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("aliases", _string_array_type(), nullable=False),
        sa.Column("metadata_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("canonical_name", "entity_type", name="uq_kag_entities_name_type"),
    )
    op.create_index("ix_kag_entities_canonical_name", "kag_entities", ["canonical_name"])
    op.create_index("ix_kag_entities_entity_type", "kag_entities", ["entity_type"])

    # 7. kag_edges
    op.create_table(
        "kag_edges",
        sa.Column("edge_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "subject_id",
            sa.String(length=64),
            sa.ForeignKey("kag_entities.entity_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("predicate", sa.String(length=64), nullable=False),
        sa.Column(
            "object_id",
            sa.String(length=64),
            sa.ForeignKey("kag_entities.entity_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "evidence_doc_id",
            sa.String(length=64),
            sa.ForeignKey("raw_documents.doc_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "version_id",
            sa.String(length=64),
            sa.ForeignKey("artifact_versions.version_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("metadata_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_kag_edges_predicate", "kag_edges", ["predicate"])
    op.create_index("ix_kag_edges_evidence_doc_id", "kag_edges", ["evidence_doc_id"])
    op.create_index("ix_kag_edges_version_id", "kag_edges", ["version_id"])
    op.create_index(
        "ix_kag_edges_subject_pred_object",
        "kag_edges",
        ["subject_id", "predicate", "object_id"],
    )


def downgrade() -> None:
    """Drop all Knowledge Store tables in reverse foreign-key dependency order."""
    op.drop_table("kag_edges")
    op.drop_table("kag_entities")
    op.drop_table("artifact_versions")
    op.drop_table("artifacts")
    op.drop_table("rag_chunks")
    op.drop_table("raw_documents")
    op.drop_table("ingestion_runs")
