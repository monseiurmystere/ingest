# Information Engine (`ingest`)

An organizational **Information Engine** that ingests heterogeneous development and business context—BRDs, support/ITSM tickets, work items, meeting transcripts, and approved code/review outcomes—and transforms them into **weighted, versioned, harness-ready knowledge artifacts** backed by **PostgreSQL (`pgvector` + `tsvector`)**.

## Repository Structure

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
- **Knowledge Store:** Dockerized **PostgreSQL (`pgvector` + `tsvector`)** storing immutable raw snapshots, hybrid RAG chunks, KAG entities/edges, and append-only artifact versions.
- **AI Providers:** Pluggable **Cloud APIs** for LLMs, embeddings, and reranking.
- **Artifact Format:** **Structured Markdown + YAML frontmatter** with explicit composite weights, Work Item tags, and model-generated `advisory_note`s.
