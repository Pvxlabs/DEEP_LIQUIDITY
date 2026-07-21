# Ranking Contract v1

| Field | Value |
| --- | --- |
| Package | `deep-liquidity-ranking-contract` `0.1.0` |
| Rule version | `ranking_aggregation_v1` |
| Owner | Ranking Service / `packages/ranking-contract` |
| Consumers | Score Engine producer boundary and Ranking Service persistence/read boundary |
| Compatibility | One explicit Score Engine version per computation; source provenance must be retained; changes to aggregation semantics require a new rule version. |

## Public Surface

`VerifiedSessionScore` is the sole input to ranking aggregation. It binds a
completed immutable game result event to a server-produced total score,
`score_engine_version`, UTC membership timestamp, and `provenance_digest`.
Client scores, MarketState projections, and paper-trading values are not valid
ranking inputs.

`RankingPeriod` defines UTC daily, ISO weekly, and explicit season windows.
`RankingRules` declares the version and ten-session minimum. `aggregate_ranking`
returns a deterministic `RankingComputation` containing a source digest and
stable entries sorted by total score descending, best score descending, games
played ascending, then user identity ascending.

## Compatibility And Ownership

The package performs no persistence. Ranking Service persists the resulting
snapshots and entries as PostgreSQL truth and may derive Redis cache data from
them. Score Engine remains responsible for all score weights and components;
Ranking must not redefine them.

Source: [Ranking Contract README](../../packages/ranking-contract/README.md).
