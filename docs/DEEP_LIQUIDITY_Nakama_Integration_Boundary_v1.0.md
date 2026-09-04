# DEEP//LIQUIDITY + Nakama Integration Boundary v1.0

## Status And Scope

**Status:** Proposed architecture boundary for Production Readiness planning.

This document evaluates Nakama as replaceable game infrastructure for
DEEP//LIQUIDITY. It defines ownership, trust, data, scheduling, adapter, and
roadmap boundaries only. It does not authorize installation, implementation,
deployment, production traffic, new gameplay, exchange connectivity, live
orders, or changes to completed Development Edition issues.

The existing DEEP//LIQUIDITY domains remain authoritative:

- Auth Service owns canonical identity, credentials, JWTs, refresh sessions,
  account lifecycle, and player profiles.
- Game Service owns game-session lifecycle, battle state, Tick Engine, Boss AI,
  score, replay, achievements, revisions, and immutable gameplay events.
- Market Provider and Market State Engine own normalized and derived market
  contracts.
- Ranking Service owns persisted ranking and tournament truth.
- Paper Trading Service owns virtual accounts, simulated orders, executions,
  ledger records, positions, and PNL.
- Exchange Adapter remains contract-only and Risk Engine remains design-only
  until separately authorized Production Readiness work.

This proposal is governed by:

- [Architecture Index](architecture/README.md)
- [API Specification v1.0](DEEP_LIQUIDITY_API_Specification_v1.0.md)
- [Data Architecture v1.0](DEEP_LIQUIDITY_Data_Architecture_v1.0.md)
- [Security and Risk Specification v1.0](DEEP_LIQUIDITY_Security_Risk_Specification_v1.0.md)
- [API Gateway Authentication and Routing v1.0](DEEP_LIQUIDITY_API_Gateway_Authentication_Routing_v1.0.md)
- [ADR 0001: Event-driven server authority](adr/0001-event-driven-server-authority.md)
- [ADR 0002: PostgreSQL truth and Redis cache projections](adr/0002-postgresql-truth-redis-cache-projections.md)
- [ADR 0004: Simulation and live execution separation](adr/0004-simulation-live-execution-separation.md)
- [ADR 0005: Nakama as Replaceable Game Infrastructure](adr/0005-nakama-integration-boundary.md)
- [Nakama Integration Roadmap v1.0](DEEP_LIQUIDITY_Nakama_Integration_Roadmap_v1.0.md)

If this proposal conflicts with an accepted DEEP contract, the accepted DEEP
contract remains authoritative until an approved Linear decision and later ADR
explicitly supersede it.

## Architecture Decision

Nakama may be introduced only as replaceable infrastructure. It may own
realtime transport, connection-oriented state, presence, rooms, matchmaking,
and optional multiplayer or social infrastructure. It must not become the
source of truth for identity, gameplay, market data, trading, score, replay,
ranking, risk, or execution authorization.

The architectural direction is:

```text
Nakama = replaceable connection and multiplayer infrastructure
DEEP    = canonical identity and business authority
```

No DEEP domain may depend directly on Nakama-specific identifiers, storage
semantics, match state, or SDK types. Nakama integration must terminate at a
dedicated adapter layer.

## Nakama Responsibility Matrix

| Capability | Nakama responsibility | DEEP responsibility | Decision |
| --- | --- | --- | --- |
| Canonical user identity | Maintain only an infrastructure account bound to a DEEP user | Own `deep_user_id`, credentials, account status, and player profile | Nakama prohibited as identity authority |
| Authentication | Accept a brokered/custom authentication assertion after DEEP authentication | Authenticate the user, issue/revoke DEEP JWT and refresh sessions | DEEP remains root of trust |
| Nakama session | Issue and validate the infrastructure session used for Nakama APIs and sockets | Authorize creation of that session and bind it to an active DEEP identity | Allowed through Session Broker only |
| Socket connection | Own connection lifecycle, transport protocol, presence, and delivery mechanics | Own authorization policy and all business effects | Allowed |
| Realtime projection | Deliver versioned DEEP projections | Create state, event, revision, and replay truth | Nakama is transport only |
| Client commands | Carry an opaque, authenticated command envelope in a future approved design | Validate intent and commit or reject every business transition | Nakama may not apply game mutations |
| Room lifecycle | Own room allocation, membership, join/leave, connection state, and room-level metadata | Own game-session lifecycle and terminal result | Allowed with explicit mapping |
| Matchmaking | Queue and form infrastructure matches | Define eligibility and any business/game rules | Allowed only in separately approved product scope |
| Match loop | Emit scheduling signals or transport callbacks | Create ticks, revisions, events, and state transitions | Nakama loop is never game authority |
| Presence | Own online/offline and connection presence | Own no business state based solely on presence | Allowed as ephemeral infrastructure state |
| Social features | Optional infrastructure capability | Own any accepted product policy and durable business record | Future scope only |
| Leaderboard display | Optionally cache or display a DEEP-produced projection | Own verified scores, snapshots, tournament results, and ordering | Projection only; rebuildable |
| Storage | Store Nakama infrastructure objects and adapter-owned metadata | Own all DEEP business truth in DEEP PostgreSQL | Separate ownership domains |
| Risk and execution | None | Own risk policy, authorization, and future execution chain | Nakama prohibited |

## Identity Boundary

### Authority

Auth Service remains the only canonical identity authority. Nakama does not
replace registration, password hashing, DEEP access JWTs, refresh-token
rotation, revocation, account suspension, deletion policy, or player profiles.

The future integration flow is:

```mermaid
sequenceDiagram
    participant Client
    participant Gateway as API Gateway
    participant Auth as DEEP Auth Service
    participant Broker as Nakama Session Broker
    participant Nakama

    Client->>Gateway: DEEP login or authenticated session request
    Gateway->>Auth: Validate credentials or active DEEP session
    Auth-->>Gateway: Canonical deep_user_id and DEEP authorization
    Gateway->>Broker: Request infrastructure session for deep_user_id
    Broker->>Nakama: Custom authentication or account-link operation
    Nakama-->>Broker: Nakama session grant
    Broker-->>Gateway: Bound session grant with expiry metadata
    Gateway-->>Client: DEEP response plus separately scoped Nakama session
```

The logical binding is:

```text
deep_user_id <-> nakama_user_id
```

The binding is adapter-owned metadata, not a second user authority. Its future
contract must cover uniqueness, idempotent creation, relinking policy,
revocation, deletion, audit events, and recovery. The physical schema and API
are deferred until implementation is separately authorized.

Required invariants:

- One active Nakama identity binding cannot represent multiple canonical DEEP
  users.
- A Nakama account or session cannot reactivate, mutate, or bypass a disabled
  DEEP account.
- Nakama session expiry does not alter the DEEP refresh-session lifecycle.
- A DEEP logout, revocation, or account restriction must have an explicit
  policy for terminating or refusing Nakama session use.
- Nakama identifiers do not replace `deep_user_id` in DEEP domain events,
  business tables, public APIs, score provenance, replay, or audit evidence.

## Realtime Boundary

Game Service remains the producer and owner of state projections, immutable
events, and revision ordering. Nakama may replace the socket transport, but it
may not become a state machine or persistence authority.

The proposed outbound projection flow is:

```text
DEEP Game Runtime
  -> committed authoritative event/state revision
  -> Nakama Realtime Adapter
  -> Nakama Socket transport
  -> subscribed clients
```

Required transport rules:

- A projection is publishable only after the corresponding DEEP transaction is
  committed.
- Every projection carries the DEEP session identity, schema version, state
  revision, event identity where applicable, and correlation metadata.
- Nakama delivery order is not business order. Clients detect gaps or stale
  data using DEEP revisions.
- Reconnect and recovery obtain the authoritative snapshot/cursor from DEEP,
  not from Nakama match memory or presence state.
- Duplicate, delayed, missing, or reordered Nakama messages must not create a
  second business effect.
- The initial migration should keep gameplay commands on their existing DEEP
  API path. Any later socket command ingress requires a separate versioned
  command contract and must invoke existing DEEP authorization and validation.

Nakama may acknowledge transport receipt. It may not acknowledge a game action
as accepted, scored, completed, or persisted before DEEP returns the committed
business result.

## Game Session And Match Boundary

`Nakama Match` and `DEEP Game Session` are different resources.

| Resource | Owner | Meaning |
| --- | --- | --- |
| Nakama Match | Nakama infrastructure | Room allocation, connected membership, presence, join/leave, transport callbacks, and ephemeral room metadata |
| DEEP Game Session | Game Service | Canonical lifecycle, owner, mode, symbol, battle state, tick sequence, score, replay, audit, and terminal result |

A match may be bound to a game session through adapter-owned operational
metadata. The binding must not imply identity equivalence or permanent 1:1
cardinality. Recovery may create a replacement Nakama match for an existing
DEEP session without rewriting session truth.

Required lifecycle rules:

- Creating or joining a Nakama match does not create a DEEP game session unless
  an authorized DEEP command succeeds.
- Leaving, disconnecting from, or deleting a Nakama match does not complete or
  fail a DEEP game session.
- Nakama membership does not prove game-session ownership or authorization.
- Game completion and failure remain private DEEP lifecycle commands.
- `DLQ-020` remains complete and unchanged; future match integration wraps its
  established lifecycle instead of replacing it.

## Tick Authority

The DEEP Tick Engine remains the only tick authority.

Nakama authoritative-match callbacks or loops may be evaluated later as a
scheduling source, but their counters, wall clock, in-memory state, and callback
success are not DEEP game ticks.

The only permitted future relationship is:

```mermaid
flowchart LR
    A["Nakama match loop or scheduler"] -->|"non-authoritative signal"| B["Nakama Match Adapter"]
    B -->|"session id and idempotency metadata"| C["DEEP Tick Scheduler Boundary"]
    C --> D["DEEP Tick Engine"]
    D --> E["PostgreSQL transaction"]
    E --> F["Immutable tick, revision, events, audit"]
    F --> G["Projection Adapter"]
    G --> H["Nakama broadcast"]
```

Required invariants:

- The next DEEP tick number is derived from authoritative persisted DEEP state.
- DEEP owns timestamp, revision increment, state transition, Boss evaluation,
  event persistence, and audit persistence.
- Duplicate or stale scheduling signals are rejected or made idempotent at the
  DEEP boundary.
- A Nakama restart, failover, delayed callback, or duplicate callback cannot
  create revision regression, skip persistence checks, or create two accepted
  ticks for the same intended step.
- Nakama match state cannot be used as replay input, score input, or terminal
  outcome evidence.

## Data Ownership Boundary

Nakama and DEEP use separate data ownership domains, credentials, migrations,
backup policies, and recovery procedures. Sharing a PostgreSQL server in a
future deployment does not permit shared schemas, shared business tables, or
cross-owner SQL access.

```mermaid
flowchart TB
    subgraph N["Nakama infrastructure data domain"]
        N1["Nakama account binding"]
        N2["Infrastructure sessions and tokens"]
        N3["Matches and room metadata"]
        N4["Presence and connection state"]
        N5["Optional infrastructure storage"]
    end

    subgraph D["DEEP PostgreSQL business-truth domain"]
        D1["users and profiles"]
        D2["game_sessions and battle_states"]
        D3["ticks, events, scores, replay"]
        D4["ranking and tournaments"]
        D5["virtual accounts, orders, ledger, portfolio, PNL"]
        D6["audit and provenance"]
    end

    M["Adapter-owned identity and match bindings"]
    N1 -. "external infrastructure identifier" .-> M
    M -. "canonical deep_user_id and session reference" .-> D1
    N3 -. "ephemeral match binding" .-> M
    M -. "canonical game_session_id" .-> D2
```

Prohibited data paths:

- Nakama runtime code writing DEEP business tables.
- DEEP domain services querying Nakama internal tables.
- Foreign keys across Nakama and DEEP ownership domains.
- Storing battle state, tick truth, score truth, replay truth, ranking truth,
  trading truth, portfolio truth, or risk decisions in Nakama storage.
- Treating presence, match memory, delivery acknowledgement, or Nakama
  leaderboard values as durable DEEP evidence.

## Adapter Layer

The proposed integration boundary is:

```text
packages/nakama-adapter/
```

This path is a design target only and is not created by this review.

Candidate interfaces:

| Interface | Responsibility | Explicit exclusion |
| --- | --- | --- |
| `NakamaSessionBroker` | Bind an authenticated `deep_user_id` to a scoped Nakama session and enforce lifecycle policy | Passwords, DEEP JWT issuance, account authority |
| `NakamaRealtimeAdapter` | Publish versioned DEEP projections and normalize transport errors/backpressure | State calculation, revision creation, gameplay mutation |
| `NakamaMatchAdapter` | Create/join/leave rooms and manage operational match bindings | DEEP session lifecycle, tick creation, terminal results |
| `NakamaPresenceAdapter` | Query and emit connection/presence signals | Durable player status or game outcome |

Dependency rules:

- DEEP domain services depend on DEEP-owned ports/contracts, never Nakama SDK
  types.
- Nakama-specific implementations live only in the adapter/infrastructure
  composition layer.
- Domain events and persisted models do not contain Nakama SDK objects.
- Nakama identifiers may appear only in adapter-owned operational bindings and
  logs with corresponding canonical DEEP identities.
- A non-Nakama implementation must be able to satisfy the same DEEP-owned
  adapter conformance contract.

## Service Interaction Diagram

```mermaid
flowchart LR
    C["React or mobile client"]
    G["API Gateway"]
    A["DEEP Auth Service"]
    B["Nakama Session Broker"]
    N["Nakama realtime, presence, rooms"]
    P["DEEP Projection Adapter"]
    M["DEEP Match Adapter boundary"]
    R["DEEP Game Runtime"]
    DB["DEEP PostgreSQL business truth"]

    C -->|"HTTP business APIs and DEEP JWT"| G
    G --> A
    G -->|"authenticated deep_user_id"| B
    B -->|"scoped infrastructure session"| N
    C <-->|"Nakama session and socket transport"| N
    N -->|"membership and scheduling signals only"| M
    M --> R
    R --> DB
    DB -->|"committed state and events"| P
    P -->|"versioned projection"| N
```

The exact external socket topology remains a Production Readiness deployment
decision. Whether Nakama is exposed through the same edge or a separately
protected realtime endpoint, the Gateway/identity policy must authorize the
session, and equivalent rate limiting, abuse control, observability, and
revocation behavior must apply.

## Production Roadmap Impact

### PVX-1329: Production Gateway And Service Identity

Nakama-related scope belongs here when it concerns:

- Nakama Session Broker trust and token-exchange boundary.
- `deep_user_id <-> nakama_user_id` mapping policy.
- DEEP JWT validation before infrastructure-session issuance.
- Session revocation, account-disable, expiry, replay, and abuse-control policy.
- Private ingress, service identity, mTLS or equivalent workload identity for
  the broker and adapters.
- Realtime-edge routing, rate limiting, request/session correlation, audit, and
  incident tracing.

The Epic must not redefine Nakama as canonical identity or move credentials,
DEEP refresh sessions, or account lifecycle out of Auth Service.

### PVX-1331: Production Game Runtime

Nakama-related scope belongs here when it concerns:

- Realtime projection transport and transport conformance.
- Match/room operational bindings to existing DEEP game sessions.
- Scheduling signals into the DEEP-owned Tick Engine boundary.
- Reconnection, backpressure, cursor recovery, multi-instance behavior, and
  Nakama outage degradation.
- Runtime capacity, fault, recovery, and cutover evidence.

The Epic must not move game rules, session lifecycle, tick/revision creation,
score, replay, terminal results, or game truth into Nakama.

### Outside Existing Production Readiness Epics

Matchmaking product rules, Arena modes, spectator behavior, tournament lobbies,
and optional social features are new product capabilities. They require a
future product decision and separately approved issues. They are not implied by
PR01 or PR03, and this design creates no implementation tasks.

## Risks

| Risk | Failure mode | Required control before implementation |
| --- | --- | --- |
| Split identity authority | Nakama account/session remains usable after DEEP revocation | Canonical identity policy, brokered session issuance, revocation and disable tests |
| Dual-session confusion | DEEP JWT and Nakama session expiry or logout semantics diverge | Documented lifecycle matrix and client recovery behavior |
| Match state leakage | Business logic moves into Nakama match memory | Adapter review, prohibited dependency checks, replay equivalence tests |
| Tick duplication or drift | Match-loop callback creates duplicate, skipped, or reordered DEEP ticks | Idempotency, persisted sequencing, revision conflict tests, restart/failover tests |
| Projection inconsistency | Socket delivery is mistaken for committed state | Publish-after-commit rule, revision cursors, resync API, duplicate/gap tests |
| Availability coupling | Nakama outage prevents business APIs or corrupts session lifecycle | Failure isolation, degraded mode, reconnect policy, no truth stored only in Nakama |
| Database coupling | Shared SQL or schemas bypass service ownership | Separate credentials, migrations, backups, network policy, access audits |
| Vendor lock-in | Domain models expose Nakama SDK types or identifiers | DEEP-owned ports, adapter conformance suite, replacement rehearsal |
| Security bypass | Direct realtime path avoids Gateway trust and abuse controls | Broker authorization, protected edge, rate limits, audit and incident correlation |
| Operational complexity | Two session systems and runtime clusters are not diagnosable | Unified correlation IDs, metrics, logs, runbooks, capacity and fault evidence |

## Migration Strategy

No migration is authorized by this review. If later approved, use staged,
reversible gates:

1. **Architecture acceptance:** approve ADR 0005, ownership invariants,
   interface contracts, security model, and PR01/PR03 division before code.
2. **Adapter contract qualification:** implement DEEP-owned ports and fake
   providers first; prove domain behavior contains no Nakama dependency.
3. **Identity bridge qualification:** introduce the Session Broker and identity
   binding behind non-production tests; prove revocation, idempotency, deletion,
   and audit behavior.
4. **Shadow projection transport:** publish committed DEEP projections through
   Nakama without making clients depend on them; compare revision and delivery
   evidence with the existing Game Service stream.
5. **Controlled realtime cutover:** move selected non-production clients to the
   Nakama transport with fallback to the existing transport contract.
6. **Match/room integration:** add room membership and operational bindings
   while DEEP session lifecycle remains unchanged.
7. **Scheduling-signal qualification:** only after restart, duplicate,
   failover, revision, replay, and deterministic tick evidence proves DEEP
   remains authoritative.
8. **Optional product expansion:** plan matchmaking, social, spectator, or new
   multiplayer modes as separately governed product work.

Every stage must have an explicit rollback. Removing or disabling Nakama must
leave DEEP users, sessions, game truth, replay, ranking, trading, audit, and
recovery evidence intact.

## Architecture Acceptance Invariants

An implementation is incompatible with this design if any of these statements
is false:

- DEEP Auth can authenticate and govern an account without Nakama being the
  canonical identity store.
- A DEEP replay and score digest are identical regardless of Nakama transport.
- Nakama loss cannot delete or rewrite DEEP business truth.
- A match disconnect cannot create a terminal DEEP result.
- A Nakama callback cannot directly choose a DEEP tick number, revision, score,
  or state transition.
- DEEP domain code can be tested with a non-Nakama adapter implementation.
- No completed Development Edition issue must be reopened or redefined to add
  Nakama.
- No real trading, credentials, execution authority, or live order capability
  is implied by this infrastructure decision.

## Rejected Alternatives

### Fork Nakama And Make It The Core Backend

Rejected because it creates upgrade burden, authority conflicts, business
coupling, migration risk, and a permanent dependency between DEEP rules and a
third-party runtime.

### Replace DEEP Auth With Nakama Auth

Rejected because it would split or transfer canonical identity, session
revocation, and account lifecycle away from the accepted Auth Service boundary.

### Move Game State And Tick Authority Into The Nakama Match Loop

Rejected because in-memory match state and callback ticks cannot replace DEEP
transactional revision ordering, immutable events, replay provenance, score
evidence, or deterministic recovery.

### Share Business Tables Between Nakama And DEEP

Rejected because shared writes bypass domain ownership, migrations, audit,
recovery, and least-privilege boundaries.

### Import Nakama Directly Throughout Domain Services

Rejected because it creates SDK coupling and prevents infrastructure
replacement. All integration must pass through DEEP-owned adapter contracts.

## Informative Nakama References

These vendor references describe candidate infrastructure capabilities; they
do not override DEEP contracts:

- [Sessions](https://heroiclabs.com/docs/nakama/concepts/session/)
- [Custom authentication](https://heroiclabs.com/docs/nakama/guides/concepts/custom-authentication/)
- [Authoritative multiplayer](https://heroiclabs.com/docs/nakama/concepts/multiplayer/authoritative/)
- [Storage](https://heroiclabs.com/docs/nakama/concepts/storage/)
