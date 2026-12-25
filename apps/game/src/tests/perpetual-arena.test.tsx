import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ArenaApiError, type ArenaApiClient, type ArenaRoundSnapshot } from '../api/arena-client.ts';
import { PerpetualArena } from '../arena/PerpetualArena.tsx';

function makeSnapshot(overrides: Partial<ArenaRoundSnapshot> = {}): ArenaRoundSnapshot {
  return {
    round_id: 'round-1',
    round_number: 1,
    symbol: 'ETH-USDT',
    status: 'RUNNING',
    end_reason: null,
    initial_margin: 10,
    target_profit: 10,
    base_leverage: 100,
    effective_leverage: 100,
    duration_seconds: 60,
    remaining_seconds: 58.4,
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
    mark_price: 2500.5,
    flow: 0.25,
    market_dimensions: {
      trend: 'UP',
      volatility: 'MEDIUM',
      condition: 'NORMAL',
      regime: 'TREND',
      pressure: 'LOW',
    },
    trailing_lock_armed: false,
    trailing_peak_pnl: null,
    skills: [
      {
        code: 'OVERDRIVE',
        name: 'OVERDRIVE // 100x',
        hotkey: '1',
        description: '10s 2x asymmetric upside +12s hold (no downside amp)',
        status: 'READY',
        remaining_seconds: 0,
      },
      {
        code: 'AEGIS',
        name: 'AEGIS // BUNKER',
        hotkey: '2',
        description: '8s liquidation immunity + 65% drawdown shield (+6s grace)',
        status: 'READY',
        remaining_seconds: 0,
      },
      {
        code: 'FLIP',
        name: 'FLIP // PIVOT',
        hotkey: '3',
        description: 'Zero-slippage stop-&-reverse with 1.2x counter notional',
        status: 'READY',
        remaining_seconds: 0,
      },
      {
        code: 'LOCK',
        name: 'LOCK // RATCHET',
        hotkey: '4',
        description: 'Instant 45% profit floor + tight dynamic ratchet trail',
        status: 'READY',
        remaining_seconds: 0,
      },
    ],
    history: [
      { price: 2499.0, flow: 0.1, timestamp: '2026-12-24T00:00:01Z' },
      { price: 2500.5, flow: 0.25, timestamp: '2026-12-24T00:00:02Z' },
    ],
    events: [
      {
        id: 'ev-1',
        timestamp: '2026-12-24T00:00:02Z',
        message: 'ROUND #1 LIVE · $10.00 MARGIN · 50x',
        tone: 'info',
      },
    ],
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

describe('PerpetualArena', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('starts a 60s 10 USDT 50x round, executes LONG and OVERDRIVE, and starts next round on WIN', async () => {
    const startRound = vi
      .fn()
      .mockResolvedValueOnce(makeSnapshot())
      .mockResolvedValueOnce(makeSnapshot({ round_id: 'round-2', round_number: 2 }));
    const getRound = vi.fn().mockResolvedValue(makeSnapshot());
    const submitAction = vi
      .fn()
      .mockResolvedValueOnce(
        makeSnapshot({
          position_side: 'LONG',
          entry_price: 2500.5,
          liquidation_price: 2450.49,
          target_price: 2550.51,
          trade_count: 1,
        }),
      )
      .mockResolvedValueOnce(
        makeSnapshot({
          status: 'WIN',
          end_reason: 'TARGET_HIT',
          equity: 20,
          net_pnl: 10,
          balance: 20,
          effective_leverage: 100,
          stats: {
            rounds_played: 1,
            wins: 1,
            losses: 0,
            win_streak: 1,
            cumulative_pnl: 10,
          },
        }),
      );

    const client = {
      baseUrl: '',
      startRound,
      getRound,
      submitAction,
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(startRound).toHaveBeenCalledWith('ETH-USDT', 'tok-test', { initialMargin: 10, baseLeverage: 100 });
    });

    const longBtn = await screen.findByRole('button', { name: /LONG/i });
    fireEvent.click(longBtn);
    await waitFor(() => {
      expect(submitAction).toHaveBeenCalledWith('round-1', 'LONG', 'tok-test');
    });

    expect(document.querySelector('.arena-rail .arena-session-panel')).not.toBeNull();
    expect(document.querySelector('.arena-footer')).toBeNull();

    const overdriveBtn = screen.getByRole('button', { name: /OVERDRIVE/i });
    fireEvent.click(overdriveBtn);
    await waitFor(() => {
      expect(submitAction).toHaveBeenCalledWith('round-1', 'OVERDRIVE', 'tok-test');
    });

    const nextButtons = await screen.findAllByRole('button', { name: /^NEXT ROUND$/i });
    expect(nextButtons.length).toBeGreaterThan(0);
    expect(document.querySelector('.arena-settle-quip')?.textContent?.length).toBeGreaterThan(10);
    fireEvent.click(nextButtons[0]);
    await waitFor(() => {
      expect(startRound).toHaveBeenCalledTimes(2);
    });
  });

  it('renders AGENT console popover, mints dl_ak_ key, and highlights S1/S2 actor badges', async () => {
    const policy = {
      policy_version: 3,
      updated_at: '2026-12-25T13:00:00Z',
      updated_by: 'S2 · GEMINI',
      note: 'Bullish internal BOS + discount OB',
      mode: 'DUAL' as const,
      paused: false,
      symbol: 'ETH-USDT',
      initial_margin: 10 as const,
      base_leverage: 100 as const,
      directional_bias: 'LONG_ONLY' as const,
      microfm_threshold: 0.65,
      min_fire_score: 2,
      smc_zone_gate: 'DISCOUNT_PREMIUM' as const,
      max_vol_bps: 35,
      combo_max_stacks: 2,
      tp_roe_pct: 40,
      sl_roe_pct: -30,
      aegis_roe_pct: -55,
      lock_arm_roe_pct: 25,
      overdrive_on_bos: true,
      flip_on_choch: false,
      auto_next_round: true,
    };
    const snap = makeSnapshot({
      events: [
        {
          id: 'ev-s2',
          timestamp: '2026-12-25T13:00:01Z',
          message: '[S2 · GEMINI] POLICY v3 -> directional_bias=LONG_ONLY',
          tone: 'warning',
        },
        {
          id: 'ev-s1',
          timestamp: '2026-12-25T13:00:02Z',
          message: '[S1 · MICROFM 82%] SNIPED LONG 100x @ $2,500.50 · CVD impulse',
          tone: 'up',
        },
      ],
    });
    const getActiveRound = vi.fn().mockResolvedValue({ round: snap, policy });
    const issueAgentKey = vi.fn().mockResolvedValue({
      api_key: 'dl_ak_test_token_123',
      label: 'ARENA_DUAL_AGENT',
      expires_at: '2027-01-24T00:00:00Z',
      scope: 'arena:agent',
    });
    const updateAgentPolicy = vi.fn().mockResolvedValue({ ...policy, paused: true, policy_version: 4 });

    const client = {
      baseUrl: '',
      startRound: vi.fn().mockResolvedValue(snap),
      getRound: vi.fn().mockResolvedValue(snap),
      getActiveRound,
      submitAction: vi.fn().mockResolvedValue(snap),
      issueAgentKey,
      updateAgentPolicy,
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
      />,
    );

    expect(await screen.findByText('S2 · GEMINI')).toBeTruthy();
    expect(screen.getByText('S1 · MICROFM 82%')).toBeTruthy();
    // Topbar no longer renders the AGENT // v3 pill button
    expect(screen.queryByRole('button', { name: /AGENT \/\//i })).toBeNull();

    // Open Settings via hamburger MENU and select AI Agent & MCP tab
    fireEvent.click(screen.getByRole('button', { name: /Open settings menu/i }));
    fireEvent.click(await screen.findByRole('tab', { name: /AI Agent & MCP/i }));
    const mintBtn = await screen.findByRole('button', { name: /MINT 30D KEY|ROTATE KEY/i });
    fireEvent.click(mintBtn);
    await waitFor(() => {
      expect(issueAgentKey).toHaveBeenCalled();
    });
    expect((screen.getByLabelText('Remote MCP URL') as HTMLInputElement).value).toContain(
      '/api/v1/arena/mcp?api_key=dl_ak_test_token_123',
    );
  });

  it('opens fixed-frame Settings modal directly from topbar hamburger MENU button, configures tabs without intermediate dropdown, and triggers Sign Out', async () => {
    window.localStorage.removeItem('sniped_exchange_api_v1');
    const snap = makeSnapshot();
    const onLogout = vi.fn();
    const client = {
      baseUrl: '',
      startRound: vi.fn().mockResolvedValue(snap),
      getRound: vi.fn().mockResolvedValue(snap),
      submitAction: vi.fn().mockResolvedValue(snap),
    } as unknown as ArenaApiClient;

    render(
      <PerpetualArena
        client={client}
        accessToken="tok-test"
        userEmail="tinzlive@gmail.com"
        symbol="ETH-USDT"
        onUnauthorized={vi.fn()}
        onLogout={onLogout}
      />,
    );

    const menuTrigger = await screen.findByRole('button', { name: /Open settings menu/i });
    expect(menuTrigger.textContent).toBe('MENU');
    expect(menuTrigger.querySelector('.sniped-hamburger-icon')).toBeTruthy();
    expect(screen.queryByRole('menu')).toBeNull();
    // SMC CFG button is moved off the main chart into Settings
    expect(screen.queryByTestId('smc-config-btn')).toBeNull();

    // Clicking hamburger MENU directly opens full Settings dialog
    fireEvent.click(menuTrigger);
    const dialog = await screen.findByRole('dialog', { name: /SNIPED Settings/i });
    const shell = dialog.querySelector('.sniped-settings-shell');
    expect(shell).toBeTruthy();

    // Switch across all 4 tabs inside the same persistent fixed-size shell
    fireEvent.click(screen.getByRole('tab', { name: /Exchange API/i }));
    expect(dialog.querySelector('.sniped-settings-shell')).toBe(shell);
    const apiKeyInput = await screen.findByPlaceholderText(/bg_\.\.\. \(BITGET\)/i);
    fireEvent.change(apiKeyInput, { target: { value: 'bg_local_test_key' } });
    fireEvent.click(screen.getByRole('button', { name: /SAVE LOCAL CONFIG/i }));
    expect(window.localStorage.getItem('sniped_exchange_api_v1')).toContain('bg_local_test_key');

    fireEvent.click(screen.getByRole('tab', { name: /Smart Money \(SMC\)/i }));
    expect(dialog.querySelector('.sniped-settings-shell')).toBe(shell);
    expect(screen.getByTestId('smc-config-pane')).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: /AI Agent & MCP/i }));
    expect(dialog.querySelector('.sniped-settings-shell')).toBe(shell);

    fireEvent.click(screen.getByRole('tab', { name: /Preferences/i }));
    expect(dialog.querySelector('.sniped-settings-shell')).toBe(shell);

    // Return to Account tab and trigger Sign Out
    fireEvent.click(screen.getByRole('tab', { name: /Account/i }));
    fireEvent.click(screen.getByRole('button', { name: /^SIGN OUT$/i }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it('retries round bootstrap after 401 token refresh without restarting an already-loaded round', async () => {
    const snap = makeSnapshot({ round_id: 'round-recovered', round_number: 7 });
    const policy = {
      mode: 'MANUAL' as const,
      paused: false,
      policy_version: 1,
      directional_bias: 'NEUTRAL' as const,
      leverage_cap: 100 as const,
      min_signal_score: 2,
      smc_zone_gate: 'OFF' as const,
      max_vol_bps: 35,
      combo_max_stacks: 2,
      tp_roe_pct: 40,
      sl_roe_pct: -30,
      aegis_roe_pct: -55,
      lock_arm_roe_pct: 25,
      overdrive_on_bos: true,
      flip_on_choch: false,
      auto_next_round: true,
    };
    const onUnauthorized = vi.fn();
    const getActiveRound = vi
      .fn()
      .mockRejectedValueOnce(new ArenaApiError(401, 'Unauthorized'))
      .mockResolvedValue({ round: snap, policy });
    const startRound = vi.fn().mockResolvedValue(snap);

    const client = {
      baseUrl: '',
      startRound,
      getRound: vi.fn().mockResolvedValue(snap),
      getActiveRound,
      submitAction: vi.fn().mockResolvedValue(snap),
    } as unknown as ArenaApiClient;

    const { rerender } = render(
      <PerpetualArena
        client={client}
        accessToken="tok-expired"
        symbol="ETH-USDT"
        onUnauthorized={onUnauthorized}
      />,
    );

    await waitFor(() => {
      expect(onUnauthorized).toHaveBeenCalledTimes(1);
    });
    expect(startRound).not.toHaveBeenCalled();

    // Token refreshes from expired -> fresh while round is still null: must re-bootstrap
    rerender(
      <PerpetualArena
        client={client}
        accessToken="tok-fresh"
        symbol="ETH-USDT"
        onUnauthorized={onUnauthorized}
      />,
    );

    await waitFor(() => {
      expect(getActiveRound).toHaveBeenCalledWith('tok-fresh', false);
    });
    expect(await screen.findByText(/ROUND #1 LIVE/i)).toBeTruthy();

    // Routine token rotation while round is already loaded must not restart the round
    const callsAfterLoad = getActiveRound.mock.calls.length;
    rerender(
      <PerpetualArena
        client={client}
        accessToken="tok-fresh-2"
        symbol="ETH-USDT"
        onUnauthorized={onUnauthorized}
      />,
    );
    expect(startRound).not.toHaveBeenCalled();
    expect(getActiveRound.mock.calls.length).toBe(callsAfterLoad);
  });
});
