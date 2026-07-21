#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/environment.sh
source "$SCRIPT_DIRECTORY/lib/environment.sh"

load_deep_liquidity_environment
deep_liquidity_compose up --detach --wait postgres redis

(
  cd "$DEEP_LIQUIDITY_ROOT/services/auth-service"
  uv run alembic -c ../../packages/backend-foundation/alembic.ini upgrade head
)

printf 'Local dependencies are ready. Run make dev to start all API services.\n'
