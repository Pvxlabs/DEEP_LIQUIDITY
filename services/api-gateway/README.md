# API Gateway

This service is the HTTP entry-point foundation. It currently exposes only
database-independent `GET /health` and `GET /ready` routes. It contains no
authentication, user, game, market, trading, exchange, or gateway-routing
business logic.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_api_gateway.main:app --reload
```

```bash
curl http://127.0.0.1:8000/health
uv run pytest
uv run ruff check src tests
```

Configuration values are loaded from `.env` or process environment. `.env` is
local-only and must never contain production credentials.

