import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import {
  createPaperTradingClient,
  type PaperOrder,
  type PaperPortfolio,
  type PaperTradingApiClient,
  type TradeHistoryPage,
  type VirtualAccount,
} from '../api/paper-trading-client.ts';
import { PaperTradingPanel } from '../paper-trading/PaperTradingPanel.tsx';

const ACCOUNT: VirtualAccount = {
  id: 'acc-1',
  user_id: 'user-1',
  currency: 'USDT',
  balance: '10000.00',
  available_balance: '10000.00',
  status: 'ACTIVE',
  created_at: '2026-12-24T12:00:00Z',
  updated_at: '2026-12-24T12:00:00Z',
};

const PORTFOLIO_AFTER_FILL: PaperPortfolio = {
  account: {
    ...ACCOUNT,
    balance: '7497.50',
    available_balance: '7497.50',
  },
  positions: [
    {
      id: 'pos-1',
      account_id: 'acc-1',
      symbol: 'BTC-USDT',
      quantity: '0.05',
      average_entry_price: '50000.00',
      realized_pnl: '0.00',
      unrealized_pnl: '25.00',
      updated_at: '2026-12-24T12:01:00Z',
    },
  ],
  total_realized_pnl: '0.00',
  total_unrealized_pnl: '25.00',
  equity: '10022.50',
};

const OPEN_LIMIT_ORDER: PaperOrder = {
  id: 'ord-limit-1',
  account_id: 'acc-1',
  symbol: 'ETH-USDT',
  side: 'BUY',
  order_type: 'LIMIT',
  quantity: '1',
  price: '2200.00',
  status: 'CREATED',
  created_at: '2026-12-24T12:02:00Z',
  updated_at: '2026-12-24T12:02:00Z',
};

const TRADES_PAGE: TradeHistoryPage = {
  entries: [
    {
      id: 'tr-1',
      account_id: 'acc-1',
      order_id: 'ord-mkt-1',
      execution_id: 'exe-1',
      symbol: 'BTC-USDT',
      side: 'BUY',
      quantity: '0.05',
      price: '50000.00',
      fee: '2.5000',
      realized_pnl: '0.00',
      timestamp: '2026-12-24T12:01:00Z',
    },
  ],
  next_cursor: null,
};

describe('PaperTradingPanel & ADR-0004 client', () => {
  it('initializes virtual account when portfolio returns null (404)', async () => {
    let initialized = false;
    const client: PaperTradingApiClient = {
      initializeAccount: vi.fn(async () => {
        initialized = true;
        return ACCOUNT;
      }),
      getPortfolio: vi.fn(async () =>
        initialized
          ? {
              account: ACCOUNT,
              positions: [],
              total_realized_pnl: '0.00',
              total_unrealized_pnl: '0.00',
              equity: '10000.00',
            }
          : null,
      ),
      submitOrder: vi.fn(),
      listOrders: vi.fn(async () => []),
      cancelOrder: vi.fn(),
      listTrades: vi.fn(async () => ({ entries: [], next_cursor: null })),
    };

    render(
      <PaperTradingPanel
        client={client}
        requestContext={{ accessToken: 'test-token' }}
      />,
    );

    const initButton = await screen.findByRole('button', {
      name: /INITIALIZE VIRTUAL ACCOUNT/i,
    });
    fireEvent.click(initButton);

    await waitFor(() => {
      expect(client.initializeAccount).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByTestId('paper-trading-metrics')).toHaveTextContent('10,000.00 USDT');
  });

  it('submits MARKET BUY order and renders refreshed positions and trades', async () => {
    const client: PaperTradingApiClient = {
      initializeAccount: vi.fn(),
      getPortfolio: vi.fn(async () => PORTFOLIO_AFTER_FILL),
      submitOrder: vi.fn(async (): Promise<PaperOrder> => ({
        id: 'ord-mkt-1',
        account_id: 'acc-1',
        symbol: 'BTC-USDT',
        side: 'BUY',
        order_type: 'MARKET',
        quantity: '0.05',
        price: null,
        status: 'FILLED',
        created_at: '2026-12-24T12:01:00Z',
        updated_at: '2026-12-24T12:01:00Z',
      })),
      listOrders: vi.fn(async () => [OPEN_LIMIT_ORDER]),
      cancelOrder: vi.fn(async () => ({ ...OPEN_LIMIT_ORDER, status: 'CANCELLED' })),
      listTrades: vi.fn(async () => TRADES_PAGE),
    };

    render(
      <PaperTradingPanel
        client={client}
        requestContext={{ accessToken: 'test-token' }}
        defaultSymbol="BTC-USDT"
      />,
    );

    const submitBtn = await screen.findByRole('button', { name: /SUBMIT MARKET BUY/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(client.submitOrder).toHaveBeenCalledWith(
        {
          symbol: 'BTC-USDT',
          side: 'BUY',
          order_type: 'MARKET',
          quantity: '0.05',
          price: null,
        },
        { accessToken: 'test-token' },
      );
    });

    expect(screen.getByRole('cell', { name: 'BTC-USDT' })).toBeInTheDocument();
    expect(screen.getByText('50,000.00')).toBeInTheDocument();

    // Switch to ORDERS tab and cancel the open LIMIT order
    fireEvent.click(screen.getByRole('tab', { name: /ORDERS \(1\)/i }));
    const cancelBtn = await screen.findByRole('button', { name: 'CANCEL' });
    fireEvent.click(cancelBtn);

    await waitFor(() => {
      expect(client.cancelOrder).toHaveBeenCalledWith('ord-limit-1', {
        accessToken: 'test-token',
      });
    });

    // Switch to TRADES tab and verify fill ledger
    fireEvent.click(screen.getByRole('tab', { name: /TRADES \(1\)/i }));
    expect(screen.getByText('2.5000')).toBeInTheDocument();
  });

  it('calls /api/v1/paper-trading/* endpoints with Bearer token and never /api/v1/trading/*', async () => {
    const calls: Array<{ url: string; method: string; auth: string | null }> = [];
    const fakeFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const headers = new Headers(init?.headers);
      calls.push({
        url,
        method: init?.method ?? 'GET',
        auth: headers.get('Authorization'),
      });
      if (url.endsWith('/portfolio')) {
        return new Response(null, { status: 404 });
      }
      return new Response(JSON.stringify(ACCOUNT), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      });
    }) as unknown as typeof fetch;

    const client = createPaperTradingClient('https://gateway.example', fakeFetch);
    expect(await client.getPortfolio({ accessToken: 'jwt-123' })).toBeNull();
    await client.initializeAccount({ accessToken: 'jwt-123' });

    expect(calls).toEqual([
      {
        url: 'https://gateway.example/api/v1/paper-trading/portfolio',
        method: 'GET',
        auth: 'Bearer jwt-123',
      },
      {
        url: 'https://gateway.example/api/v1/paper-trading/account',
        method: 'POST',
        auth: 'Bearer jwt-123',
      },
    ]);
    expect(calls.every((call) => !call.url.includes('/api/v1/trading'))).toBe(true);
  });
});
