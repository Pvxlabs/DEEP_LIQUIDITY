#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NAKAMA_BIN="${NAKAMA_BIN:-$HOME/.local/bin/nakama}"
PG_BIN="${PG_BIN:-$HOME/.local/p620-apt/usr/lib/postgresql/16/bin}"
PG_LIB="${PG_LIB:-$HOME/.local/p620-apt/usr/lib/x86_64-linux-gnu}"
PG_HOST="${NAKAMA_PG_HOST:-127.0.0.1}"
PG_PORT="${NAKAMA_PG_PORT:-54329}"
PG_USER="${NAKAMA_PG_USER:-deep_liquidity}"
PG_PASS="${NAKAMA_PG_PASS:-change-this-local-password}"
NAKAMA_DB="${NAKAMA_DB_NAME:-nakama}"
NAKAMA_DATA_DIR="${NAKAMA_DATA_DIR:-$HOME/.local/share/deep-liquidity-nakama}"

if [ ! -x "$NAKAMA_BIN" ]; then
  echo "ERROR: nakama binary not found at $NAKAMA_BIN" >&2
  exit 1
fi

mkdir -p "$NAKAMA_DATA_DIR"

# ADR-0005: Nakama uses its own isolated database ("nakama"), never sharing DEEP business tables.
export LD_LIBRARY_PATH="${PG_LIB}:${LD_LIBRARY_PATH:-}"
export PGPASSWORD="$PG_PASS"
if ! "$PG_BIN/psql" -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname='${NAKAMA_DB}'" | grep -q 1; then
  "$PG_BIN/psql" -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d postgres -c \
    "CREATE DATABASE \"${NAKAMA_DB}\";"
fi

DSN="${PG_USER}:${PG_PASS}@${PG_HOST}:${PG_PORT}/${NAKAMA_DB}?sslmode=disable"
"$NAKAMA_BIN" migrate up --database.address "$DSN"

exec "$NAKAMA_BIN" \
  --config "$REPO_ROOT/infra/nakama/local.yml" \
  --database.address "$DSN" \
  --data_dir "$NAKAMA_DATA_DIR" \
  --runtime.path "$REPO_ROOT/infra/nakama/modules"
