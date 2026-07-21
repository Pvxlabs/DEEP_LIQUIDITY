# User Service

This is an infrastructure-only service shell. It exposes only `GET /health`
and `GET /ready`; no profile, progression, achievement, ranking, account, or
user business logic is implemented by `DLQ-002`.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_user_service.main:app --reload --port 8002
```

```bash
curl http://127.0.0.1:8002/health
uv run pytest
uv run ruff check src tests
```

Configuration values are loaded from `.env` or process environment. `.env` is
local-only and must never contain production credentials.

