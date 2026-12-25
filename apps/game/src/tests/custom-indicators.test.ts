import { describe, expect, it } from 'vitest';

import {
  evaluateCustomIndicator,
  formatCustomIndicatorLabel,
  type CustomIndicatorSpec,
  type IndicatorCandle,
} from '../arena/custom-indicators.ts';

function makeCandles(closes: number[]): IndicatorCandle[] {
  return closes.map((c) => ({ open: c, high: c + 1, low: c - 1, close: c }));
}

describe('custom-indicators', () => {
  it('computes SMA, EMA, BBANDS, and DONCHIAN accurately', () => {
    const candles = makeCandles([100, 102, 104, 106, 108, 110]);

    const smaSpec: CustomIndicatorSpec = { id: 's1', kind: 'SMA', period: 3, color: '#38bdf8', enabled: true };
    const smaRes = evaluateCustomIndicator(smaSpec, candles, 0);
    expect(smaRes.mid[0]).toBeNull();
    expect(smaRes.mid[2]).toBeCloseTo(102, 5);
    expect(smaRes.latestMid).toBeCloseTo(108, 5);

    const emaSpec: CustomIndicatorSpec = { id: 'e1', kind: 'EMA', period: 3, color: '#f472b6', enabled: true };
    const emaRes = evaluateCustomIndicator(emaSpec, candles, 0);
    expect(emaRes.latestMid).toBeGreaterThan(106);

    const bbSpec: CustomIndicatorSpec = { id: 'b1', kind: 'BBANDS', period: 4, mult: 2.0, color: '#a78bfa', enabled: true };
    const bbRes = evaluateCustomIndicator(bbSpec, candles, 0);
    expect(bbRes.upper?.[5]).toBeGreaterThan(bbRes.mid[5]!);
    expect(bbRes.lower?.[5]).toBeLessThan(bbRes.mid[5]!);
    expect(formatCustomIndicatorLabel(bbSpec)).toBe('BB 4 (2σ)');

    const donSpec: CustomIndicatorSpec = { id: 'd1', kind: 'DONCHIAN', period: 3, color: '#2dd4bf', enabled: true };
    const donRes = evaluateCustomIndicator(donSpec, candles, 0);
    expect(donRes.upper?.[5]).toBe(111);
    expect(donRes.lower?.[5]).toBe(105);
  });
});
