#!/usr/bin/env bash

set -euo pipefail

DEEP_LIQUIDITY_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEEP_LIQUIDITY_COMPOSE_PROJECT="deep-liquidity-local"
DEEP_LIQUIDITY_COMPOSE_FILE="$DEEP_LIQUIDITY_ROOT/infrastructure/docker-compose.yml"

load_deep_liquidity_environment() {
  local environment_file="${DEEP_LIQUIDITY_ENV_FILE:-$DEEP_LIQUIDITY_ROOT/.env}"

  if [[ "$environment_file" != /* ]]; then
    environment_file="$DEEP_LIQUIDITY_ROOT/$environment_file"
  fi

  if [[ ! -f "$environment_file" ]]; then
    printf 'Missing local environment file: %s\nCopy .env.example to .env before running this command.\n' "$environment_file" >&2
    exit 1
  fi

  set -a
  # shellcheck disable=SC1090
  source "$environment_file"

  if [[ -f "$DEEP_LIQUIDITY_ROOT/.env.local" && "$environment_file" == "$DEEP_LIQUIDITY_ROOT/.env" ]]; then
    # shellcheck disable=SC1091
    source "$DEEP_LIQUIDITY_ROOT/.env.local"
  fi
  set +a

  : "${ENVIRONMENT:?ENVIRONMENT must be set}"
  : "${DATABASE_URL:?DATABASE_URL must be set}"
  : "${REDIS_URL:?REDIS_URL must be set}"
  : "${POSTGRES_USER:?POSTGRES_USER must be set}"
  : "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set}"
  : "${POSTGRES_DB:?POSTGRES_DB must be set}"
  : "${POSTGRES_PORT:?POSTGRES_PORT must be set}"
  : "${REDIS_PORT:?REDIS_PORT must be set}"
}

deep_liquidity_compose() {
  docker compose \
    --project-name "$DEEP_LIQUIDITY_COMPOSE_PROJECT" \
    --file "$DEEP_LIQUIDITY_COMPOSE_FILE" \
    "$@"
}

