#!/usr/bin/env bash
# =============================================================================
# Information Engine — Ephemeral End-to-End Container Test Script
# Spins up an isolated PostgreSQL (pgvector/pgvector:pg16) container, runs
# Alembic migrations, executes the full lint + unit + live PostgreSQL test
# suite, and tears down all ephemeral containers, networks, and volumes on exit.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

RUNTIME_OVERRIDE=""
KEEP_RESOURCES=false

usage() {
  cat <<'EOF'
Usage: ./scripts/test-e2e.sh [OPTIONS]

Run full ephemeral end-to-end verification against a fresh PostgreSQL (pgvector)
container and automatically tear down all created resources on exit.

Options:
  --runtime <mode>  Force container runtime: docker-compose | podman-compose | docker | podman
  --keep            Do not tear down container/volumes on exit (for debugging)
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --runtime)
      RUNTIME_OVERRIDE="${2:-}"
      shift 2
      ;;
    --keep)
      KEEP_RESOURCES=true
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

detect_runtime() {
  if [[ -n "${RUNTIME_OVERRIDE}" ]]; then
    echo "${RUNTIME_OVERRIDE}"
    return
  fi
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "docker-compose"
  elif command -v podman >/dev/null 2>&1 && podman compose version >/dev/null 2>&1; then
    echo "podman-compose"
  elif command -v docker >/dev/null 2>&1; then
    echo "docker"
  elif command -v podman >/dev/null 2>&1; then
    echo "podman"
  else
    echo ""
  fi
}

RUNTIME="$(detect_runtime)"
if [[ -z "${RUNTIME}" ]]; then
  echo "Error: No container runtime found (docker compose, podman compose, docker, or podman)." >&2
  exit 1
fi

# Ensure the Python environment exists before starting containers.
if [[ ! -x ".venv/bin/python" ]]; then
  echo "==> Bootstrapping Python environment (.venv)"
  "${SCRIPT_DIR}/init.sh" --skip-migrate
fi

# Select an unused local port so E2E runs never collide with a dev Postgres instance.
E2E_PORT="$(.venv/bin/python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
E2E_ID="info-engine-e2e-$(date +%s)-$$"
export POSTGRES_USER="info_engine_e2e"
export POSTGRES_PASSWORD="info_engine_e2e_pw"
export POSTGRES_DB="info_engine_e2e"
export POSTGRES_PORT="${E2E_PORT}"
export POSTGRES_CONTAINER_NAME="${E2E_ID}"

TEST_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@127.0.0.1:${E2E_PORT}/${POSTGRES_DB}"
STARTED=false

cleanup() {
  local exit_code=$?
  if [[ "${STARTED}" != "true" ]]; then
    exit "${exit_code}"
  fi
  if [[ "${KEEP_RESOURCES}" == "true" ]]; then
    echo "==> Skipping teardown (--keep enabled). Container: ${E2E_ID} on port ${E2E_PORT}"
    exit "${exit_code}"
  fi
  echo "==> Tearing down ephemeral PostgreSQL resources (${E2E_ID})"
  case "${RUNTIME}" in
    docker-compose)
      docker compose -p "${E2E_ID}" down -v --remove-orphans >/dev/null 2>&1 || true
      ;;
    podman-compose)
      podman compose -p "${E2E_ID}" down -v --remove-orphans >/dev/null 2>&1 || true
      ;;
    docker)
      docker rm -f -v "${E2E_ID}" >/dev/null 2>&1 || true
      ;;
    podman)
      podman rm -f -v "${E2E_ID}" >/dev/null 2>&1 || true
      ;;
  esac
  echo "    Cleanup complete."
  exit "${exit_code}"
}

trap cleanup EXIT INT TERM

echo "==> [1/5] Starting ephemeral pgvector/pgvector:pg16 container (runtime=${RUNTIME}, port=${E2E_PORT})"
STARTED=true
case "${RUNTIME}" in
  docker-compose)
    docker compose -p "${E2E_ID}" up -d postgres
    ;;
  podman-compose)
    podman compose -p "${E2E_ID}" up -d postgres
    ;;
  docker)
    docker run -d \
      --name "${E2E_ID}" \
      -e "POSTGRES_USER=${POSTGRES_USER}" \
      -e "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}" \
      -e "POSTGRES_DB=${POSTGRES_DB}" \
      -p "127.0.0.1:${E2E_PORT}:5432" \
      docker.io/pgvector/pgvector:pg16 >/dev/null
    ;;
  podman)
    podman run -d \
      --name "${E2E_ID}" \
      -e "POSTGRES_USER=${POSTGRES_USER}" \
      -e "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}" \
      -e "POSTGRES_DB=${POSTGRES_DB}" \
      -p "127.0.0.1:${E2E_PORT}:5432" \
      docker.io/pgvector/pgvector:pg16 >/dev/null
    ;;
  *)
    echo "Unsupported runtime: ${RUNTIME}" >&2
    exit 1
    ;;
esac

echo "==> [2/5] Waiting for PostgreSQL readiness"
READY=false
for _ in $(seq 1 45); do
  if DATABASE_URL="${TEST_DB_URL}" .venv/bin/python -c '
import os, psycopg
with psycopg.connect(os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://"), connect_timeout=2) as conn:
    conn.execute("SELECT 1")
' >/dev/null 2>&1; then
    READY=true
    break
  fi
  sleep 1
done

if [[ "${READY}" != "true" ]]; then
  echo "Error: Ephemeral PostgreSQL container did not become ready within 45s." >&2
  exit 1
fi
echo "    PostgreSQL is accepting connections on 127.0.0.1:${E2E_PORT}."

echo "==> [3/5] Running Alembic migration round-trip (upgrade -> downgrade -> upgrade)"
DATABASE_URL="${TEST_DB_URL}" .venv/bin/alembic upgrade head
DATABASE_URL="${TEST_DB_URL}" .venv/bin/alembic downgrade base
DATABASE_URL="${TEST_DB_URL}" .venv/bin/alembic upgrade head

echo "==> [4/5] Verifying CLI readiness check against live PostgreSQL"
DATABASE_URL="${TEST_DB_URL}" .venv/bin/info-engine db check

echo "==> [5/5] Running ruff checks and full pytest suite (unit + live PostgreSQL/pgvector)"
.venv/bin/ruff check src tests migrations
.venv/bin/ruff format --check src tests migrations
TEST_POSTGRES_URL="${TEST_DB_URL}" .venv/bin/pytest -v
