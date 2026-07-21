# Contract Registry

This registry describes shared code contracts that cross domain boundaries.
Package releases and wire/event schema versions are independent: a package may
contain multiple stable schema versions, and a schema change still requires
consumer compatibility review.

| Contract | Current package version | Owner | Consumers | Record |
| --- | --- | --- | --- | --- |
| Market Provider | `0.1.0` | Market Data domain | Future Market Data Service, Game Service, Paper Trading Service, Exchange Adapter | [Market Provider v1](market-provider-v1.md) |
| Ranking Contract | `0.1.0` | Ranking Service | Score Engine producer boundary, Ranking Service persistence/read boundary | [Ranking Contract v1](ranking-contract-v1.md) |
| Exchange Adapter | `0.1.0` | Exchange infrastructure boundary | Future Execution Engine and Exchange Gateway only | [Exchange Adapter v1](exchange-adapter-v1.md) |

## Registry Rules

- Contract owners approve changes, maintain the record, and preserve a stable
  migration path for every declared consumer.
- Consumers may depend on public exports only. They must not import another
  service's internal models or implementation modules.
- Every contract change includes validated models, deterministic tests, and
  rejection coverage for invalid values. Event changes additionally preserve
  identity, ordering/revision, timestamp, and provenance semantics.
- Breaking changes require a new major/schema version, a compatibility window
  or migration plan, and explicit consumer sign-off in the Linear issue.
- Deprecated versions remain documented until every declared consumer is
  migrated and the deprecation/removal is accepted.

The detailed governance rules are in [Documentation Governance v1.0](../DOCUMENTATION_GOVERNANCE_v1.0.md).
