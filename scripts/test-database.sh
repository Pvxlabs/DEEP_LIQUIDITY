#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/environment.sh
source "$SCRIPT_DIRECTORY/lib/environment.sh"

load_deep_liquidity_environment
"$SCRIPT_DIRECTORY/dev-up.sh"

(
  cd "$DEEP_LIQUIDITY_ROOT/packages/backend-foundation"
  TEST_DATABASE_URL="$DATABASE_URL" uv run pytest -m integration
)

(
  cd "$DEEP_LIQUIDITY_ROOT/services/auth-service"
  TEST_DATABASE_URL="$DATABASE_URL" uv run pytest -m integration
)

(
  cd "$DEEP_LIQUIDITY_ROOT/services/game-service"
  TEST_DATABASE_URL="$DATABASE_URL" uv run pytest -m integration
)

(
  cd "$DEEP_LIQUIDITY_ROOT/services/ranking-service"
  TEST_DATABASE_URL="$DATABASE_URL" uv run pytest -m integration
)

(
  cd "$DEEP_LIQUIDITY_ROOT/services/paper-trading-service"
  TEST_DATABASE_URL="$DATABASE_URL" uv run pytest -m integration
)
