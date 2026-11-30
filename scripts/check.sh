#!/usr/bin/env bash
# =============================================================================
# Information Engine — Quality & Verification Script
# Runs Ruff linting, Ruff formatting verification, and the pytest test suite.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -x ".venv/bin/pytest" ]]; then
  echo "Error: .venv not found. Run './scripts/init.sh' first." >&2
  exit 1
fi

echo "==> Running ruff lint checks"
.venv/bin/ruff check src tests migrations

echo "==> Checking ruff code formatting"
.venv/bin/ruff format --check src tests migrations

echo "==> Running pytest suite"
.venv/bin/pytest -v
