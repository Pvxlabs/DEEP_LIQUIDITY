# Architecture Decision Records

ADRs record accepted, durable architecture decisions. They describe why a
decision exists and its consequences; they do not replace implementation specs
or Linear acceptance criteria.

## Lifecycle

- Create an ADR before or with a change that alters a long-lived ownership,
  persistence, trust, or compatibility boundary.
- Number records sequentially as `NNNN-short-title.md`; never reuse a number.
- Set the status to `Proposed`, `Accepted`, `Superseded`, or `Deprecated`.
- A later ADR supersedes an earlier decision by linking to it; historical ADRs
  remain immutable.
- Link the ADR from its Linear issue and update affected architecture, contract,
  API, and runbook documentation in the same change.

## Current Records

- [0001 Event-driven server authority](0001-event-driven-server-authority.md)
- [0002 PostgreSQL truth and Redis cache projections](0002-postgresql-truth-redis-cache-projections.md)
- [0003 Score Engine and Ranking separation](0003-score-engine-ranking-separation.md)
- [0004 Simulation and live execution separation](0004-simulation-live-execution-separation.md)
- [0005 Nakama as replaceable game infrastructure](0005-nakama-integration-boundary.md) (Proposed)

Use [TEMPLATE.md](TEMPLATE.md) for new records.
