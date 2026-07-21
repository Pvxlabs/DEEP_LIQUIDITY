# Developer Workflow

## Scope And Safety

Use this runbook for local development only. Do not point `DATABASE_URL` or
`TEST_DATABASE_URL` at a shared or production database. Do not add exchange
credentials, use real funds, or invoke live execution from these commands.

## Local Setup

Prerequisites are Python 3.11, `uv`, Node.js 22 or later, npm, and Docker
Compose for local PostgreSQL/Redis integration tests.

```bash
cp .env.example .env
make dev-up
```

`.env` is local-only. Keep credentials out of the repository. The checked-in
`.env.example` values are local development defaults only.

For the game client:

```bash
cd apps/game
npm ci
npm run dev
```

For a Python component, run commands in that component's directory:

```bash
cd services/game-service
uv sync --all-groups
uv run uvicorn deep_liquidity_game_service.main:app --reload --port 8003
```

## Component Verification

Python packages and services use locked dependencies, Ruff, pytest, and
package builds:

```bash
uv sync --locked --all-groups
uv run ruff check src tests
uv run pytest
uv build --out-dir dist
```

The React game client uses:

```bash
cd apps/game
npm ci
npm run typecheck
npm run test
npm run build
```

## Deterministic Verification

Run the cross-domain foundation from the repository root:

```bash
make verify-framework
```

Run the local end-to-end journeys against an explicit disposable PostgreSQL
database:

```bash
set -a
source .env.test
set +a
export TEST_DATABASE_URL="$DATABASE_URL"
make verify-e2e
```

This suite exercises persisted Auth, Game, Ranking, Tournament, and Paper
Trading flows. It does not invoke a deployed service, an exchange, or a live
trading path.

Use [Regression Checklist](../../tests/REGRESSION_CHECKLIST.md) before closing
cross-domain work. Run the focused tests for every changed owner; test evidence
must state what was exercised and what remains unproven.

## Database And Migration Workflow

Start disposable local stores using a test-only environment file:

```bash
docker compose --env-file .env.test -f infrastructure/docker-compose.yml up -d postgres redis
set -a
source .env.test
set +a
export TEST_DATABASE_URL="$DATABASE_URL"
```

From `packages/backend-foundation`, verify the shared migration chain on the
local disposable database:

```bash
uv sync --locked --all-groups
uv run alembic upgrade head
uv run alembic current --check-heads
uv run alembic check
```

For a changed migration, also verify downgrade compatibility before declaring
it complete:

```bash
uv run alembic downgrade -1
uv run alembic upgrade head
```

Service integration tests create separate disposable databases from
`TEST_DATABASE_URL`. Stop test stores after the run:

```bash
docker compose --env-file .env.test -f infrastructure/docker-compose.yml down
```

## CI-Equivalent Verification

[CI Pipeline v1.0](../DEEP_LIQUIDITY_CI_Pipeline_v1.0.md) defines the GitHub
Actions jobs, cache behavior, migration checks, and failure diagnosis. CI is a
repository verification gate, not deployment approval or evidence of production
readiness.
