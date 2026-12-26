#!/usr/bin/env bash
set -euo pipefail

# SNIPED Ubuntu 24.04 GCP one-shot bootstrap.
# Usage:
#   sudo SNIPED_DOMAIN=trade.example.com SNIPED_REPO_URL=git@github.com:Pvxlabs/SNIPED.git \
#     bash deploy/gcp/bootstrap.sh

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: run bootstrap.sh as root (sudo)." >&2
  exit 1
fi

APP_DIR="${SNIPED_APP_DIR:-/opt/sniped}"
REPO_URL="${SNIPED_REPO_URL:-https://github.com/Pvxlabs/SNIPED.git}"
BRANCH="${SNIPED_BRANCH:-main}"
APP_USER="sniped"
ENV_FILE="${APP_DIR}/.env.production"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export DEBIAN_FRONTEND=noninteractive

echo "[1/9] Installing system packages..."
apt-get update -y
apt-get install -y --no-install-recommends \
  ca-certificates curl gnupg git rsync build-essential \
  python3 python3-venv python3-dev libpq-dev \
  debian-keyring debian-archive-keyring apt-transport-https

if ! command -v uv >/dev/null 2>&1; then
  echo "[2/9] Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
  if [[ ! -x /usr/local/bin/uv && -x /root/.local/bin/uv ]]; then
    install -m 755 /root/.local/bin/uv /usr/local/bin/uv
  fi
fi
command -v uv >/dev/null 2>&1 || { echo "ERROR: uv installation failed." >&2; exit 1; }

if ! command -v node >/dev/null 2>&1 || [[ "$(node -v)" != v22.* ]]; then
  echo "[3/9] Installing Node.js 22..."
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt-get install -y nodejs
fi
command -v node >/dev/null 2>&1 || { echo "ERROR: Node.js installation failed." >&2; exit 1; }

if ! command -v caddy >/dev/null 2>&1; then
  echo "[4/9] Installing Caddy..."
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
    /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y
  apt-get install -y caddy
fi

if ! id -u "$APP_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$APP_DIR" --no-create-home --shell /usr/sbin/nologin "$APP_USER"
fi

echo "[5/9] Syncing SNIPED repository to ${APP_DIR}..."
install -d -m 755 "$APP_DIR"
git config --global --add safe.directory "$APP_DIR"
if [[ ! -d "$APP_DIR/.git" ]]; then
  if [[ -n "$(ls -A "$APP_DIR" 2>/dev/null)" ]]; then
    echo "ERROR: ${APP_DIR} exists, is non-empty, and is not a git checkout." >&2
    exit 1
  fi
  git clone --branch "$BRANCH" --single-branch "$REPO_URL" "$APP_DIR"
else
  git -C "$APP_DIR" fetch --prune origin "$BRANCH"
  git -C "$APP_DIR" checkout "$BRANCH"
  git -C "$APP_DIR" reset --hard "origin/${BRANCH}"
fi

if [[ ! -f "$ENV_FILE" ]]; then
  install -m 600 "$APP_DIR/deploy/gcp/.env.production.example" "$ENV_FILE"
  chown root:root "$ENV_FILE"
  echo "Created ${ENV_FILE} from template."
  echo "Edit secrets and SNIPED_DOMAIN, then re-run bootstrap.sh." >&2
  exit 1
fi
chmod 600 "$ENV_FILE"

DOMAIN="${SNIPED_DOMAIN:-$(sed -n 's/^SNIPED_DOMAIN=//p' "$ENV_FILE" | tail -n 1 | tr -d '\r')}"
DOMAIN="${DOMAIN%\"}"; DOMAIN="${DOMAIN#\"}"
if [[ -z "$DOMAIN" || "$DOMAIN" == *"example.com"* || "$DOMAIN" == *"REPLACE_WITH"* ]]; then
  echo "ERROR: set a real SNIPED_DOMAIN in ${ENV_FILE} (or pass SNIPED_DOMAIN=...)." >&2
  exit 1
fi

echo "[6/9] Building React game client..."
cd "$APP_DIR/apps/game"
npm ci
VITE_API_BASE_URL= VITE_GAME_API_BASE_URL= VITE_GAME_REALTIME_BASE_URL= npm run build

echo "[7/9] Installing Python virtualenv..."
UV_PROJECT_ENVIRONMENT="$APP_DIR/.venv" uv sync --locked --no-dev --directory "$APP_DIR/services/api-gateway"
install -d -m 755 "$APP_DIR/var"

chown -R "$APP_USER:$APP_USER" "$APP_DIR"
chmod 600 "$ENV_FILE"
chmod 755 "$APP_DIR" "$APP_DIR/apps" "$APP_DIR/apps/game"
chmod -R o+rX "$APP_DIR/apps/game/dist"

echo "[8/9] Applying database migrations..."
if [[ "${SNIPED_SKIP_MIGRATIONS:-0}" != "1" ]]; then
  (
    set -a
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +a
    cd "$APP_DIR/packages/backend-foundation"
    "$APP_DIR/.venv/bin/alembic" -c alembic.ini upgrade head
  )
fi

echo "[9/9] Installing systemd unit + Caddy site..."
install -m 644 "$APP_DIR/deploy/gcp/sniped-api.service" /etc/systemd/system/sniped-api.service
systemctl daemon-reload
systemctl enable sniped-api.service
systemctl restart sniped-api.service

install -d -m 755 /etc/caddy
install -m 644 "$APP_DIR/deploy/gcp/Caddyfile.template" /etc/caddy/Caddyfile
install -d -m 755 /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/sniped-domain.conf <<EOF2
[Service]
Environment="SNIPED_DOMAIN=${DOMAIN}"
EOF2
systemctl daemon-reload
SNIPED_DOMAIN="$DOMAIN" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable caddy.service
systemctl restart caddy.service

for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8000/health | grep -q '"status":"ok"'; then
    echo "SNIPED is live on https://${DOMAIN} (API healthy on 127.0.0.1:8000)."
    exit 0
  fi
  sleep 1
done
echo "ERROR: API did not become healthy; check: journalctl -u sniped-api -n 100" >&2
exit 1
