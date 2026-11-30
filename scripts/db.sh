#!/usr/bin/env bash
# =============================================================================
# Information Engine — Database Lifecycle & Migration Helper
# Supports Docker Compose or Podman Compose for pgvector/pgvector:pg16, plus
# Alembic migrations against PostgreSQL or the local SQLite fallback store.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

# Detect either Docker Compose or Podman Compose.
detect_compose() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "docker compose"
  elif command -v podman >/dev/null 2>&1 && podman compose version >/dev/null 2>&1; then
    echo "podman compose"
  elif command -v podman-compose >/dev/null 2>&1; then
    echo "podman-compose"
  else
    echo ""
  fi
}

require_venv() {
  if [[ ! -x ".venv/bin/python" ]]; then
    echo "Error: .venv not found. Run './scripts/init.sh' first." >&2
    exit 1
  fi
}

usage() {
  cat <<'EOF'
Usage: ./scripts/db.sh <command> [options]

Commands:
  up                      Start PostgreSQL (pgvector:pg16) container and wait until healthy
  down                    Stop PostgreSQL container (preserves data volume)
  migrate [--sqlite]      Run `alembic upgrade head` (use --sqlite for local fallback DB)
  downgrade [rev]         Run `alembic downgrade <rev>` (default: -1)
  check [--allow-fallback] Verify DB connectivity, pgvector extension, and migrated tables
EOF
}

CMD="${1:-}"
shift || true

case "${CMD}" in
  up)
    COMPOSE_CMD="$(detect_compose)"
    if [[ -z "${COMPOSE_CMD}" ]]; then
      echo "Error: Neither 'docker compose' nor 'podman compose' is available." >&2
      echo "Tip: Point DATABASE_URL to a managed Postgres instance or use '--sqlite'." >&2
      exit 1
    fi
    echo "==> Starting PostgreSQL (pgvector/pgvector:pg16) via '${COMPOSE_CMD}'"
    ${COMPOSE_CMD} up -d postgres
    echo "==> Waiting for PostgreSQL healthcheck..."
    for _ in $(seq 1 30); do
      if ${COMPOSE_CMD} exec -T postgres pg_isready -U "${POSTGRES_USER:-info_engine}" -d "${POSTGRES_DB:-info_engine}" >/dev/null 2>&1; then
        echo "    PostgreSQL is ready."
        exit 0
      fi
      sleep 1
    done
    echo "Error: PostgreSQL did not become ready within 30s." >&2
    exit 1
    ;;
  down)
    COMPOSE_CMD="$(detect_compose)"
    if [[ -z "${COMPOSE_CMD}" ]]; then
      echo "Error: Neither 'docker compose' nor 'podman compose' is available." >&2
      exit 1
    fi
    ${COMPOSE_CMD} down
    ;;
  migrate)
    require_venv
    if [[ "${1:-}" == "--sqlite" ]]; then
      SQLITE_URL="${DATABASE_FALLBACK_URL:-sqlite:///./data/info_engine.sqlite3}"
      echo "==> Running Alembic migrations against SQLite fallback (${SQLITE_URL})"
      DATABASE_URL="${SQLITE_URL}" .venv/bin/alembic upgrade head
    else
      echo "==> Running Alembic migrations (upgrade head)"
      .venv/bin/alembic upgrade head
    fi
    ;;
  downgrade)
    require_venv
    TARGET_REV="${1:--1}"
    echo "==> Running Alembic downgrade to '${TARGET_REV}'"
    .venv/bin/alembic downgrade "${TARGET_REV}"
    ;;
  check)
    require_venv
    .venv/bin/info-engine db check "$@"
    ;;
  -h|--help|"")
    usage
    exit 0
    ;;
  *)
    echo "Unknown command: ${CMD}" >&2
    usage >&2
    exit 1
    ;;
esac
