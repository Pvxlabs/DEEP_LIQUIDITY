import { describe, expect, it } from 'vitest';
import {
  computeSmartMoneyConcepts,
  DEFAULT_SMC_CONFIG,
  LUXALGO_ORIGINAL_SMC_CONFIG,
  MONO_BULLISH,
  MONO_BEARISH,
  type SmcInputBar,
} from '../arena/smart-money-concepts.ts';

function buildWaveBars(count = 160): SmcInputBar[] {
  const bars: SmcInputBar[] = [];
  let prevClose = 1500;
  const baseMs = Date.parse('2026-12-23T00:00:00Z');
  for (let i = 0; i < count; i++) {
    // Multi-frequency wave with trend upward so BOS, CHoCH, OB, FVG, Swings, and Zones all trigger
    const wave = Math.sin(i * 0.22) * 3.2 + Math.sin(i * 0.07) * 5.5 + i * 0.045;
    let close = Number((1500 + wave).toFixed(2));
    // Inject clean impulsive bullish FVG around bar 142
    if (i === 141) close = prevClose + 2.8;
    if (i === 142) close = prevClose + 1.4;
    const open = prevClose;
    const high = i === 140 ? Math.max(open, close) + 0.05 : Math.max(open, close) + 0.35;
    const low = i === 142 ? Math.min(open, close) - 0.02 : Math.min(open, close) - 0.35;
    bars.push({
      open,
      high,
      low,
      close,
      timestamp: new Date(baseMs + i * 1000).toISOString(),
    });
    prevClose = close;
  }
  return bars;
}

describe('Smart Money Concepts [LuxAlgo] engine', () => {
  it('computes Internal/Swing BOS & CHoCH, Order Blocks, FVG, Trailing Swings, MTF & Premium/Discount Zones', () => {
    const bars = buildWaveBars(180);
    const res = computeSmartMoneyConcepts(bars, {
      ...DEFAULT_SMC_CONFIG,
      swingsLength: 12,
      equalHighsLowsThreshold: 0.45,
      showTrend: true,
    });

    expect(res.structures.length).toBeGreaterThan(0);
    expect(res.structures.some((s) => s.internal)).toBe(true);
    expect(res.structures.some((s) => !s.internal)).toBe(true);
    expect(res.swingPoints.length).toBeGreaterThan(0);
    expect(res.internalOrderBlocks.length + res.swingOrderBlocks.length).toBeGreaterThan(0);
    expect(res.fairValueGaps.length).toBeGreaterThan(0);
    expect(res.trailingSwings.length).toBe(2);
    expect(res.premiumDiscountZones.map((z) => z.kind)).toEqual(['Premium', 'Equilibrium', 'Discount']);
    expect(res.mtfLevels.map((m) => m.tag)).toContain('P1MH');
    expect(res.mtfLevels.map((m) => m.tag)).toContain('P1ML');
    expect(res.candleColors.every((c) => c !== null)).toBe(true);
  });

  it('respects Present mode and Monochrome style accurately', () => {
    const bars = buildWaveBars(180);
    const res = computeSmartMoneyConcepts(bars, {
      ...LUXALGO_ORIGINAL_SMC_CONFIG,
      mode: 'Present',
      style: 'Monochrome',
      swingsLength: 12,
      showSwings: true,
      showPremiumDiscountZones: true,
    });

    // Present mode caps structure lines to at most 4 (1 per call site: ibull, ibear, sbull, sbear)
    expect(res.structures.length).toBeLessThanOrEqual(4);
    expect(res.swingPoints.length).toBeLessThanOrEqual(1);
    for (const s of res.structures) {
      expect([MONO_BULLISH, MONO_BEARISH]).toContain(s.color);
    }
    const prem = res.premiumDiscountZones.find((z) => z.kind === 'Premium');
    const disc = res.premiumDiscountZones.find((z) => z.kind === 'Discount');
    expect(prem?.color).toBe(MONO_BEARISH);
    expect(disc?.color).toBe(MONO_BULLISH);
  });
});
