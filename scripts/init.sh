#!/usr/bin/env bash
# =============================================================================
# Information Engine — Project Initialization Script
# Bootstraps `.env`, Python virtual environment (via `uv` or `venv`+`pip`),
# package dependencies, and optionally starts PostgreSQL + runs migrations.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

WITH_DB=false
USE_SQLITE=false
SKIP_MIGRATE=false
RUN_CHECK=false

usage() {
  cat <<'EOF'
Usage: ./scripts/init.sh [OPTIONS]

Initialize the Information Engine Python project and Knowledge Store.

Options:
  --with-db       Start Docker/Podman PostgreSQL (pgvector) and run Alembic migrations
  --sqlite        Run Alembic migrations against the local SQLite fallback database
  --skip-migrate  Skip database startup and Alembic migration steps
  --check         Run lint, formatting, and pytest verification after initialization
  -h, --help      Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-db)
      WITH_DB=true
      shift
      ;;
    --sqlite)
      USE_SQLITE=true
      shift
      ;;
    --skip-migrate)
      SKIP_MIGRATE=true
      shift
      ;;
    --check)
      RUN_CHECK=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

echo "==> [1/4] Checking environment configuration (.env)"
if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "    Created .env from .env.example (update API keys before calling cloud providers)."
else
  echo "    .env already exists; leaving untouched."
fi

echo "==> [2/4] Setting up Python virtual environment (.venv) and installing dependencies"
if command -v uv >/dev/null 2>&1; then
  echo "    Detected uv; using uv for fast virtualenv & dependency install."
  [[ -d ".venv" ]] || uv venv .venv
  uv pip install --python .venv/bin/python -e ".[dev]"
else
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required when uv is not installed." >&2
    exit 1
  fi
  echo "    uv not found; using standard python3 -m venv + pip."
  [[ -d ".venv" ]] || python3 -m venv .venv
  .venv/bin/pip install --upgrade pip >/dev/null
  .venv/bin/pip install -e ".[dev]"
fi

echo "==> [3/4] Database bootstrap & Alembic migrations"
if [[ "${SKIP_MIGRATE}" == "true" ]]; then
  echo "    Skipping database migration (--skip-migrate)."
elif [[ "${WITH_DB}" == "true" ]]; then
  "${SCRIPT_DIR}/db.sh" up
  "${SCRIPT_DIR}/db.sh" migrate
  "${SCRIPT_DIR}/db.sh" check
elif [[ "${USE_SQLITE}" == "true" ]]; then
  "${SCRIPT_DIR}/db.sh" migrate --sqlite
  DATABASE_ENABLE_FALLBACK=true "${SCRIPT_DIR}/db.sh" check --allow-fallback
else
  echo "    No database flag passed. Run './scripts/init.sh --with-db' (PostgreSQL)"
  echo "    or './scripts/init.sh --sqlite' (local SQLite fallback) to migrate the schema."
fi

echo "==> [4/4] Verification"
if [[ "${RUN_CHECK}" == "true" ]]; then
  "${SCRIPT_DIR}/check.sh"
else
  echo "    Skipping tests (pass --check or run './scripts/check.sh' to verify)."
fi

cat <<'EOF'

Initialization complete! Next steps:
  1. Activate the virtual environment: source .venv/bin/activate
  2. Inspect sanitized configuration:  info-engine config
  3. List registered AI providers:     info-engine providers list
  4. Start Postgres & migrate:         ./scripts/db.sh up && ./scripts/db.sh migrate
  5. Run lint & test suite:            ./scripts/check.sh
EOF
