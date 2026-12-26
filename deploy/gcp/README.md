# SNIPED GCP Production Deployment (Ubuntu 24.04)

Single-VM production layout:

- `/opt/sniped` — git checkout (bootstrap builds the React SPA to `apps/game/dist`)
- `/opt/sniped/.venv` — Python virtualenv for API Gateway + all local packages
- `sniped-api.service` — hardened Uvicorn on `127.0.0.1:8000`
- Caddy — automatic HTTPS for `SNIPED_DOMAIN`, `/api/*` reverse proxy (REST + WS), SPA static host

## First Boot

```bash
# On the GCP Ubuntu 24.04 VM (DNS A record already points at the external IP):
sudo apt-get update && sudo apt-get install -y git
sudo git clone --branch main https://github.com/Pvxlabs/SNIPED.git /tmp/sniped-bootstrap
sudo SNIPED_DOMAIN=trade.example.com bash /tmp/sniped-bootstrap/deploy/gcp/bootstrap.sh
```

The first run creates `/opt/sniped/.env.production` from
`deploy/gcp/.env.production.example` and stops. Fill in the real domain, database
URL, Redis URL, and 32+ character secrets, then re-run `bootstrap.sh`.

## Updates

```bash
sudo bash /opt/sniped/deploy/gcp/update.sh
```

The update script pulls `origin/main`, rebuilds `apps/game/dist`, syncs the
Python virtualenv, runs Alembic migrations (set `SNIPED_SKIP_MIGRATIONS=1` to
skip), restarts `sniped-api`, and reloads Caddy.
