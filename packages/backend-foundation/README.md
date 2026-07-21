# Backend Foundation Package

`deep-liquidity-backend-foundation` provides the reusable runtime pieces shared
by the initial FastAPI services:

- typed, environment-based settings with non-secret configuration failures;
- an application factory with database-independent health and readiness routes;
- lazy SQLAlchemy engine and session dependency factories; and
- a versioned Alembic database-foundation baseline.

It contains no business models, application tables, domain routes, or Redis
usage. The baseline revision records the database foundation only. Domain
models remain service-owned; their migrations use this shared Alembic
environment from the owning service's dependency context.

## Local Checks

```bash
uv sync
uv run pytest
uv run ruff check src tests
```

Alembic requires valid `ENVIRONMENT`, `DATABASE_URL`, and `REDIS_URL`
environment values. See `docs/BACKEND_DEVELOPMENT.md` for the local PostgreSQL
and migration workflow.
