# Phase 7: Evaluation, Observability & Dev-Loop Feedback

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Measure ingestion/retrieval/sifting quality objectively and close the loop with approved code and review outputs.

## Implementation Steps
1. Curate a **Golden Evaluation Set** (`eval/golden_set.json`) of 25–40 realistic engineering scenarios spanning BRDs, tickets, transcripts, and PR/review outputs (including conflict/versioning and unanswerable cases).
2. Build an automated eval runner measuring:
   - **Retrieval:** `Recall@5`, `MRR`, and Work-Item tag accuracy.
   - **KAG Sifting:** Schema validity rate, entity/relation precision, and conflict-handling accuracy.
   - **Groundedness:** Citation accuracy and abstention on unanswerable queries.
3. Add run-level observability (token usage, API cost, parse/sift error counts, latency per stage) logged to `ingestion_runs` (and optionally Langfuse / Arize Phoenix).
4. Add a **Dev-Loop Feedback Template** so approved PR diffs and code review comments can be dropped/acquired directly back into Phase 2/3 to reinforce or evolve conventions.

## Factors to Consider
- **Silent quality regressions:** Prompt tweaks or chunk-size changes can improve one source type while breaking another.
- **Cost visibility:** Cloud LLM sifting over large document sets can accumulate cost quickly if re-run carelessly.

## Contingencies
- **If Cloud LLM sifting cost is too high at scale:** Use **tiered model routing** — a fast/cheap cloud model (e.g., Gemini Flash / GPT-4o-mini) for initial classification, tagging, and simple sifting, reserving frontier reasoning models only for conflict resolution and complex architecture/PR analysis.
- **If eval scores drop after a prompt/chunk change:** Because `raw_documents` is immutable (ELT), roll back the prompt/config version and re-run T1/T2 cleanly.
