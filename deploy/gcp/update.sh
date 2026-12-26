#!/usr/bin/env bash
set -euo pipefail

# Pull latest SNIPED main, rebuild frontend + virtualenv, migrate, restart API.
# Usage: sudo bash /opt/sniped/deploy/gcp/update.sh

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: run update.sh as root (sudo)." >&2
  exit 1
fi

APP_DIR="${SNIPED_APP_DIR:-/opt/sniped}"
BRANCH="${SNIPED_BRANCH:-main}"
APP_USER="sniped"
ENV_FILE="${APP_DIR}/.env.production"

if [[ ! -d "$APP_DIR/.git" ]]; then
  echo "ERROR: ${APP_DIR} is not a git checkout. Run deploy/gcp/bootstrap.sh first." >&2
  exit 1
fi
if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: missing ${ENV_FILE}." >&2
  exit 1
fi
command -v uv >/dev/null 2>&1 || { echo "ERROR: uv is not installed." >&2; exit 1; }
command -v node >/dev/null 2>&1 || { echo "ERROR: node is not installed." >&2; exit 1; }

DOMAIN="${SNIPED_DOMAIN:-$(sed -n 's/^SNIPED_DOMAIN=//p' "$ENV_FILE" | tail -n 1 | tr -d '\r')}"
DOMAIN="${DOMAIN%\"}"; DOMAIN="${DOMAIN#\"}"

echo "[1/6] Pulling origin/${BRANCH}..."
git config --global --add safe.directory "$APP_DIR"
git -C "$APP_DIR" fetch --prune origin "$BRANCH"
git -C "$APP_DIR" checkout "$BRANCH"
git -C "$APP_DIR" reset --hard "origin/${BRANCH}"

echo "[2/6] Building React game client..."
cd "$APP_DIR/apps/game"
npm ci
VITE_API_BASE_URL= VITE_GAME_API_BASE_URL= VITE_GAME_REALTIME_BASE_URL= npm run build

echo "[3/6] Syncing Python virtualenv..."
UV_PROJECT_ENVIRONMENT="$APP_DIR/.venv" uv sync --locked --no-dev --directory "$APP_DIR/services/api-gateway"
install -d -m 755 "$APP_DIR/var"

if [[ "${SNIPED_SKIP_MIGRATIONS:-0}" != "1" ]]; then
  echo "[4/6] Applying database migrations..."
  (
    set -a
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +a
    cd "$APP_DIR/packages/backend-foundation"
    "$APP_DIR/.venv/bin/alembic" -c alembic.ini upgrade head
  )
else
  echo "[4/6] Skipping migrations (SNIPED_SKIP_MIGRATIONS=1)."
fi

chown -R "$APP_USER:$APP_USER" "$APP_DIR"
chmod 600 "$ENV_FILE"
chmod 755 "$APP_DIR" "$APP_DIR/apps" "$APP_DIR/apps/game"
chmod -R o+rX "$APP_DIR/apps/game/dist"

echo "[5/6] Restarting API service..."
systemctl daemon-reload
systemctl restart sniped-api.service

if command -v caddy >/dev/null 2>&1 && [[ -f /etc/caddy/Caddyfile ]]; then
  echo "[6/6] Reloading Caddy..."
  install -m 644 "$APP_DIR/deploy/gcp/Caddyfile.template" /etc/caddy/Caddyfile
  SNIPED_DOMAIN="$DOMAIN" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
  systemctl reload caddy.service 2>/dev/null || systemctl restart caddy.service
else
  echo "[6/6] Caddy not installed; skipping reload."
fi

for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8000/health | grep -q '"status":"ok"'; then
    echo "SNIPED update complete; API healthy on 127.0.0.1:8000."
    exit 0
  fi
  sleep 1
done
echo "ERROR: API did not become healthy; check: journalctl -u sniped-api -n 100" >&2
exit 1
