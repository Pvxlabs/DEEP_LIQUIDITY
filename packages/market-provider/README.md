# Market Provider Contracts

`deep-liquidity-market-provider` owns the exchange-independent market-data
contract approved in `PVX-1310 / DLQ-040`. It is a shared package because the
future Market Data Service, Game Service, and paper-trading service need the
same normalized data types without importing an exchange adapter.

## Public Contract

`MarketProvider` uses Python method names for the Linear consumer contract:

| Linear contract | Python method | Return value |
| --- | --- | --- |
| `getPrice()` | `get_price(symbol)` | `MarketRead[MarketPrice]` |
| `getFlow()` | `get_flow(symbol)` | `MarketRead[MarketFlow]` |
| `getOrderbook()` | `get_orderbook(symbol)` | `MarketRead[OrderBook]` |

It also exposes `get_ticker(symbol)`, `subscribe_trades(symbol)`, and
`subscribe_orderbook(symbol)` for the normalized ticker and stream surfaces.
Subscriptions yield immutable `MarketEvent` values. The package defines no
HTTP, WebSocket, Kafka, Redis, PostgreSQL, ClickHouse, or Game Service
integration.

Every `MarketRead` carries a provider-observed timestamp, a freshness window,
and one of these states:

- `FRESH`: data is present and within the provider's freshness window.
- `STALE`: data is present but has exceeded that window.
- `UNAVAILABLE`: data is absent and a typed `MarketDataFailure` is present.

Consumers must handle `STALE` and `UNAVAILABLE`; neither state permits a
consumer to invent a price or flow value.

## Simulation Provider

`SimulationMarketProvider` is the deterministic v1 reference implementation.
Its immutable `SimulationConfig` records the seed, scenario, timestamps, price
and volume assumptions, volatility, order-book shape, event length, and a
configuration digest for replay/debugging. It supports `TREND_UP`,
`TREND_DOWN`, `RANGE`, `BREAKOUT`, and `SHOCK` scenarios.

The provider emits ticker, trade, order-book, and scenario events through the
same normalized contract. `SimulationMarketState` and each simulation event
include the scenario, source event timestamp, provider timestamp, sequence,
and configuration digest. Same configuration plus seed produces the same
sequence. It opens no exchange connection and does not model game state,
trading, execution, scoring, or results.

```python
provider = SimulationMarketProvider(seed=12345, scenario=SimulationScenario.BREAKOUT)
state = provider.get_market_state("BTC-USDT", sequence=5)
```

## Market State Engine

`MarketStateEngine` consumes ordered, immutable ticker, trade, order-book, and
simulation scenario events and produces immutable `MARKET_STATE_UPDATED`
events. Its frozen `market-state-v1` configuration classifies each source
sequence into `trend`, `volatility`, `condition`, `regime`, `pressure`, and
`confidence`.

`MarketState` carries source and provider-received timestamps, computed
freshness, classifier version, and a deterministic ID. The v1 source window is
identified by the state end `source_sequence` plus the fixed classifier window
in its versioned configuration. It is a realtime derived projection only:
this package creates no PostgreSQL model, Redis record, ClickHouse record,
API route, WebSocket publisher, or Game Service dependency.

## Future Adapter Path

A future exchange adapter normalizes its source payload at the Market Data
Service boundary into these schemas, implements `MarketProvider`, and reports
its source failures through `MarketDataFailure`. Game and paper-trading
consumers remain dependent on this package only; they must not receive an
exchange-specific payload or credential.

## Development

```bash
cd packages/market-provider
uv sync --all-groups
uv run pytest
uv run ruff check src tests
```
