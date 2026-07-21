# DEEP//LIQUIDITY End-to-End Regression Framework v1.0

## Status And Scope

**Status:** local persisted-state journey verification for `DLQ-084`.

**Owners:** `tests/e2e` owns complete supported local journeys. Component
owners retain their unit, contract, and service integration suites.

This framework validates that existing Auth, Game, Ranking, Tournament, and
Paper Trading domains work together through their current persisted-state
boundaries. It adds no API, service, migration, exchange connection, live
execution, or deployment behavior.

The framework is intentionally not a deployed public product end-to-end test.
The Gateway smoke scenario verifies the existing composed Auth -> Game ->
Ranking HTTP path. The Game/Ranking/Tournament and Trading journeys otherwise
invoke existing application functions and verify durable PostgreSQL evidence
in one disposable local database; Trading has no Gateway route in this scope.

## Architecture

```text
Auth registration/login
        -> users, profiles, audit/session records
        -> Game session, ticks, boss, score, replay, achievements
        -> verified session scores
        -> Ranking snapshot and derived cache projection
        -> Tournament instance binding

Auth identity
        -> Virtual account
        -> captured market event -> order/execution -> immutable ledger
        -> position and portfolio projection
```

`tests/e2e` owns its own locked Python environment and creates a UUID-named
database from `TEST_DATABASE_URL`. Alembic applies the full schema before a
journey and the fixture terminates connections and drops the database after it.
No shared, production, or user-owned database is allowed.

## Scenarios

| Scenario | Existing domains | Expected evidence |
| --- | --- | --- |
| Identity journey | Auth | Registration creates `users`, `user_profiles`, registration/profile audits; login creates a hashed server session and login audit. |
| Game journey | Game | A session creates battle state; ordered ticks produce deterministic boss events; terminal result produces immutable score events, score provenance, replay digest, and achievement evidence. |
| Ranking journey | Game, Ranking Contract, Ranking | Ten completed verified sessions meet the v1 eligibility rule; one persisted snapshot has stable rank ordering and a cache projection equal to PostgreSQL truth. |
| Tournament journey | Ranking, Tournament | Draft to open to running to completed binds only the published ranking snapshot; standing source references the immutable result. |
| Trading journey | Auth, Market Contract, Paper Trading | Virtual account, captured ticker, market order, execution, immutable trade ledger, position, and portfolio snapshots agree on deterministic PNL and provenance. |
| Cross-domain consistency | Game, Ranking | Re-reading one immutable game timeline produces the same score and replay digest; rerunning ranking persistence reuses the same source digest and snapshot. |

The ranking scenario deliberately creates ten completed sessions because
`ranking_aggregation_v1` excludes players below the established minimum. It
does not lower the rule in test-only code.

## Fixture Design

| Fixture | Purpose | Determinism boundary |
| --- | --- | --- |
| `e2e_database_url` | Fresh migrated PostgreSQL database for one test. | Requires explicit `TEST_DATABASE_URL`; creates and drops only `dlq_e2e_<uuid>` databases. |
| `auth_client` | Existing Auth registration, login, identity, and profile routes. | Local ASGI client with a test-only JWT secret. |
| `complete_game_journey` | Reusable complete session with optional full battle events. | Uses existing Game application functions and records their server-owned terminal timestamp, score, and replay evidence. |
| `deterministic_ticker` | Normalized market event for Paper Trading. | UUIDv5 event identity, fixed price/sequence/timestamp. |
| `create_trading_account` | One virtual account for a test identity. | Uses the existing account-creation service and captures its immutable audit event. |
| `deterministic_trading_order_scenario` | Reusable buy, mark, and sell ticker sequence. | Fixed UUIDv5 market identities, prices, sequences, and timestamps. |
| `InMemoryLeaderboardCache` | Derived leaderboard read double. | Accepts only an already persisted ranking projection. |

## Commands

Start local dependencies and load the test-only configuration:

```bash
docker compose --env-file .env.test -f infrastructure/docker-compose.yml up -d postgres redis
set -a
source .env.test
set +a
export TEST_DATABASE_URL="$DATABASE_URL"
make verify-e2e
```

The command performs locked dependency execution from `tests/e2e` and runs
Ruff plus pytest. GitHub Actions runs it in `Full Verification` with its own
PostgreSQL 16 service.

## Failure Diagnosis

| Failure | First check | Likely boundary |
| --- | --- | --- |
| Fixture cannot create database | Confirm local PostgreSQL and `TEST_DATABASE_URL`; never substitute a shared database. | Local dependency or database permission. |
| Auth identity/profile evidence absent | Run the identity journey and inspect registration/login audit rows. | Auth transaction or session configuration. |
| Game replay/score mismatch | Inspect the ordered game tick, boss, action, result, and score records for the same session. | Server-owned event ordering or score provenance. |
| Ranking snapshot empty or reordered | Confirm ten completed verified sessions fall inside the UTC period and use `score_engine_v1`. | Ranking eligibility, time window, or source contract. |
| Tournament completion rejected | Confirm the snapshot has a `RANKING_PUBLISHED` audit event. | Ranking publication before tournament binding. |
| Trading ledger or PNL mismatch | Compare captured ticker sequence, execution provenance, ledger rows, and portfolio snapshots. | Market normalization, execution simulation, or projection replay. |

## Limitations

- The tests prove only local code and a disposable PostgreSQL schema.
- Cache consistency uses a deterministic in-memory derived-cache double; Redis
  transport and availability are separately covered by Ranking Service tests.
- The Gateway smoke scenario proves local HTTP JWT validation and signed
  context handling only. The suite does not prove private ingress, browser
  session deployment, load behavior, production deployment, exchange
  ingestion, or permission to trade live.
