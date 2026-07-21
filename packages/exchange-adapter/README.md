# Exchange Adapter Contracts

`deep-liquidity-exchange-adapter` defines a contract-only infrastructure
boundary for future exchange execution. It contains no adapter implementation,
credentials, API-key model, HTTP/WebSocket client, persistence, or runtime
execution path.

## Authority Boundaries

- The Paper Trading Service is the only owner of simulated orders, executions,
  trade-ledger records, positions, and PNL. It does not implement a
  `SimulationExecutionProvider` in this package.
- Game Service never accesses an exchange adapter.
- A future real order follows `Risk Engine -> ExecutionProvider ->
  ExchangeExecutionProvider -> ExchangeAdapter`.
- Future adapter instances may normalize an external venue, but credentials and
  account binding stay in the future Exchange Gateway boundary. No contract in
  this package accepts a key, secret, passphrase, or account credential.

## Public Contracts

`ExchangeAdapter` exposes the future adapter operations:

- `get_balance(asset=None)`
- `get_ticker(symbol)`
- `get_orderbook(symbol)`
- `place_order(request)`
- `cancel_order(order_id)`
- `get_order(order_id)`
- `get_positions(symbol=None)`

`ExecutionProvider` is the separate contract visible to the Trading Domain.
It exposes balances, submission, cancellation, order lookup, and positions
only after the future Risk Engine authorizes a request.

All new values are immutable Pydantic contracts. `Ticker` and `OrderBook` are
re-exported from `deep-liquidity-market-provider`; that package remains the
sole normalized market-schema authority.

`ExchangeCapabilities` advertises `SPOT`, `PERPETUAL`, `ORDERBOOK`, and
`TRADING` without asserting that any venue is configured. Typed errors expose
a stable code and retryability: `OrderRejected`, `ExchangeUnavailable`,
`RateLimited`, `InvalidRequest`, and `AuthenticationFailed`.

## Development

```bash
cd packages/exchange-adapter
uv sync --all-groups
uv run pytest
uv run ruff check src tests
uv build
```
