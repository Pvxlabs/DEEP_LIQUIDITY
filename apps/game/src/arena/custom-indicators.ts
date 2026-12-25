export type CustomIndicatorKind = 'EMA' | 'SMA' | 'BBANDS' | 'DONCHIAN';

export interface CustomIndicatorSpec {
  readonly id: string;
  readonly kind: CustomIndicatorKind;
  readonly period: number;
  readonly mult?: number;
  readonly color: string;
  readonly enabled: boolean;
}

export interface IndicatorCandle {
  readonly open: number;
  readonly high: number;
  readonly low: number;
  readonly close: number;
}

export interface EvaluatedCustomIndicator {
  readonly spec: CustomIndicatorSpec;
  readonly label: string;
  readonly mid: readonly (number | null)[];
  readonly upper?: readonly (number | null)[];
  readonly lower?: readonly (number | null)[];
  readonly latestMid: number | null;
}

export const CUSTOM_INDICATORS_STORAGE_KEY = 'sniped.custom_indicators.v1';

export const CUSTOM_INDICATOR_COLORS = [
  '#38bdf8',
  '#f472b6',
  '#a78bfa',
  '#f5b942',
  '#2dd4bf',
  '#fb7185',
] as const;

export const DEFAULT_CUSTOM_INDICATORS: readonly CustomIndicatorSpec[] = [
  { id: 'preset-ema-9', kind: 'EMA', period: 9, color: '#38bdf8', enabled: false },
  { id: 'preset-ema-21', kind: 'EMA', period: 21, color: '#f472b6', enabled: false },
  { id: 'preset-bb-20', kind: 'BBANDS', period: 20, mult: 2.0, color: '#a78bfa', enabled: false },
];

export function formatCustomIndicatorLabel(spec: CustomIndicatorSpec): string {
  if (spec.kind === 'BBANDS') {
    const m = spec.mult ?? 2.0;
    return `BB ${spec.period} (${m}σ)`;
  }
  if (spec.kind === 'DONCHIAN') {
    return `DON ${spec.period}`;
  }
  return `${spec.kind} ${spec.period}`;
}

export function loadCustomIndicators(): CustomIndicatorSpec[] {
  try {
    const raw = window.localStorage.getItem(CUSTOM_INDICATORS_STORAGE_KEY);
    if (!raw) return [...DEFAULT_CUSTOM_INDICATORS];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [...DEFAULT_CUSTOM_INDICATORS];
    const valid: CustomIndicatorSpec[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== 'object') continue;
      const obj = item as Partial<CustomIndicatorSpec>;
      if (
        typeof obj.id === 'string' &&
        (obj.kind === 'EMA' || obj.kind === 'SMA' || obj.kind === 'BBANDS' || obj.kind === 'DONCHIAN') &&
        typeof obj.period === 'number' &&
        Number.isFinite(obj.period) &&
        obj.period >= 2 &&
        obj.period <= 200 &&
        typeof obj.color === 'string'
      ) {
        valid.push({
          id: obj.id,
          kind: obj.kind,
          period: Math.round(obj.period),
          mult: typeof obj.mult === 'number' && Number.isFinite(obj.mult) ? obj.mult : undefined,
          color: obj.color,
          enabled: Boolean(obj.enabled),
        });
      }
    }
    return valid;
  } catch {
    return [...DEFAULT_CUSTOM_INDICATORS];
  }
}

export function saveCustomIndicators(items: readonly CustomIndicatorSpec[]): void {
  try {
    window.localStorage.setItem(CUSTOM_INDICATORS_STORAGE_KEY, JSON.stringify(items));
  } catch {
    // Ignore storage quota/sandbox errors.
  }
}

export function evaluateCustomIndicator(
  spec: CustomIndicatorSpec,
  allCandles: readonly IndicatorCandle[],
  visibleStart: number,
): EvaluatedCustomIndicator {
  const n = allCandles.length;
  const p = Math.max(2, Math.min(200, Math.round(spec.period)));
  const fullMid: (number | null)[] = new Array(n).fill(null);
  let fullUpper: (number | null)[] | undefined;
  let fullLower: (number | null)[] | undefined;

  if (spec.kind === 'EMA') {
    const alpha = 2 / (p + 1);
    let cur = n > 0 ? allCandles[0].close : 0;
    for (let i = 0; i < n; i++) {
      cur = i === 0 ? allCandles[i].close : alpha * allCandles[i].close + (1 - alpha) * cur;
      fullMid[i] = cur;
    }
  } else if (spec.kind === 'SMA') {
    let sum = 0;
    for (let i = 0; i < n; i++) {
      sum += allCandles[i].close;
      if (i >= p) sum -= allCandles[i - p].close;
      if (i >= p - 1) fullMid[i] = sum / p;
    }
  } else if (spec.kind === 'BBANDS') {
    const mult = spec.mult ?? 2.0;
    fullUpper = new Array(n).fill(null);
    fullLower = new Array(n).fill(null);
    for (let i = p - 1; i < n; i++) {
      let sum = 0;
      for (let j = i - p + 1; j <= i; j++) sum += allCandles[j].close;
      const mean = sum / p;
      let varSum = 0;
      for (let j = i - p + 1; j <= i; j++) {
        const d = allCandles[j].close - mean;
        varSum += d * d;
      }
      const std = Math.sqrt(varSum / p);
      fullMid[i] = mean;
      fullUpper[i] = mean + mult * std;
      fullLower[i] = mean - mult * std;
    }
  } else if (spec.kind === 'DONCHIAN') {
    fullUpper = new Array(n).fill(null);
    fullLower = new Array(n).fill(null);
    for (let i = p - 1; i < n; i++) {
      let hi = -Infinity;
      let lo = Infinity;
      for (let j = i - p + 1; j <= i; j++) {
        if (allCandles[j].high > hi) hi = allCandles[j].high;
        if (allCandles[j].low < lo) lo = allCandles[j].low;
      }
      fullUpper[i] = hi;
      fullLower[i] = lo;
      fullMid[i] = 0.5 * (hi + lo);
    }
  }

  const mid = fullMid.slice(visibleStart);
  const upper = fullUpper ? fullUpper.slice(visibleStart) : undefined;
  const lower = fullLower ? fullLower.slice(visibleStart) : undefined;
  const latestMid = mid.length > 0 ? mid[mid.length - 1] : null;

  return {
    spec,
    label: formatCustomIndicatorLabel(spec),
    mid,
    upper,
    lower,
    latestMid,
  };
}
