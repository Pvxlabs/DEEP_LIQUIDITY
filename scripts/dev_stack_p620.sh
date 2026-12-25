#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC1091
source "$REPO_ROOT/scripts/lib/environment.sh"

export PATH="$HOME/.local/bin:$PATH"

LOG_DIR="${DEEP_STACK_LOG_DIR:-/tmp/deep-liquidity-stack}"
PID_DIR="${DEEP_STACK_PID_DIR:-$LOG_DIR/pids}"
mkdir -p "$LOG_DIR" "$PID_DIR"

PG_BIN="${PG_BIN:-$HOME/.local/p620-apt/usr/lib/postgresql/16/bin}"
PG_LIB="${PG_LIB:-$HOME/.local/p620-apt/usr/lib/x86_64-linux-gnu}"
PG_DATA_DIR="${PG_DATA_DIR:-$HOME/.local/share/deep-liquidity-pg16}"
PG_SOCK_DIR="${PG_SOCK_DIR:-/tmp/dlq-pg16-sock}"
PG_HOST="${DEEP_PG_HOST:-127.0.0.1}"
PG_PORT="${DEEP_PG_PORT:-54329}"

NAKAMA_HOST="${NAKAMA_HOST:-127.0.0.1}"
NAKAMA_PORT="${NAKAMA_PORT:-7350}"
NAKAMA_CONSOLE_PORT="${NAKAMA_CONSOLE_PORT:-7351}"

GATEWAY_HOST="${GATEWAY_HOST:-0.0.0.0}"
GATEWAY_PORT="${GATEWAY_PORT:-8000}"

FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

export LD_LIBRARY_PATH="${PG_LIB}:${LD_LIBRARY_PATH:-}"

port_listening() {
  local port="$1"
  ss -ltn | grep -q ":${port} "
}

wait_for_port() {
  local label="$1"
  local port="$2"
  local retries="${3:-30}"
  for ((i = 1; i <= retries; i++)); do
    if port_listening "$port"; then
      return 0
    fi
    sleep 1
  done
  echo "ERROR: ${label} did not listen on port ${port} within ${retries}s" >&2
  return 1
}

http_probe() {
  local host="$1"
  local port="$2"
  local path="$3"
  python3 - "$host" "$port" "$path" << 'PY'
import sys, urllib.request, urllib.error
host, port, path = sys.argv[1], sys.argv[2], sys.argv[3]
url = f"{'http'}://{host}:{port}{path}"
try:
    with urllib.request.urlopen(url, timeout=3) as resp:
        print(resp.status)
        sys.exit(0 if 200 <= resp.status < 400 else 1)
except urllib.error.HTTPError as exc:
    print(exc.code)
    sys.exit(1)
except Exception as exc:
    print(f"ERR:{exc}", file=sys.stderr)
    sys.exit(1)
PY
}

start_pg16() {
  if "$PG_BIN/pg_isready" -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
    echo "[pg16] already running on ${PG_HOST}:${PG_PORT}"
  else
    mkdir -p "$PG_SOCK_DIR"
    "$PG_BIN/pg_ctl" -D "$PG_DATA_DIR" \
      -o "-p ${PG_PORT} -k ${PG_SOCK_DIR} -h ${PG_HOST}" \
      -l "$LOG_DIR/pg16.log" start >/dev/null
    wait_for_port "PG16" "$PG_PORT" 20
    echo "[pg16] started on ${PG_HOST}:${PG_PORT}"
  fi
  load_deep_liquidity_environment
  (
    cd "$REPO_ROOT/packages/backend-foundation"
    uv run --no-sync alembic -c alembic.ini upgrade head >/dev/null 2>&1 || \
      uv run alembic -c alembic.ini upgrade head >/dev/null
  )
}

start_nakama() {
  if port_listening "$NAKAMA_PORT"; then
    echo "[nakama] already running on ${NAKAMA_HOST}:${NAKAMA_PORT}"
    return 0
  fi
  setsid bash "$REPO_ROOT/scripts/start_nakama_local.sh" > "$LOG_DIR/nakama.log" 2>&1 < /dev/null &
  echo $! > "$PID_DIR/nakama.pid"
  wait_for_port "Nakama" "$NAKAMA_PORT" 25
  echo "[nakama] started on ${NAKAMA_HOST}:${NAKAMA_PORT} (console :${NAKAMA_CONSOLE_PORT})"
}

start_gateway() {
  if port_listening "$GATEWAY_PORT"; then
    echo "[api-gateway] already running on port ${GATEWAY_PORT}"
    return 0
  fi
  load_deep_liquidity_environment
  local http_scheme="http"
  export API_GATEWAY_NAKAMA_ENABLED="${API_GATEWAY_NAKAMA_ENABLED:-true}"
  export API_GATEWAY_NAKAMA_MODE="${API_GATEWAY_NAKAMA_MODE:-runtime}"
  export NAKAMA_BASE_URL="${NAKAMA_BASE_URL:-${http_scheme}://${NAKAMA_HOST}:${NAKAMA_PORT}}"
  export NAKAMA_SERVER_KEY="${NAKAMA_SERVER_KEY:-defaultkey}"
  export NAKAMA_HTTP_KEY="${NAKAMA_HTTP_KEY:-defaulthttpkey}"
  export GAME_SERVICE_MARKET_SOURCE="${GAME_SERVICE_MARKET_SOURCE:-hot_perp}"
  export DEEP_HOT_PARQUET_DATE="${DEEP_HOT_PARQUET_DATE:-2026-12-23}"
  export DEEP_HOT_PARQUET_TPS="${DEEP_HOT_PARQUET_TPS:-1.0}"
  export GAME_SERVICE_TICK_SCHEDULER_ENABLED="${GAME_SERVICE_TICK_SCHEDULER_ENABLED:-true}"
  export GAME_SERVICE_TICK_INTERVAL_MS="${GAME_SERVICE_TICK_INTERVAL_MS:-1000}"
  local default_cors="${http_scheme}://localhost:${FRONTEND_PORT},${http_scheme}://127.0.0.1:${FRONTEND_PORT}"
  local ip
  for ip in $(hostname -I 2>/dev/null); do
    case "$ip" in
      *.*.*.*)
        default_cors="${default_cors},${http_scheme}://${ip}:${FRONTEND_PORT}"
        ;;
    esac
  done
  export CORS_ALLOWED_ORIGINS="${CORS_ALLOWED_ORIGINS:-${default_cors}}"

  setsid uv run --directory "$REPO_ROOT/services/api-gateway" \
    uvicorn deep_liquidity_api_gateway.main:app \
    --host "$GATEWAY_HOST" --port "$GATEWAY_PORT" \
    > "$LOG_DIR/gateway.log" 2>&1 < /dev/null &
  echo $! > "$PID_DIR/gateway.pid"
  wait_for_port "api-gateway" "$GATEWAY_PORT" 25
  http_probe 127.0.0.1 "$GATEWAY_PORT" "/health" >/dev/null
  echo "[api-gateway] started on ${GATEWAY_HOST}:${GATEWAY_PORT} (Nakama=${API_GATEWAY_NAKAMA_MODE}, Market=${GAME_SERVICE_MARKET_SOURCE})"
}

start_frontend() {
  if port_listening "$FRONTEND_PORT"; then
    echo "[apps/game] already running on port ${FRONTEND_PORT}"
    return 0
  fi
  setsid npm --prefix "$REPO_ROOT/apps/game" run dev -- \
    --host "$FRONTEND_HOST" --port "$FRONTEND_PORT" --strictPort \
    > "$LOG_DIR/frontend.log" 2>&1 < /dev/null &
  echo $! > "$PID_DIR/frontend.pid"
  wait_for_port "apps/game Vite" "$FRONTEND_PORT" 25
  http_probe 127.0.0.1 "$FRONTEND_PORT" "/" >/dev/null
  echo "[apps/game] started Vite dev server on ${FRONTEND_HOST}:${FRONTEND_PORT}"
}

stop_by_pid_or_pattern() {
  local name="$1"
  local pid_file="$PID_DIR/${name}.pid"
  local pattern="$2"
  local stopped=0
  if [ -f "$pid_file" ]; then
    local pid
    pid="$(cat "$pid_file")"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
      stopped=1
    fi
    rm -f "$pid_file"
  fi
  if pgrep -f "$pattern" >/dev/null 2>&1; then
    pkill -f "$pattern" 2>/dev/null || true
    stopped=1
  fi
  if [ "$stopped" -eq 1 ]; then
    echo "[${name}] stopped"
  else
    echo "[${name}] not running"
  fi
}

cmd_up() {
  start_pg16
  start_nakama
  start_gateway
  start_frontend
  echo ""
  cmd_status
}

cmd_status() {
  local http_scheme="http"
  printf "%-14s %-8s %-10s %s\n" "SERVICE" "STATE" "PORT" "DETAILS"
  if "$PG_BIN/pg_isready" -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
    printf "%-14s %-8s %-10s %s\n" "pg16" "UP" "${PG_PORT}" "db=deep_liquidity + nakama (isolated)"
  else
    printf "%-14s %-8s %-10s %s\n" "pg16" "DOWN" "${PG_PORT}" "-"
  fi

  if port_listening "$NAKAMA_PORT"; then
    printf "%-14s %-8s %-10s %s\n" "nakama" "UP" "${NAKAMA_PORT}" "console=${http_scheme}://${NAKAMA_HOST}:${NAKAMA_CONSOLE_PORT}"
  else
    printf "%-14s %-8s %-10s %s\n" "nakama" "DOWN" "${NAKAMA_PORT}" "-"
  fi

  if port_listening "$GATEWAY_PORT"; then
    local gw_code
    gw_code="$(http_probe 127.0.0.1 "$GATEWAY_PORT" "/health" 2>/dev/null || echo ERR)"
    printf "%-14s %-8s %-10s %s\n" "api-gateway" "UP" "${GATEWAY_PORT}" "/health=${gw_code} log=${LOG_DIR}/gateway.log"
  else
    printf "%-14s %-8s %-10s %s\n" "api-gateway" "DOWN" "${GATEWAY_PORT}" "-"
  fi

  if port_listening "$FRONTEND_PORT"; then
    local fe_code
    fe_code="$(http_probe 127.0.0.1 "$FRONTEND_PORT" "/" 2>/dev/null || echo ERR)"
    printf "%-14s %-8s %-10s %s\n" "apps/game" "UP" "${FRONTEND_PORT}" "vite=${fe_code} url=${http_scheme}://127.0.0.1:${FRONTEND_PORT}"
  else
    printf "%-14s %-8s %-10s %s\n" "apps/game" "DOWN" "${FRONTEND_PORT}" "-"
  fi
}

cmd_down() {
  local stop_all="${1:-}"
  stop_by_pid_or_pattern "frontend" "vite.*--port ${FRONTEND_PORT}"
  stop_by_pid_or_pattern "gateway" "uvicorn deep_liquidity_api_gateway.main:app"
  stop_by_pid_or_pattern "nakama" "/.local/bin/nakama.*local.yml"
  if [ "$stop_all" = "--all" ]; then
    if "$PG_BIN/pg_isready" -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; then
      "$PG_BIN/pg_ctl" -D "$PG_DATA_DIR" stop -m fast >/dev/null
      echo "[pg16] stopped"
    else
      echo "[pg16] not running"
    fi
  else
    echo "[pg16] left running (pass --all to stop PG16 as well)"
  fi
}

cmd_logs() {
  local target="${1:-all}"
  if [ "$target" = "all" ]; then
    for name in pg16 nakama gateway frontend; do
      if [ -f "$LOG_DIR/${name}.log" ]; then
        echo "=== ${LOG_DIR}/${name}.log (tail 20) ==="
        tail -n 20 "$LOG_DIR/${name}.log"
      fi
    done
  else
    tail -n 50 "$LOG_DIR/${target}.log"
  fi
}

case "${1:-status}" in
  up) cmd_up ;;
  status) cmd_status ;;
  down) cmd_down "${2:-}" ;;
  logs) cmd_logs "${2:-all}" ;;
  *)
    echo "Usage: $0 {up|status|down [--all]|logs [pg16|nakama|gateway|frontend|all]}" >&2
    exit 2
    ;;
esac
