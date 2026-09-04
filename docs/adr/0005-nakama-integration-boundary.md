# ADR 0005: Nakama as Replaceable Game Infrastructure

- Status: Proposed
- Date: 2026-08-05
- Owners: Architecture, Auth Service, API Gateway, and Game Service
- Related Linear issues: `PVX-1329`, `PVX-1331`

## Context

DEEP//LIQUIDITY Development Edition established canonical identity, game,
market, ranking, tournament, paper-trading, replay, audit, and future execution
boundaries. Production Readiness requires scalable realtime transport,
connection lifecycle, room infrastructure, reconnection, scheduling, and
multi-instance behavior without transferring business authority.

Nakama is being evaluated as a replaceable infrastructure provider for sockets,
presence, rooms, matchmaking, multiplayer transport, and optional social
capabilities. A durable decision is required before any integration because
Nakama also offers authentication, storage, authoritative match loops, and
leaderboards that could conflict with accepted DEEP ownership and truth.

This ADR records an architecture boundary only. It does not authorize Nakama
installation, code, deployment, traffic, new gameplay, or Linear changes.

## Decision

Nakama may be used only as replaceable infrastructure behind DEEP-owned adapter
contracts.

1. **Identity:** Auth Service remains canonical owner of `deep_user_id`,
   credentials, DEEP JWTs, refresh-token rotation, revocation, account
   lifecycle, and player profiles. A future `NakamaSessionBroker` may exchange
   an authenticated DEEP identity for a separately scoped Nakama session and
   maintain a `deep_user_id <-> nakama_user_id` binding. Nakama Auth does not
   replace DEEP Auth.
2. **Realtime:** Nakama may own socket connections, delivery, presence, and
   room transport. Game Service remains owner of projections, events, revision
   ordering, authorization, and business effects. Nakama delivery
   acknowledgement is not a committed gameplay result.
3. **Game sessions:** Nakama Match owns room allocation, membership, and
   connection state. DEEP Game Session owns lifecycle, battle state, tick,
   score, replay, audit, and terminal results. Match and session identifiers are
   related only through adapter-owned operational bindings.
4. **Tick authority:** Nakama Match Loop may emit a non-authoritative scheduling
   signal. DEEP Tick Engine remains the only creator of tick number, timestamp,
   revision, state transition, immutable events, Boss evaluation, and audit.
5. **Data:** Nakama and DEEP use separate data ownership domains, credentials,
   migrations, backup, and recovery. Nakama must not write DEEP business tables,
   and DEEP services must not query Nakama internal tables. No shared business
   tables or cross-domain foreign keys are permitted.
6. **Adapter layer:** Candidate interfaces are `NakamaSessionBroker`,
   `NakamaRealtimeAdapter`, `NakamaMatchAdapter`, and
   `NakamaPresenceAdapter` under a future `packages/nakama-adapter/` boundary.
   No implementation is created by this ADR.
7. **Roadmap:** Identity/session-broker, trust, edge, revocation, and service
   identity concerns belong to `PVX-1329`. Realtime transport, room bindings,
   scheduling signals, reconnection, backpressure, recovery, and multi-instance
   runtime concerns belong to `PVX-1331`. New matchmaking rules, Arena modes,
   spectator features, tournament lobbies, and social products require separate
   future product decisions.
8. **Compatibility:** Completed Development Edition issues, including existing
   Auth, Game Session, Tick Engine, and realtime boundaries, remain unchanged.
   Future integration wraps them and must prove equivalent authority, replay,
   ordering, recovery, and rollback behavior.

The detailed responsibility matrix, diagrams, risks, and staged migration gates
are defined in
[DEEP//LIQUIDITY + Nakama Integration Boundary v1.0](../DEEP_LIQUIDITY_Nakama_Integration_Boundary_v1.0.md).
The proposed sequencing, Linear ownership, planning issues, dependency graph,
and readiness gates are defined in
[DEEP//LIQUIDITY Nakama Integration Roadmap v1.0](../DEEP_LIQUIDITY_Nakama_Integration_Roadmap_v1.0.md).

## Consequences

Positive consequences:

- DEEP may use mature connection, presence, room, matchmaking, and multiplayer
  infrastructure without giving up business ownership.
- Domain services remain testable and replaceable independently of Nakama.
- Existing replay, score, audit, trading, and recovery semantics remain the
  acceptance authority.
- A Nakama outage or later removal need not delete or rewrite DEEP truth.

Costs and risks:

- The platform must operate and reconcile two session concepts: DEEP identity
  sessions and Nakama infrastructure sessions.
- Identity binding, revocation propagation, reconnect, projection ordering,
  backpressure, observability, and failure isolation require explicit contracts
  and production evidence.
- Nakama match callbacks can introduce duplicate, delayed, or reordered
  scheduling signals; DEEP must reject or idempotently absorb them.
- Separate database ownership, access control, backup, and recovery increase
  operational complexity.
- Realtime cutover requires a staged rollback path and conformance comparison
  with the existing Game Service projection stream.

Before this ADR can become Accepted, the owning Production Readiness decision
must confirm the PR01/PR03 split, identity/session lifecycle, external realtime
edge, adapter contracts, data isolation, security controls, migration evidence,
rollback gates, PR06 qualification ownership, and the proposed roadmap issue
structure.

## Rejected Alternatives

### Fork Nakama And Make It The Core Backend

Rejected because it creates upgrade burden, authority conflicts, business
coupling, difficult upstream adoption, and a permanent migration dependency.

### Replace DEEP Auth With Nakama Auth

Rejected because canonical user identity, credentials, JWTs, refresh sessions,
revocation, and account lifecycle already belong to Auth Service.

### Make Nakama Match Loop The Game Authority

Rejected because Nakama in-memory match state and callback ticks cannot replace
DEEP transactional revisions, immutable events, replay provenance, score
evidence, audit, or deterministic recovery.

### Share Nakama And DEEP Business Tables

Rejected because cross-owner writes bypass service ownership, migration
governance, least privilege, auditability, backup, and recovery contracts.

### Couple Domain Services Directly To The Nakama SDK

Rejected because direct SDK types and identifiers would prevent infrastructure
replacement and leak transport concerns into business domains.
