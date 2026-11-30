"""Tests for Alembic migrations, ORM schema, atomic transactions, HNSW DDL, and SQLite fallback."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from info_engine.config import Settings
from info_engine.db import (
    Artifact,
    ArtifactVersion,
    IngestionRun,
    KagEdge,
    KagEntity,
    RagChunk,
    RawDocument,
    atomic_transaction,
    build_engine_from_url,
    build_partial_hnsw_index_sql,
    check_database_health,
    create_db_engine,
    normalize_database_url,
)
from tests.conftest import make_alembic_config

EXPECTED_TABLES = {
    "alembic_version",
    "artifacts",
    "artifact_versions",
    "ingestion_runs",
    "kag_edges",
    "kag_entities",
    "rag_chunks",
    "raw_documents",
}


def test_alembic_upgrade_downgrade_roundtrip(sqlite_url: str) -> None:
    cfg = make_alembic_config(sqlite_url)

    command.upgrade(cfg, "head")
    engine = build_engine_from_url(sqlite_url)
    try:
        health = check_database_health(engine)
        assert health.ok is True
        assert health.dialect == "sqlite"
        assert EXPECTED_TABLES.issubset(set(health.tables))
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = build_engine_from_url(sqlite_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert tables == {"alembic_version"}
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    engine = build_engine_from_url(sqlite_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
    finally:
        engine.dispose()


def test_end_to_end_schema_crud_and_multi_dim_embeddings(
    session_factory: sessionmaker[Session],
) -> None:
    with atomic_transaction(session_factory) as session:
        run = IngestionRun(
            stage="full",
            status="completed",
            config_snapshot={"llm": {"provider": "openai_compat"}},
            total_input_tokens=100,
            total_output_tokens=50,
            total_embedding_tokens=80,
            estimated_cost_usd=0.002,
            documents_processed=2,
        )
        session.add(run)
        session.flush()

        doc_v1 = RawDocument(
            canonical_source_id="brd/payments-v2",
            run_id=run.run_id,
            source_type="brd",
            source_path="/input/payments-v2.pdf",
            content_hash="a" * 64,
            raw_text="Original refund policy: 14 days.",
            parsed_markdown="# Refund Policy\n14 days.",
            metadata_json={"work_item_ids": ["PROJ-142"]},
            is_latest=False,
        )
        session.add(doc_v1)
        session.flush()

        doc_v2 = RawDocument(
            canonical_source_id="brd/payments-v2",
            previous_doc_id=doc_v1.doc_id,
            run_id=run.run_id,
            source_type="brd",
            source_path="/input/payments-v2.pdf",
            content_hash="b" * 64,
            raw_text="Updated refund policy: 30 days.",
            parsed_markdown="# Refund Policy\n30 days.",
            metadata_json={"work_item_ids": ["PROJ-142", "PROJ-199"]},
            is_latest=True,
        )
        session.add(doc_v2)
        session.flush()

        # Unconstrained vector column allows chunks from different embedding models/dims to coexist.
        chunk_model_a = RagChunk(
            doc_id=doc_v1.doc_id,
            chunk_index=0,
            content="Original refund policy: 14 days.",
            content_hash="c" * 64,
            embedding=[0.1, 0.2, 0.3],
            embedding_model="provider-a/embed-small",
            embedding_dim=3,
            tsv="origin:1 refund:2 polici:3",
            metadata_json={"section": "Refund Policy"},
        )
        chunk_model_b = RagChunk(
            doc_id=doc_v2.doc_id,
            chunk_index=0,
            content="Updated refund policy: 30 days.",
            content_hash="d" * 64,
            embedding=[0.5, 0.4, 0.3, 0.2, 0.1],
            embedding_model="provider-b/embed-large",
            embedding_dim=5,
            tsv="updat:1 refund:2 polici:3",
            metadata_json={"section": "Refund Policy"},
        )
        session.add_all([chunk_model_a, chunk_model_b])

        artifact = Artifact(
            logical_id="payments-refund-policy",
            artifact_type="requirement",
            current_version=2,
            domain="payments",
            component="refund-service",
        )
        session.add(artifact)
        session.flush()

        ver_1 = ArtifactVersion(
            logical_id=artifact.logical_id,
            version_num=1,
            status="superseded",
            source_authority=0.8,
            status_factor=0.2,
            reinforcement_count=1,
            computed_weight=0.16,
            advisory_note="Superseded by v2.",
            work_item_ids=["PROJ-142"],
            tags=["payments", "refunds"],
            markdown_body="# v1\n14-day refund window.",
            file_path="artifacts/payments/payments-refund-policy/v1.md",
        )
        session.add(ver_1)
        session.flush()

        ver_2 = ArtifactVersion(
            logical_id=artifact.logical_id,
            version_num=2,
            status="active",
            supersedes_version_id=ver_1.version_id,
            change_summary="Extended refund window from 14 to 30 days.",
            source_authority=0.9,
            status_factor=1.0,
            reinforcement_count=2,
            computed_weight=0.95,
            advisory_note="Enforce 30-day refund window across all payment handlers.",
            work_item_ids=["PROJ-142", "PROJ-199"],
            tags=["payments", "refunds", "approved"],
            markdown_body="# v2\n30-day refund window.",
            file_path="artifacts/payments/payments-refund-policy/v2.md",
        )
        session.add(ver_2)
        session.flush()

        subj = KagEntity(
            canonical_name="refund-service",
            entity_type="component",
            aliases=["Refund Service", "refund-svc"],
        )
        obj = KagEntity(
            canonical_name="PROJ-199",
            entity_type="work_item",
            aliases=[],
        )
        session.add_all([subj, obj])
        session.flush()

        edge = KagEdge(
            subject_id=subj.entity_id,
            predicate="derived_from",
            object_id=obj.entity_id,
            evidence_doc_id=doc_v2.doc_id,
            confidence=0.95,
            version_id=ver_2.version_id,
        )
        session.add(edge)

    with atomic_transaction(session_factory) as session:
        chunks = session.scalars(select(RagChunk).order_by(RagChunk.embedding_dim)).all()
        assert len(chunks) == 2
        assert len(chunks[0].embedding or []) == 3
        assert len(chunks[1].embedding or []) == 5

        versions = session.scalars(
            select(ArtifactVersion).order_by(ArtifactVersion.version_num)
        ).all()
        assert len(versions) == 2
        assert versions[1].supersedes_version_id == versions[0].version_id
        assert versions[1].work_item_ids == ["PROJ-142", "PROJ-199"]


def test_atomic_transaction_rolls_back_on_error(
    session_factory: sessionmaker[Session],
) -> None:
    with (
        pytest.raises(RuntimeError, match="simulated crash"),
        atomic_transaction(session_factory) as session,
    ):
        doc = RawDocument(
            canonical_source_id="ticket/INC-1",
            source_type="incident",
            source_path="/input/inc-1.md",
            content_hash="e" * 64,
            raw_text="Incident details",
            parsed_markdown="# INC-1",
        )
        session.add(doc)
        session.flush()
        raise RuntimeError("simulated crash")

    with atomic_transaction(session_factory) as session:
        docs = session.scalars(select(RawDocument)).all()
        assert docs == []


def test_create_db_engine_falls_back_to_sqlite_when_postgres_unreachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fallback_file = tmp_path / "nested" / "fallback.sqlite3"
    # Port 1 on localhost refuses connections immediately.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:1/nonexistent")
    monkeypatch.setenv("DATABASE_FALLBACK_URL", f"sqlite:///{fallback_file}")
    monkeypatch.setenv("DATABASE_ENABLE_FALLBACK", "true")

    settings = Settings(_env_file=None)
    engine: Engine = create_db_engine(settings)
    try:
        health = check_database_health(engine)
        assert health.ok is True
        assert health.dialect == "sqlite"
        assert fallback_file.parent.exists()
    finally:
        engine.dispose()


def test_partial_hnsw_index_sql_handles_standard_and_halfvec_dimensions() -> None:
    ddl_1536 = build_partial_hnsw_index_sql("text-embedding-3-small", 1536)
    assert "USING hnsw ((embedding::vector(1536)) vector_cosine_ops)" in ddl_1536
    assert "WHERE embedding_model = 'text-embedding-3-small' AND embedding_dim = 1536" in ddl_1536

    ddl_3072 = build_partial_hnsw_index_sql("text-embedding-3-large", 3072, concurrently=True)
    assert "CREATE INDEX CONCURRENTLY IF NOT EXISTS" in ddl_3072
    assert "USING hnsw ((embedding::halfvec(3072)) halfvec_cosine_ops)" in ddl_3072


def test_normalize_database_url_adds_psycopg_driver() -> None:
    assert normalize_database_url("postgres://u:p@host/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgresql://u:p@host/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("sqlite:///./local.db") == "sqlite:///./local.db"
