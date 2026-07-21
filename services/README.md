# Services

`services/` contains independently runnable backend services. The v1.0 backend
uses FastAPI and owns all business logic, validation, state transitions, and
audit-capable event production.

Service directories are added only when their owning Linear issue is active.
Each service owns its Python project metadata, local configuration examples,
migrations or adapters it controls, and focused tests. Services communicate
through documented, versioned contracts rather than source imports.

`DLQ-002` provides the shared service foundation. `api-gateway/` and
`user-service/` remain infrastructure-only shells with health and readiness
routes. Later M02 work makes `auth-service/` the owner of registration,
authentication sessions, and player profiles.

`DLQ-020` adds `game-service/`, which owns game-session lifecycle state. Its
external API accepts identity only through API Gateway-resolved request
context; it does not import Auth Service code or handle JWT secrets.

`DLQ-051` adds `ranking-service/`, which owns authoritative leaderboard
snapshots, entries, and cache lifecycle audit events. It can only read
completed, server-produced score contributions and derives Redis cache content
from PostgreSQL snapshots. `DLQ-053` adds the authorized public leaderboard
read route.

`DLQ-060` adds `paper-trading-service/`, which owns server-created simulated
virtual accounts and immutable account-creation audit events. It does not
accept client balances or state, import other service runtimes, expose an
uncontracted public account route, or access exchange accounts or real funds.

`DLQ-061` extends `paper-trading-service/` with internal, deterministic order
simulation. It consumes only the shared Market Provider event contract and
persists order lifecycle, immutable execution provenance, long spot positions,
reservation effects, fees, and PNL. It is not an exchange, strategy, Game
Service, or public order API boundary.

`DLQ-062` adds an immutable, replay-compatible paper-trade ledger to
`paper-trading-service`. One ledger entry is derived atomically from each
server-owned execution and binds account, order, execution, market provenance,
execution-policy version, fee, and realized PNL with a deterministic digest.
Internal consumers use account-scoped, keyset-paginated reads; the service does
not add a public history endpoint, exchange history synchronization, analytics,
strategy behavior, or live trading.

`DLQ-063` makes `paper-trading-service` the owner of server-side portfolio and
PNL projections. It consumes immutable ledger entries and normalized ticker
events to maintain weighted average entry, mark price, realized/unrealized PNL,
and append-only portfolio snapshots. The order simulator retains cash and
reservation validation but no longer mutates position economics directly. No
trading or portfolio HTTP route, market generation, exchange integration, or
live-account behavior is introduced.

The Development Edition includes authentication, game, ranking, competition,
market-simulation, and internal paper-trading responsibilities. Live risk,
execution, credentials, and venue adapters remain design or contract-only
boundaries. The gateway, browser-auth composition, market transport, and a
public paper-trading API are not integrated in v1.0.
