import { describe, expect, it } from 'vitest';

import {
  DEFAULT_VISIBLE_BARS,
  MAX_VISIBLE_BARS,
  MIN_VISIBLE_BARS,
  clampYAxisZoom,
  computeEffectiveViewport,
  createLiveChartViewport,
  panChartViewportBy,
  panChartViewportTo,
  resetLiveChartViewport,
  zoomChartViewport,
} from '../arena/chart-viewport.ts';

describe('chart viewport state machine', () => {
  it('adapts short histories to fill width without a left gutter', () => {
    const live = createLiveChartViewport();
    const short = computeEffectiveViewport(live, 2);
    expect(short.mode).toBe('live');
    expect(short.leftEdge).toBe(0);
    expect(short.rightEdge).toBeGreaterThanOrEqual(2);
    expect(short.visibleCount).toBeLessThanOrEqual(3);

    const full = computeEffectiveViewport(live, 300);
    expect(full.visibleCount).toBe(DEFAULT_VISIBLE_BARS);
    expect(full.rightEdge - full.leftEdge).toBe(DEFAULT_VISIBLE_BARS);
    expect(full.leftEdge).toBeGreaterThan(0);
  });

  it('zooms around the cursor anchor time and clamps visible count', () => {
    const live = createLiveChartViewport(60);
    const before = computeEffectiveViewport(live, 1000);
    const anchorFraction = 0.4;
    const anchorIndex = before.leftEdge + anchorFraction * before.visibleCount;

    const zoomedIn = zoomChartViewport(live, 1000, anchorFraction, 0.5);
    const after = computeEffectiveViewport(zoomedIn, 1000);
    expect(zoomedIn.mode).toBe('manual');
    expect(zoomedIn.visibleCount).toBe(30);
    expect(after.visibleCount).toBe(30);
    expect(after.leftEdge + anchorFraction * after.visibleCount).toBeCloseTo(anchorIndex, 5);

    const minZoom = zoomChartViewport(live, 1000, 0.5, 0.001);
    expect(minZoom.visibleCount).toBe(MIN_VISIBLE_BARS);
    const maxZoom = zoomChartViewport(live, 1000, 0.5, 1000);
    expect(maxZoom.visibleCount).toBe(MAX_VISIBLE_BARS);
  });

  it('pans into history and future whitespace, then snaps back to live', () => {
    const live = createLiveChartViewport();
    const effective = computeEffectiveViewport(live, 300);

    const older = panChartViewportBy(live, 300, -10);
    expect(older.mode).toBe('manual');
    const olderView = computeEffectiveViewport(older, 300);
    expect(olderView.rightEdge).toBeLessThan(effective.liveRightEdge);

    const futureWhitespace = panChartViewportBy(live, 300, 10);
    expect(futureWhitespace.mode).toBe('manual');
    const futureView = computeEffectiveViewport(futureWhitespace, 300);
    expect(futureView.rightEdge).toBeGreaterThan(effective.liveRightEdge);

    const backToLive = panChartViewportTo(older, 300, effective.liveRightEdge);
    expect(backToLive.mode).toBe('live');
    expect(backToLive.visibleCount).toBe(DEFAULT_VISIBLE_BARS);
    expect(backToLive.manualRightEdge).toBeNull();

    const liveAgain = panChartViewportTo(futureWhitespace, 300, effective.liveRightEdge);
    expect(liveAgain.mode).toBe('live');

    const reset = resetLiveChartViewport();
    expect(reset.mode).toBe('live');
    expect(reset.visibleCount).toBe(DEFAULT_VISIBLE_BARS);
  });

  it('clamps y-axis zoom within safe bounds', () => {
    expect(clampYAxisZoom(0.001)).toBeGreaterThan(0);
    expect(clampYAxisZoom(1000)).toBeLessThanOrEqual(8);
    expect(clampYAxisZoom(Number.NaN)).toBe(1);
  });
});
