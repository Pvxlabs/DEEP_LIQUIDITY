import { describe, expect, it } from 'vitest';
import {
  evaluateCustomIndicator,
  evaluateFormula,
  validateFormula,
  type CustomIndicatorSpec,
  type IndicatorCandle,
} from '../arena/custom-indicators.ts';

function makeCandles(count: number): IndicatorCandle[] {
  const out: IndicatorCandle[] = [];
  for (let i = 0; i < count; i++) {
    const c = 1500 + i * 0.5 + Math.sin(i * 0.4) * 1.2;
    out.push({
      open: c - 0.2,
      high: c + 0.6,
      low: c - 0.6,
      close: c,
      volume: 10 + (i % 5),
      flow: i % 2 === 0 ? 0.3 : -0.2,
    });
  }
  return out;
}

describe('custom-indicators', () => {
  it('computes EMA, SMA, BBANDS, and DONCHIAN overlays cleanly', () => {
    const candles = makeCandles(40);
    const specs: CustomIndicatorSpec[] = [
      { id: 'e9', kind: 'EMA', period: 9, color: '#38bdf8', enabled: true },
      { id: 's10', kind: 'SMA', period: 10, color: '#f472b6', enabled: true },
      { id: 'bb20', kind: 'BBANDS', period: 20, mult: 2.0, color: '#a78bfa', enabled: true },
      { id: 'don15', kind: 'DONCHIAN', period: 15, color: '#f5b942', enabled: true },
    ];
    for (const spec of specs) {
      const ev = evaluateCustomIndicator(spec, candles, 10);
      expect(ev.mid.length).toBe(30);
      expect(ev.latestMid).not.toBeNull();
      expect(ev.isPriceScale).toBe(true);
      if (spec.kind === 'BBANDS' || spec.kind === 'DONCHIAN') {
        expect(ev.upper?.length).toBe(30);
        expect(ev.lower?.length).toBe(30);
        const hi = ev.upper?.[29] ?? 0;
        const lo = ev.lower?.[29] ?? 0;
        expect(hi).toBeGreaterThan(lo);
      }
    }
  });

  it('parses and evaluates price-scale and oscillator formulas safely without eval', () => {
    const candles = makeCandles(50);

    const priceSpec: CustomIndicatorSpec = {
      id: 'fx-keltner',
      kind: 'FORMULA',
      period: 14,
      name: 'Keltner Hi',
      formula: 'ema(hlc3, 14) + 1.5 * stdev(close, 20)',
      color: '#38bdf8',
      enabled: true,
    };
    const evPrice = evaluateCustomIndicator(priceSpec, candles, 10);
    expect(evPrice.error).toBeUndefined();
    expect(evPrice.isPriceScale).toBe(true);
    expect(evPrice.latestMid).not.toBeNull();
    expect(evPrice.latestMid!).toBeGreaterThan(1500);

    const oscSpec: CustomIndicatorSpec = {
      id: 'fx-spread',
      kind: 'FORMULA',
      period: 14,
      name: 'Spread bp',
      formula: '(ema(close, 9) - ema(close, 21)) / close * 10000',
      color: '#c6ff2e',
      enabled: true,
    };
    const evOsc = evaluateCustomIndicator(oscSpec, candles, 10);
    expect(evOsc.error).toBeUndefined();
    expect(evOsc.isPriceScale).toBe(false);
    expect(evOsc.latestMid).not.toBeNull();

    const rsiRes = evaluateFormula('rsi(close, 14)', candles);
    expect(rsiRes.ok).toBe(true);
    if (rsiRes.ok) {
      const latestRsi = rsiRes.series[rsiRes.series.length - 1];
      expect(latestRsi).not.toBeNull();
      expect(latestRsi!).toBeGreaterThanOrEqual(0);
      expect(latestRsi!).toBeLessThanOrEqual(100);
    }
  });

  it('rejects invalid syntax, unknown variables, and unknown functions cleanly', () => {
    expect(validateFormula('')).toEqual({ ok: false, error: 'Formula cannot be empty' });
    const badFn = validateFormula('eval(close)');
    expect(badFn.ok).toBe(false);
    const badVar = validateFormula('window + close');
    expect(badVar.ok).toBe(false);
    const badParen = validateFormula('(ema(close, 9) + 1');
    expect(badParen.ok).toBe(false);
  });
});
