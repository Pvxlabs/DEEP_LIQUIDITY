import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { ArenaRoundSnapshot } from '../api/arena-client.ts';
import { OpenMarketChart } from '../arena/OpenMarketChart.tsx';

function makeSnapshot(count = 200): ArenaRoundSnapshot {
  const history = Array.from({ length: count }, (_, idx) => {
    const base = 2400 + idx;
    return {
      price: base,
      open: base - 0.5,
      high: base + 1,
      low: base - 1,
      close: base,
      flow: idx % 2 === 0 ? 0.2 : -0.2,
      volume: 10 + (idx % 5),
      timestamp: new Date(Date.UTC(2026, 11, 25, 10, 0, idx)).toISOString(),
    };
  });
  return {
    round_id: 'round-chart-1',
    round_number: 1,
    symbol: 'ETH-USDT',
    status: 'RUNNING',
    end_reason: null,
    initial_margin: 10,
    target_profit: 10,
    base_leverage: 100,
    effective_leverage: 100,
    duration_seconds: 60,
    remaining_seconds: 50,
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
    mark_price: history[history.length - 1].close,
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
    history,
    events: [],
    stats: {
      rounds_played: 0,
      wins: 0,
      losses: 0,
      win_streak: 0,
      cumulative_pnl: 0,
    },
  } as ArenaRoundSnapshot;
}

function renderChart(count = 200, timeframe: '1s' | '1m' = '1s') {
  return render(
    <OpenMarketChart
      round={makeSnapshot(count)}
      laserShot={null}
      hitCallouts={[]}
      timeframe={timeframe}
    />,
  );
}

describe('OpenMarketChart interactions', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('zooms with wheel, shows LIVE button, and returns live when clicked', () => {
    renderChart(300);
    const plot = screen.getByTestId('arena-plot-area');
    expect(plot.getAttribute('data-viewport-mode')).toBe('live');
    expect(plot.getAttribute('data-visible-count')).toBe('60.00');

    fireEvent.wheel(plot, { deltaY: -100, clientX: 450 });
    expect(plot.getAttribute('data-viewport-mode')).toBe('manual');
    expect(Number(plot.getAttribute('data-visible-count'))).toBeLessThan(60);
    const liveBtn = screen.getByTestId('chart-live-btn');
    expect(liveBtn.textContent).toContain('LIVE');

    fireEvent.click(liveBtn);
    expect(plot.getAttribute('data-viewport-mode')).toBe('live');
    expect(plot.getAttribute('data-visible-count')).toBe('60.00');
    expect(screen.queryByTestId('chart-live-btn')).toBeNull();
  });

  it('pans by dragging, keeps manual mode, and double click resets live view', () => {
    renderChart(300);
    const plot = screen.getByTestId('arena-plot-area');
    const liveLeft = Number(plot.getAttribute('data-left-edge'));

    fireEvent.mouseDown(plot, { button: 0, clientX: 400 });
    fireEvent.mouseMove(window, { clientX: 520 });
    fireEvent.mouseUp(window);
    expect(plot.getAttribute('data-viewport-mode')).toBe('manual');
    expect(Number(plot.getAttribute('data-left-edge'))).toBeLessThan(liveLeft);
    expect(screen.getByTestId('chart-live-btn')).toBeTruthy();

    fireEvent.doubleClick(plot);
    expect(plot.getAttribute('data-viewport-mode')).toBe('live');
    expect(Number(plot.getAttribute('data-left-edge'))).toBeCloseTo(liveLeft, 2);
  });

  it('zooms y-axis by dragging price axis and auto-fits on double click', () => {
    renderChart(120);
    const axis = screen.getByTestId('chart-price-axis');
    expect(axis.getAttribute('data-y-zoom')).toBe('1.000');

    fireEvent.mouseDown(axis, { button: 0, clientY: 100 });
    fireEvent.mouseMove(window, { clientY: 180 });
    fireEvent.mouseUp(window);
    expect(Number(axis.getAttribute('data-y-zoom'))).not.toBeCloseTo(1, 3);

    fireEvent.doubleClick(axis);
    expect(axis.getAttribute('data-y-zoom')).toBe('1.000');
  });

  it('shows crosshair labels and linked OHLC on hover, restoring latest on leave', () => {
    renderChart(200);
    const plot = screen.getByTestId('arena-plot-area');
    const legend = document.querySelector('.om-legend-ohlc');
    expect(legend?.textContent).toContain('2,599.00');

    fireEvent.mouseMove(plot, { clientX: 300, clientY: 220 });
    expect(screen.getByTestId('chart-crosshair')).toBeTruthy();
    expect(screen.getByTestId('chart-crosshair-price')).toBeTruthy();
    expect(screen.getByTestId('chart-crosshair-time')).toBeTruthy();
    expect(legend?.textContent).not.toContain('2,599.00');

    fireEvent.mouseLeave(plot);
    expect(screen.queryByTestId('chart-crosshair')).toBeNull();
    expect(legend?.textContent).toContain('2,599.00');
  });

  it('renders timeframe in the axis corner and avoids left blank on short history', () => {
    renderChart(2, '1m');
    expect(document.querySelector('.om-axis-corner')?.textContent).toBe('1m');
    expect(screen.getByTestId('arena-plot-area').getAttribute('data-left-edge')).toBe('0.000');
    cleanup();
    renderChart(2, '1s');
    expect(document.querySelector('.om-axis-corner')?.textContent).toBe('1s');
  });
});
