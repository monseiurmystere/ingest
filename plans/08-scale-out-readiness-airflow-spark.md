# Phase 8: Scale-Out Readiness (Apache Airflow & Apache Spark)

> **Parent Plan:** [plans/README.md](./README.md)

## Goal
Ensure v1 code is structured so graduating to **Apache Airflow** (orchestration) and **Apache Spark** (distributed processing) requires minimal refactoring.

## Implementation Steps
1. Enforce strict **stage isolation**: every ELT stage (`acquire`, `extract_load_raw`, `rag_index`, `kag_sift`, `export_artifacts`) accepts explicit `run_id` / batch parameters, is idempotent, and reads/writes only through defined storage contracts (no hidden global state).
2. Store intermediate raw/parsed payloads in a clean storage abstraction (`StorageBackend`: local filesystem for v1 → S3/GCS/MinIO later) so Spark workers can read partitions directly.
3. Keep CLI entrypoints clean (`python -m info_engine.stages.<stage> --run-id ...`) so Airflow `PythonOperator` / `KubernetesPodOperator` DAGs can orchestrate them directly.

## Factors to Consider
- **Database connection limits under Spark parallelism:** Distributed Spark executors writing directly to Postgres can exhaust connection pools.
- **LLM rate limits under fan-out:** Parallelizing sifting across Spark workers without a shared rate limiter will trigger Cloud API throttling.

## Contingencies
- **When scaling to Spark:** Write transformed Parquet/JSONL outputs to object storage first and bulk-load into Postgres (`COPY`) or use PgBouncer, rather than opening hundreds of direct executor connections.
- **When scaling to Airflow:** Use Airflow pools / concurrency limits on LLM/embedding tasks to respect Cloud API quotas.
