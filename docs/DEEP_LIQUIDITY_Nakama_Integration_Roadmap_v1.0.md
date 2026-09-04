# DEEP//LIQUIDITY Nakama Integration Roadmap v1.0

## Status And Scope

**Status:** Proposed Production Readiness planning roadmap.

**Date:** 2026-08-05.

This roadmap aligns the proposed Nakama infrastructure boundary with the
DEEP//LIQUIDITY architecture documents, ADR records, Production Readiness
Epics, future planning issues, dependencies, acceptance gates, and eventual
implementation order.

This is architecture and project-governance documentation only. It does not
authorize Nakama installation, an evaluation runtime, production code,
deployment, traffic, new services, new gameplay, live exchange connectivity,
real orders, or Linear mutations. Completed Development Edition issues remain
unchanged.

Authoritative inputs:

- [Nakama Integration Boundary v1.0](DEEP_LIQUIDITY_Nakama_Integration_Boundary_v1.0.md)
- [ADR 0005: Nakama as Replaceable Game Infrastructure](adr/0005-nakama-integration-boundary.md)
- [Architecture Index](architecture/README.md)
- [API Gateway Authentication and Routing v1.0](DEEP_LIQUIDITY_API_Gateway_Authentication_Routing_v1.0.md)
- [Data Architecture v1.0](DEEP_LIQUIDITY_Data_Architecture_v1.0.md)
- [Engineering Roadmap v1.0](DEEP_LIQUIDITY_Engineering_Roadmap_v1.0.md)
- Linear Production Readiness Epics `PVX-1329` through `PVX-1334`

Linear remains the execution source of truth. The issue identifiers in this
document are proposed planning identifiers only until reviewed and created in
Linear.

## Purpose

Nakama is considered because Production Readiness needs scalable realtime
transport, socket lifecycle, presence, room/match infrastructure,
reconnection, backpressure, multi-instance behavior, and a future path to
matchmaking or social infrastructure.

Nakama is not introduced to replace DEEP business services. The governing rule
is:

```text
Nakama owns replaceable game infrastructure.
DEEP owns canonical identity and all business truth.
```

The roadmap must preserve the ability to disable or replace Nakama without
rewriting DEEP users, game sessions, ticks, scores, replay, rankings, trading,
risk, or audit evidence.

## Responsibility Matrix

| Domain or capability | Nakama may own | DEEP remains authoritative | Roadmap treatment |
| --- | --- | --- | --- |
| Identity | Infrastructure account and scoped Nakama session after broker authorization | `deep_user_id`, credentials, DEEP JWT, refresh rotation, revocation, profile, account lifecycle | PR01 / proposed N02 |
| Realtime | Socket transport, connection lifecycle, delivery, presence, room channels | Projection content, event identity, revision ordering, command validation, committed effects | PR03 / proposed N03 |
| Room and match | Allocation, join/leave, connected membership, ephemeral room metadata | Game-session lifecycle, ownership, battle state, terminal result | PR03 / proposed N04 |
| Tick scheduling | Non-authoritative scheduling signal | Tick number, timestamp, revision, transitions, events, audit, replay inputs | PR03 / proposed N04 |
| Matchmaking | Queue and infrastructure match formation | Eligibility, product rules, game rules, tournament truth | Future product N05 only |
| Social infrastructure | Optional transport/infrastructure features | Accepted social policy and durable business records | Future product N05 only |
| Market | No authority | Provider ingestion, normalization, Market State, provenance | PR02; no Nakama issue |
| Ranking and tournament | Optional display projection only | Verified scores, ranking snapshots, tournament results | No Nakama authority transfer |
| Paper trading | No authority | Virtual account, orders, execution simulation, ledger, portfolio, PNL | PR04; no Nakama issue |
| Risk and live execution | No role | Risk policy, authorization, credentials, order lifecycle, kill switches | PR05; Nakama explicitly excluded |
| Verification and operations | Runtime signals and infrastructure telemetry | Acceptance evidence, release gates, rollback, capacity, fault and recovery decisions | PR06 / proposed N01 and cross-cutting qualification |

## Architecture Summary

### Identity Architecture

```mermaid
sequenceDiagram
    participant Client
    participant Gateway as API Gateway
    participant Auth as DEEP Auth Service
    participant Broker as Nakama Session Broker
    participant Nakama

    Client->>Gateway: Authenticate with DEEP
    Gateway->>Auth: Validate credentials or DEEP session
    Auth-->>Gateway: Canonical deep_user_id
    Gateway->>Broker: Request scoped Nakama session
    Broker->>Nakama: Bind or authenticate infrastructure identity
    Nakama-->>Broker: nakama_user_id and Nakama session
    Broker-->>Gateway: Auditable session grant
    Gateway-->>Client: Separately scoped Nakama session
```

The logical mapping is:

```text
deep_user_id <-> nakama_user_id
```

The mapping is infrastructure metadata. It cannot change DEEP account state,
replace DEEP JWT subjects, or become the identifier in DEEP business tables,
events, replay, score, ranking, trading, or audit contracts.

### Game Runtime Architecture

```text
Nakama Match != DEEP Game Session
```

Nakama Match owns room and connection concerns. DEEP Game Session owns the
canonical lifecycle, battle state, ticks, revisions, state transitions,
immutable events, score, replay, audit, and terminal result.

```mermaid
flowchart LR
    C["Client"] <-->|"socket transport"| N["Nakama realtime and room"]
    N -->|"membership or scheduling signal"| A["DEEP Nakama adapters"]
    A --> G["DEEP Game Runtime"]
    G --> DB["DEEP PostgreSQL business truth"]
    DB -->|"committed projection and revision"| A
    A -->|"transport projection"| N
```

Nakama connection state does not prove DEEP ownership. A disconnect cannot
complete or fail a DEEP game session.

## Tick Authority Decision

DEEP Tick Engine remains the only tick authority.

Nakama Match Loop may eventually:

- emit a non-authoritative scheduling signal;
- identify the infrastructure room producing that signal;
- participate in connection and room lifecycle;
- receive a committed DEEP projection for broadcast.

Nakama Match Loop may not:

- create a canonical DEEP tick number;
- choose a DEEP timestamp or state revision;
- modify battle state;
- execute Boss, score, replay, or terminal-result rules;
- persist gameplay truth;
- use in-memory match state as replay or score evidence;
- acknowledge a business transition before DEEP commits it.

Duplicate, delayed, reordered, or replayed scheduling signals must be rejected
or absorbed idempotently by the DEEP scheduling boundary. Nakama callback count
and DEEP tick number are separate concepts.

## Data Ownership

| Data class | Nakama infrastructure domain | DEEP PostgreSQL domain |
| --- | --- | --- |
| Users | Nakama infrastructure identity required for runtime binding | Canonical `users`, credentials, profiles, account lifecycle |
| Sessions | Nakama session/token metadata and connection-oriented state | DEEP access/refresh sessions, revocation, authorization evidence |
| Matches | Room/match metadata, membership, presence, ephemeral match state | Canonical `game_sessions`, ownership, lifecycle and result |
| Game state | Transport caches only; never authoritative | `battle_states`, ticks, immutable events, score and replay |
| Competition | Optional display projection | Ranking snapshots, entries, tournaments and verified score sources |
| Trading | Prohibited | Virtual accounts, simulated orders, ledger, positions, portfolio and PNL |
| Risk | Prohibited | Future approved risk policy and decision evidence |
| Audit | Infrastructure operational logs | Canonical business audit, event provenance and acceptance evidence |

Required controls:

- Separate ownership domains, database credentials, migrations, backups, and
  recovery procedures.
- No shared business tables, cross-domain foreign keys, or cross-owner SQL.
- Nakama runtime code cannot write DEEP tables.
- DEEP domain services cannot query Nakama internal tables.
- Loss of Nakama infrastructure storage cannot delete or rewrite DEEP truth.

## Adapter Architecture

The future design target is `packages/nakama-adapter/`. This roadmap does not
create that path or any implementation.

| Interface | Future responsibility | Must not own |
| --- | --- | --- |
| `NakamaSessionBroker` | Issue a scoped Nakama session after DEEP authentication; maintain identity binding and lifecycle policy | Credentials, DEEP JWT issuance, canonical account status |
| `NakamaRealtimeAdapter` | Publish committed, versioned DEEP projections; normalize delivery, retry and backpressure signals | Game calculation, revision creation, business acknowledgement |
| `NakamaMatchAdapter` | Create/join/leave rooms; maintain operational match/session bindings; relay scheduling signals | DEEP session lifecycle, tick creation, state transition, terminal result |
| `NakamaPresenceAdapter` | Expose online/offline and connection presence | Durable player state, eligibility, score, ranking or outcome |

All interfaces are DEEP-owned ports. Nakama SDK types and identifiers may not
leak into DEEP domain models or public business contracts.

## Production Readiness Epic Mapping

The six current Epics were reviewed in Linear on 2026-08-05. All remain
Backlog and unstarted. This roadmap recommends scope alignment only; it does not
edit them.

| Epic | Nakama relationship | Recommended treatment |
| --- | --- | --- |
| `PVX-1329` PR01 Production Gateway and Service Identity | Direct owner | Own Session Broker, identity mapping, trusted-context/session exchange, revocation propagation, protected realtime edge, rate limiting, service identity and audit |
| `PVX-1330` PR02 Production Market Infrastructure | Dependency, not integration owner | Keep market ingestion, normalized transport, provenance, freshness and recovery independent of Nakama; PR03 runtime acceptance may consume PR02 outputs |
| `PVX-1331` PR03 Production Game Runtime | Direct owner | Own Realtime Adapter, Match Adapter, room binding, reconnect, backpressure, multi-instance behavior and non-authoritative tick scheduling signals |
| `PVX-1333` PR04 Authorized Paper Trading Product API | No Nakama authority | Continue through protected DEEP product APIs; may reuse PR01 identity context but does not use Nakama for trading commands or truth |
| `PVX-1332` PR05 Live Exchange Connectivity and Execution Safety | Explicitly isolated | Nakama has no role in credentials, risk decisions, execution authorization, order transport, reconciliation or kill switches |
| `PVX-1334` PR06 Production Verification and Operations | Qualification owner | Own isolated evaluation evidence, dependency/security review, observability, load/fault/capacity tests, backup/recovery, replacement and rollback evidence |

Cross-Epic rules:

- PR01 identity/session decisions precede authenticated Nakama client traffic in
  PR03.
- PR02 production market contracts may be consumed by PR03 but are not routed
  through Nakama as market truth.
- PR03 integration cannot be accepted until PR06 verifies failure isolation,
  ordering, recovery, security, capacity, and rollback.
- PR04 and PR05 remain functional and authoritative without Nakama.

## Proposed Linear Planning Structure

No issues or milestones are created by this roadmap.

### Proposed Coordination Container

Use **Nakama Integration Phase** as a proposed Production Readiness project
milestone, rather than a new domain Epic. A milestone can group cross-Epic work
without making Nakama the parent authority over Gateway, Game Runtime, or
Verification.

N05 is excluded from that implementation milestone until separately approved
as future product scope.

### Proposed Issues

#### N01 Nakama Evaluation Environment

- **Recommended owner:** `PVX-1334` PR06.
- **Purpose:** Define and later qualify an isolated, non-production Nakama
  evaluation environment without DEEP production integration.
- **Planning deliverables:** version/licensing review, topology, threat model,
  dependency inventory, database isolation, observability requirements,
  resource baseline, shutdown/removal procedure, and evidence format.
- **Exclusions:** production traffic, DEEP credentials, business data, game
  authority, live exchange access, and persistent product dependency.
- **Dependencies:** Boundary Design and Proposed ADR 0005.
- **Planning exit:** evaluation plan proves isolation, cleanup, evidence, and
  no-authority boundaries before any environment is created.

#### N02 Session Broker Design

- **Recommended owner:** `PVX-1329` PR01.
- **Purpose:** Define `DEEP Auth -> Gateway -> NakamaSessionBroker -> Nakama
  Session` without replacing Auth Service.
- **Planning deliverables:** identity binding contract, token/session lifecycle,
  revocation and disable propagation, idempotency, deletion, audit, replay
  protection, rate limits, trusted context and failure behavior.
- **Exclusions:** password handling in Nakama, canonical Nakama identity,
  migration of DEEP refresh sessions, or public deployment.
- **Dependencies:** ADR 0005; N01 capability findings may refine but may not
  override the DEEP identity decision.
- **Planning exit:** every identity/session state transition has a named owner,
  authorization rule, audit event, failure state, and recovery rule.

#### N03 Realtime Adapter Design

- **Recommended owner:** `PVX-1331` PR03.
- **Purpose:** Define Nakama Socket as a replaceable transport for committed
  DEEP projections.
- **Planning deliverables:** projection envelope, revision cursor, delivery and
  retry semantics, duplicate/gap handling, reconnect/resync, backpressure,
  client cutover, fallback and transport conformance evidence.
- **Exclusions:** gameplay calculation, direct state mutation, canonical event
  ordering, score/replay truth, or market truth.
- **Dependencies:** N01 and N02; existing Game Service realtime projection
  contract remains the compatibility baseline.
- **Planning exit:** transport replacement cannot change a replay digest,
  accepted command result, state revision, or terminal outcome.

#### N04 Match Binding Design

- **Recommended owner:** `PVX-1331` PR03.
- **Purpose:** Define `Nakama Match <-> DEEP Game Session` operational binding
  and optional non-authoritative scheduling signals.
- **Planning deliverables:** mapping lifecycle, room membership, authorization,
  reconnect/rebind, replacement match behavior, signal idempotency, tick
  conflict handling, failover and cleanup.
- **Exclusions:** replacement of `DLQ-020`, game-session ownership in Nakama,
  battle mutation, canonical tick creation, revisions, score or terminal result.
- **Dependencies:** N01, N02 and the N03 projection/reconnect contract.
- **Planning exit:** Nakama restart, match deletion or duplicate callback cannot
  complete a session, regress a revision, or create duplicate accepted ticks.

#### N05 Multiplayer Expansion

- **Recommended owner:** future product roadmap; no current PR01/PR03 parent.
- **Purpose:** Evaluate future matchmaking, Arena, spectator, tournament lobby,
  and optional social capabilities after infrastructure qualification.
- **Exclusions:** Production Readiness closure, implicit product authorization,
  ranking-truth transfer, rewards, payments, live-trading competition, or
  client authority.
- **Dependencies:** N01 through N04 accepted and operationally qualified,
  followed by an explicit product decision.
- **Planning exit:** a separate product contract defines rules, ownership,
  abuse controls, persistence, ranking/tournament integration, and acceptance.

## Dependency Graph

```mermaid
flowchart TD
    A["Architecture Boundary v1.0"] --> B["ADR 0005 Accepted"]
    R["Nakama Integration Roadmap v1.0"] --> B
    B --> N1["N01 Evaluation Environment"]
    B --> N2["N02 Session Broker Design / PR01"]
    N1 --> N3["N03 Realtime Adapter Design / PR03"]
    N2 --> N3
    N1 --> N4["N04 Match Binding Design / PR03"]
    N2 --> N4
    N3 --> N4
    P2["PR02 Production Market Contracts"] --> Q["PR03 Runtime Qualification"]
    N3 --> Q
    N4 --> Q
    Q --> P6["PR06 Verification and Operations Acceptance"]
    N1 --> P6
    N2 --> P6
    P6 --> G["Production Readiness Nakama Gate"]
    G -. "separate product approval" .-> N5["N05 Multiplayer Expansion"]
```

PR04 and PR05 are intentionally outside the Nakama dependency chain. Their
business authority and safety gates cannot depend on Nakama availability.

## Readiness Gates

| Gate | Required evidence | Current planning status |
| --- | --- | --- |
| Architecture | Boundary document defines authority, identity, realtime, match, tick, data, adapters and exclusions | PASS |
| ADR record | ADR 0005 records the durable proposed decision and rejected alternatives | PASS as Proposed; acceptance pending |
| Ownership boundaries | Responsibility/data tables and diagrams preserve DEEP authority | PASS |
| Production roadmap mapping | All six PR Epics have an explicit Nakama relationship or exclusion | PASS |
| Proposed Linear structure | N01-N05 have recommended owner, purpose, dependencies, exclusions and planning exits | PASS as recommendation; no Linear write performed |
| Implementation authorization | Approved issues, owners, priority, estimates, acceptance criteria and explicit start authorization | NOT PRESENT |
| Nakama runtime | Installed, configured, deployed or connected | NOT STARTED and not required for planning PASS |

Planning completion does not imply ADR acceptance or permission to start N01.

## Risks And Governance Controls

| Risk | Roadmap control |
| --- | --- |
| Nakama becomes a de facto business owner | ADR acceptance, adapter-only dependency rule, responsibility matrix and architecture review gate |
| Proposed issues duplicate existing PR Epics | N01-N04 remain children/work items of PR01, PR03 or PR06; milestone used only for coordination |
| N05 expands current scope | Keep N05 outside PR01/PR03 and require a separate product decision |
| Evaluation environment becomes an undeclared integration | N01 remains isolated, removable, non-production and free of DEEP business credentials/data |
| Identity and session lifecycle diverge | N02 must define complete state, revocation, disable, expiry, audit and recovery matrix |
| Realtime transport changes business outcomes | N03 requires projection conformance, replay equivalence and fallback evidence |
| Match loop becomes tick authority | N04 requires signal idempotency and DEEP-created ticks/revisions only |
| Market, paper trading or execution route through Nakama | PR02/PR04/PR05 exclusions remain explicit and independently verified |
| Vendor dependency cannot be removed | PR06 requires replacement/rollback exercise and proof that DEEP truth survives removal |

## Recommended Implementation Order

No implementation is authorized. If later approved, the recommended order is:

1. **Accept architecture:** review Boundary Design, Roadmap and ADR 0005;
   reconcile PR01/PR03/PR06 ownership in Linear.
2. **Create planning structure:** create the Nakama Integration Phase milestone
   and approved N01-N04 issues; do not create N05 without product approval.
3. **N01 isolated evaluation:** qualify Nakama capabilities, topology, security,
   operational cost and complete removal without DEEP integration.
4. **N02 identity/session design and qualification:** prove the brokered
   identity lifecycle before any authenticated realtime cutover.
5. **N03 shadow realtime transport:** compare Nakama projection delivery with
   the existing Game Service stream before client dependency.
6. **N04 room/match binding and scheduling signals:** add only after N03
   reconnect/revision semantics are accepted; retain DEEP tick authority.
7. **PR03 runtime qualification:** combine accepted PR02 market inputs with the
   qualified transport and match boundaries.
8. **PR06 production-readiness acceptance:** verify security, observability,
   load, fault, recovery, backup, replacement and rollback evidence.
9. **N05 future product review:** consider multiplayer expansion only after the
   infrastructure path is accepted and separately authorized.

## Linear Writeback Recommendation

After human review, a separately authorized Linear writeback should:

1. Add links to the Boundary Design, Roadmap and ADR 0005 on PR01, PR03 and
   PR06.
2. Create the Nakama Integration Phase milestone if cross-Epic coordination is
   approved.
3. Create N01 under PR06, N02 under PR01, and N03/N04 under PR03 with the
   exclusions and planning exits above.
4. Leave PR02, PR04 and PR05 authority descriptions unchanged, adding only
   cross-reference comments if needed.
5. Keep N05 uncreated until an explicit future product decision.
6. Do not reopen, modify, reparent or reinterpret completed DLQ issues.

No Linear writeback was performed by this roadmap task.
