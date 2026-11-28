# Phase 3: Extract, Parse & Immutable Raw Load (ELT: E + L)

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Reliably parse heterogeneous organizational documents from the directory into clean intermediate Markdown/JSON and store immutable raw snapshots in PostgreSQL.

## Implementation Steps
1. Build a `ParserRouter` dispatching by file type and `source_type`:
   - Native & complex PDFs (tables, multi-column BRDs) → `Docling` / `PyMuPDF`
   - DOCX / PPTX / XLSX → `Docling` / `python-docx`
   - Markdown / TXT / JSON / YAML (work items, PR diffs, code review exports) → lightweight structured parsers
   - Meeting transcripts (`.vtt`, `.srt`, `.txt`, `.docx`) → speaker-turn parser preserving timestamps & speaker labels
2. Clean & normalize output (remove repeated headers/footers, fix broken hyphenation, preserve tables as Markdown).
3. Compute deterministic `doc_id` (from canonical source path/ID) and `content_hash` (SHA-256 of normalized content).
4. Load into `raw_documents`:
   - If `content_hash` matches the latest stored snapshot → skip (idempotent).
   - If changed → insert new immutable raw snapshot linked to the previous one, flagging downstream T1/T2 for reprocessing.

## Factors to Consider
- **Messy enterprise PDFs & scanned docs:** Naive text extraction scrambles multi-column layouts and destroys tables.
- **Transcript noise:** Raw meeting transcripts contain filler, crosstalk, and misheard technical acronyms.
- **Large files & memory:** Huge exports (e.g., 500-page BRDs or bulk ticket dumps) can spike parser memory if not streamed/batched.

## Contingencies
- **If local PDF parser (`Docling`/`PyMuPDF`) mangles a complex/scanned document:** Fall back to a **Cloud Vision LLM** page-to-Markdown parser for flagged low-confidence/image-only pages.
- **If a file cannot be parsed at all:** Record the failure in `ingestion_runs`, store the raw file reference in `quarantine/`, and alert the operator rather than crashing the batch.
- **If transcript speaker/format varies by platform (Teams vs. Meet vs. Zoom):** Use a generic fallback line-parser when platform-specific regexes don't match, letting the KAG sifting LLM normalize speaker intent.
