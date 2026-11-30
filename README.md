# Information Engine (`ingest`)

An organizational **Information Engine** that ingests heterogeneous development and business context—BRDs, support/ITSM tickets, work items, meeting transcripts, and approved code/review outcomes—and transforms them into **weighted, versioned, harness-ready knowledge artifacts** backed by **PostgreSQL (`pgvector` + `tsvector`)**.

## What the Python Project (`info_engine`) Is For

The `info_engine` Python package (`src/info_engine/`) is the core runtime and library powering the staged **ELT + RAG/KAG** knowledge pipeline. Its purpose is to:

1. **Preserve immutable source lineage (ELT):** Store raw and normalized snapshots of organizational documents (`raw_documents`) alongside run metadata (`ingestion_runs`) so downstream indexing and sifting can be replayed cleanly as prompts, weights, or embedding models evolve.
2. **Power hybrid RAG + KAG storage:** Maintain a unified Knowledge Store backed by **PostgreSQL (`pgvector` + `tsvector`)**—with an automatic **SQLite fallback** for local development/dry-runs—storing:
   - `rag_chunks` with unconstrained `vector` embeddings + `embedding_model`/`embedding_dim` metadata (avoiding provider dimension lock-in) and `tsvector` full-text search.
   - `artifacts` & `artifact_versions` for append-only version history, composite weights, Work Item tags, and model-generated `advisory_note`s.
   - `kag_entities` & `kag_edges` for typed knowledge-graph relationships with document and version provenance.
3. **Stay strictly AI-provider agnostic:** Expose normalized protocols (`LLMProvider`, `EmbeddingProvider`, `RerankProvider`), an extensible `ProviderRegistry`, pure-HTTP adapters (`openai_compat`, `anthropic`, `gemini`, and deterministic `local_fallback`), and automatic primary→fallback failover configured entirely via environment variables.
4. **Enforce operational hygiene:** Validate all configuration through Pydantic `BaseSettings` with `SecretStr` masking and `structlog` secret redaction so API keys and database credentials are never logged or persisted in `ingestion_runs`.

## Getting Started

### Prerequisites

- **Python 3.11+** (or [`uv`](https://docs.astral.sh/uv/) — automatically detected and preferred if installed)
- **Docker** / **Docker Compose** or **Podman** / **Podman Compose** for local PostgreSQL (`pgvector/pgvector:pg16`), *or* a managed PostgreSQL `DATABASE_URL`, *or* use the built-in `--sqlite` local fallback mode without containers.

### Quickstart

```bash
# Option A: Full setup with local PostgreSQL (pgvector) + migrations + tests
./scripts/init.sh --with-db --check

# Option B: No Docker/Podman available — initialize with SQLite fallback + tests
./scripts/init.sh --sqlite --check

# Option C: Run an ephemeral end-to-end container test (spin up, migrate, test, tear down)
./scripts/test-e2e.sh

# Activate the virtual environment for interactive CLI usage
source .venv/bin/activate
```

## Project Scripts

All scripts live in `scripts/` and can be executed from anywhere in the repository:

| Script | Purpose | Common Usage |
| :--- | :--- | :--- |
| [`scripts/init.sh`](./scripts/init.sh) | One-command project bootstrap: copies `.env.example` → `.env` (if absent), creates `.venv` (using `uv` if installed, else `python3 -m venv` + `pip`), installs `info-engine` with `[dev]` dependencies, and optionally starts Postgres / runs migrations / runs checks. | `./scripts/init.sh --with-db --check`<br>`./scripts/init.sh --sqlite --check`<br>`./scripts/init.sh --skip-migrate` |
| [`scripts/db.sh`](./scripts/db.sh) | Manages the persistent local PostgreSQL (`pgvector:pg16`) container (Docker or Podman Compose), Alembic schema migrations, and database health checks. | `./scripts/db.sh up`<br>`./scripts/db.sh migrate`<br>`./scripts/db.sh migrate --sqlite`<br>`./scripts/db.sh downgrade -1`<br>`./scripts/db.sh check --allow-fallback`<br>`./scripts/db.sh down` |
| [`scripts/check.sh`](./scripts/check.sh) | Fast offline verification: runs Ruff lint checks, Ruff formatting checks, and the `pytest` unit/SQLite suite. | `./scripts/check.sh` |
| [`scripts/test-e2e.sh`](./scripts/test-e2e.sh) | Full ephemeral end-to-end container test: boots an isolated `pgvector/pgvector:pg16` container on an unused local port (auto-detecting `docker compose`, `podman compose`, `docker`, or `podman`), runs Alembic `upgrade` → `downgrade` → `upgrade`, verifies `info-engine db check`, runs Ruff + the full `pytest` suite (including live `@pytest.mark.postgres` `pgvector`/`tsvector`/partial-HNSW tests), and automatically tears down all containers, networks, and volumes on exit via `trap`. | `./scripts/test-e2e.sh`<br>`./scripts/test-e2e.sh --runtime podman`<br>`./scripts/test-e2e.sh --keep` |

### CLI Commands (`info-engine`)

Once initialized (`source .venv/bin/activate` or via `.venv/bin/info-engine`):

```bash
# Print active configuration with all API keys and DB passwords redacted
info-engine config

# List all registered AI-provider adapters (LLM, embedding, rerank)
info-engine providers list

# Verify DB connectivity, pgvector extension status, and migrated tables
info-engine db check
info-engine db check --allow-fallback

# Preview or create a model-scoped partial HNSW index on PostgreSQL
info-engine db ensure-hnsw --model text-embedding-3-small --dim 1536 --dry-run
info-engine db ensure-hnsw --model text-embedding-3-large --dim 3072 --dry-run
```

## Configuration

Copy `.env.example` to `.env` (done automatically by `./scripts/init.sh`) and configure:

- **Database:** `DATABASE_URL` (PostgreSQL primary), `DATABASE_FALLBACK_URL` + `DATABASE_ENABLE_FALLBACK=true` (optional SQLite fallback).
- **AI Providers (vendor-agnostic):** `LLM_PROVIDER` / `LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY` (and matching `EMBEDDING_*`, `RERANK_*`, plus optional `*_FALLBACK_*` variables). Built-in providers: `openai_compat`, `openai`, `anthropic`, `gemini`, `local_fallback`.

> Never commit `.env` — it is excluded by `.gitignore`.

## Repository Structure

- [src/info_engine/](./src/info_engine/) — Python package (`config.py`, `logging.py`, `cli.py`, `db/`, `providers/`).
- [migrations/](./migrations/) & [alembic.ini](./alembic.ini) — Versioned Alembic migrations supporting PostgreSQL (`pgvector` + `tsvector`) and SQLite fallback.
- [scripts/](./scripts/) — Project initialization (`init.sh`), database lifecycle (`db.sh`), fast checks (`check.sh`), and ephemeral container E2E testing (`test-e2e.sh`).
- [tests/](./tests/) — Automated unit & live PostgreSQL (`pgvector` + `tsvector`) integration test suite.
- [docker-compose.yml](./docker-compose.yml) — Local `pgvector/pgvector:pg16` PostgreSQL service with persistent volume and healthcheck.
- [INTENT.md](./INTENT.md) — System vision, workflow goals, and confirmed v1 architectural decisions.
- [plans/](./plans/README.md) — Overarching v1 implementation plan, system architecture, risk matrix, and phase-by-phase sub-plans:
  1. [Phase 1: Foundation & Knowledge Store](./plans/01-foundation-and-knowledge-store.md)
  2. [Phase 2: External Skills & Command-Template Acquisition](./plans/02-external-skills-and-acquisition.md)
  3. [Phase 3: Extract, Parse & Immutable Raw Load (ELT: E+L)](./plans/03-extract-parse-and-raw-load.md)
  4. [Phase 4: RAG Indexing & Hybrid Search (ELT: T1)](./plans/04-rag-indexing-and-hybrid-search.md)
  5. [Phase 5: KAG Sifting, Weights & Versioned Artifacts (ELT: T2)](./plans/05-kag-sifting-weights-and-versioning.md)
  6. [Phase 6: Harness Query & Context Export](./plans/06-harness-query-and-context-export.md)
  7. [Phase 7: Evaluation, Observability & Dev-Loop Feedback](./plans/07-evaluation-observability-and-feedback.md)
  8. [Phase 8: Scale-Out Readiness (Airflow & Spark)](./plans/08-scale-out-readiness-airflow-spark.md)
- [docs/notes/](./docs/notes/) — Background RAG ingestion reference notes:
  - [01-getting-started-ingestion.md](./docs/notes/01-getting-started-ingestion.md)
  - [02-resources-and-stack.md](./docs/notes/02-resources-and-stack.md)
  - [03-core-concepts.md](./docs/notes/03-core-concepts.md)

## v1 Architecture Summary

- **Pipeline Pattern:** Lightweight staged Python **ELT** (`extract` → `load_raw` → `rag_index` / `kag_sift` → `export_artifacts`), designed to scale out to **Apache Airflow** and **Apache Spark** in future iterations.
- **Knowledge Store:** Dockerized **PostgreSQL (`pgvector` + `tsvector`)** storing immutable raw snapshots, hybrid RAG chunks, KAG entities/edges, and append-only artifact versions (with SQLite fallback for local dry-runs).
- **AI Providers:** AI-provider agnostic HTTP adapter layer (`LLMProvider`, `EmbeddingProvider`, `RerankProvider`) configured strictly via environment variables.
- **Artifact Format:** **Structured Markdown + YAML frontmatter** with explicit composite weights, Work Item tags, and model-generated `advisory_note`s.
