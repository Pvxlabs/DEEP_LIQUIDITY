# ADR 0002: PostgreSQL Truth and Redis Cache Projections

- Status: Accepted
- Date: 2026-07-22
- Owners: Owning business services; Ranking Service for leaderboard projections
- Related Linear issues: DLQ-042, DLQ-051, DLQ-053

## Context

The platform needs fast reads for realtime and leaderboard views while
retaining rebuildable, auditable business records. Treating a cache as the
source of truth would make cache loss, stale values, and rebuild behavior
ambiguous.

## Decision

PostgreSQL is business truth for persisted domains, including ranking snapshots
and entries. Redis is a derived cache/projection only and may be discarded and
rebuilt from authoritative PostgreSQL data. Market state is a realtime derived
contract; its future hot Redis and historical ClickHouse storage roles do not
make it a PostgreSQL `market_states` table.

## Consequences

Every cache value must carry enough identity/version information to validate it
against truth. Cache misses, malformed data, and stale generations fall back to
the authoritative store or fail closed according to the owning contract.
Rebuild operations emit auditable evidence. Persistence-role changes require an
ADR, migration impact assessment, and recovery verification.
