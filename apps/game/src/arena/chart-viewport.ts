export const DEFAULT_VISIBLE_BARS = 60;
export const MIN_VISIBLE_BARS = 15;
export const MAX_VISIBLE_BARS = 200;
export const LIVE_RIGHT_PAD_BARS = 6;
export const SNAP_TO_LIVE_EPSILON = 0.35;
export const MIN_Y_AXIS_ZOOM = 0.25;
export const MAX_Y_AXIS_ZOOM = 8;

export type ChartViewportMode = 'live' | 'manual';

export interface ChartViewportState {
  readonly mode: ChartViewportMode;
  readonly visibleCount: number;
  readonly manualRightEdge: number | null;
}

export interface EffectiveChartViewport {
  readonly mode: ChartViewportMode;
  readonly visibleCount: number;
  readonly leftEdge: number;
  readonly rightEdge: number;
  readonly liveRightEdge: number;
}

export function createLiveChartViewport(
  visibleCount: number = DEFAULT_VISIBLE_BARS,
): ChartViewportState {
  return {
    mode: 'live',
    visibleCount: clampVisibleCount(visibleCount),
    manualRightEdge: null,
  };
}

export function clampVisibleCount(count: number): number {
  if (!Number.isFinite(count)) return DEFAULT_VISIBLE_BARS;
  return Math.max(MIN_VISIBLE_BARS, Math.min(MAX_VISIBLE_BARS, count));
}

export function clampYAxisZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) return 1;
  return Math.max(MIN_Y_AXIS_ZOOM, Math.min(MAX_Y_AXIS_ZOOM, zoom));
}

export function liveRightPadding(barCount: number): number {
  if (barCount <= 0) return 1;
  return Math.min(LIVE_RIGHT_PAD_BARS, Math.max(1, barCount * 0.12));
}

export function clampManualRightEdge(
  rightEdge: number,
  visibleCount: number,
  barCount: number,
): number {
  const liveRightEdge = Math.max(0, barCount) + liveRightPadding(Math.max(0, barCount));
  // Keep the left edge >= 0 so short histories never show a huge blank left gutter.
  const minRightEdge = Math.min(liveRightEdge, visibleCount);
  const maxRightEdge = liveRightEdge + Math.max(visibleCount * 0.5, liveRightPadding(barCount));
  if (!Number.isFinite(rightEdge)) return liveRightEdge;
  return Math.max(minRightEdge, Math.min(maxRightEdge, rightEdge));
}

export function computeEffectiveViewport(
  state: ChartViewportState,
  barCount: number,
): EffectiveChartViewport {
  const count = Math.max(0, barCount);
  const livePad = liveRightPadding(count);
  const liveRightEdge = count + livePad;
  const desiredVisible = clampVisibleCount(state.visibleCount);
  // Adapt the viewport width to short histories instead of reserving a full
  // default window and leaving the candles crammed on the right.
  const maxUsefulSlots = Math.max(2, count + livePad);
  const visibleCount = Math.min(desiredVisible, maxUsefulSlots);

  if (state.mode === 'live' || state.manualRightEdge === null) {
    return {
      mode: 'live',
      visibleCount,
      leftEdge: liveRightEdge - visibleCount,
      rightEdge: liveRightEdge,
      liveRightEdge,
    };
  }

  const rightEdge = clampManualRightEdge(state.manualRightEdge, visibleCount, count);
  return {
    mode: 'manual',
    visibleCount,
    leftEdge: rightEdge - visibleCount,
    rightEdge,
    liveRightEdge,
  };
}

export function zoomChartViewport(
  state: ChartViewportState,
  barCount: number,
  anchorFraction: number,
  factor: number,
): ChartViewportState {
  const effective = computeEffectiveViewport(state, barCount);
  const frac = Math.max(0, Math.min(1, Number.isFinite(anchorFraction) ? anchorFraction : 0.5));
  const safeFactor = Number.isFinite(factor) && factor > 0 ? factor : 1;
  const nextVisibleCandidate = clampVisibleCount(effective.visibleCount * safeFactor);
  const anchorIndex = effective.leftEdge + frac * effective.visibleCount;
  const rawRightEdge = anchorIndex + (1 - frac) * nextVisibleCandidate;
  const clampedRightEdge = clampManualRightEdge(rawRightEdge, nextVisibleCandidate, barCount);
  if (Math.abs(clampedRightEdge - effective.liveRightEdge) <= SNAP_TO_LIVE_EPSILON) {
    return createLiveChartViewport(nextVisibleCandidate);
  }
  return {
    mode: 'manual',
    visibleCount: nextVisibleCandidate,
    manualRightEdge: clampedRightEdge,
  };
}

export function panChartViewportTo(
  state: ChartViewportState,
  barCount: number,
  targetRightEdge: number,
): ChartViewportState {
  const effective = computeEffectiveViewport(state, barCount);
  const clamped = clampManualRightEdge(targetRightEdge, effective.visibleCount, barCount);
  const startEdge = effective.rightEdge;
  const liveEdge = effective.liveRightEdge;
  const nearLive = Math.abs(clamped - liveEdge) <= SNAP_TO_LIVE_EPSILON;
  const crossedLive =
    (startEdge < liveEdge - SNAP_TO_LIVE_EPSILON && clamped >= liveEdge - SNAP_TO_LIVE_EPSILON) ||
    (startEdge > liveEdge + SNAP_TO_LIVE_EPSILON && clamped <= liveEdge + SNAP_TO_LIVE_EPSILON);
  if (nearLive || crossedLive) {
    return createLiveChartViewport();
  }
  return {
    mode: 'manual',
    visibleCount: effective.visibleCount,
    manualRightEdge: clamped,
  };
}

export function panChartViewportBy(
  state: ChartViewportState,
  barCount: number,
  deltaBars: number,
): ChartViewportState {
  const effective = computeEffectiveViewport(state, barCount);
  return panChartViewportTo(state, barCount, effective.rightEdge + deltaBars);
}

export function resumeLiveViewport(state: ChartViewportState): ChartViewportState {
  return createLiveChartViewport(state.visibleCount);
}

export function resetLiveChartViewport(): ChartViewportState {
  return createLiveChartViewport();
}
