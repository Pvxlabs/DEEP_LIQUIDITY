# Architecture Index

This index maps implemented DEEP//LIQUIDITY domains to their authoritative
specifications and owning components. It is a navigation and ownership layer;
it does not replace Linear acceptance criteria or the v1.0 specifications.

## System Architecture

The platform is server-authoritative. Clients render projections, animate
events, and submit intent. Services own business truth, deterministic
calculation, persistence, and audit evidence.

- Authority: [System Architecture v1.0](../DEEP_LIQUIDITY_System_Architecture_v1.0.md)
- Data roles: [Data Architecture v1.0](../DEEP_LIQUIDITY_Data_Architecture_v1.0.md)
- API boundary: [API Specification v1.0](../DEEP_LIQUIDITY_API_Specification_v1.0.md)
- Security boundary: [Security and Risk Specification v1.0](../DEEP_LIQUIDITY_Security_Risk_Specification_v1.0.md)
- Current implementation order: [Engineering Roadmap v1.0](../DEEP_LIQUIDITY_Engineering_Roadmap_v1.0.md) and the active Linear issue.

## Proposed Nakama Infrastructure Boundary

[Nakama Integration Boundary v1.0](../DEEP_LIQUIDITY_Nakama_Integration_Boundary_v1.0.md)
evaluates Nakama as replaceable Production Readiness infrastructure for
brokered sessions, realtime transport, presence, rooms, and future multiplayer
capabilities. It is a proposed boundary only and does not alter current domain
ownership: Auth Service remains canonical identity authority, Game Service
remains session/tick/state/score/replay authority, and DEEP PostgreSQL remains
business truth. The proposed sequence and Linear ownership are defined in the
[Nakama Integration Roadmap v1.0](../DEEP_LIQUIDITY_Nakama_Integration_Roadmap_v1.0.md).
See [ADR 0005](../adr/0005-nakama-integration-boundary.md).

## Identity Domain

`services/auth-service` owns registration, Argon2id password hashes, JWT access
and refresh tokens, revocable server-side sessions, and player profiles. The
API Gateway is the external HTTP identity boundary for the composed Auth, Game,
and Ranking routes. It validates Auth-issued access JWTs, removes untrusted
caller identity/context headers, and issues a short-lived signed target-bound
context for Game and Ranking. Game WebSocket transport remains owned by Game
Service and is not currently Gateway-proxied.

- Owners: Auth Service for credentials and sessions; API Gateway for external
  HTTP authentication and trusted-context forwarding; Game and Ranking for
  target-bound context verification.
- Primary evidence: [Auth Service README](../../services/auth-service/README.md)
- Exclusions: OAuth, 2FA, production service authentication, API-key vaults,
  exchange accounts, and client-owned progression.

## Game Domain

`services/game-service` owns game sessions, battle state, immutable player,
tick, Boss, score-input, result, replay, and achievement events. It accepts
trusted user context from the API Gateway but never JWT secrets or Auth Service
internals. The React client is presentation-only and does not calculate HP,
damage, score, or results.

- Owner: Game Service
- Primary evidence: [Game Service README](../../services/game-service/README.md)
- Invariants: event identity, ordered state revisions, immutable events,
  deterministic replay, and server-controlled terminal results.
- Exclusions: market consumption, exchange access, real execution, ranking
  computation, and client-authoritative state.

## Market Domain

`packages/market-provider` owns normalized market contracts, deterministic
simulation, and derived `MarketState` classification. It is isolated from game
truth, boss behavior, score, trading, and persistence. Market state is a
versioned realtime projection, not a PostgreSQL record.

- Owner: Market Data domain / `packages/market-provider`
- Contract record: [Market Provider v1](../contracts/market-provider-v1.md)
- Primary evidence: [Market Provider README](../../packages/market-provider/README.md)
- Storage direction: future Redis for hot projections and ClickHouse for
  history; no storage implementation is introduced by the contract package.

## Ranking Domain

Score Engine produces versioned, verified game scores. `packages/ranking-contract`
aggregates those values deterministically, and `services/ranking-service`
persists authoritative ranking snapshots and entries. Redis is only a rebuildable
read cache.

- Owners: Game Service for score truth; Ranking Contract for aggregation; Ranking Service for snapshot persistence and reads.
- Contract record: [Ranking Contract v1](../contracts/ranking-contract-v1.md)
- Primary evidence: [Ranking Service README](../../services/ranking-service/README.md)
- Invariants: verified completed-game input only, UTC membership time,
  versioned rule/source digests, PostgreSQL truth, and deterministic ordering.

## Competition Domain

`services/ranking-service` owns the server-controlled tournament lifecycle,
participant enrollment, and binding of a completed tournament to an immutable
published ranking snapshot. It does not calculate standings independently,
award rewards, accept client results, or expose a public tournament API.

- Owner: Ranking Service.
- Primary evidence: [Ranking Service README](../../services/ranking-service/README.md)
- Exclusions: matchmaking, rewards, payments, public tournament management,
  and live-trading competition.

## Trading Domain

`services/paper-trading-service` owns virtual accounts, simulated orders,
executions, ledger records, positions, and PNL. The contract-only exchange
adapter package is reserved for future external execution. A future live order
must pass `Risk Engine -> Execution Engine -> Exchange Adapter`; it cannot use
the paper-trading simulation path as an execution provider.

- Owner: Paper Trading Service for simulation; future Exchange Gateway / Execution Engine for live execution.
- Contract record: [Exchange Adapter v1](../contracts/exchange-adapter-v1.md)
- Primary evidence: [Paper Trading Service README](../../services/paper-trading-service/README.md)
- Future safety design: [Risk Engine Design v1.0](../DEEP_LIQUIDITY_Risk_Engine_Design_v1.0.md)
- Exclusions: exchange credentials, real orders, leverage, margin, funding,
  liquidation, and live-fund behavior.

## Execution Boundary

`packages/exchange-adapter` is contract-only, and the Risk Engine is a
design-only artifact. No adapter, credential flow, risk runtime, execution
provider, order transport, or live route exists. This absence is a required
Development Edition safety property.

- Contract record: [Exchange Adapter v1](../contracts/exchange-adapter-v1.md)
- Design record: [Risk Engine Design v1.0](../DEEP_LIQUIDITY_Risk_Engine_Design_v1.0.md)
- Required future order: `Risk Engine -> Execution Engine -> Exchange Adapter`.

## Verification Domain

Component tests own business behavior and database integration. The shared
verification framework owns deterministic fixtures, contract checks, replay
digests, and named cross-domain regression paths. GitHub workflow definitions
run component lint/test/build, migrations, frontend verification, and the
shared framework, but do not prove deployment or production readiness.

- Owner: component owners plus `tests/verification` for shared harnesses.
- Primary evidence: [Verification Framework v1.0](../DEEP_LIQUIDITY_Verification_Framework_v1.0.md)
- Limitation: named cross-domain scenarios coordinate focused suites; they are
  not an automated end-to-end platform runtime.

## Change Triggers

Update this index and its linked domain documentation whenever an accepted
change alters a service owner, source of truth, data flow, persistence role,
or explicit exclusion. See [Documentation Governance v1.0](../DOCUMENTATION_GOVERNANCE_v1.0.md).
