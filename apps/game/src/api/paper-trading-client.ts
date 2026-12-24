import type { AuthenticatedRequestContext } from './game-client.ts';

export type PaperOrderSide = 'BUY' | 'SELL';
export type PaperOrderType = 'MARKET' | 'LIMIT';

export interface VirtualAccount {
  readonly id: string;
  readonly user_id: string;
  readonly currency: string;
  readonly balance: string;
  readonly available_balance: string;
  readonly status: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PaperOrder {
  readonly id: string;
  readonly account_id: string;
  readonly symbol: string;
  readonly side: PaperOrderSide;
  readonly order_type: PaperOrderType;
  readonly quantity: string;
  readonly price: string | null;
  readonly status: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PaperPosition {
  readonly id: string;
  readonly account_id: string;
  readonly symbol: string;
  readonly quantity: string;
  readonly average_entry_price: string;
  readonly realized_pnl: string;
  readonly unrealized_pnl: string;
  readonly updated_at: string;
}

export interface PaperPortfolio {
  readonly account: VirtualAccount;
  readonly positions: readonly PaperPosition[];
  readonly total_realized_pnl: string;
  readonly total_unrealized_pnl: string;
  readonly equity: string;
}

export interface TradeLedgerEntry {
  readonly id: string;
  readonly account_id: string;
  readonly order_id: string;
  readonly execution_id: string;
  readonly symbol: string;
  readonly side: PaperOrderSide;
  readonly quantity: string;
  readonly price: string;
  readonly fee: string;
  readonly realized_pnl: string;
  readonly timestamp: string;
}

export interface TradeHistoryPage {
  readonly entries: readonly TradeLedgerEntry[];
  readonly next_cursor: string | null;
}

export interface SubmitPaperOrderRequest {
  readonly symbol: string;
  readonly side: PaperOrderSide;
  readonly order_type: PaperOrderType;
  readonly quantity: string;
  readonly price?: string | null;
}

export interface PaperTradingApiClient {
  initializeAccount(context: AuthenticatedRequestContext): Promise<VirtualAccount>;
  getPortfolio(context: AuthenticatedRequestContext): Promise<PaperPortfolio | null>;
  submitOrder(
    request: SubmitPaperOrderRequest,
    context: AuthenticatedRequestContext,
  ): Promise<PaperOrder>;
  listOrders(
    context: AuthenticatedRequestContext,
    limit?: number,
  ): Promise<readonly PaperOrder[]>;
  cancelOrder(orderId: string, context: AuthenticatedRequestContext): Promise<PaperOrder>;
  listTrades(
    context: AuthenticatedRequestContext,
    limit?: number,
  ): Promise<TradeHistoryPage>;
}

const PAPER_TRADING_PREFIX = '/api/v1/paper-trading';

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === 'string' && payload.detail.trim().length > 0) {
      return payload.detail;
    }
    if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      const first = payload.detail[0] as { msg?: unknown };
      if (typeof first.msg === 'string') {
        return first.msg;
      }
    }
  } catch {
    // Fallback to HTTP status text.
  }
  return `Paper trading request failed (${response.status}).`;
}

export function createPaperTradingClient(
  apiBaseUrl: string,
  fetchImpl: typeof fetch = fetch,
): PaperTradingApiClient {
  const baseUrl = apiBaseUrl.replace(/\/$/, '');

  const buildHeaders = (context: AuthenticatedRequestContext, hasBody: boolean): HeadersInit => {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${context.accessToken}`,
    };
    if (hasBody) {
      headers['Content-Type'] = 'application/json';
    }
    return headers;
  };

  return {
    async initializeAccount(context) {
      const response = await fetchImpl(`${baseUrl}${PAPER_TRADING_PREFIX}/account`, {
        method: 'POST',
        headers: buildHeaders(context, false),
      });
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as VirtualAccount;
    },

    async getPortfolio(context) {
      const response = await fetchImpl(`${baseUrl}${PAPER_TRADING_PREFIX}/portfolio`, {
        method: 'GET',
        headers: buildHeaders(context, false),
      });
      if (response.status === 404) {
        return null;
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as PaperPortfolio;
    },

    async submitOrder(request, context) {
      const body: Record<string, unknown> = {
        symbol: request.symbol.trim().toUpperCase(),
        side: request.side,
        order_type: request.order_type,
        quantity: request.quantity.trim(),
      };
      if (request.order_type === 'LIMIT' && request.price !== undefined && request.price !== null) {
        body.price = request.price.trim();
      }
      const response = await fetchImpl(`${baseUrl}${PAPER_TRADING_PREFIX}/orders`, {
        method: 'POST',
        headers: buildHeaders(context, true),
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as PaperOrder;
    },

    async listOrders(context, limit = 25) {
      const response = await fetchImpl(
        `${baseUrl}${PAPER_TRADING_PREFIX}/orders?limit=${encodeURIComponent(String(limit))}`,
        {
          method: 'GET',
          headers: buildHeaders(context, false),
        },
      );
      if (response.status === 404) {
        return [];
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as PaperOrder[];
    },

    async cancelOrder(orderId, context) {
      const response = await fetchImpl(
        `${baseUrl}${PAPER_TRADING_PREFIX}/orders/${encodeURIComponent(orderId)}/cancel`,
        {
          method: 'POST',
          headers: buildHeaders(context, false),
        },
      );
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as PaperOrder;
    },

    async listTrades(context, limit = 25) {
      const response = await fetchImpl(
        `${baseUrl}${PAPER_TRADING_PREFIX}/trades?limit=${encodeURIComponent(String(limit))}`,
        {
          method: 'GET',
          headers: buildHeaders(context, false),
        },
      );
      if (response.status === 404) {
        return { entries: [], next_cursor: null };
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as TradeHistoryPage;
    },
  };
}
