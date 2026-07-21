# DEEP//LIQUIDITY Ranking Contract

`deep-liquidity-ranking-contract` defines the deterministic, server-owned
aggregation contract between Score Engine and the Ranking Service.

## Ownership

The Ranking Service owns this package. Score Engine supplies verified game
score outputs; Ranking consumes them and never recalculates score components
or accepts client-derived values.

## Public API

- `VerifiedSessionScore` represents one completed `GameResultEvent` and its
  verified `SessionScore` contribution.
- `RankingPeriod` provides UTC daily, ISO-week, and explicit season periods.
- `aggregate_ranking` creates deterministic eligible user aggregates,
  ordering, and a source digest.

The output is intentionally not persisted here. DLQ-051 owns PostgreSQL
snapshots, Redis cache derivation, rebuilds, and ranking audit events. DLQ-053
owns the public leaderboard read API.

## Compatibility

The package is immutable and versioned through `RankingRules.version`. A
consumer must select one explicit Score Engine version per computation.

## Development

```bash
cd packages/ranking-contract
uv run pytest
uv run ruff check .
uv build
```
