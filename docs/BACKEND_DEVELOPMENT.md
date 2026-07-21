# Backend Development Guide

## Scope

`PVX-1294` establishes independently packaged FastAPI runtime shells:

- `services/api-gateway/`
- `services/auth-service/`
- `services/user-service/`
- `services/game-service/`
- `services/ranking-service/`
- `services/paper-trading-service/`

They share `packages/backend-foundation/` for settings, health/readiness routes,
pooled SQLAlchemy sessions, timestamped UUID base fields, and Alembic state.
The foundation now supports Auth Service registration/session authentication
and the Game Service session lifecycle plus server-authoritative battle-state
scope. It does not include Redis business usage, Kafka, exchange adapters,
OAuth, 2FA, production deployment, or trading features.

## Prerequisites

- Python 3.11 or newer
- `uv` 0.11 or newer
- Docker Desktop or a compatible Docker Engine with Compose
- GNU Make

## Local Quick Start

```bash
cp .env.example .env
make dev
```

`make dev` starts PostgreSQL and Redis, waits for their health checks, applies
the current Alembic migration, and runs the API gateway, auth service, user
service, game service, ranking service, and paper trading service at ports
`8000`, `8001`, `8002`, `8003`, `8004`, and `8005`. It remains in the foreground; use
`Ctrl-C` to stop the API processes, then run `make dev-down` to stop the local
containers.

In a second terminal, verify the complete running environment:

```bash
make verify
```

Use `make dev-reset` to recreate the local PostgreSQL and Redis volumes and
reapply the migration.

## Start Local PostgreSQL

```bash
make dev-up
```

The local-only Compose project exposes PostgreSQL on `POSTGRES_PORT` and Redis
on `REDIS_PORT` (the safe templates use `54329` and `6379`). It creates no
cloud or production infrastructure.

## Start A Service

To run one service manually after `make dev-up`, copy its service template and
start it from the service directory:

```bash
cd services/api-gateway
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_api_gateway.main:app --reload
```

`GET /health` and `GET /ready` both return:

```json
{"status":"ok"}
```

They intentionally do not connect to PostgreSQL or Redis. Use ports `8001`,
`8002`, `8003`, `8004`, and `8005` for the auth, user, game, ranking, and
paper trading services respectively, as documented in their READMEs. The Ranking Service publishes
only derived Redis cache data; PostgreSQL remains ranking truth when Redis is
absent or cleared.

## Configuration

The root `.env.example` is the tracked development template. Copy it to `.env`
for local values. The scripts load `.env` and then, when present, `.env.local`
as an ignored developer-only override. Keep `.env.local` limited to local
overrides; it is not a substitute for the complete `.env` contract.

`.env.test` is a tracked, safe template for database integration tests. Use it
without copying by passing `ENV_FILE=.env.test` to a Make command.

All service processes receive these environment variables:

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `DATABASE_URL` | PostgreSQL SQLAlchemy connection URL |
| `REDIS_URL` | Redis connection URL reserved for future compatible use |
| `JWT_SECRET_KEY` | Required Auth Service signing secret; use a unique 32+ character local value |
| `TRUSTED_CONTEXT_SIGNING_KEY` | Separate 32+ character HMAC secret used by API Gateway and private Game/Ranking context verification |
| `ACCESS_TOKEN_TTL_SECONDS` | Optional Auth Service access-token lifetime; default `900` |
| `REFRESH_TOKEN_TTL_SECONDS` | Optional Auth Service refresh-token lifetime; default `604800` |
| `GAME_SERVICE_DEVELOPMENT_USER_ID` | Optional UUID used only for direct local Game Service development |
| `GAME_SERVICE_DEVELOPMENT_INTERNAL_COMMANDS_ENABLED` | Enables internal session commands only in local development/test |
| `GAME_SERVICE_REALTIME_POLL_INTERVAL_MS` | Optional Game Service projection polling interval; default `250`, allowed `50..10000` |
| `DATABASE_POOL_SIZE` | Optional SQLAlchemy pool size; default `5` |
| `DATABASE_MAX_OVERFLOW` | Optional pool overflow; default `10` |
| `DATABASE_POOL_TIMEOUT_SECONDS` | Optional pool checkout timeout; default `30` |

Do not commit `.env` files. Configuration validation fails fast with a generic
error that does not echo supplied URL values, credentials, or token secrets.

## Test And Lint

```bash
uv run --directory packages/backend-foundation pytest
uv run --directory packages/backend-foundation ruff check src tests
uv run --directory services/api-gateway pytest
uv run --directory services/auth-service pytest
uv run --directory services/user-service pytest
uv run --directory services/game-service pytest
uv run --directory services/ranking-service pytest
uv run --directory services/paper-trading-service pytest
```

## Alembic

The shared Alembic environment is in `packages/backend-foundation/alembic/`.
The `20260721_0001` baseline revision contains no domain tables. Its migration
metadata loader discovers registered service models only while running Alembic;
service runtimes do not import each other. `20260721_0002` is owned by Auth
Service and creates the registration identity, minimal profile, and audit
tables. `20260721_0003` adds server-controlled authentication sessions.
`20260721_0004` expands `user_profiles` with player display, avatar, level,
and XP fields; it backfills existing display names from `users.username`.
`20260721_0005` creates ERD-named `game_sessions` lifecycle state for Game
Service. `20260721_0006` adds `battle_states` and v1.1-compatible immutable
`player_actions` event persistence. `20260721_0007` adds immutable
time-only `game_ticks` that advance battle revision without market inputs or
gameplay calculations. `20260721_0008` adds deterministic `boss_states` and
immutable tick-ordered `boss_events`; they are intent events only.
`20260721_0009` adds immutable `game_result_events`, simulated
`battle_position_snapshots`, normalized `risk_events`, accepted/rejected
`player_actions`, versioned `score_events`, and immutable `session_scores`.
Score Engine v1 runs only during the private completed-session transaction and
uses those verified event records, never mutable session results or client
claims. Through `20260721_0009`, these revisions do not calculate market
prices, battle damage, rankings, XP, achievements, or rewards. `20260721_0010` adds immutable derived
`replay_snapshots`. Replay reconstructs only from authoritative events and
verifies snapshot prefix digests before reuse; it does not write gameplay
truth, video, social, or ranking data. `20260721_0011` adds versioned
achievement definitions, immutable unlock events, and idempotent user awards.
Game Service evaluates its v1 rules only after replay verification succeeds in
the completed-session transaction. The established Auth Service profile read
path exposes awards only when the award and matching immutable unlock event
agree on the user and achievement. It does not modify level, XP, rewards,
ranking, or leaderboard state.
`20260721_0012` adds immutable `ranking_snapshots`, ordered
`ranking_entries`, and attributable `ranking_audit_events`. Ranking Service
persists the DLQ-050 aggregation output, including its source digest, score
version, rule version, and UTC period bounds. Redis is rebuilt only from a
persisted snapshot; it is never ranking truth.
`20260721_0013` adds the Ranking Service tournament framework:
`tournaments`, `tournament_instances`, `tournament_participants`, and immutable
`tournament_audit_events`. The server enforces
`DRAFT -> OPEN -> RUNNING -> COMPLETED -> CLOSED`; completion only binds a
previously published ranking snapshot. This revision does not calculate scores
or standings, process rewards/payments, execute trades, or expose tournament
routes.
`20260721_0014` adds the Paper Trading Service virtual-account foundation:
`virtual_accounts` and immutable `virtual_account_audit_events`. One user can
own one server-initialized `USDT` account with `10000.00000000` balance and
available balance. The service permits only validated internal lifecycle state
transitions; it creates no account API, balance ledger, reservation, reset,
order, execution, position, PNL, exchange, or real-fund capability.
`20260721_0015` adds internal paper-trading simulation: mutable `orders` and
current `positions`, plus immutable `executions` and
`paper_trading_audit_events`. Its deterministic v1 policy consumes a captured
Market Provider ticker event, charges a fixed 10 bps fee, and records
execution-policy and market-event provenance. It supports only full market
fills and basic triggered limits; it does not expose a paper-order HTTP route,
connect an exchange, or implement leverage, liquidation, funding, strategy,
or real-money functionality. `20260721_0016` adds immutable
`trade_ledger_entries`, one per execution, with source order/account references,
captured fill economics, fee currency, per-fill realized PNL, and a SHA-256
digest over canonical order, execution-policy, and market-input provenance.
The migration also records `TRADE_EXECUTED` and `TRADE_RECORDED` audit events.
Internal account-scoped reads use UTC range filters and keyset pagination by
`timestamp DESC, id DESC`; no paper-trade history HTTP route, exchange sync,
analytics, strategy, or live-trading behavior is introduced.
`20260721_0017` moves mutable position economics behind the Paper Trading
portfolio projection. It renames `positions.entry_price` to
`average_entry_price`, adds server-owned mark price and ordering state, and
creates immutable `portfolio_snapshots`. The portfolio consumes only immutable
trade ledger entries and normalized `MarketEvent[Ticker]` values: weighted
average entry is preserved across buys; sell PNL is verified against the ledger;
unrealized PNL is marked from newer ticker sequences; and snapshot equity is
`balance + aggregate unrealized PNL`. `POSITION_UPDATED`, `PNL_UPDATED`, and
`PORTFOLIO_SNAPSHOT_CREATED` remain immutable audit evidence. This revision
adds no portfolio HTTP API, exchange integration, live accounts, leverage,
margin, funding, liquidation, or strategy execution.

## Leaderboard Read API

Ranking Service exposes `GET /api/v1/ranking/global` for authorized public
leaderboard reads. Requests supply `period` as `DAILY:YYYY-MM-DD`,
`WEEKLY:YYYY-Www`, or `SEASON:<key>`, plus an optional opaque `cursor` and an
optional `limit` from `1` through `100`. The first page resolves the latest
PostgreSQL `RANKING_PUBLISHED` snapshot; subsequent cursors stay pinned to
that immutable snapshot. Redis is an optional acceleration layer only after
the snapshot has been resolved and every cache identity/version field matches.
On cache miss, corruption, or version mismatch the service reads PostgreSQL;
when no published projection is available it returns `503` without deriving a
new ranking during the request.

The API Gateway validates access JWTs, removes client-supplied identity
headers, and issues a short-lived signed `ranking-service` context envelope
with `user_id`, `request_id`, and target service. Ranking Service verifies that
envelope and does not parse client JWTs or access Auth Service internals. For
local development/tests, configure `RANKING_SERVICE_DEVELOPMENT_USER_ID`; do
not use that setting in production.

## Realtime Game Stream

Game Service exposes the API-specified `WS /api/v1/game/{session_id}/stream`
for server-authoritative state projections. The socket accepts only the
`AUTHENTICATE` and matching `SUBSCRIBE_SESSION` control frames, then sends
`STATE_UPDATE` and immutable `BOSS_EVENT` messages. The future API Gateway
WebSocket transport must validate the browser session and forward the same
short-lived signed `game-service` context envelope through the private service
boundary; Game Service does not parse client JWTs or share the JWT signing secret.

Direct local Game Service use remains available only with
`GAME_SERVICE_DEVELOPMENT_USER_ID`. Action intent stays on the REST endpoint
`POST /api/v1/game/action`; the projection socket never accepts a game state
mutation. No market stream is started or produced by this scope.

Load the local values and run migration commands from the repository root:

```bash
set -a
source .env
set +a
export ENVIRONMENT=development
export DATABASE_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@localhost:${POSTGRES_PORT}/${POSTGRES_DB}"
export REDIS_URL=redis://localhost:6379/0

uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini current
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini upgrade head
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini downgrade -1
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini upgrade head
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini downgrade base
```

For a future approved model change, inspect the generated revision before it is
applied:

```bash
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini revision -m "describe change"
uv run --directory services/auth-service alembic -c ../../packages/backend-foundation/alembic.ini revision --autogenerate -m "describe change"
```

Run the local PostgreSQL integration checks against a disposable generated
database:

```bash
ENV_FILE=.env.test make test-db
```

## Reset Local Services

The following command deletes the local `deep-liquidity-local` PostgreSQL and
Redis volumes, then recreates them and reapplies the Alembic migration. It does
not affect other Docker projects:

```bash
make dev-reset
```
