# Overarching Implementation Plan: Information Engine (v1)

> **Source of Intent:** [../INTENT.md](../INTENT.md)  
> **Architecture:** Lightweight Python ELT + RAG/KAG Sifting + External Skills Runner → PostgreSQL (`pgvector` + `tsvector`) Knowledge Store → Harness-Ready Structured Markdown Artifacts  
> **Scale-Out Roadmap:** Apache Airflow (orchestration) & Apache Spark (distributed processing)

---

## 1. High-Level System Architecture

```mermaid
flowchart TD
    subgraph Acq ["Facet 1: Acquisition & External Skills"]
        CT["Command Templates &<br/>External Skills Runner"] --> DIR["Input Directory<br/>(BRDs, Tickets, Work Items,<br/>Transcripts, PR/Review Outputs)"]
    end

    subgraph ELT ["Facet 2: Staged Python ELT (Airflow/Spark-ready)"]
        DIR --> E["E: Extract & Parse<br/>(Docling / PyMuPDF / Text)"]
        E --> L["L: Load Immutable Raw<br/>(SHA-256 Hash + Lineage)"]
        L --> T1["T1: RAG Pipeline<br/>(Chunk + Cloud Embed + Hybrid Index)"]
        L --> T2["T2: KAG Sifting Pipeline<br/>(Cloud LLM Extract + Weights +<br/>Advisory Note + Version Chain)"]
    end

    subgraph Store ["Facet 3: External Knowledge Store (PostgreSQL + pgvector)"]
        L --> DB1[("raw_documents &<br/>ingestion_runs")]
        T1 --> DB2[("rag_chunks<br/>(pgvector + tsvector)")]
        T2 --> DB3[("artifacts & versions +<br/>kag_entities & kag_edges")]
    end

    subgraph Out ["Facet 4: Harness & Knowledge Consumers"]
        T2 --> MD["Structured Markdown Artifacts<br/>(YAML Frontmatter + Body)"]
        DB2 --> Q["Weighted Hybrid + KAG<br/>Retrieval & Rerank API/CLI"]
        DB3 --> Q
        MD --> H["Dev Agent Harnesses &<br/>Org Documentation"]
        Q --> H
    end
```

---

## 2. Sub-Plan Index & Facets Overview

| Phase | Sub-Plan | Responsibility | Primary Outputs |
| :-: | :--- | :--- | :--- |
| 1 | [01-foundation-and-knowledge-store.md](./01-foundation-and-knowledge-store.md) | Project scaffold, config management, Dockerized PostgreSQL (`pgvector`), relational/KAG/vector schema | Running DB, versioned migrations, typed settings |
| 2 | [02-external-skills-and-acquisition.md](./02-external-skills-and-acquisition.md) | Direct invocation or templated execution of external skills to gather/enrich source docs | Populated input directory + source acquisition manifests |
| 3 | [03-extract-parse-and-raw-load.md](./03-extract-parse-and-raw-load.md) | Format-aware parsing (PDF, DOCX, MD, transcripts, tickets, diffs), normalization, content hashing | Immutable `raw_documents` records, idempotent run logs |
| 4 | [04-rag-indexing-and-hybrid-search.md](./04-rag-indexing-and-hybrid-search.md) | Structure-aware chunking, contextual headers, Cloud API embeddings, `pgvector` + `tsvector` indexing | Searchable `rag_chunks` with RRF hybrid retrieval |
| 5 | [05-kag-sifting-weights-and-versioning.md](./05-kag-sifting-weights-and-versioning.md) | Cloud LLM structured extraction, composite weighting, Work Item tagging, `advisory_note`, append-only versioning, Markdown export | `artifacts`, `artifact_versions`, `kag_entities`, `kag_edges`, `.md` artifact files |
| 6 | [06-harness-query-and-context-export.md](./06-harness-query-and-context-export.md) | Weight-aware hybrid + KAG graph retrieval, cloud reranking, harness-ready context assembly | CLI (`info-engine`), FastAPI service, context bundles |
| 7 | [07-evaluation-observability-and-feedback.md](./07-evaluation-observability-and-feedback.md) | Golden dataset evals (RAG + KAG), cost/latency tracing, re-ingestion of PR/code-review outcomes | Eval reports, run metrics, closed dev-loop ingestion |
| 8 | [08-scale-out-readiness-airflow-spark.md](./08-scale-out-readiness-airflow-spark.md) | Stateless, idempotent stage contracts & serialization boundaries | Drop-in Airflow task wrappers & Spark batch compatibility |

---

## 3. Cross-Cutting Risk & Contingency Matrix

| Risk Area | Likely Failure Mode | Built-in Contingency |
| :--- | :--- | :--- |
| **Cloud API Outage / Throttling** | HTTP 429/5xx stalls ingestion or query | Pluggable provider fallback (primary → secondary cloud provider), exponential backoff, embedding cache, local RRF fallback if reranker fails |
| **Document Parsing Failures** | Scanned PDFs or unusual exports fail extraction | Cloud Vision LLM fallback for complex PDFs; quarantine folder + non-blocking batch continuation |
| **KAG Hallucination / Bad Supersede** | Low-trust transcript overwrites approved convention | Authority guardrails (`draft`/`conflict_flagged` instead of auto-supersede), strict Pydantic schema validation, append-only version history |
| **PostgreSQL Bottleneck** | High write concurrency or large vector scale | PgBouncer + bulk `COPY` loads, HNSW tuning, partitioned tables by domain/date, or offloading cold vectors later while keeping Postgres as system of record |
| **External Skill Breakage** | Upstream tool CLI/auth changes | Graceful per-skill isolation, `acquisition_manifest.json` contract, seamless fallback to manual directory drop-in |

---

## 4. Definition of Done for v1

- [ ] Dockerized PostgreSQL (`pgvector` + `tsvector`) running with Alembic migrations.
- [ ] External skills / command templates can populate the input directory (with manual directory mode also working).
- [ ] Idempotent ELT pipeline ingests at least 3 heterogeneous sample document types (e.g., BRD, Work Item/Ticket, Meeting Transcript, and a sample PR/Code Review).
- [ ] Produces versioned **Structured Markdown + YAML frontmatter** artifacts with explicit composite weights, Work Item tags, and `advisory_note`s.
- [ ] Conflict/update test proves `v1` → `v2` append-only versioning and `supersedes` edge creation.
- [ ] Weighted hybrid RAG + KAG CLI query returns grounded, cited, harness-ready context.
- [ ] Starter golden eval script runs end-to-end and reports baseline retrieval & sifting metrics.
