import { describe, expect, it } from 'vitest';
import type { ArenaRoundSnapshot } from '../api/arena-client.ts';
import { computeFireControl } from '../arena/fire-control.ts';

function makeRound(overrides: Partial<ArenaRoundSnapshot> = {}): ArenaRoundSnapshot {
  const baseHistory = Array.from({ length: 20 }, (_, i) => ({
    price: 2000 + i * 0.02,
    open: 2000 + i * 0.02,
    high: 2001.5 + i * 0.02,
    low: 1998.5 + i * 0.02,
    close: 2000 + i * 0.02,
    flow: 0.35,
    volume: i >= 18 ? 20 : 8,
    timestamp: `2026-12-25T10:00:${String(i).padStart(2, '0')}Z`,
  }));
  return {
    round_id: 'r-1',
    round_number: 1,
    symbol: 'ETH-USDT',
    status: 'RUNNING',
    end_reason: null,
    duration_seconds: 60,
    remaining_seconds: 60,
    initial_margin: 10,
    target_profit: 10,
    balance: 10,
    equity: 10,
    unrealized_pnl: 0,
    net_pnl: 0,
    peak_pnl: 0,
    market_dimensions: {
      trend: 'UP',
      volatility: 'LOW',
      condition: 'CALM',
      regime: 'TREND',
      pressure: 'BUY',
    },
    trailing_lock_armed: false,
    trailing_peak_pnl: null,
    mark_price: 2000.4,
    flow: 0.4,
    position_side: 'FLAT',
    entry_price: null,
    position_stacks: 0,
    base_leverage: 100,
    effective_leverage: 100,
    liquidation_price: null,
    target_price: null,
    trade_count: 0,
    skills: [
      { code: 'OVERDRIVE', name: 'OVERDRIVE', hotkey: '1', description: '', status: 'READY', remaining_seconds: 0 },
      { code: 'AEGIS', name: 'AEGIS', hotkey: '2', description: '', status: 'READY', remaining_seconds: 0 },
      { code: 'FLIP', name: 'FLIP', hotkey: '3', description: '', status: 'READY', remaining_seconds: 0 },
      { code: 'LOCK', name: 'LOCK', hotkey: '4', description: '', status: 'READY', remaining_seconds: 0 },
    ],
    history: baseHistory,
    events: [],
    stats: { rounds_played: 0, wins: 0, losses: 0, win_streak: 0, cumulative_pnl: 0 },
    ...overrides,
  };
}

describe('computeFireControl', () => {
  it('locks SNIPE LONG when VWAP, 15s/1s flow, volume, and regime align above fee floor', () => {
    const fc = computeFireControl(makeRound(), 100);
    expect(fc.strikeAction).toBe('STRIKE_LONG');
    expect(fc.reticleLabel).toBe('LOCKED // LONG');
    expect(fc.score).toBeGreaterThanOrEqual(3);
    expect(fc.lamps.filter((l) => l.active).length).toBeGreaterThanOrEqual(3);
  });

  it('classifies low-volatility chop below 1.6x round-trip fee as NOISE // LOW VOL', () => {
    const narrowHistory = Array.from({ length: 20 }, (_, i) => ({
      price: 2000 + i * 0.02,
      open: 2000 + i * 0.02,
      high: 2000.1 + i * 0.02,
      low: 1999.9 + i * 0.02,
      close: 2000 + i * 0.02,
      flow: 0.35,
      volume: i >= 18 ? 20 : 8,
      timestamp: `2026-12-25T10:00:${String(i).padStart(2, '0')}Z`,
    }));
    const fc = computeFireControl(makeRound({ history: narrowHistory }), 100);
    expect(fc.vol15sBps).toBeLessThan(3.0 * 1.6);
    expect(fc.strikeAction).toBe('HOLD_FIRE');
    expect(fc.reticleLabel).toBe('NOISE // LOW VOL');
  });

  it('shows PRESSURE // READY at exactly 2/4 confluence with chargeable volatility', () => {
    const pressureHistory = Array.from({ length: 20 }, (_, i) => ({
      price: 2000,
      open: 2000,
      high: 2005,
      low: 1995,
      close: 2000,
      flow: 0.3,
      volume: 10,
      timestamp: `2026-12-25T10:00:${String(i).padStart(2, '0')}Z`,
    }));
    const fc = computeFireControl(
      makeRound({ history: pressureHistory, mark_price: 2000.5, flow: 0.3 }),
      100,
    );
    expect(fc.score).toBe(2);
    expect(fc.reticleLabel).toBe('PRESSURE // READY');
    expect(fc.strikeAction).toBe('WAIT');
  });

  it('signals HOLD_FIRE during flat balanced chop', () => {
    const chopHistory = Array.from({ length: 15 }, (_, i) => ({
      price: 2000,
      open: 2000,
      high: 2000.05,
      low: 1999.95,
      close: 2000,
      flow: i % 2 === 0 ? 0.04 : -0.04,
      volume: 5,
      timestamp: `2026-12-25T10:00:${String(i).padStart(2, '0')}Z`,
    }));
    const fc = computeFireControl(makeRound({ history: chopHistory, flow: 0.02, mark_price: 2000 }), 100);
    expect(fc.strikeAction).toBe('HOLD_FIRE');
    expect(fc.reticleLabel).toBe('NOISE // LOW VOL');
  });

  it('emits TAKE_PROFIT lock alert at >= +25% margin and CUT_LOSS alert at <= -35% margin', () => {
    const tp = computeFireControl(
      makeRound({ position_side: 'LONG', unrealized_pnl: 2.8, initial_margin: 10 }),
      100,
    );
    expect(tp.exitAlert?.type).toBe('TAKE_PROFIT');
    expect(tp.exitAlert?.recommendLock).toBe(true);
    expect(tp.exitAlert?.label).toBe('LOCK PROFIT [4]');

    const sl = computeFireControl(
      makeRound({ position_side: 'LONG', unrealized_pnl: -3.6, initial_margin: 10 }),
      100,
    );
    expect(sl.exitAlert?.type).toBe('CUT_LOSS');
    expect(sl.exitAlert?.label).toBe('CUT LOSS [X]');
  });
});
