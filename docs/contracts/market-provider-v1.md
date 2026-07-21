# Market Provider Contract v1

| Field | Value |
| --- | --- |
| Package | `deep-liquidity-market-provider` `0.1.0` |
| Schema versions | `market-event-v1`, `market-state-v1` |
| Owner | Market Data domain / `packages/market-provider` |
| Consumers | Future Market Data Service, Game Service, Paper Trading Service, and Exchange Adapter boundary |
| Compatibility | Additive immutable schemas only within v1; consumers must handle `FRESH`, `STALE`, and `UNAVAILABLE`; breaking changes require a new schema major. |

## Public Surface

`MarketProvider` defines normalized reads for price, flow, ticker, and
order-book data plus immutable trade/order-book subscriptions. `Ticker`,
`Trade`, `OrderBook`, `MarketRead`, and `MarketEvent` are strict immutable
Pydantic values. Symbols are normalized uppercase identifiers; timestamps are
UTC-aware; event sequences begin at one and event identity is explicit.

`MarketStateEngine` folds ordered normalized inputs into immutable
`MARKET_STATE_UPDATED` outputs. Its `trend`, `volatility`, `condition`,
`regime`, `pressure`, confidence, source sequence, timestamps, freshness, and
classifier version are deterministic from versioned inputs.

`SimulationMarketProvider` is the v1 reference implementation. It is seed
and configuration deterministic and supports `TREND_UP`, `TREND_DOWN`,
`RANGE`, `BREAKOUT`, and `SHOCK`. It does not create game state, trading
execution, score, or results.

## Compatibility And Ownership

No consumer may invent missing market values, accept exchange-specific payloads,
or use stale/unavailable data as fresh. The contract package contains no HTTP,
WebSocket, Kafka, Redis, PostgreSQL, ClickHouse, or exchange connection.
Future providers normalize at the Market Data boundary and must pass the shared
contract verification before use.

Source: [Market Provider README](../../packages/market-provider/README.md).
