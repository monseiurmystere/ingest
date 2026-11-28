# 2. Resources Needed to Build a RAG Document Ingestion System

Building a RAG system requires resources across **six categories**: data, software/components, models, infrastructure/compute, evaluation/observability, and learning references. You can start almost entirely **free/local** and scale to managed services as needed.

---

## 1. Document & Test Data Resources

- **Target Corpus:** A small, realistic starter set (10–50 docs) covering both clean and "messy" edge cases (tables, scanned pages, long docs).
- **Golden Evaluation Dataset:** 20–50 curated `(question, expected_source_chunks, reference_answer)` pairs, plus a few *unanswerable* questions to test hallucination resistance.

---

## 2. Core Software Stack Components

| Layer | Purpose | Good Starter / Local Options | Production / Managed Options |
| :--- | :--- | :--- | :--- |
| **Document Parsing & OCR** | Turn PDFs, DOCX, HTML, images into clean text/Markdown | `Docling`, `PyMuPDF (fitz)`, `Unstructured`, `Marker`, `Tesseract` | LlamaParse, Azure AI Document Intelligence, AWS Textract, Google Document AI |
| **Chunking & Text Processing** | Split text while preserving structure and token counts | Custom Python + `tiktoken`, `chonkie`, LangChain text splitters | Same (usually runs in your own ingestion worker) |
| **Vector + Hybrid Store** | Store vectors, full-text index, and metadata | `Qdrant` (Docker/local), `Chroma`, `SQLite-vec`, `PostgreSQL + pgvector` | Qdrant Cloud, Pinecone, Weaviate, Postgres (`pgvector` + `pg_search`), OpenSearch |
| **Document / Blob Storage** | Keep original raw files and parsed intermediates | Local filesystem | S3, GCS, Azure Blob Storage, MinIO |
| **Metadata / State DB** | Track ingestion jobs, file hashes, versions, permissions | SQLite | PostgreSQL |
| **Orchestration / Glue** | Pipeline structure (optional—raw Python is fine to start!) | Plain Python / FastAPI | LlamaIndex, Haystack, LangGraph, Celery/Temporal for async jobs |

---

## 3. AI Models Needed

You typically need **2 to 3 distinct model types**:

1. **Embedding Model (Required):** Converts chunks and queries into vectors.
   - *API:* OpenAI (`text-embedding-3-small` / `large`), Cohere (`embed-v3`/`v4`), Google (`text-embedding-004` / Gemini embeddings), Voyage AI.
   - *Local / Open-Weight:* `BGE-M3`, `nomic-embed-text`, `E5`, `Qwen3-Embedding` (via `sentence-transformers` or Ollama).
2. **Generation LLM (Required):** Synthesizes grounded answers from retrieved chunks.
   - *API:* Gemini, Claude, OpenAI models.
   - *Local:* Ollama / vLLM running open models (e.g., Llama, Qwen, Mistral) if you have a GPU or Apple Silicon.
3. **Reranker Model (Strongly Recommended):** Re-scores top-N retrieved candidates (e.g., top 25 → top 5) for much higher precision.
   - *API:* Cohere Rerank, Jina Reranker, Voyage Rerank.
   - *Local:* `bge-reranker-v2-m3`, `ms-marco-MiniLM` cross-encoders.
4. **Vision / VLM (Optional):** For complex PDFs with charts, diagrams, or handwritten/scanned pages.

---

## 4. Compute & Infrastructure Resources

- **Local Prototyping:** A standard laptop (16GB RAM) is enough if using API-based models + Docker for Qdrant/Postgres.
- **Local Model Inference / Heavy OCR:** A machine with a GPU (8GB–24GB+ VRAM) or unified memory (e.g., Apple Silicon 16GB–32GB+) speeds up local embeddings, reranking, and layout-aware PDF parsing (like Docling/Marker).
- **Production:**
  - Stateless ingestion workers (CPU or GPU depending on OCR/embedding choice) + a job queue (Redis/Celery, SQS, or Temporal).
  - Hosted database/vector store with backups.
  - API budget & rate-limit handling (batching, retries, caching).

---

## 5. Evaluation & Observability Tools

- **Tracing & Debugging:** Langfuse (open-source), Arize Phoenix (open-source), LangSmith — lets you inspect exact retrieved chunks, latency, and token costs per query.
- **Evaluation Frameworks:** `Ragas`, `DeepEval`, `Promptfoo`, or a simple custom Python script computing `Recall@k` and `MRR`.

---

## 6. Recommended Learning & Reference Resources

- **MTEB Leaderboard (Hugging Face):** Compare embedding and reranking models across retrieval benchmarks and languages.
- **Vector DB & Retrieval Engineering Guides:** Qdrant, Weaviate, and Pinecone engineering blogs (especially articles on hybrid search, HNSW, and chunking).
- **Anthropic's "Contextual Retrieval" write-up:** Practical pattern for combining contextual chunk enrichment + BM25 + embeddings + reranking.
- **Hands-on Practice:** Build a minimal RAG pipeline *without* a framework first so you understand every moving part before adopting LlamaIndex, Haystack, or LangChain.
