# Paper Trading Service

Paper Trading Service owns simulated account truth. DLQ-060 creates the
server-owned virtual account foundation only: one `USDT` account per user,
initialized with `10000.00000000` available units and an explicit lifecycle.
It is separate from Auth, Game, Ranking, exchange-account, and live-fund
boundaries.

## Order Simulation

DLQ-061 adds exchange-neutral, server-only simulated orders. A validated
`OrderIntent` becomes a `CREATED` order, then uses one immutable normalized
`MarketEvent[Ticker]` to become `SUBMITTED`, `FILLED`, or remain waiting for a
limit trigger. Market orders fill immediately at the captured ticker price;
limit buys trigger at or below their limit and limit sells at or above it.

The v1 execution policy is `paper-execution-v1`: full fills only, a fixed
`0.10%` fee, cash reservation for limit buys, and position-quantity reservation
for limit sells. The service persists immutable executions with captured market
event identity, sequence, timestamp, provenance, and policy version. It
updates virtual cash from server-validated fills only. Portfolio projection and
PNL accounting are applied after the immutable ledger record is created.

There is deliberately no public paper-order route. API Specification v1.0's
`/api/v1/trading/order` is reserved for the future live-trading Risk Engine,
Execution Engine, and Exchange Adapter flow. Paper Trading does not create
exchange connectivity, leverage, liquidation, funding, strategies, game state,
or real-fund capability.

## Trade History

DLQ-062 records one immutable `trade_ledger_entries` row for every immutable
`Execution`, in the same database transaction that fills the order and updates
the position. The ledger captures the source order, execution, account, fill
economics, fee currency, per-fill realized PNL, timestamp, and a SHA-256 digest
of canonical order, execution-policy, and market-input provenance. PostgreSQL
rejects ledger updates and deletes.

Internal consumers query history only through an account-scoped
`InternalTradeHistoryContext`. Reads can filter by symbol, UTC time range, and
side, and use opaque keyset cursors ordered by `timestamp DESC, id DESC`.
There is no public paper-trade history route in this scope. `TRADE_EXECUTED`
and `TRADE_RECORDED` are immutable audit events emitted alongside each ledger
record. This remains a simulated-only history boundary; no exchange sync,
analytics dashboard, strategy, or live-trading capability is included.

## Portfolio And PNL

DLQ-063 makes `positions` a mutable portfolio projection consumed from immutable
trade ledger entries. Positions retain `available_quantity` for validated limit
order reservations, and record quantity, weighted `average_entry_price`,
`mark_price`, realized PNL, unrealized PNL, and the latest accepted market
sequence. A buy increases the weighted average; a sell verifies the immutable
ledger PNL as `(fill_price - average_entry_price) * quantity - fee` before
reducing the position. Unrealized PNL is
`quantity * (mark_price - average_entry_price)`.

`portfolio_snapshots` are append-only account projections created after each
applied ledger entry or accepted normalized ticker. They calculate
`equity = balance + aggregate unrealized PNL` and carry source-event identity
for idempotent consumption. Only normalized `MarketEvent[Ticker]` values mark
positions; stale sequences are rejected. Portfolio writes immutable
`POSITION_UPDATED`, `PNL_UPDATED`, and `PORTFOLIO_SNAPSHOT_CREATED` audit
evidence, but creates no order, execution, market data, public API, leverage,
margin, funding, liquidation, strategy, exchange, or live-fund capability.

## Lifecycle

```text
ACTIVE -> LOCKED -> CLOSED
   |         |
   +-------> CLOSED
LOCKED -> ACTIVE
```

`CLOSED` is terminal. Lifecycle changes are internal service operations;
clients cannot supply balances, available balance, currency, or account state.
Every account creation writes an immutable `VIRTUAL_ACCOUNT_CREATED` audit
record in the same PostgreSQL transaction.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_paper_trading_service.main:app --reload --port 8005
```

```bash
curl http://127.0.0.1:8005/health
uv run pytest
uv run ruff check src tests
```

Run shared database migrations from the repository root:

```bash
uv --directory packages/backend-foundation run alembic upgrade head
```
