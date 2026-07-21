# ADR 0001: Event-Driven Server Authority

- Status: Accepted
- Date: 2026-07-22
- Owners: Game Service and each immutable-event producer
- Related Linear issues: DLQ-021 through DLQ-027, DLQ-080

## Context

Game state, score, achievements, ranking input, and replay must be resistant
to client manipulation and reproducible from recorded server facts. Clients
need responsive projections but cannot be trusted as the source of HP, damage,
score, or terminal results.

## Decision

Server services create immutable events with explicit identity, UTC timestamps,
and authoritative order/revision where their domain requires it. Game Service
owns battle state and terminal results; Score Engine consumes verified events;
Replay reconstructs derived state without creating gameplay truth. The React
client receives projections and submits intent only.

## Consequences

Producers must retain ordering, provenance, and version semantics. Consumers
must reject duplicate, missing, stale, or unordered inputs according to their
contract. Changes to an event schema require contract documentation, replay or
determinism coverage where applicable, and a compatibility decision. This adds
persistence and test discipline but prevents client-side truth from entering
gameplay or scoring.
