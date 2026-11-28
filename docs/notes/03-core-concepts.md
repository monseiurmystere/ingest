# 3. Core Concepts to Understand Effectively

Mastering these concepts will let you diagnose *why* a RAG system is failing and know *which* lever to pull instead of guessing.

---

## 1. Document Parsing & Structure Preservation

Raw file formats (especially PDFs) are designed for *visual rendering*, not structured text extraction.

- **Layout awareness:** Multi-column PDFs read left-to-right across columns if parsed naively, scrambling sentences.
- **Tables & Lists:** Flattening tables destroys row/column relationships. Converting tables to **Markdown** or **HTML** (or storing a natural-language summary alongside the table) preserves meaning.
- **OCR vs. Native Text:** Scanned PDFs require OCR or Vision-Language Models (VLMs); native PDFs have embedded text layers.
- **Noise removal:** Repeated headers, footers, watermarks, and page numbers degrade embeddings and waste context tokens.

---

## 2. Chunking Strategies

Chunking is the trade-off between **retrieval precision** (smaller chunks match specific facts better) and **generation context** (larger chunks give the LLM enough surrounding detail).

- **Fixed-size with overlap:** Simple baseline, but often cuts mid-thought.
- **Recursive / Structure-aware chunking:** Split along natural boundaries first (`# Headings` → paragraphs → sentences).
- **Semantic chunking:** Split when embedding similarity between adjacent sentences drops.
- **Parent-Child (Small-to-Big) Retrieval:** Embed small chunks for accurate matching, but pass the larger parent section/window to the LLM.
- **Contextual Enrichment:** Prepend a short document/section header (e.g., *"Document: Q3 Security Policy > Section: Access Control"*) to each chunk before embedding so pronouns and references make sense out of context.
- **Tokenization:** Always measure chunk sizes in **tokens**, not characters, and stay well within your embedding model's max token limit (otherwise text gets silently truncated!).

---

## 3. Embeddings & Vector Similarity

- **Dense Embeddings:** Map text into a high-dimensional vector space where semantically similar meanings sit close together.
- **Distance Metrics:** Cosine similarity, dot product, and Euclidean (L2) distance — always match the metric your embedding model was trained with.
- **Asymmetric Retrieval:** Queries are short questions; chunks are longer passages. Some embedding models use special prefixes (e.g., `query: ` vs `passage: `) — using them correctly matters.
- **Domain & Model Lock-in:** If you switch embedding models later, you **must re-embed and re-index all documents** (vectors from different models are incompatible).
- **Blind Spots of Dense Embeddings:** They can struggle with exact matches like error codes (`ERR_4092`), SKUs, acronyms, proper nouns, and rare jargon.

---

## 4. Indexing & Search Architecture

- **ANN (Approximate Nearest Neighbor):** Indexes like **HNSW** and **IVF** trade a tiny bit of recall for massive speed gains at scale.
- **Sparse / Lexical Search (BM25 / SPLADE):** Matches exact keywords and rare terms where dense vectors struggle.
- **Hybrid Search:** Combines dense vector search + sparse keyword search, typically merged with **Reciprocal Rank Fusion (RRF)** or weighted scoring. This is one of the highest-ROI upgrades in RAG.
- **Metadata Filtering:** Narrow the search space *before* or *during* vector search (e.g., `tenant_id == "acme"`, `year >= 2025`, `doc_type == "policy"`). Understand **pre-filtering vs. post-filtering** so filters don't accidentally return zero results.

---

## 5. Reranking (Two-Stage Retrieval)

- **Bi-encoders (Embedding models):** Encode query and chunk *separately* → very fast, good for fetching the top 20–50 candidates.
- **Cross-encoders (Rerankers):** Read `(query, chunk)` *together* with full cross-attention → slower, but dramatically more accurate at ranking the best top 3–8 chunks for the LLM.

---

## 6. Ingestion Lifecycle & Data Hygiene

Production RAG breaks most often because of stale or duplicated data:

- **Idempotency:** Re-ingesting the same document should not create duplicate chunks. Use deterministic IDs and content hashes.
- **Incremental Updates & Tombstoning:** Track `doc_id` → `chunk_ids` so updating or deleting a source file cleanly removes old chunks.
- **Deduplication:** Near-duplicate documents crowd the top-k slots with redundant text and push out other useful evidence.
- **Permissions / ACLs (Security):** Enforce document-level access controls at **retrieval time** (via metadata filters), never by asking the LLM to "hide" restricted info.

---

## 7. Context Assembly & Grounded Generation

- **Lost in the Middle:** LLMs pay strongest attention to the beginning and end of the context window; put highest-ranked chunks first and keep context focused rather than stuffing 50 chunks.
- **Faithfulness vs. Hallucination:** Explicitly instruct the model to rely only on retrieved context, return citations (`[source, page]`), and abstain when evidence is absent.
- **Query Transformation (Advanced):** Techniques like query rewriting (resolving follow-up pronouns in chat), multi-query expansion, or HyDE help when user queries are vague.

---

## 8. Evaluation (Separating Retrieval from Generation)

Always evaluate the two halves independently so you know where errors originate:

- **Retrieval Metrics:**
  - *Recall@k:* Did the right chunk(s) appear in the top `k` results?
  - *Precision@k / MRR / NDCG:* How high up in the rankings did the relevant chunks appear?
- **Generation Metrics (RAG Triad):**
  - *Context Relevance:* Is the retrieved context relevant to the query?
  - *Faithfulness (Groundedness):* Is every claim in the answer supported by the retrieved context?
  - *Answer Relevance:* Does the answer actually address the user's question?
