#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/environment.sh
source "$SCRIPT_DIRECTORY/lib/environment.sh"

load_deep_liquidity_environment
"$SCRIPT_DIRECTORY/dev-up.sh"

declare -a service_processes=()

start_service() {
  local service_directory="$1"
  local application_module="$2"
  local port="$3"

  (
    cd "$DEEP_LIQUIDITY_ROOT/services/$service_directory"
    exec uv run uvicorn "$application_module" --host 127.0.0.1 --port "$port"
  ) &
  service_processes+=("$!")
}

stop_services() {
  local process_id
  for process_id in "${service_processes[@]}"; do
    kill "$process_id" 2>/dev/null || true
  done
}

trap stop_services EXIT INT TERM

start_service "api-gateway" "deep_liquidity_api_gateway.main:app" "8000"
start_service "auth-service" "deep_liquidity_auth_service.main:app" "8001"
start_service "user-service" "deep_liquidity_user_service.main:app" "8002"
start_service "game-service" "deep_liquidity_game_service.main:app" "8003"
start_service "ranking-service" "deep_liquidity_ranking_service.main:app" "8004"
start_service "paper-trading-service" "deep_liquidity_paper_trading_service.main:app" "8005"

printf 'API gateway: http://127.0.0.1:8000/health\n'
printf 'Auth service: http://127.0.0.1:8001/health\n'
printf 'User service: http://127.0.0.1:8002/health\n'
printf 'Game service: http://127.0.0.1:8003/health\n'
printf 'Ranking service: http://127.0.0.1:8004/health\n'
printf 'Paper Trading service: http://127.0.0.1:8005/health\n'

for process_id in "${service_processes[@]}"; do
  wait "$process_id"
done
