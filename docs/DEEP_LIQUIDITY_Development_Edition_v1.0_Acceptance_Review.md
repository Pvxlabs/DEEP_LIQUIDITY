# DEEP//LIQUIDITY Development Edition v1.0 Acceptance Review

**Issue:** PVX-1292 / M09 Testing & Quality  
**Review date:** 2026-07-22  
**Decision:** Not accepted as a repository release; conditionally accepted as a
local component architecture.

## Decision Basis

The working tree implements the intended Development Edition domain
foundations and passes the complete local automated verification set. The
repository release is blocked because none of the platform implementation,
documentation, migration, test, or CI files are tracked at the reviewed `main`
HEAD (`0da5eaa`). A fresh checkout contains only 62 prototype-era files and no
M09 workflow. CI therefore cannot validate the reviewed implementation.

This review does not authorize a commit, push, deployment, exchange
connection, live order, or Linear state change.

## Architecture Status

| Domain | Status | Accepted capability | Remaining boundary |
| --- | --- | --- | --- |
| Identity | Component complete | Registration, Argon2id passwords, JWT access/refresh rotation, revocable sessions, profile projection and audit records. | API Gateway routing/auth composition, production service authentication, OAuth/2FA, and progression remain absent. |
| Game Engine | Component complete | Server-owned sessions, battle revisions, actions, ticks, deterministic Boss decisions, scores, replay, achievements, and read-only realtime projections. | No runtime tick scheduler, market-to-game feed, authenticated browser composition, or product end-to-end flow. |
| Market | Contract and simulation complete | Strict normalized contracts, freshness states, deterministic scenarios, and Market State classification. | No exchange ingestion, Market Data Service, persistence, transport, or Game Service integration. |
| Competition | Foundation complete | Deterministic ranking aggregation, PostgreSQL snapshots, rebuildable Redis cache, authorized leaderboard reads, and bounded tournament lifecycle. | No public tournament API, matchmaking, rewards, or event-driven score ingestion. |
| Trading | Internal paper engine complete | Virtual accounts, deterministic order simulation, immutable executions and ledger, positions, PNL, snapshots, and replay. | No authorized public paper-trading API or composed user workflow. |
| Execution Boundary | Design complete only | ExchangeAdapter and ExecutionProvider protocols, typed failures, and fail-closed Risk Engine design. | No credentials, adapters, runtime Risk/Execution Engine, provider, or live order path. |
| Verification | Locally complete | Component lint/test/build, isolated PostgreSQL integration tests, migration validation, deterministic contract/replay harness, frontend checks, and CI definitions. | No committed CI execution, verified branch protection, cloud test environment, coverage threshold, performance/load test, or automated cross-service end-to-end test. |

## Contract Review

### Accepted Existing Contracts

- **market-provider:** strict immutable market values, normalized symbols and
  UTC timestamps, explicit `FRESH`/`STALE`/`UNAVAILABLE` behavior, ordered event
  identity, deterministic simulation, and contract verification.
- **ranking-contract:** verified server score provenance only, explicit period
  and rule versions, deterministic aggregation and tie breaks, source digest,
  and separation from Score Engine calculation.
- **exchange-adapter:** strict immutable request/response values, normalized
  market schemas, capability discovery, typed failures, and a separate
  ExecutionProvider boundary. It correctly contains no credential or adapter
  implementation.

### Required Future Contracts

1. Trusted service identity/context contract with authenticated provenance,
   audience, expiry, and replay protection.
2. Versioned Game Result and Session Score publication/consumption contract so
   Ranking does not rely on another domain's database tables.
3. Market event transport, consumer checkpoint, freshness, and recovery
   contract for Game and Paper Trading consumers.
4. Authorized public paper-trading command/query contract, including account
   ownership, idempotency, and error semantics.
5. Runtime RiskRequest, RiskDecision, policy, and trusted snapshot contracts.
6. Execution authorization and dispatch contract binding one unexpired risk
   decision to one idempotent order, plus execution-report/reconciliation
   events.
7. Opaque exchange-account binding, permission attestation, and credential-vault
   reference contract; credentials must never enter trading or game schemas.
8. Durable audit/outbox contracts for cross-service state publication and
   recovery.

## Security Review

Authentication correctly keeps passwords and refresh-token material
server-side, uses Argon2id, validates required JWT claims, checks live session
state, rotates refresh sessions, and avoids distinguishing unknown users from
incorrect passwords. JWT secrets use `SecretStr`, require at least 32
characters, and are supplied by environment configuration. No apparent live
credential was found in the reviewed working tree.

Production trust is not ready. Game and Ranking accept a user UUID header on
the assumption that only the API Gateway can reach them, while the gateway is
not implemented. Game internal commands accept any non-empty internal-caller
header outside local mode. A production topology must enforce private ingress
and authenticated service identity, preferably mTLS or a signed short-lived
context envelope. JWT audience/key rotation, rate limiting, login abuse
controls, and production secret management also remain future work.

Trading safety is preserved: Paper Trading has no public order route; the
exchange package has no adapter implementation or credential fields; there is
no API-key vault, Risk/Execution runtime, exchange connection, or live-order
path. The future ExecutionProvider contract still needs an explicit binding to
the approved RiskDecision before it can be implemented safely.

## Verification Evidence

The review ran the repository's declared local checks with PostgreSQL 16 and
Redis 7:

- 147 Python tests passed across the shared framework, four packages, and six
  services; all Ruff checks passed.
- 19 React/Vitest tests passed; TypeScript checking and the production Vite
  build passed.
- Locked dependency synchronization and Python package builds passed for all
  ten Python components.
- A clean disposable database passed all 17 migrations through `head`,
  `current --check-heads`, and `alembic check`; the full downgrade to `base` and
  second upgrade to `head` also passed with no metadata drift.
- The documented `make dev-up` precondition advanced the already-running local
  development database from migration `0013` to `0017`; the existing
  PostgreSQL and Redis containers were left running.
- Auth Service and Game Service each emitted one non-blocking Starlette
  TestClient deprecation warning.

Replay verification exists at two levels: a generic strict-sequence/double-fold
digest harness, and domain tests for Game replay and Paper Trading portfolio
reconstruction. Simulation, Boss decisions, score aggregation, ranking, market
classification, ledger provenance, PNL, and replay folds are deterministic
from persisted/versioned inputs. Runtime event identity and timestamps are
server-generated and become replay inputs rather than recalculated values.

The two cross-domain regression scenarios are registries of component commands,
not executable end-to-end workflows. No remote is configured and branch
protection or an actual CI run could not be verified.

## Completed Capabilities

- Local monorepo, configuration, PostgreSQL/Redis development services, and 17
  reversible migrations.
- Identity/session/profile foundation with server-owned audit evidence.
- Server-authoritative game, score, replay, achievement, realtime projection,
  and React presentation foundations.
- Deterministic market simulation and normalized provider contract.
- Ranking, leaderboard cache/read, and tournament lifecycle foundations.
- Complete internal paper account-to-order-to-ledger-to-portfolio/PNL flow.
- Future exchange/execution protocols and risk-boundary design without live
  capability.
- Local and CI-defined verification, documentation governance, ADRs, and
  contract registry.

## Known Limitations And Deferred Scope

The following are explicitly not implemented:

- AWS deployment
- exchange adapters
- live trading
- API key vault
- mobile
- payments

Also deferred are cloud/Kubernetes deployment, production monitoring and
recovery, live market ingestion, Kafka/ClickHouse, external gateway routing,
public paper trading, public tournament management, load/performance testing,
and a composed end-to-end product flow.

## Technical Debt

- All reviewed platform files are untracked; the current Git history does not
  preserve the delivered milestones or activate CI.
- Ranking and Auth profile projections read tables owned by other domains in a
  shared PostgreSQL schema instead of consuming versioned events.
- Trusted identity and internal-caller headers depend on undeployed network
  isolation rather than cryptographic service authentication.
- The API Gateway, User Service, browser authentication composition, market
  transport, and public paper-trading surface remain shells or absent.
- Realtime Game projections poll PostgreSQL; no event-driven transport or
  scale/capacity evidence exists.
- Cross-domain regression scenarios are descriptive, and no coverage threshold
  or automated platform end-to-end suite is enforced.
- The local `make test-db` helper omits the Paper Trading integration suite;
  CI includes it, but the local aggregate database command is incomplete.
- Some root specifications describe target production architecture; the dated
  status blocks added during this review must remain synchronized as features
  are delivered.

## V1.1 Recommendations

1. Put the full Development Edition baseline under version control through an
   approved review, then run the committed workflows and require their checks
   on the default branch.
2. Implement API Gateway authentication/routing and authenticated service
   context, compose the browser runtime, and add one identity-to-game-to-ranking
   end-to-end smoke test.
3. Define versioned cross-service Game Result/Score and market transport
   contracts with an outbox/consumer checkpoint model; remove cross-domain
   table reads.
4. Expose a separately named, authorized paper-trading API and verify the full
   account/order/trade/portfolio flow without reusing live-trading routes.
5. Add JWT audience and key-rotation strategy, rate limiting/abuse controls,
   production secret management, security scanning, and dependency policy.
6. Add coverage policy, contract compatibility checks, observability, and
   performance/load baselines for the supported local product path.
7. Keep exchange adapters and live trading behind separate acceptance gates
   until vault, permission attestation, runtime risk, execution authorization,
   reconciliation, audit, and incident controls are implemented and verified.

## Closure Gates

PVX-1292 can be accepted only after the reviewed platform and workflow files
are tracked, a clean checkout passes the documented verification set, and an
actual CI run is recorded. Production deployment and live trading are not M09
closure gates and remain unauthorized.

## Post-Review Closure Addendum (2026-12-24)

The following items from the 2026-07-22 review have since been resolved in
`main`:

- The Development Edition v1.0 baseline, migrations, CI workflows, and
  `tests/e2e` regression suite are tracked in Git (`521e677`, `8e3e39d`).
- `api-gateway` now authenticates Bearer access JWTs, verifies live
  `UserSession` revocation/expiry state, strips untrusted client identity and
  internal headers, and issues short-lived HMAC-SHA256
  `X-Deep-Liquidity-Trusted-Context` envelopes.
- `game-service` internal lifecycle endpoints now require a signed
  `X-Deep-Liquidity-Internal-Context` envelope outside local development/test
  mode instead of accepting an unauthenticated caller header.
- `scripts/test-database.sh` now includes the `paper-trading-service`
  integration suite to match CI.

Remaining product-path work for active development: wiring the React client's
authenticated runtime (`apps/game`), realtime transport/tick scheduling (aligned
with ADR 0005), public paper-trading API routes, and `user-service` endpoints.
