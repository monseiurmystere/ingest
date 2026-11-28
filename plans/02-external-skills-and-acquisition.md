# Phase 2: External Skills & Command-Template Acquisition Layer

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Enable v1 to directly invoke external skills or execute declarative command templates alongside external skills to fetch/generate source documents into the ingestion directory.

## Implementation Steps
1. Design a declarative `skills_pipeline.yaml` manifest defining acquisition jobs:
   - `skill_ref` (name/path of external skill or CLI tool)
   - `command_template` (parameterized shell/CLI command or skill invocation with safe variable substitution, e.g., `{{work_item_id}}`, `{{output_dir}}`, `{{since}}`)
   - `source_type` (`brd`, `incident`, `request_item`, `work_item`, `transcript`, `code_approval`, `code_review`)
   - `timeout_seconds`, `retry_policy`, `expected_output_glob`
2. Implement an `AcquisitionRunner` module that:
   - Renders command templates safely (no raw shell injection; list-based `argv` execution where possible).
   - Executes external skills/commands, captures stdout/stderr, enforces timeouts, and verifies expected output files landed in the target ingestion directory.
   - Writes a sidecar `acquisition_manifest.json` recording provenance (which skill produced which file, parameters used, timestamp).
3. Support two modes: **Active mode** (run skills/templates → then ingest) and **Directory-only mode** (ingest files already placed in the directory).

## Factors to Consider
- **External skill variability:** External skills may have different CLI conventions, auth mechanisms (OAuth, PATs, SSO), rate limits, or output formats.
- **Security & sandboxing:** Executing command templates requires strict argument sanitization and least-privilege credentials.
- **Partial failures:** One external skill failing (e.g., a Teams transcript fetcher timing out) should not abort ingestion of BRDs or work items.

## Contingencies
- **If an external skill fails or is unreachable:** Log a structured warning in `ingestion_runs`, quarantine the failed job for retry, and continue ingesting all other available directory sources (graceful degradation).
- **If a skill lacks a clean CLI/API interface:** Fall back to a **manual/hybrid drop-in workflow** using the exact same `acquisition_manifest.json` contract so the rest of the ELT pipeline remains 100% unaffected.
- **If external skill output format drifts:** Validate outputs against lightweight pre-ingestion checks; route unrecognized payloads to a `quarantine/` folder instead of polluting the knowledge store.
