import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ArenaApiError, type ArenaApiClient, type ArenaRoundSnapshot } from '../api/arena-client.ts';
import { PerpetualArena } from '../arena/PerpetualArena.tsx';
import { describeSystemError } from '../components/SystemErrorModal.tsx';

function makeSnapshot(overrides: Partial<ArenaRoundSnapshot> = {}): ArenaRoundSnapshot {
  return {
    round_id: 'round-error-1',
    round_number: 1,
    symbol: 'ETH-USDT',
    status: 'RUNNING',
    end_reason: null,
    initial_margin: 10,
    target_profit: 10,
    base_leverage: 100,
    effective_leverage: 100,
    duration_seconds: 60,
    remaining_seconds: 55,
    balance: 10,
    unrealized_pnl: 0,
    equity: 10,
    net_pnl: 0,
    peak_pnl: 0,
    trade_count: 0,
    position_side: 'FLAT',
    entry_price: null,
    liquidation_price: null,
    target_price: null,
    mark_price: 2500,
    flow: 0.1,
    market_dimensions: {
      trend: 'UP',
      volatility: 'LOW',
      condition: 'NORMAL',
      regime: 'RANGE',
      pressure: 'LOW',
    },
    trailing_lock_armed: false,
    trailing_peak_pnl: null,
    skills: [],
    history: [{ price: 2500, flow: 0.1, timestamp: '2026-12-26T00:00:01Z' }],
    events: [],
    stats: {
      rounds_played: 0,
      wins: 0,
      losses: 0,
      win_streak: 0,
      cumulative_pnl: 0,
    },
    ...overrides,
  };
}

describe('PerpetualArena error modal', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders Failed to fetch as a centered modal with readable reason and no inline red bar', async () => {
    const startRound = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));
    const client = {
      baseUrl: '',
      startRound,
      getRound: vi.fn(),
      submitAction: vi.fn(),
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
      />,
    );

    const dialog = await screen.findByRole('dialog', { name: /CONNECTION LOST/i });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog.querySelector('.sniped-error-backdrop')).toBeNull();
    expect(dialog.className).toContain('sniped-error-backdrop');
    expect(screen.getByText('无法连接到交易网关，可能是服务正在重启或网络瞬断。')).toBeTruthy();
    expect(dialog.querySelector('.sniped-error-raw-row code')?.textContent).toBe('Failed to fetch');

    // Top document-flow error banner is gone; main workspace remains the only flow child after topbar.
    expect(document.querySelector('.transport-error')).toBeNull();
    expect(document.querySelector('.arena-shell > .arena-workspace')).not.toBeNull();
    const shell = document.querySelector('.arena-shell') as HTMLElement;
    const flowChildren = Array.from(shell.children).filter(
      (el) => !el.classList.contains('sniped-error-backdrop'),
    );
    expect(flowChildren.map((el) => el.className)).toEqual(['arena-topbar', 'arena-workspace']);
  });

  it('resets and refreshes by reinitializing the round when clicking 重置刷新', async () => {
    const startRound = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(makeSnapshot({ round_id: 'round-recovered', round_number: 2 }));
    const client = {
      baseUrl: '',
      startRound,
      getRound: vi.fn().mockResolvedValue(makeSnapshot()),
      submitAction: vi.fn(),
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
      />,
    );

    const dialog = await screen.findByRole('dialog', { name: /CONNECTION LOST/i });
    expect(startRound).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /重置刷新/ }));

    await waitFor(() => {
      expect(startRound).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /CONNECTION LOST/i })).toBeNull();
    });
    expect(dialog.isConnected).toBe(false);
    expect(
      await screen.findByLabelText(/ETH-USDT perpetual 1s live candlestick chart/i),
    ).toBeTruthy();
  });

  it('supports Esc and 关闭 to dismiss the modal without clearing the underlying arena layout', async () => {
    const client = {
      baseUrl: '',
      startRound: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
      getRound: vi.fn(),
      submitAction: vi.fn(),
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
      />,
    );

    await screen.findByRole('dialog', { name: /CONNECTION LOST/i });
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /CONNECTION LOST/i })).toBeNull();
    });
    expect(document.querySelector('.arena-shell > .arena-workspace')).not.toBeNull();
  });

  it('classifies auth and gateway failures with clear explanations', () => {
    const unauthorized = describeSystemError({ message: 'Unauthorized', status: 401 });
    expect(unauthorized.kind).toBe('auth');
    expect(unauthorized.title).toBe('SESSION EXPIRED');
    expect(unauthorized.description).toContain('登录或鉴权会话已过期');

    const forbidden = describeSystemError(new ArenaApiError(403, 'Forbidden'));
    expect(forbidden.kind).toBe('auth');
    expect(forbidden.description).toContain('登录或鉴权会话已过期');
    expect(forbidden.raw).toBe('Forbidden');

    const gateway = describeSystemError({ message: 'Arena API failed with status 502.', status: 502 });
    expect(gateway.kind).toBe('gateway');
    expect(gateway.title).toBe('GATEWAY ERROR');
    expect(gateway.description).toContain('网关服务响应异常');
    expect(gateway.raw).toBe('Arena API failed with status 502.');
  });
});
