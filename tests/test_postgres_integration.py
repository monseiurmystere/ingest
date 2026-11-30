"""Live PostgreSQL (`pgvector` + `tsvector`) integration tests.

Executed automatically when `TEST_POSTGRES_URL` is set (for example via
`./scripts/test-e2e.sh`). Skipped cleanly during offline/SQLite-only runs.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from typer.testing import CliRunner

from info_engine.cli import app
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
    check_database_health,
    create_session_factory,
    ensure_partial_hnsw_index,
)
from tests.conftest import make_alembic_config

pytestmark = pytest.mark.postgres


def _postgres_test_url() -> str:
    """Return `TEST_POSTGRES_URL` or skip when no live PostgreSQL test instance is configured."""
    url = os.environ.get("TEST_POSTGRES_URL", "").strip()
    if not url:
        pytest.skip("TEST_POSTGRES_URL not set; skipping live PostgreSQL integration tests")
    return url


@pytest.fixture()
def pg_engine() -> Iterator[Engine]:
    """Provide a freshly migrated PostgreSQL engine and wipe all rows between tests."""
    url = _postgres_test_url()
    cfg = make_alembic_config(url)
    command.upgrade(cfg, "head")
    engine = build_engine_from_url(url)
    try:
        yield engine
    finally:
        # Clean tables after each test so tests remain isolated on the shared ephemeral container.
        with engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE kag_edges, kag_entities, artifact_versions, artifacts, "
                    "rag_chunks, raw_documents, ingestion_runs CASCADE"
                )
            )
        engine.dispose()


def test_postgres_alembic_roundtrip_and_pgvector_extension() -> None:
    """Verify Alembic upgrade -> downgrade -> upgrade and GIN/pgvector setup on real Postgres."""
    url = _postgres_test_url()
    cfg = make_alembic_config(url)

    command.upgrade(cfg, "head")
    engine = build_engine_from_url(url)
    try:
        health = check_database_health(engine)
        assert health.ok is True
        assert health.dialect == "postgresql"
        assert health.pgvector_installed is True
        assert {
            "ingestion_runs",
            "raw_documents",
            "rag_chunks",
            "artifacts",
            "artifact_versions",
            "kag_entities",
            "kag_edges",
        }.issubset(set(health.tables))

        with engine.connect() as conn:
            indexes = {
                row[0]
                for row in conn.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
                ).fetchall()
            }
        assert "ix_rag_chunks_tsv_gin" in indexes
        assert "ix_artifact_versions_work_item_ids_gin" in indexes
        assert "ix_artifact_versions_tags_gin" in indexes
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = build_engine_from_url(url)
    try:
        health = check_database_health(engine)
        assert health.tables == ["alembic_version"]
    finally:
        engine.dispose()

    # Restore schema to head for any subsequent tests.
    command.upgrade(cfg, "head")


def test_postgres_unconstrained_vectors_partial_hnsw_and_tsvector(pg_engine: Engine) -> None:
    """Verify multi-dim vectors, partial HNSW (`vector` + `halfvec`), and `tsvector` queries."""
    session_factory = create_session_factory(pg_engine)

    # Create model-scoped partial HNSW indexes for both <=2000 (vector) and >2000 (halfvec).
    with pg_engine.begin() as conn:
        idx_small = ensure_partial_hnsw_index(conn, "test/embed-3d", 3)
        idx_large = ensure_partial_hnsw_index(conn, "test/embed-2048d", 2048)
        assert idx_small is not None
        assert idx_large is not None
        pg_indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'rag_chunks'")
            ).fetchall()
        }
        assert idx_small in pg_indexes
        assert idx_large in pg_indexes

    with atomic_transaction(session_factory) as session:
        run = IngestionRun(stage="e2e", status="completed", config_snapshot={"mode": "postgres"})
        session.add(run)
        session.flush()

        doc = RawDocument(
            canonical_source_id="brd/refund-policy",
            run_id=run.run_id,
            source_type="brd",
            source_path="/input/refund-policy.md",
            content_hash="f" * 64,
            raw_text="Refunds are approved within 30 calendar days.",
            parsed_markdown="# Refund Policy\nRefunds are approved within 30 calendar days.",
            metadata_json={"work_item_ids": ["PROJ-142"]},
        )
        session.add(doc)
        session.flush()

        large_vec = [0.0] * 2048
        large_vec[0] = 1.0

        session.add_all(
            [
                RagChunk(
                    doc_id=doc.doc_id,
                    chunk_index=0,
                    content="Refunds are approved within 30 calendar days.",
                    content_hash="1" * 64,
                    embedding=[1.0, 0.0, 0.0],
                    embedding_model="test/embed-3d",
                    embedding_dim=3,
                    metadata_json={"section": "Refunds"},
                ),
                RagChunk(
                    doc_id=doc.doc_id,
                    chunk_index=1,
                    content="High-dimensional vector from a second provider.",
                    content_hash="2" * 64,
                    embedding=large_vec,
                    embedding_model="test/embed-2048d",
                    embedding_dim=2048,
                    metadata_json={"section": "Multi-Provider"},
                ),
            ]
        )
        session.flush()
        # Populate native PostgreSQL tsvector column directly via `to_tsvector`.
        session.execute(
            text("UPDATE rag_chunks SET tsv = to_tsvector('english', content) WHERE doc_id = :id"),
            {"id": doc.doc_id},
        )

    # Verify native pgvector cosine distance and native tsvector full-text match.
    with pg_engine.connect() as conn:
        nearest = conn.execute(
            text(
                "SELECT chunk_index, (embedding::vector(3) <=> '[1,0,0]'::vector(3)) AS dist "
                "FROM rag_chunks WHERE embedding_model = 'test/embed-3d' ORDER BY dist ASC LIMIT 1"
            )
        ).fetchone()
        assert nearest is not None
        assert nearest[0] == 0
        assert nearest[1] == pytest.approx(0.0, abs=1e-6)

        lexical_hits = conn.execute(
            text(
                "SELECT chunk_index FROM rag_chunks "
                "WHERE tsv @@ plainto_tsquery('english', 'refund calendar')"
            )
        ).fetchall()
        assert [row[0] for row in lexical_hits] == [0]


def test_postgres_atomic_rollback_and_cli_check(
    pg_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PostgreSQL transaction rollback, KAG/Artifact writes, and `info-engine db check`."""
    session_factory = create_session_factory(pg_engine)

    with (
        pytest.raises(RuntimeError, match="abort tx"),
        atomic_transaction(session_factory) as session,
    ):
        session.add(
            Artifact(
                logical_id="rollback-test",
                artifact_type="convention",
                current_version=1,
                domain="core",
                component="db",
            )
        )
        session.flush()
        raise RuntimeError("abort tx")

    with atomic_transaction(session_factory) as session:
        count = session.scalar(select(func.count()).select_from(Artifact))
        assert count == 0

        # Persist a full artifact + version + KAG entity/edge chain in Postgres.
        art = Artifact(
            logical_id="auth-jwt-policy",
            artifact_type="convention",
            current_version=1,
            domain="security",
            component="auth-service",
        )
        session.add(art)
        session.flush()

        ver = ArtifactVersion(
            logical_id=art.logical_id,
            version_num=1,
            status="active",
            source_authority=1.0,
            status_factor=1.0,
            reinforcement_count=1,
            computed_weight=1.0,
            advisory_note="Use short-lived JWTs with rotating refresh tokens.",
            work_item_ids=["SEC-42"],
            tags=["auth", "jwt"],
            markdown_body="# Auth JWT Policy",
        )
        session.add(ver)
        session.flush()

        e1 = KagEntity(canonical_name="auth-service", entity_type="component")
        e2 = KagEntity(canonical_name="SEC-42", entity_type="work_item")
        session.add_all([e1, e2])
        session.flush()

        session.add(
            KagEdge(
                subject_id=e1.entity_id,
                predicate="establishes",
                object_id=e2.entity_id,
                version_id=ver.version_id,
            )
        )

    monkeypatch.setenv("DATABASE_URL", _postgres_test_url())
    runner = CliRunner()
    result = runner.invoke(app, ["db", "check"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["dialect"] == "postgresql"
    assert payload["pgvector_installed"] is True
