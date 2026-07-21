# Exchange Adapter Contract v1

| Field | Value |
| --- | --- |
| Package | `deep-liquidity-exchange-adapter` `0.1.0` |
| Owner | Exchange infrastructure boundary / `packages/exchange-adapter` |
| Consumers | Future Execution Engine and Exchange Gateway only |
| Compatibility | Strict immutable request/response models; capabilities and errors are additive within v1; a changed method or value semantic requires a new contract major. |

## Public Surface

`ExchangeAdapter` defines the future normalized methods `get_balance`,
`get_ticker`, `get_orderbook`, `place_order`, `cancel_order`, `get_order`, and
`get_positions`. `ExecutionProvider` is a separate abstraction visible to the
future Trading Domain. Models cover `OrderRequest`, `OrderResponse`, `Balance`,
`Position`, and the Market Provider-owned `Ticker` and `OrderBook` values.

Capabilities advertise `SPOT`, `PERPETUAL`, `ORDERBOOK`, and `TRADING` without
claiming that a venue is configured. Typed errors are `OrderRejected`,
`ExchangeUnavailable`, `RateLimited`, `InvalidRequest`, and
`AuthenticationFailed`.

## Compatibility And Ownership

This is contract-only. It contains no simulation execution provider, exchange
implementation, credentials, API-key storage, persistence, HTTP/WebSocket
client, or runtime order path. Paper Trading Service remains the only owner of
simulation execution. A future live order requires the independently owned
`Risk Engine -> Execution Engine -> Exchange Adapter` path.

Source: [Exchange Adapter README](../../packages/exchange-adapter/README.md).
