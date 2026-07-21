# DEEP//LIQUIDITY CI Pipeline v1.0

## Scope

This document defines the CI verification boundary introduced by `DLQ-081`.
It automates existing repository verification only. It does not deploy services,
access cloud infrastructure, manage secrets, release artifacts, connect to an
exchange, or submit a trading action.

## Workflows

| Workflow | Trigger | Verification responsibility |
| --- | --- | --- |
| `Backend Verification` | Pull requests, pushes, manual dispatch | Python components, integration tests, package builds, and migration drift. |
| `Frontend Verification` | Pull requests, pushes, manual dispatch | React game client type checks, tests, and production build. |
| `Full Verification` | Pull requests, pushes, manual dispatch | Cross-domain deterministic framework plus local persisted-state end-to-end journeys. |

All workflows have read-only repository permissions. Dependency installation
uses lockfiles and caches keyed by the relevant `uv.lock` or
`apps/game/package-lock.json` file.

## Backend Verification

`Backend Verification` runs independently for every package and service that
owns a Python `pyproject.toml` and lockfile:

- `packages/backend-foundation`
- `packages/market-provider`
- `packages/ranking-contract`
- `packages/exchange-adapter`
- `services/api-gateway`
- `services/auth-service`
- `services/user-service`
- `services/game-service`
- `services/paper-trading-service`
- `services/ranking-service`

Each matrix job runs in an isolated GitHub-hosted runner with disposable
PostgreSQL 16 and Redis 7 containers. It executes the following commands in
the component directory:

```bash
uv sync --locked --all-groups
uv run ruff check src tests
uv run pytest
uv build --out-dir dist
```

The migration job uses a separate clean PostgreSQL database. It loads the
shared backend metadata and service models through the existing Alembic
environment, then executes:

```bash
cd packages/backend-foundation
uv sync --locked --all-groups
uv run alembic upgrade head
uv run alembic current --check-heads
uv run alembic check
```

`upgrade head` proves that the migration chain can create the current schema.
`current --check-heads` proves that the database reaches the declared head.
`alembic check` fails when SQLAlchemy metadata would generate uncommitted
migration operations.

## Frontend Verification

The game client workflow runs these locked and reproducible commands from
`apps/game`:

```bash
npm ci
npm run typecheck
npm run test
npm run build
```

## Cross-Domain Verification

`Full Verification` runs the existing deterministic framework, then provisions
an isolated PostgreSQL 16 service for the E2E journey suite:

```bash
uv sync --locked --all-groups --project tests
make verify-framework
uv sync --locked --all-groups --project tests/e2e
make verify-e2e
```

The E2E suite creates and drops a unique database for each journey. Its Gateway
smoke case exercises existing composed HTTP routers; its remaining journeys
invoke existing service application functions and read persisted evidence. It
does not add public APIs, exchange access, or deployment behavior.

## Required-Check Policy

Repository branch protection must require every successful job from Backend
Verification, Frontend Verification, and Full Verification before merging into
the protected default branch. GitHub branch-protection configuration is an
administrative repository setting and is intentionally not mutated by these
workflow files.

## Local Reproduction

For Python component tests that include integration coverage, bring up the
local disposable stores first and export the test database URL:

```bash
docker compose --env-file .env.test -f infrastructure/docker-compose.yml up -d postgres redis
set -a
source .env.test
set +a
export TEST_DATABASE_URL="$DATABASE_URL"
```

Then run the component commands shown in the backend section from that
component directory. The migration commands use the same exported
`DATABASE_URL`. Stop local stores after verification when they are no longer
needed:

```bash
docker compose --env-file .env.test -f infrastructure/docker-compose.yml down
```

## Failure Diagnosis

| Failing stage | First local action | Typical cause |
| --- | --- | --- |
| Dependency install | Re-run `uv sync --locked --all-groups` or `npm ci` in the reported directory. | Manifest and lockfile are out of sync, or an unavailable dependency. |
| Ruff or type check | Run the command printed by the job locally. | Style, import, or TypeScript contract regression. |
| Pytest | Start local PostgreSQL and Redis, export `TEST_DATABASE_URL`, then rerun the exact component suite. | Behavioral regression or missing local integration dependency. |
| Package build | Run `uv build --out-dir dist` or `npm run build`. | Invalid build metadata, packaging boundary, or frontend compilation failure. |
| Migration validation | Recreate the disposable local stores and run all Alembic commands in order. | Broken revision chain or model metadata drift. |
| Verification framework | Run `make verify-framework` from the repository root. | Deterministic fixture, replay digest, or contract regression. |
| End-to-end regression | Start disposable PostgreSQL, export `TEST_DATABASE_URL`, then run `make verify-e2e`. | Broken cross-domain persisted-state journey, migration, or fixture boundary. |

Workflow logs preserve the failed command and its output. No retry changes
repository state; resolve the deterministic failure and rerun the workflow.

## Limitations

CI validates committed source and disposable local-service behavior. It does
not constitute deployment approval, production readiness, exchange
connectivity, or authorization for live orders.
