# Phase 6: Harness Query & Context Export Layer

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Expose the Knowledge Store so coding harnesses, agents, and developers can retrieve high-signal, weight-ranked, lineage-aware context.

## Implementation Steps
1. Build a **Weighted Retrieval Engine** that executes:
   - **KAG Lookup:** Filter active artifacts by `work_item_ids`, `component`, `domain`, or graph traversal (`1–2` hops via `kag_edges`).
   - **Hybrid RAG Lookup:** Pull top-20 chunks via RRF (`pgvector` + `tsvector`).
   - **Weight-Aware Reranking:** Apply Cloud Reranker API (e.g., Cohere/Jina) and blend relevance score with `computed_weight` (so active, approved conventions outrank stale transcripts).
2. Provide two clean consumption surfaces:
   - **CLI (`info-engine`):** `acquire`, `ingest`, `sift`, `query`, `export-harness-context`, `history <logical_id>`.
   - **REST API (FastAPI):** `/query`, `/artifacts/{logical_id}/history`, `/work-items/{id}/context`, `/ingest`.
3. Add a **Harness Context Packager** that outputs a compact, token-budgeted Markdown bundle containing: active rules/conventions, `advisory_note`s, relevant Work Item tags, and cited supporting evidence.

## Factors to Consider
- **Context window bloat:** Dumping too many artifacts degrades coding agent focus ("lost in the middle").
- **Latency:** Multi-step retrieval (SQL + vector + graph + cloud rerank) must stay fast enough for interactive dev loops (< 1.5–2s target).
- **Traceability:** Every statement fed to a harness should trace back to `artifact_id@version` and `raw_document_id`.

## Contingencies
- **If Cloud Reranker API is unavailable or too slow:** Fall back automatically to local deterministic RRF + `computed_weight` ranking (no hard dependency on reranker uptime).
- **If returned context exceeds harness token budget:** Enforce a strict token-budget trimmer that prioritizes `advisory_note` + highest-weight `active` artifacts first, then trims raw RAG evidence snippets.
