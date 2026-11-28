# System Build: Information Engine

## INTRODUCTION

The intent of this system is to build an effective information ingestion system to improve the quality of development loops within organizations. How that needs to be achieved is to be able to take control of the ingestion of information to be able to provide more detailed information using external skills and data sources to be able to provide the information using various data sources such as **Business Requirements Documents**, **Support Tickets** (such as **Incident Records**, **Request Items** or other **Fulfillment Items**), existing **Work Items** (_regardless of which project management systems have been chosen_ in the organization), **Transcripts** from meetings (regardless of the platform, Teams, Meet etc.)

## ARCHITECTURE

### WORKFLOW

- Ingest information using source documents, provided by a directory. 
  - For v1 of this, prefer a directory with the documents that are needed to be ingested.
- The ingested information need to be able to create weights to assist models to provide decision making. Artifact documents should be created in a sifted form to be able to be ingested by a model to provide context to the operation. The artifacts that are created should be formatted in a way that they can be ingested from harnesses to provide extra context to development processes. This includes: 
  - Outputs from the development processes from related, such as:
    - Code that has been approved in the process. 
      - Patterns that come from the change or approval.
      - Conventions that come from the change or approval.
      - Results from any code reviews performed in the process.
- Use the information provided to be propagated to a system that will be used as a knowledge collection system. This would act as part of Knowledge-Augmentation for information accumulation.

### SYSTEMS IN PLACE

- There will need to be an introduction of **Retrieval Augmented Generation** to assist with indexing of information based on the ingestion sources in question. 
  - The ingestion sources will be coming from documents that have been generated using external skills. 
- Some **Data Pipelines** could possibly be needed for kicking off processes that begin data filtration/sifting to send to a knowledge store. 
  - This is a point where discussion would be needed. **Workflow Automation** might also be needed to kick off processes but would **ETL/ELT Pipelines** pose any benefit for this?
- For the knowledge store, **Knowledge Augmented Generation** could be introduced to be able to format the data to be able to store in ingestable information.
  - This will need to be clarified to see where this fits in.

### ADDRESSING QUESTIONS

- OUTPUT FORMAT: Initially the file could be formatted as **structured markdown** but could also be considered to be in a form that is easier to ingest.
  - This is something that can be decided on your end. However, Artifacts that are readable can definitely be considered to be able to create documentation with it.
- WEIGHTS: Definitely explicit metadata. This is something that will be able to be used as a side-effect, to be able to tag information such as the **Work Items** in question. This will assist with categorization.
  - This will still need some advisory statement from the model. 
- ARTIFACT CONFLICT: Keep versioned history of artifacts to be able to track a flow of information change in the same area.
- COLLECTION TARGET: This will definitely have to be an external target. 
  - Let's consider a Vector DB using PostgreSQL or Mongo.


### PIPELINE DECISIONS (ELT & ORCHESTRATION)

- **Architecture Pattern:** Use an **ELT (Extract → Load Raw → Transform/Sift)** approach so raw source snapshots are preserved immutably, enabling versioned history and re-sifting as prompts, weighting rules, or embedding models evolve.
- **v1 Implementation:** Lightweight, modular Python ELT stages (`extract` → `load_raw` → `sift_kag` → `publish_index`) triggered via CLI or a simple directory watcher.
- **Future Iterations (Scale-Out Roadmap):** Keep **Apache Airflow** (workflow automation/orchestration) and **Apache Spark** (large-scale distributed data processing) in the pipeline roadmap for future organizational scale-out.


### CONFIRMED V1 DECISIONS

- **Core Stack:** Python + **PostgreSQL (`pgvector` + `tsvector`)** running in Docker for v1, serving as the unified external Knowledge Collection Store (raw snapshots, RAG chunks/vectors, KAG entities/edges, and versioned artifacts).
- **LLM & Embedding Providers:** **Cloud APIs** via a pluggable provider adapter layer (configurable via environment/config for Gemini, OpenAI, Anthropic, and cloud embedding/reranker APIs).
- **RAG + KAG Architecture:**
  - **RAG** indexes raw/cleaned source evidence for high-recall hybrid (vector + full-text) retrieval.
  - **KAG** operates in the sifting layer to extract structured entities, typed relationships (`supersedes`, `derived_from`, `establishes`, `relates_to`), explicit weights, and advisory notes.
- **Artifact Output Format:** **Structured Markdown with strict YAML frontmatter** — human-readable as living organizational documentation and deterministically parseable by agent harnesses.
- **Weights & Categorization:** Explicit composite metadata (`source_authority`, `status_factor`, `reinforcement_count`, plus a model-generated `advisory_note`) alongside categorical tags (`work_item_ids`, `domain`, `component`, `artifact_type`) to tag Work Items as a side-effect.
- **Artifact Conflict & Lineage:** Append-only versioned history per `logical_id` (`v1` → `v2`, `supersedes_version`, `change_summary`, `status`) so information evolution is fully traceable.
- **External Skills Integration (v1):** Directly invoke external skills and/or reference them through configurable **command templates** during the acquisition/enrichment step so v1 can actively pull and enrich source material before/during directory ingestion.
