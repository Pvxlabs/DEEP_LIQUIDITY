# ADR 0003: Score Engine and Ranking Separation

- Status: Accepted
- Date: 2026-07-22
- Owners: Game Service for Score Engine; Ranking Service for aggregation and leaderboard persistence
- Related Linear issues: DLQ-024, DLQ-050, DLQ-051, DLQ-053

## Context

Gameplay quality rules and leaderboard aggregation evolve independently.
Combining them would let ranking persistence redefine game scoring and make
score provenance difficult to audit.

## Decision

Score Engine owns deterministic component calculation and emits versioned
`SessionScore` values from verified immutable events. Ranking consumes only a
completed result plus a `VerifiedSessionScore` carrying `total_score`,
`score_engine_version`, UTC result membership time, and provenance digest.
Ranking aggregates scores by its own explicit rule version and persists output;
it does not calculate score weights or components.

## Consequences

Score and ranking versions are both retained in snapshots and audit records.
Changing score weights does not silently change ranking aggregation rules;
changing aggregation does not rewrite score inputs. Contract tests must reject
client score input, mixed score-engine versions, invalid result provenance, and
non-canonical ranking periods.
