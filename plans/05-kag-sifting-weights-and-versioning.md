# Phase 5: KAG Sifting, Weighting, Tagging & Versioned Markdown Artifacts (ELT: T2)

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Transform raw evidence into structured, weighted, harness-ready Markdown artifacts with YAML frontmatter, KAG graph links, Work Item tags, and append-only version history.

## Implementation Steps
1. **KAG Sifting Prompt & Strict Schema Extraction:**
   - Send raw document (+ relevant existing active artifacts retrieved via RAG for conflict/update detection) to the Cloud LLM using structured outputs (JSON Schema / Pydantic).
   - Extract:
     - `logical_id` (matched to existing artifact if updating, or newly minted)
     - `artifact_type` (`requirement`, `convention`, `pattern`, `code_review_learning`, `incident_learning`, `decision`)
     - `summary`, `decisions`, `conventions`, `evidence_quotes`
     - `entities` & `relations` (`establishes`, `supersedes`, `relates_to`, `derived_from`, `caused_by`)
     - `work_item_ids`, `domain`, `component`, `tags`
     - `advisory_note` (concise guidance for downstream coding harnesses)
     - `change_assessment` (`new` | `reinforces` | `supersedes` | `contradicts` + `change_summary`)
2. **Deterministic Composite Weighting Engine:**
   - Compute explicit metadata weights in code (not opaque LLM guesses):
     - `source_authority`: `code_approval` (`1.0`), `code_review` (`0.9`), `brd` (`0.8`), `work_item` (`0.7`), `incident`/`support` (`0.65`), `transcript` (`0.5`).
     - `status_factor`: `active` (`1.0`), `draft` (`0.6`), `superseded` (`0.2`).
     - `reinforcement_count`: increments when independent sources corroborate the same `logical_id`.
     - `computed_weight`: transparent formula stored alongside its components.
3. **Append-Only Versioned History:**
   - On `reinforces`: increment `reinforcement_count`, attach new evidence edge, optionally bump minor version.
   - On `supersedes`: insert new `artifact_versions` row (`v+1`, `status=active`, `supersedes_version_id=prev`), mark previous row `status=superseded` (never delete), and add a `supersedes` edge in `kag_edges`.
4. **Structured Markdown + YAML Frontmatter Exporter:**
   - Emit deterministic `.md` files (e.g., `artifacts/{domain}/{logical_id}/v{N}.md` + `latest.md` symlink/copy) with full YAML frontmatter + clean Markdown sections so both humans and agent harnesses can consume them directly.

## Factors to Consider
- **LLM extraction hallucination / schema drift:** Models may invent Work Item IDs, misclassify conflicts, or omit required fields.
- **False superseding:** A casual comment in a meeting transcript must not automatically supersede an approved code convention (`authority` guardrails are essential).
- **Entity resolution:** "Auth Service", "auth-svc", and "Authentication API" may refer to the same component and fragment the KAG graph.

## Contingencies
- **If Cloud LLM returns invalid JSON or fails schema validation:** Auto-retry (up to 2x) with validation error feedback; if still failing, route to a `needs_review` queue with the raw document preserved.
- **If a lower-authority source tries to supersede a higher-authority artifact (e.g., transcript vs. approved PR):** Enforce an **authority guardrail** — mark the new version as `status: draft` / `conflict_flagged: true` with an explicit `advisory_note` instead of auto-superseding `active` truth.
- **If entity names fragment across sources:** Maintain a lightweight `aliases.yaml` canonicalization map (and periodic LLM-assisted entity merge job) to normalize component/domain names.
