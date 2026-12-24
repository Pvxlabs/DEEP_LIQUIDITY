import { type FormEvent, useCallback, useEffect, useState } from 'react';

import type { AuthenticatedRequestContext } from '../api/game-client.ts';
import type {
  PaperOrder,
  PaperOrderSide,
  PaperOrderType,
  PaperPortfolio,
  PaperTradingApiClient,
  TradeLedgerEntry,
} from '../api/paper-trading-client.ts';

const PAPER_SYMBOLS = ['BTC-USDT', 'ETH-USDT', 'SOL-USDT'] as const;

type PanelTab = 'positions' | 'orders' | 'trades';

export interface PaperTradingPanelProps {
  readonly client: PaperTradingApiClient;
  readonly requestContext: AuthenticatedRequestContext;
  readonly defaultSymbol?: string;
  readonly onClose?: () => void;
}

function formatDecimal(raw: string, decimals = 2): string {
  const numeric = Number(raw);
  if (!Number.isFinite(numeric)) {
    return raw;
  }
  return numeric.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function formatQuantity(raw: string): string {
  const numeric = Number(raw);
  if (!Number.isFinite(numeric)) {
    return raw;
  }
  return numeric.toLocaleString('en-US', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 6,
  });
}

function pnlToneClass(raw: string): string {
  const numeric = Number(raw);
  if (!Number.isFinite(numeric) || numeric === 0) {
    return 'dl-pt-neutral';
  }
  return numeric > 0 ? 'dl-pt-positive' : 'dl-pt-negative';
}

function isCancellableOrder(status: string): boolean {
  return status === 'CREATED' || status === 'OPEN' || status === 'PARTIALLY_FILLED';
}

export function PaperTradingPanel({
  client,
  requestContext,
  defaultSymbol = 'BTC-USDT',
  onClose,
}: PaperTradingPanelProps) {
  const [portfolio, setPortfolio] = useState<PaperPortfolio | null>(null);
  const [orders, setOrders] = useState<readonly PaperOrder[]>([]);
  const [trades, setTrades] = useState<readonly TradeLedgerEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [cancellingOrderId, setCancellingOrderId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<PanelTab>('positions');

  const [symbol, setSymbol] = useState<string>(defaultSymbol);
  const [side, setSide] = useState<PaperOrderSide>('BUY');
  const [orderType, setOrderType] = useState<PaperOrderType>('MARKET');
  const [quantity, setQuantity] = useState<string>('0.05');
  const [limitPrice, setLimitPrice] = useState<string>('');

  const refreshState = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const nextPortfolio = await client.getPortfolio(requestContext);
      setPortfolio(nextPortfolio);
      if (nextPortfolio === null) {
        setOrders([]);
        setTrades([]);
        return;
      }
      const [nextOrders, nextTrades] = await Promise.all([
        client.listOrders(requestContext, 25),
        client.listTrades(requestContext, 25),
      ]);
      setOrders(nextOrders);
      setTrades(nextTrades.entries);
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : 'Failed to load paper trading state.',
      );
    } finally {
      setLoading(false);
    }
  }, [client, requestContext]);

  useEffect(() => {
    void refreshState();
  }, [refreshState]);

  const handleInitializeAccount = async () => {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await client.initializeAccount(requestContext);
      setStatusMessage('Virtual account initialized (10,000.00 USDT).');
      await refreshState();
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : 'Failed to initialize virtual account.',
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitOrder = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await client.submitOrder(
        {
          symbol,
          side,
          order_type: orderType,
          quantity,
          price: orderType === 'LIMIT' ? limitPrice : null,
        },
        requestContext,
      );
      setStatusMessage(
        `${created.order_type} ${created.side} ${formatQuantity(created.quantity)} ${created.symbol} → ${created.status}`,
      );
      await refreshState();
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Order submission failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    setCancellingOrderId(orderId);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const cancelled = await client.cancelOrder(orderId, requestContext);
      setStatusMessage(`Order ${cancelled.symbol} ${cancelled.side} cancelled.`);
      await refreshState();
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to cancel order.');
    } finally {
      setCancellingOrderId(null);
    }
  };

  return (
    <section
      className="dl-pt-panel"
      data-testid="paper-trading-panel"
      aria-label="Paper Trading Terminal"
    >
      <header className="dl-pt-header">
        <div>
          <p className="dl-pt-eyebrow">ADR-0004 // /api/v1/paper-trading</p>
          <h2 className="dl-pt-title">PAPER TRADING TERMINAL</h2>
        </div>
        <div className="dl-pt-header-actions">
          <button
            type="button"
            className="dl-btn-ghost"
            onClick={() => void refreshState()}
            disabled={loading || submitting}
          >
            {loading ? 'SYNCING...' : 'REFRESH'}
          </button>
          {onClose !== undefined && (
            <button type="button" className="dl-btn-ghost" onClick={onClose}>
              CLOSE
            </button>
          )}
        </div>
      </header>

      {errorMessage !== null && (
        <p className="dl-error" role="alert">
          {errorMessage}
        </p>
      )}
      {statusMessage !== null && (
        <p className="dl-pt-status" role="status">
          {statusMessage}
        </p>
      )}

      {loading && portfolio === null ? (
        <p className="dl-pt-muted">Syncing server-authoritative portfolio...</p>
      ) : portfolio === null ? (
        <div className="dl-pt-empty-account">
          <p>No server-owned virtual account found for your profile.</p>
          <button
            type="button"
            className="dl-btn-primary"
            disabled={submitting}
            onClick={() => void handleInitializeAccount()}
          >
            {submitting ? 'INITIALIZING...' : 'INITIALIZE VIRTUAL ACCOUNT (10,000 USDT)'}
          </button>
        </div>
      ) : (
        <>
          <div className="dl-pt-metrics" data-testid="paper-trading-metrics">
            <div className="dl-pt-metric">
              <span>EQUITY</span>
              <strong>
                {formatDecimal(portfolio.equity)} {portfolio.account.currency}
              </strong>
            </div>
            <div className="dl-pt-metric">
              <span>BALANCE</span>
              <strong>{formatDecimal(portfolio.account.balance)}</strong>
            </div>
            <div className="dl-pt-metric">
              <span>AVAILABLE</span>
              <strong>{formatDecimal(portfolio.account.available_balance)}</strong>
            </div>
            <div className="dl-pt-metric">
              <span>REALIZED PNL</span>
              <strong className={pnlToneClass(portfolio.total_realized_pnl)}>
                {formatDecimal(portfolio.total_realized_pnl)}
              </strong>
            </div>
            <div className="dl-pt-metric">
              <span>UNREALIZED PNL</span>
              <strong className={pnlToneClass(portfolio.total_unrealized_pnl)}>
                {formatDecimal(portfolio.total_unrealized_pnl)}
              </strong>
            </div>
          </div>

          <form className="dl-pt-ticket" onSubmit={handleSubmitOrder} aria-label="Paper Order Ticket">
            <label className="dl-field">
              <span>SYMBOL</span>
              <select
                aria-label="Symbol"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
              >
                {PAPER_SYMBOLS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>

            <div className="dl-field">
              <span>SIDE</span>
              <div className="dl-pt-segmented">
                <button
                  type="button"
                  className={side === 'BUY' ? 'dl-pt-seg active-buy' : 'dl-pt-seg'}
                  onClick={() => setSide('BUY')}
                >
                  BUY
                </button>
                <button
                  type="button"
                  className={side === 'SELL' ? 'dl-pt-seg active-sell' : 'dl-pt-seg'}
                  onClick={() => setSide('SELL')}
                >
                  SELL
                </button>
              </div>
            </div>

            <div className="dl-field">
              <span>TYPE</span>
              <div className="dl-pt-segmented">
                <button
                  type="button"
                  className={orderType === 'MARKET' ? 'dl-pt-seg active' : 'dl-pt-seg'}
                  onClick={() => setOrderType('MARKET')}
                >
                  MARKET
                </button>
                <button
                  type="button"
                  className={orderType === 'LIMIT' ? 'dl-pt-seg active' : 'dl-pt-seg'}
                  onClick={() => setOrderType('LIMIT')}
                >
                  LIMIT
                </button>
              </div>
            </div>

            <label className="dl-field">
              <span>QUANTITY</span>
              <input
                aria-label="Quantity"
                type="text"
                inputMode="decimal"
                required
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                placeholder="0.05"
              />
            </label>

            {orderType === 'LIMIT' && (
              <label className="dl-field">
                <span>LIMIT PRICE</span>
                <input
                  aria-label="Limit Price"
                  type="text"
                  inputMode="decimal"
                  required
                  value={limitPrice}
                  onChange={(e) => setLimitPrice(e.target.value)}
                  placeholder="50000"
                />
              </label>
            )}

            <div className="dl-pt-submit-wrap">
              <button type="submit" className="dl-btn-primary" disabled={submitting}>
                {submitting ? 'EXECUTING...' : `SUBMIT ${orderType} ${side}`}
              </button>
            </div>
          </form>

          <div className="dl-pt-tabs" role="tablist" aria-label="Paper Trading Views">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'positions'}
              className={activeTab === 'positions' ? 'dl-tab active' : 'dl-tab'}
              onClick={() => setActiveTab('positions')}
            >
              POSITIONS ({portfolio.positions.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'orders'}
              className={activeTab === 'orders' ? 'dl-tab active' : 'dl-tab'}
              onClick={() => setActiveTab('orders')}
            >
              ORDERS ({orders.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'trades'}
              className={activeTab === 'trades' ? 'dl-tab active' : 'dl-tab'}
              onClick={() => setActiveTab('trades')}
            >
              TRADES ({trades.length})
            </button>
          </div>

          <div className="dl-pt-table-wrap">
            {activeTab === 'positions' &&
              (portfolio.positions.length === 0 ? (
                <p className="dl-pt-muted">No open virtual positions.</p>
              ) : (
                <table className="dl-pt-table">
                  <thead>
                    <tr>
                      <th>SYMBOL</th>
                      <th>QTY</th>
                      <th>AVG ENTRY</th>
                      <th>REALIZED</th>
                      <th>UNREALIZED</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.positions.map((pos) => (
                      <tr key={pos.id}>
                        <td>{pos.symbol}</td>
                        <td>{formatQuantity(pos.quantity)}</td>
                        <td>{formatDecimal(pos.average_entry_price)}</td>
                        <td className={pnlToneClass(pos.realized_pnl)}>
                          {formatDecimal(pos.realized_pnl)}
                        </td>
                        <td className={pnlToneClass(pos.unrealized_pnl)}>
                          {formatDecimal(pos.unrealized_pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ))}

            {activeTab === 'orders' &&
              (orders.length === 0 ? (
                <p className="dl-pt-muted">No simulated orders yet.</p>
              ) : (
                <table className="dl-pt-table">
                  <thead>
                    <tr>
                      <th>SYMBOL</th>
                      <th>SIDE</th>
                      <th>TYPE</th>
                      <th>QTY</th>
                      <th>PRICE</th>
                      <th>STATUS</th>
                      <th>ACTION</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((order) => (
                      <tr key={order.id}>
                        <td>{order.symbol}</td>
                        <td className={order.side === 'BUY' ? 'dl-pt-positive' : 'dl-pt-negative'}>
                          {order.side}
                        </td>
                        <td>{order.order_type}</td>
                        <td>{formatQuantity(order.quantity)}</td>
                        <td>{order.price !== null ? formatDecimal(order.price) : 'MKT'}</td>
                        <td>{order.status}</td>
                        <td>
                          {isCancellableOrder(order.status) ? (
                            <button
                              type="button"
                              className="dl-btn-ghost dl-pt-cancel-btn"
                              disabled={cancellingOrderId === order.id}
                              onClick={() => void handleCancelOrder(order.id)}
                            >
                              {cancellingOrderId === order.id ? '...' : 'CANCEL'}
                            </button>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ))}

            {activeTab === 'trades' &&
              (trades.length === 0 ? (
                <p className="dl-pt-muted">No executed trades recorded.</p>
              ) : (
                <table className="dl-pt-table">
                  <thead>
                    <tr>
                      <th>SYMBOL</th>
                      <th>SIDE</th>
                      <th>QTY</th>
                      <th>PRICE</th>
                      <th>FEE</th>
                      <th>REALIZED PNL</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trades.map((trade) => (
                      <tr key={trade.id}>
                        <td>{trade.symbol}</td>
                        <td className={trade.side === 'BUY' ? 'dl-pt-positive' : 'dl-pt-negative'}>
                          {trade.side}
                        </td>
                        <td>{formatQuantity(trade.quantity)}</td>
                        <td>{formatDecimal(trade.price)}</td>
                        <td>{formatDecimal(trade.fee, 4)}</td>
                        <td className={pnlToneClass(trade.realized_pnl)}>
                          {formatDecimal(trade.realized_pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ))}
          </div>
        </>
      )}
    </section>
  );
}
