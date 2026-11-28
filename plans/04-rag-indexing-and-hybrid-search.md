# Phase 4: RAG Indexing — Chunking, Cloud Embeddings & Hybrid Search (ELT: T1)

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Turn normalized raw documents into high-recall, metadata-rich searchable chunks in PostgreSQL.

## Implementation Steps
1. Implement **structure-aware chunking**:
   - Split along Markdown headings → paragraphs → sentences (~350–500 tokens, ~15% overlap, counted with `tiktoken`).
   - Keep Markdown tables and code blocks intact where possible.
   - Prepend a **contextual header** to every chunk (e.g., `[Source: BRD | Title: Payments v2 | Section: Refund Rules | Work Items: PROJ-142]`).
2. Call the Cloud Embedding API in batches with exponential backoff, rate-limit handling, and token usage logging.
3. Upsert into `rag_chunks` (replacing old chunks for updated `doc_id` inside a single DB transaction) and populate both `embedding` (`pgvector` HNSW index) and `tsv` (`tsvector` GIN index).
4. Implement **Hybrid Search** combining dense cosine similarity + `tsvector` lexical rank via **Reciprocal Rank Fusion (RRF)** with SQL pre-filtering on metadata (`source_type`, `work_item_ids`, `date_range`).

## Factors to Consider
- **Token limits & silent truncation:** Chunks exceeding the embedding model's max input length get silently truncated.
- **Cloud API rate limits & cost:** Bulk backfills can trigger HTTP 429s or unexpected spend if unthrottled.
- **Exact-match queries:** Engineering queries often contain ticket IDs (`INC-4021`), error codes, or function names where pure vector search underperforms.

## Contingencies
- **If Cloud Embedding API hits rate limits or transient outages:** Use bounded concurrency + exponential backoff (`tenacity`) + checkpointed batch progress so runs resume from the last uncommitted batch instead of restarting.
- **If embedding API costs spike during experimentation:** Cache embeddings keyed by `(model_name, sha256(chunk_text))` so identical chunks are never embedded twice.
- **If pure hybrid RRF recall is noisy on long docs:** Enable parent-child (small-to-big) window expansion so matching a small chunk returns its surrounding section.
