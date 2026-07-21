#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/environment.sh
source "$SCRIPT_DIRECTORY/lib/environment.sh"

load_deep_liquidity_environment

deep_liquidity_compose exec --no-TTY postgres \
  pg_isready --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" >/dev/null
deep_liquidity_compose exec --no-TTY redis redis-cli ping | grep -q '^PONG$'

for port in 8000 8001 8002 8003 8004 8005; do
  curl --fail --silent --show-error "http://127.0.0.1:${port}/health" | \
    grep -q '"status":"ok"'
done

printf 'PostgreSQL, Redis, and all API health endpoints are available.\n'
