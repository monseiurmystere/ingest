# Phase 1: Foundation & PostgreSQL Knowledge Store

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Establish a clean Python codebase, pluggable Cloud API configuration, and a Dockerized PostgreSQL (`pgvector`) database with schema support for immutable raw snapshots, RAG chunks, KAG graph edges, and append-only artifact versions.

## Implementation Steps
1. Initialize Python project (`pyproject.toml`, `uv`/`poetry`, Pydantic `BaseSettings`, structured logging).
2. Add `docker-compose.yml` running `pgvector/pgvector:pg16` with persistent volume and healthcheck.
3. Define Alembic migrations for core tables:
   - `ingestion_runs` (run ID, status, timestamps, config snapshot, token/cost totals)
   - `raw_documents` (`doc_id`, `source_type`, `source_path`, `content_hash`, `raw_text`, `parsed_markdown`, `metadata_json`, `ingested_at`)
   - `rag_chunks` (`chunk_id`, `doc_id`, `chunk_index`, `content`, `embedding vector(N)`, `tsv tsvector`, `metadata_json`)
   - `artifacts` (`logical_id`, `artifact_type`, `current_version`, `domain`, `component`)
   - `artifact_versions` (`version_id`, `logical_id`, `version_num`, `status`, `supersedes_version_id`, `change_summary`, `source_authority`, `status_factor`, `reinforcement_count`, `computed_weight`, `advisory_note`, `work_item_ids`, `tags`, `markdown_body`, `file_path`, `created_at`)
   - `kag_entities` & `kag_edges` (`subject_id`, `predicate`, `object_id`, `evidence_doc_id`, `confidence`, `version_id`)
4. Build a pluggable Cloud Provider interface (`LLMProvider`, `EmbeddingProvider`, `RerankProvider`) with concrete adapters (e.g., Gemini / OpenAI / Anthropic) configured strictly via environment variables.

## Factors to Consider
- **Embedding dimension lock-in:** `vector(N)` column dimensions depend on the chosen embedding model (e.g., 1536 vs. 768 vs. 3072). Changing models requires re-embedding.
- **Transaction boundaries:** Raw loads, chunk inserts, and artifact version promotions must be atomic per document to avoid half-indexed states.
- **Secret management:** Cloud API keys and DB credentials must never be committed or logged in `ingestion_runs`.

## Contingencies
- **If embedding model changes mid-project:** Store `embedding_model` and `embedding_dim` in `rag_chunks` (or use `halfvec`/unconstrained `vector` + partial HNSW indexes per model) and leverage the ELT `raw_documents` table to replay T1 without re-parsing.
- **If Docker/local Postgres is unavailable on a developer machine:** Support pointing `DATABASE_URL` to a managed Postgres instance (Neon/Supabase/RDS) or provide a SQLite+local-file fallback adapter for dry-run parsing/sifting tests.
