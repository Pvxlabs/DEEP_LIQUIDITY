import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { ArenaCandle, ArenaRoundSnapshot } from '../api/arena-client.ts';
import type { FireControlTelemetry } from './fire-control.ts';
import { arenaSfx } from './arena-sfx.ts';
import {
  clampYAxisZoom,
  computeEffectiveViewport,
  createLiveChartViewport,
  panChartViewportTo,
  resetLiveChartViewport,
  zoomChartViewport,
  type ChartViewportState,
} from './chart-viewport.ts';
import {
  computeSmartMoneyConcepts,
  readStoredSmcConfig,
  type SmcCombatEvent,
  type SmcConfig,
  type SmcLineStyle,
} from './smart-money-concepts.ts';
import {
  CUSTOM_INDICATOR_COLORS,
  DEFAULT_CUSTOM_INDICATORS,
  FORMULA_PRESETS,
  evaluateCustomIndicator,
  formatCustomIndicatorLabel,
  loadCustomIndicators,
  saveCustomIndicators,
  validateFormula,
  type CustomIndicatorKind,
  type CustomIndicatorSpec,
} from './custom-indicators.ts';

const LEVEL_TAG_LEFT_X = 10;
const LEVEL_TAG_EDGE_GAP = 0;

/** Fallback width estimate in SVG plot units when DOM measurement is unavailable (e.g. jsdom). */
function estimateLevelTagWidth(text: string, variant: 'entry' | 'default' = 'default'): number {
  const fontSizePx = variant === 'entry' ? 11.84 : 9.92;
  const horizontalPaddingPx = variant === 'entry' ? 19.92 : 15.44;
  const letterSpacingPx = fontSizePx * (variant === 'entry' ? 0.05 : 0.06);
  return Math.ceil(text.length * (fontSizePx * 0.6 + letterSpacingPx) + horizontalPaddingPx);
}

function fmtNotionalUsd(usd: number): string {
  const abs = Math.max(0, usd);
  if (abs >= 1_000_000) return `${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${(abs / 1_000).toFixed(1)}K`;
  return `${Math.round(abs)}`;
}

interface ShatterShard {
  readonly points: string;
  readonly crackDx: number;
  readonly crackDy: number;
  readonly dx: number;
  readonly dy: number;
  readonly rot: number;
  readonly delayMs: number;
  readonly fillOpacity: number;
  readonly isSpecular: boolean;
}

function hashSeed(str: string): number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function createRng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildGlassShatter(
  seedKey: string,
  x1: number,
  yTop: number,
  w: number,
  h: number,
  impactX: number,
  isBullishBreak: boolean,
): { readonly shards: readonly ShatterShard[]; readonly cracks: readonly string[] } {
  const rng = createRng(hashSeed(seedKey));
  const effW = Math.max(22, w);
  const effH = Math.max(10, h);
  const x0 = x1;
  const x2 = x1 + effW;
  const y0 = yTop;
  const y2 = yTop + effH;

  // Impact epicenter: anchored near breaking candle X, slightly inside the pierced edge
  const ix = Math.max(x0 + effW * 0.16, Math.min(x2 - effW * 0.16, impactX));
  const iy = y0 + effH * (isBullishBreak ? 0.64 - rng() * 0.22 : 0.36 + rng() * 0.22);

  // Build organic perimeter vertices: 4 corners + 6..10 irregular edge splits scaled by aspect ratio
  const pts: { x: number; y: number }[] = [
    { x: x0, y: y0 },
    { x: x2, y: y0 },
    { x: x2, y: y2 },
    { x: x0, y: y2 },
  ];
  const horizCuts = Math.max(2, Math.min(5, Math.round(effW / 55) + 1));
  const vertCuts = effH >= 28 ? 2 : 1;

  for (let c = 1; c <= horizCuts; c++) {
    const tTop = (c + (rng() - 0.5) * 0.48) / (horizCuts + 1);
    const tBot = (c + (rng() - 0.5) * 0.48) / (horizCuts + 1);
    pts.push({ x: x0 + effW * Math.max(0.08, Math.min(0.92, tTop)), y: y0 });
    pts.push({ x: x0 + effW * Math.max(0.08, Math.min(0.92, tBot)), y: y2 });
  }
  for (let c = 1; c <= vertCuts; c++) {
    const tL = (c + (rng() - 0.5) * 0.42) / (vertCuts + 1);
    const tR = (c + (rng() - 0.5) * 0.42) / (vertCuts + 1);
    pts.push({ x: x0, y: y0 + effH * Math.max(0.14, Math.min(0.86, tL)) });
    pts.push({ x: x2, y: y0 + effH * Math.max(0.14, Math.min(0.86, tR)) });
  }

  // Sort perimeter vertices clockwise around impact epicenter
  const ordered = pts
    .map((pt) => ({ ...pt, ang: Math.atan2(pt.y - iy, pt.x - ix) }))
    .sort((a, b) => a.ang - b.ang);

  const p = (x: number, y: number) => `${x.toFixed(1)},${y.toFixed(1)}`;
  const dirY = isBullishBreak ? -1 : 1;

  // Inner concentric fracture ring vertices along alternating rays for authentic spiderweb glass facets
  const innerRing = ordered.map((pt) => {
    const rFrac = 0.34 + rng() * 0.24;
    return {
      x: ix + (pt.x - ix) * rFrac,
      y: iy + (pt.y - iy) * rFrac,
    };
  });

  const shards: ShatterShard[] = [];
  const cracks: string[] = [];
  const n = ordered.length;

  for (let i = 0; i < n; i++) {
    const next = (i + 1) % n;
    const oA = ordered[i];
    const oB = ordered[next];
    const iA = innerRing[i];
    const iB = innerRing[next];

    // Radial spiderweb crack line from epicenter through inner ring to perimeter (skip a few for organic density)
    if (i % 2 === 0 || rng() > 0.35) {
      cracks.push(`${p(ix, iy)} ${p(iA.x, iA.y)} ${p(oA.x, oA.y)}`);
    }

    // Inner triangular glass splinter radiating from epicenter
    const inCx = (ix + iA.x + iB.x) / 3;
    const inCy = (iy + iA.y + iB.y) / 3;
    const inAng = Math.atan2(inCy - iy, inCx - ix);
    const inSpeed = 24 + rng() * 24;
    shards.push({
      points: `${p(ix, iy)} ${p(iA.x, iA.y)} ${p(iB.x, iB.y)}`,
      crackDx: Math.cos(inAng) * 2.2,
      crackDy: Math.sin(inAng) * 1.8,
      dx: Math.cos(inAng) * inSpeed,
      dy: Math.sin(inAng) * (inSpeed * 0.78) + dirY * (16 + rng() * 14),
      rot: (rng() - 0.5) * 64,
      delayMs: Math.round(rng() * 14),
      fillOpacity: 0.14 + rng() * 0.12,
      isSpecular: rng() > 0.62,
    });

    // Outer irregular polygonal glass shard
    const outCx = (iA.x + oA.x + oB.x + iB.x) / 4;
    const outCy = (iA.y + oA.y + oB.y + iB.y) / 4;
    const outAng = Math.atan2(outCy - iy, outCx - ix);
    const outSpeed = 14 + rng() * 20;
    shards.push({
      points: `${p(iA.x, iA.y)} ${p(oA.x, oA.y)} ${p(oB.x, oB.y)} ${p(iB.x, iB.y)}`,
      crackDx: Math.cos(outAng) * 1.4,
      crackDy: Math.sin(outAng) * 1.2,
      dx: Math.cos(outAng) * outSpeed,
      dy: Math.sin(outAng) * (outSpeed * 0.72) + dirY * (10 + rng() * 12),
      rot: (rng() - 0.5) * 44,
      delayMs: Math.round(14 + rng() * 26),
      fillOpacity: 0.08 + rng() * 0.10,
      isSpecular: rng() > 0.82,
    });
  }

  // Concentric spiderweb crack loop connecting inner ring
  if (innerRing.length >= 3) {
    const ringPts = [...innerRing, innerRing[0]].map((pt) => p(pt.x, pt.y)).join(' ');
    cracks.push(ringPts);
  }

  return { shards, cracks };
}

export interface ChartIndicatorsState {
  readonly smc: boolean;
  readonly vwap: boolean;
  readonly cvd: boolean;
  readonly volume: boolean;
  readonly fireControl: boolean;
  readonly heatmap: boolean;
}

const INDICATORS_STORAGE_KEY = 'deep_liquidity.chart_indicators.v1';
const DEFAULT_INDICATORS: ChartIndicatorsState = {
  smc: true,
  vwap: true,
  cvd: true,
  volume: true,
  fireControl: true,
  heatmap: false,
};

const INDICATOR_META: readonly {
  readonly key: keyof ChartIndicatorsState;
  readonly label: string;
  readonly tag: 'REAL' | 'SIM';
  readonly desc: string;
}[] = [
  { key: 'smc', label: 'SMC // LUXALGO', tag: 'REAL', desc: 'BOS/CHoCH · OB · FVG · EQH/L · Zones' },
  { key: 'vwap', label: 'VWAP // 60S', tag: 'REAL', desc: '60s volume-weighted fair price' },
  { key: 'cvd', label: 'CVD // 1S PANE', tag: 'REAL', desc: 'Cumulative delta + EMA & div' },
  { key: 'volume', label: 'VOL + MA', tag: 'REAL', desc: '1s volume bars & 10-bar MA' },
  { key: 'fireControl', label: 'FIRE CONTROL', tag: 'REAL', desc: 'Reticle strike & exit alerts' },
  { key: 'heatmap', label: 'HEATMAP BG', tag: 'SIM', desc: 'Decorative wall grid (non-L2)' },
];

function readStoredIndicators(): ChartIndicatorsState {
  try {
    const raw = window.localStorage.getItem(INDICATORS_STORAGE_KEY);
    if (!raw) return DEFAULT_INDICATORS;
    const parsed = JSON.parse(raw) as Partial<ChartIndicatorsState>;
    return {
      smc: typeof parsed.smc === 'boolean' ? parsed.smc : DEFAULT_INDICATORS.smc,
      vwap: typeof parsed.vwap === 'boolean' ? parsed.vwap : DEFAULT_INDICATORS.vwap,
      cvd: typeof parsed.cvd === 'boolean' ? parsed.cvd : DEFAULT_INDICATORS.cvd,
      volume: typeof parsed.volume === 'boolean' ? parsed.volume : DEFAULT_INDICATORS.volume,
      fireControl:
        typeof parsed.fireControl === 'boolean' ? parsed.fireControl : DEFAULT_INDICATORS.fireControl,
      heatmap: typeof parsed.heatmap === 'boolean' ? parsed.heatmap : DEFAULT_INDICATORS.heatmap,
    };
  } catch {
    return DEFAULT_INDICATORS;
  }
}

function dashForSmcStyle(style: SmcLineStyle): string | undefined {
  if (style === 'Dashed') return '5 3';
  if (style === 'Dotted') return '2 3';
  return undefined;
}

export interface HitCalloutItem {
  readonly id: number;
  readonly text: string;
  readonly sub: string;
  readonly tone: 'long' | 'short' | 'combo' | 'flip' | 'close-up' | 'close-down';
  readonly price: number;
}

export function fmtPrice(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '--';
  if (value >= 1000) return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (value >= 10) return value.toFixed(2);
  return value.toFixed(4);
}

export function fmtTimeShort(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return '--:--:--';
  return parsed.toISOString().slice(11, 19);
}

function fmtCompactDelta(value: number): string {
  const abs = Math.abs(value);
  const sign = value > 0 ? '+' : value < 0 ? '-' : '';
  if (abs >= 1000) return `${sign}${(abs / 1000).toFixed(2)}K`;
  if (abs >= 100) return `${sign}${abs.toFixed(0)}`;
  return `${sign}${abs.toFixed(1)}`;
}

function buildSmoothPath(pts: readonly { x: number; y: number }[]): string {
  if (pts.length === 0) return '';
  if (pts.length === 1) return `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`;
  let d = `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`;
  for (let i = 1; i < pts.length; i++) {
    const prev = pts[i - 1];
    const curr = pts[i];
    const mx = ((prev.x + curr.x) / 2).toFixed(1);
    const my = ((prev.y + curr.y) / 2).toFixed(1);
    d += ` Q${prev.x.toFixed(1)},${prev.y.toFixed(1)} ${mx},${my}`;
  }
  const last = pts[pts.length - 1];
  d += ` L${last.x.toFixed(1)},${last.y.toFixed(1)}`;
  return d;
}

export function OpenMarketChart({
  round,
  laserShot,
  hitCallouts,
  fireControl,
  smcConfig: externalSmcConfig,
  toolbarRightEl,
  candles: candlesOverride,
  timeframe = '1s',
  snipeTarget,
}: {
  readonly round: ArenaRoundSnapshot;
  readonly laserShot: { readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null;
  readonly hitCallouts: readonly HitCalloutItem[];
  readonly fireControl?: FireControlTelemetry;
  readonly smcConfig?: SmcConfig;
  readonly toolbarRightEl?: HTMLDivElement | null;
  readonly candles?: readonly ArenaCandle[];
  readonly timeframe?: '1s' | '1m' | string;
  readonly snipeTarget?: {
    readonly mode: 'QUICK' | 'HEADSHOT' | 'MAX';
    readonly tpPrice: number | null;
    readonly slPrice: number | null;
    readonly tpRoePct: number | null;
    readonly slRoePct: number | null;
  } | null;
}) {
  const [indicators, setIndicators] = useState<ChartIndicatorsState>(() => readStoredIndicators());
  const [customIndicators, setCustomIndicators] = useState<CustomIndicatorSpec[]>(() =>
    loadCustomIndicators(),
  );
  const [newIndKind, setNewIndKind] = useState<CustomIndicatorKind>('EMA');
  const [newIndPeriod, setNewIndPeriod] = useState<string>('14');
  const [newIndFormula, setNewIndFormula] = useState<string>('(ema(close, 9) + ema(close, 21)) / 2');
  const [newIndName, setNewIndName] = useState<string>('');
  const [newIndColor, setNewIndColor] = useState<string>(CUSTOM_INDICATOR_COLORS[0]);
  const [showAgentIndicators, setShowAgentIndicators] = useState<boolean>(true);
  const [fallbackSmcConfig] = useState<SmcConfig>(() => readStoredSmcConfig());
  const smcConfig = externalSmcConfig ?? fallbackSmcConfig;
  const [menuOpen, setMenuOpen] = useState(false);
  const [combatPopups, setCombatPopups] = useState<readonly SmcCombatEvent[]>([]);
  const [shatterGhosts, setShatterGhosts] = useState<readonly SmcCombatEvent[]>([]);
  const seenCombatIdsRef = useRef<Set<string>>(new Set());
  const prevRenderedZonesRef = useRef<
    Map<string, { readonly startIndex: number; readonly top: number; readonly bottom: number; readonly pxH: number }>
  >(new Map());
  const combatRoundRef = useRef<string>('');
  const combatTimersRef = useRef<number[]>([]);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const plotRef = useRef<HTMLDivElement | null>(null);
  const entryTagRef = useRef<HTMLSpanElement | null>(null);
  const breakevenTagRef = useRef<HTMLSpanElement | null>(null);
  const snipeTpTagRef = useRef<HTMLSpanElement | null>(null);
  const snipeSlTagRef = useRef<HTMLSpanElement | null>(null);
  const [measuredTagBounds, setMeasuredTagBounds] = useState<{
    entry?: { left: number; width: number };
    breakeven?: { left: number; width: number };
    snipeTp?: { left: number; width: number };
    snipeSl?: { left: number; width: number };
  }>({});
  const priceAxisRef = useRef<HTMLDivElement | null>(null);
  const dragPanCleanupRef = useRef<(() => void) | null>(null);
  const dragYCleanupRef = useRef<(() => void) | null>(null);
  const wheelBarCountRef = useRef(0);
  const [viewport, setViewport] = useState<ChartViewportState>(() => createLiveChartViewport());
  const [yAxisZoom, setYAxisZoom] = useState(1);
  const [isPanning, setIsPanning] = useState(false);
  const [isYAxisDragging, setIsYAxisDragging] = useState(false);
  const [hover, setHover] = useState<{
    readonly x: number;
    readonly y: number;
    readonly price: number;
    readonly timeLabel: string;
    readonly candleIndex: number;
  } | null>(null);

  const toggleIndicator = (key: keyof ChartIndicatorsState) => {
    setIndicators((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      try {
        window.localStorage.setItem(INDICATORS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage errors in restricted contexts.
      }
      return next;
    });
  };

  const toggleCustomIndicator = (id: string) => {
    setCustomIndicators((prev) => {
      const next = prev.map((item) =>
        item.id === id ? { ...item, enabled: !item.enabled } : item,
      );
      saveCustomIndicators(next);
      return next;
    });
  };

  const removeCustomIndicator = (id: string) => {
    setCustomIndicators((prev) => {
      const next = prev.filter((item) => item.id !== id);
      saveCustomIndicators(next);
      return next;
    });
  };

  const formulaCheck = useMemo(
    () => (newIndKind === 'FORMULA' ? validateFormula(newIndFormula) : ({ ok: true } as const)),
    [newIndKind, newIndFormula],
  );

  const addCustomIndicator = () => {
    if (newIndKind === 'FORMULA') {
      if (!formulaCheck.ok) return;
      const spec: CustomIndicatorSpec = {
        id: `custom-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        kind: 'FORMULA',
        period: 14,
        formula: newIndFormula.trim(),
        name: newIndName.trim() || undefined,
        color: newIndColor,
        enabled: true,
      };
      setCustomIndicators((prev) => {
        const next = [...prev, spec];
        saveCustomIndicators(next);
        return next;
      });
      setNewIndName('');
    } else {
      const parsed = Number.parseInt(newIndPeriod, 10);
      const period = Number.isFinite(parsed) ? Math.max(2, Math.min(200, parsed)) : 14;
      const spec: CustomIndicatorSpec = {
        id: `custom-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        kind: newIndKind,
        period,
        mult: newIndKind === 'BBANDS' ? 2.0 : undefined,
        color: newIndColor,
        enabled: true,
      };
      setCustomIndicators((prev) => {
        const next = [...prev, spec];
        saveCustomIndicators(next);
        return next;
      });
    }
    const nextColorIdx =
      (CUSTOM_INDICATOR_COLORS.indexOf(newIndColor as (typeof CUSTOM_INDICATOR_COLORS)[number]) + 1) %
      CUSTOM_INDICATOR_COLORS.length;
    setNewIndColor(CUSTOM_INDICATOR_COLORS[nextColorIdx]);
  };

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuOpen(false);
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [menuOpen]);

  useEffect(() => {
    return () => {
      dragPanCleanupRef.current?.();
      dragYCleanupRef.current?.();
    };
  }, []);

  const activeIndicatorCount = INDICATOR_META.filter((item) => indicators[item.key]).length;

  // Pure plot coordinate space (right price axis & bottom time axis are native HTML so text NEVER distorts)
  const plotW = 900;
  const plotH = 500;
  const padTop = 18;
  const padBottom = 8;
  const innerH = plotH - padTop - padBottom;

  const history = round.history;
  const sourceHistory: readonly (ArenaCandle | (typeof history)[number])[] =
    candlesOverride && candlesOverride.length > 0 ? candlesOverride : history;
  const allCandles = useMemo(
    () =>
      sourceHistory.map((pt, idx) => {
        const ptPrice = 'price' in pt ? pt.price : pt.close;
        const close = pt.close ?? ptPrice;
        const prevRaw = idx > 0 ? sourceHistory[idx - 1] : null;
        const prevClose = prevRaw
          ? prevRaw.close ?? ('price' in prevRaw ? prevRaw.price : close)
          : close;
        const open = pt.open ?? prevClose;
        const high = pt.high ?? Math.max(open, close);
        const low = pt.low ?? Math.min(open, close);
        return {
          open,
          high,
          low,
          close,
          flow: pt.flow,
          volume: pt.volume !== undefined ? Math.max(0, pt.volume) : Math.max(0.05, Math.abs(pt.flow) * 10),
          timestamp: pt.timestamp,
          isBull: close >= open,
        };
      }),
    [sourceHistory],
  );

  const smcResult = useMemo(
    () => (indicators.smc ? computeSmartMoneyConcepts(allCandles, smcConfig) : null),
    [allCandles, indicators.smc, smcConfig],
  );

  const combatFxEnabled = indicators.smc && smcConfig.showCombatFx !== false;

  const chartViewport = computeEffectiveViewport(viewport, allCandles.length);
  const visibleStart = Math.max(0, Math.floor(chartViewport.leftEdge) - 1);
  const visibleEnd = Math.min(
    allCandles.length,
    Math.ceil(chartViewport.rightEdge) + 1,
  );
  const candles = allCandles.slice(visibleStart, visibleEnd);

  // Cleanup pending combat FX timers on unmount
  useEffect(() => {
    return () => {
      for (const t of combatTimersRef.current) {
        window.clearTimeout(t);
      }
      combatTimersRef.current = [];
    };
  }, []);

  // Trigger live-only SMC combat callouts, zone shatter ghosts & subtle SFX (1:1 locked to zones visibly rendered >=4px on previous frame)
  useEffect(() => {
    if (!smcResult || allCandles.length === 0) {
      prevRenderedZonesRef.current = new Map();
      return;
    }
    const winStart = visibleStart;
    const vis = candles;
    const scVals = vis.flatMap((c) => [c.high, c.low]);
    if (round.entry_price !== null) scVals.push(round.entry_price);
    const vMin = Math.min(...scVals);
    const vMax = Math.max(...scVals);
    const vSpread = vMax - vMin;
    const vPad = vSpread > 0 ? vSpread * 0.24 : Math.max(0.1, round.mark_price * 0.0008);
    const effMinP = vMin - vPad;
    const effMaxP = vMax + vPad;
    const effRangeP = Math.max(1e-9, effMaxP - effMinP);
    const effY = (p: number) => padTop + (1 - (p - effMinP) / effRangeP) * innerH;

    const currentRendered = new Map<
      string,
      { readonly startIndex: number; readonly top: number; readonly bottom: number; readonly pxH: number }
    >();
    const recordIfRendered = (id: string, startIndex: number, top: number, bottom: number) => {
      if (startIndex < winStart - 2) return;
      if (top < effMinP || bottom > effMaxP) return;
      const yT = Math.max(0, Math.min(plotH, effY(top)));
      const yB = Math.max(0, Math.min(plotH, effY(bottom)));
      const pxH = Math.abs(yB - yT);
      if (pxH < 4) return;
      currentRendered.set(id, { startIndex, top, bottom, pxH });
    };

    for (const ob of [...smcResult.swingOrderBlocks, ...smcResult.internalOrderBlocks]) {
      recordIfRendered(ob.id, ob.startIndex, ob.top, ob.bottom);
    }
    for (const fvg of smcResult.fairValueGaps) {
      recordIfRendered(fvg.id, fvg.startIndex, fvg.top, fvg.bottom);
    }

    if (combatRoundRef.current !== round.round_id) {
      combatRoundRef.current = round.round_id;
      seenCombatIdsRef.current = new Set(smcResult.combatEvents.map((e) => e.id));
      prevRenderedZonesRef.current = currentRendered;
      for (const t of combatTimersRef.current) {
        window.clearTimeout(t);
      }
      combatTimersRef.current = [];
      setCombatPopups([]);
      setShatterGhosts([]);
      return;
    }
    const prevRendered = prevRenderedZonesRef.current;
    prevRenderedZonesRef.current = currentRendered;

    if (!combatFxEnabled) {
      for (const ev of smcResult.combatEvents) {
        seenCombatIdsRef.current.add(ev.id);
      }
      return;
    }
    const latestIdx = allCandles.length - 1;
    const dedupMap = new Map<string, SmcCombatEvent>();
    for (const ev of smcResult.combatEvents) {
      if (seenCombatIdsRef.current.has(ev.id)) continue;
      seenCombatIdsRef.current.add(ev.id);
      if (ev.barIndex < latestIdx - 2) continue;
      const prevSnap = prevRendered.get(ev.zoneId);
      if (ev.kind === 'FVG_CLEARED' || ev.kind === 'OB_BROKEN') {
        if (!prevSnap) continue;
      } else if (!prevSnap && !currentRendered.has(ev.zoneId)) {
        continue;
      }
      const lockedEv: SmcCombatEvent = prevSnap
        ? {
            ...ev,
            startIndex: prevSnap.startIndex,
            top: prevSnap.top,
            bottom: prevSnap.bottom,
          }
        : ev;
      const key = `${ev.kind}:${ev.bias}:${ev.barIndex}`;
      const existing = dedupMap.get(key);
      if (!existing || lockedEv.notionalUsd > existing.notionalUsd) {
        dedupMap.set(key, lockedEv);
      }
    }
    const fresh = Array.from(dedupMap.values());
    if (fresh.length === 0) return;

    const latestEv = fresh[fresh.length - 1];
    arenaSfx.playZoneCombat(latestEv.kind, latestEv.bias === 'bullish');

    setCombatPopups((prev) => [...prev, ...fresh].slice(-2));
    const shatterFresh = fresh.filter((e) => e.kind === 'FVG_CLEARED' || e.kind === 'OB_BROKEN');
    if (shatterFresh.length > 0) {
      setShatterGhosts((prev) => [...prev, ...shatterFresh].slice(-2));
    }

    const freshIds = new Set(fresh.map((e) => e.id));
    const popupTimer = window.setTimeout(() => {
      setCombatPopups((prev) => prev.filter((item) => !freshIds.has(item.id)));
      combatTimersRef.current = combatTimersRef.current.filter((id) => id !== popupTimer);
    }, 720);
    combatTimersRef.current.push(popupTimer);

    if (shatterFresh.length > 0) {
      const ghostTimer = window.setTimeout(() => {
        setShatterGhosts((prev) => prev.filter((item) => !freshIds.has(item.id)));
        combatTimersRef.current = combatTimersRef.current.filter((id) => id !== ghostTimer);
      }, 720);
      combatTimersRef.current.push(ghostTimer);
    }
  }, [allCandles, combatFxEnabled, round.round_id, smcResult, visibleEnd, visibleStart]);

  const latestCandle = allCandles[allCandles.length - 1] ?? {
    open: round.mark_price,
    high: round.mark_price,
    low: round.mark_price,
    close: round.mark_price,
    flow: round.flow,
    volume: 0,
    timestamp: new Date().toISOString(),
    isBull: true,
  };
  const displayCandle =
    hover && allCandles[hover.candleIndex] ? allCandles[hover.candleIndex] : latestCandle;
  const lastPrice = round.mark_price;
  const takerFeeRate = round.taker_fee_rate ?? 0.00015;
  const rtFeeRate = takerFeeRate * 2;
  const breakevenPrice =
    round.position_side !== 'FLAT' && round.entry_price !== null
      ? round.position_side === 'LONG'
        ? round.entry_price * (1 + rtFeeRate)
        : round.entry_price * (1 - rtFeeRate)
      : null;
  const breakevenInProfit =
    breakevenPrice !== null &&
    (round.position_side === 'LONG' ? lastPrice >= breakevenPrice : lastPrice <= breakevenPrice);
  // Auto-fit Y-axis strictly from visible candles so firing a shot or showing
  // QUICK / HEADSHOT TP & SL never compresses price action; off-screen levels
  // remain hidden until price or manual Y-axis zoom brings them into view.
  const scaleValues = candles.flatMap((c) => [c.high, c.low]);
  if (scaleValues.length === 0) scaleValues.push(lastPrice);
  const sMin = Math.min(...scaleValues);
  const sMax = Math.max(...scaleValues);
  const spread = sMax - sMin;
  const padPrice = spread > 0 ? spread * 0.24 : Math.max(0.1, lastPrice * 0.0008);
  const autoMinP = sMin - padPrice;
  const autoMaxP = sMax + padPrice;
  const effectiveYAxisZoom = clampYAxisZoom(yAxisZoom);
  const autoCenterP = (autoMinP + autoMaxP) / 2;
  const autoHalfP = Math.max(1e-9, (autoMaxP - autoMinP) / 2);
  const minP = autoCenterP - autoHalfP / effectiveYAxisZoom;
  const maxP = autoCenterP + autoHalfP / effectiveYAxisZoom;
  const rangeP = Math.max(1e-9, maxP - minP);

  const yForPrice = (p: number) => padTop + (1 - (p - minP) / rangeP) * innerH;
  const yPct = (y: number) => `${Math.max(3, Math.min(97, (y / plotH) * 100)).toFixed(2)}%`;

  const changeVal = displayCandle.close - displayCandle.open;
  const changePct = displayCandle.open > 0 ? (changeVal / displayCandle.open) * 100 : 0;
  const isBarUp = changeVal >= 0;

  const slotCount = chartViewport.visibleCount;
  const slotW = plotW / Math.max(1e-6, slotCount);
  const candleW = Math.max(2, Math.min(22, slotW * 0.62));
  const startOffset = (visibleStart - chartViewport.leftEdge) * slotW;

  const maxVol = Math.max(1e-6, ...candles.map((c) => c.volume));
  const volBaseY = plotH;
  const volMaxH = Math.min(96, plotH * 0.22);

  const volMaPoints = candles.map((_, idx) => {
    const from = Math.max(0, idx - 6);
    let sum = 0;
    for (let j = from; j <= idx; j++) sum += candles[j].volume;
    const avg = sum / (idx - from + 1);
    const cx = startOffset + (idx + 0.5) * slotW;
    const y = volBaseY - Math.max(2, (avg / maxVol) * volMaxH);
    return { x: cx, y, avg };
  });
  const volMaPath = volMaPoints
    .map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
    .join(' ');
  const latestVolMa = volMaPoints[volMaPoints.length - 1]?.avg ?? latestCandle.volume;

  const xForGlobalIdx = (gIdx: number) => startOffset + (gIdx - visibleStart + 0.5) * slotW;
  const xPct = (x: number) => `${Math.max(1, Math.min(98.5, (x / plotW) * 100)).toFixed(2)}%`;

  const vwapPoints = candles.map((_, idx) => {
    const gIdx = visibleStart + idx;
    const from = Math.max(0, gIdx - 59);
    let pvSum = 0;
    let vSum = 0;
    for (let j = from; j <= gIdx; j++) {
      const bar = allCandles[j];
      const tp = (bar.high + bar.low + bar.close) / 3;
      pvSum += tp * bar.volume;
      vSum += bar.volume;
    }
    const vwap = vSum > 0 ? pvSum / vSum : allCandles[gIdx].close;
    const cx = startOffset + (idx + 0.5) * slotW;
    return { x: cx, y: yForPrice(vwap), vwap };
  });
  const vwapPath = vwapPoints
    .map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
    .join(' ');
  const latestVwap = vwapPoints[vwapPoints.length - 1]?.vwap ?? lastPrice;
  const vwapDiffBps = latestVwap > 0 ? ((lastPrice - latestVwap) / latestVwap) * 10000 : 0;

  const evaluatedCustomIndicators = useMemo(
    () => customIndicators.map((spec) => evaluateCustomIndicator(spec, allCandles, visibleStart)),
    [allCandles, customIndicators, visibleStart],
  );
  const activeCustomCount = customIndicators.filter((c) => c.enabled).length;
  const buildSeriesPath = (series: readonly (number | null)[] | undefined): string => {
    if (!series) return '';
    let d = '';
    let penDown = false;
    for (let idx = 0; idx < candles.length; idx++) {
      const v = series[idx];
      if (v === null || v === undefined || !Number.isFinite(v)) {
        penDown = false;
        continue;
      }
      const x = startOffset + (idx + 0.5) * slotW;
      const y = yForPrice(v);
      d += `${penDown ? ' L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`;
      penDown = true;
    }
    return d.trim();
  };
  const customIndicatorOverlays = evaluatedCustomIndicators
    .filter((ev) => ev.spec.enabled && ev.isPriceScale && !ev.error)
    .map((ev) => ({
      ev,
      midPath: buildSeriesPath(ev.mid),
      upperPath: buildSeriesPath(ev.upper),
      lowerPath: buildSeriesPath(ev.lower),
    }));
  const customOscillatorReadouts = evaluatedCustomIndicators.filter(
    (ev) => ev.spec.enabled && !ev.isPriceScale && ev.latestMid !== null && !ev.error,
  );

  // Agent live-synced custom indicators (from /api/v1/arena/agent/stream or POST /agent/indicators)
  const agentIndicatorSeries = round.agent_indicators ?? [];
  const candleTsIndexMap = new Map<string, number>();
  for (let i = 0; i < candles.length; i++) {
    candleTsIndexMap.set(candles[i].timestamp, i);
  }
  const agentOverlayPaths = showAgentIndicators
    ? agentIndicatorSeries
        .filter((s) => s.overlay && s.points.length > 0)
        .map((s) => {
          const pts: { x: number; y: number }[] = [];
          let matchedAny = false;
          for (const pt of s.points) {
            const idx = candleTsIndexMap.get(pt.timestamp);
            if (idx !== undefined && Number.isFinite(pt.value)) {
              matchedAny = true;
              pts.push({ x: startOffset + (idx + 0.5) * slotW, y: yForPrice(pt.value) });
            }
          }
          if (!matchedAny) {
            const tail = s.points.slice(-candles.length);
            const offset = Math.max(0, candles.length - tail.length);
            for (let i = 0; i < tail.length; i++) {
              const v = tail[i].value;
              if (!Number.isFinite(v)) continue;
              pts.push({ x: startOffset + (offset + i + 0.5) * slotW, y: yForPrice(v) });
            }
          }
          const d = pts
            .map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
            .join(' ');
          const lastPt = pts.length > 0 ? pts[pts.length - 1] : null;
          return { series: s, path: d, lastPt };
        })
        .filter((item) => item.path.length > 0)
    : [];

  // Cumulative Volume Delta (CVD) + 14-bar EMA Baseline for OpenMarket-style sub-pane
  const cvdH = 120;
  const cvdPadTop = 14;
  const cvdPadBottom = 10;
  const cvdInnerH = cvdH - cvdPadTop - cvdPadBottom;
  const cvdAlpha = 2 / (14 + 1);
  let runningCvd = 0;
  let runningEma = 0;
  const cvdRaw = candles.map((c, idx) => {
    const barDelta = c.flow * c.volume;
    runningCvd += barDelta;
    runningEma = idx === 0 ? runningCvd : cvdAlpha * runningCvd + (1 - cvdAlpha) * runningEma;
    return {
      x: startOffset + (idx + 0.5) * slotW,
      cvd: runningCvd,
      ema: runningEma,
    };
  });
  const cvdVals = cvdRaw.flatMap((d) => [d.cvd, d.ema, 0]);
  const cvdMinRaw = Math.min(...cvdVals);
  const cvdMaxRaw = Math.max(...cvdVals);
  const cvdSpan = Math.max(1e-6, cvdMaxRaw - cvdMinRaw);
  const cvdMin = cvdMinRaw - cvdSpan * 0.14;
  const cvdMax = cvdMaxRaw + cvdSpan * 0.14;
  const cvdRange = Math.max(1e-6, cvdMax - cvdMin);
  const yForCvd = (v: number) => cvdPadTop + (1 - (v - cvdMin) / cvdRange) * cvdInnerH;
  const cvdYPct = (y: number) => `${Math.max(8, Math.min(92, (y / cvdH) * 100)).toFixed(2)}%`;

  const cvdPts = cvdRaw.map((d) => ({ x: d.x, y: yForCvd(d.cvd) }));
  const emaPts = cvdRaw.map((d) => ({ x: d.x, y: yForCvd(d.ema) }));
  const cvdLinePath = buildSmoothPath(cvdPts);
  const emaLinePath = buildSmoothPath(emaPts);
  const cvdAreaPath =
    cvdPts.length > 1
      ? `${cvdLinePath} ${emaPts
          .slice()
          .reverse()
          .map((pt) => `L${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
          .join(' ')} Z`
      : '';
  const emaClipAbove =
    emaPts.length > 0
      ? `M0,0 L${plotW},0 L${plotW},${emaPts[emaPts.length - 1].y.toFixed(1)} ${emaPts
          .slice()
          .reverse()
          .map((pt) => `L${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
          .join(' ')} L0,${emaPts[0].y.toFixed(1)} Z`
      : '';
  const emaClipBelow =
    emaPts.length > 0
      ? `M0,${cvdH} L${plotW},${cvdH} L${plotW},${emaPts[emaPts.length - 1].y.toFixed(1)} ${emaPts
          .slice()
          .reverse()
          .map((pt) => `L${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
          .join(' ')} L0,${emaPts[0].y.toFixed(1)} Z`
      : '';

  const cvdZeroY = yForCvd(0);
  const latestCvdItem = cvdRaw[cvdRaw.length - 1] ?? { cvd: 0, ema: 0 };
  const latestCvdBull = latestCvdItem.cvd >= latestCvdItem.ema;
  const cvdTicks = [cvdMaxRaw, 0, cvdMinRaw].map((val) => ({
    val,
    topPct: cvdYPct(yForCvd(val)),
  }));

  // Price vs CVD Divergence over last 12 bars
  let cvdDivergence: 'BULL DIV' | 'BEAR DIV' | null = null;
  if (candles.length >= 12) {
    const prevCandles = candles.slice(-12, -2);
    const prevCvd = cvdRaw.slice(-12, -2);
    const prevMinP = Math.min(...prevCandles.map((c) => c.low));
    const prevMaxP = Math.max(...prevCandles.map((c) => c.high));
    const prevMinCvd = Math.min(...prevCvd.map((d) => d.cvd));
    const prevMaxCvd = Math.max(...prevCvd.map((d) => d.cvd));
    if (latestCandle.low <= prevMinP && latestCvdItem.cvd > prevMinCvd && latestCvdBull) {
      cvdDivergence = 'BULL DIV';
    } else if (latestCandle.high >= prevMaxP && latestCvdItem.cvd < prevMaxCvd && !latestCvdBull) {
      cvdDivergence = 'BEAR DIV';
    }
  }

  const tickCount = 10;
  const priceTicks = Array.from({ length: tickCount }, (_, i) => {
    const frac = i / (tickCount - 1);
    const p = maxP - frac * rangeP;
    const y = yForPrice(p);
    return { price: p, y, topPct: yPct(y), isMajor: i % 2 === 1 };
  });

  const heatmapBands = useMemo(() => {
    const bands: { y: number; cells: { x: number; fill: string; opacity: number }[] }[] = [];
    const bandRows = 14;
    const colCount = Math.max(8, Math.min(72, Math.round(slotCount)));
    const colW = plotW / colCount;
    for (let r = 0; r < bandRows; r++) {
      const frac = (r + 0.5) / bandRows;
      const p = maxP - frac * rangeP;
      const y = yForPrice(p);
      const roundScore = Math.abs(Math.sin(p * 3.7) * Math.cos(p * 0.41));
      if (roundScore < 0.32) continue;
      const cells: { x: number; fill: string; opacity: number }[] = [];
      const isStrongWall = roundScore > 0.72;
      const isMidWall = roundScore > 0.52;
      for (let c = 0; c < Math.max(1, colCount - 4); c++) {
        const wave = Math.sin((c + r * 3) * 0.28 + roundScore * 6);
        if (!isStrongWall && wave < -0.15) continue;
        const fill = isStrongWall
          ? wave > 0.35
            ? '#c8ff3d'
            : '#7ea82b'
          : isMidWall
            ? '#5a7a26'
            : '#323b3f';
        const opacity = isStrongWall ? (wave > 0.35 ? 0.42 : 0.24) : isMidWall ? 0.18 : 0.22;
        cells.push({ x: c * colW + 1, fill, opacity });
      }
      if (cells.length > 0) bands.push({ y, cells });
    }
    return bands;
  }, [maxP, plotW, rangeP, slotCount]);

  const latestX = xForGlobalIdx(allCandles.length - 1);
  const latestY = yForPrice(lastPrice);
  const latestVisible = latestX >= 0 && latestX <= plotW;
  const latestXPct = `${Math.max(4, Math.min(94, (latestX / plotW) * 100)).toFixed(2)}%`;
  const latestYPct = yPct(latestY);

  const activeFireControl = indicators.fireControl ? fireControl : undefined;
  const reticleState =
    laserShot !== null
      ? `reticle-fire reticle-${laserShot.side.toLowerCase()}`
      : round.position_side === 'LONG'
        ? activeFireControl?.exitAlert?.type === 'CUT_LOSS'
          ? 'reticle-locked-short'
          : 'reticle-locked-long'
        : round.position_side === 'SHORT'
          ? activeFireControl?.exitAlert?.type === 'TAKE_PROFIT'
            ? 'reticle-locked-long'
            : 'reticle-locked-short'
          : activeFireControl?.reticleLabel === 'NOISE // LOW VOL'
            ? 'reticle-noise'
            : activeFireControl?.reticleLabel === 'PRESSURE // READY'
              ? 'reticle-pressure'
              : activeFireControl?.strikeAction === 'STRIKE_LONG'
                ? 'reticle-strike-long reticle-locked-long'
                : activeFireControl?.strikeAction === 'STRIKE_SHORT'
                  ? 'reticle-strike-short reticle-locked-short'
                  : 'reticle-aiming';

  const entryY =
    round.entry_price !== null && round.entry_price >= minP && round.entry_price <= maxP
      ? yForPrice(round.entry_price)
      : null;
  const isAvgCost = (round.position_stacks ?? 0) > 1;
  const isLongPos = round.position_side === 'LONG';
  const isShortPos = round.position_side === 'SHORT';
  const sidePrefix = isLongPos ? 'LONG // ' : isShortPos ? 'SHORT // ' : '';
  const costLineColor = isLongPos ? '#c8ff3d' : isShortPos ? '#ff5d45' : '#e9e7de';
  const breakevenY =
    breakevenPrice !== null && breakevenPrice >= minP && breakevenPrice <= maxP
      ? yForPrice(breakevenPrice)
      : null;
  const snipeTargetTpY =
    snipeTarget?.tpPrice != null && snipeTarget.tpPrice >= minP && snipeTarget.tpPrice <= maxP
      ? yForPrice(snipeTarget.tpPrice)
      : null;
  const snipeTargetSlY =
    snipeTarget?.slPrice != null && snipeTarget.slPrice >= minP && snipeTarget.slPrice <= maxP
      ? yForPrice(snipeTarget.slPrice)
      : null;
  const beTagOffsetRight =
    entryY !== null && breakevenY !== null && Math.abs(breakevenY - entryY) < 20;

  const entryTagText =
    entryY !== null && round.entry_price !== null
      ? isAvgCost
        ? `${sidePrefix}AVG COST x${round.position_stacks} · $${fmtPrice(round.entry_price)}`
        : `${sidePrefix}ENTRY $${fmtPrice(round.entry_price)}`
      : null;
  const breakevenTagText =
    breakevenY !== null && breakevenPrice !== null
      ? breakevenInProfit
        ? `BE ✓ $${fmtPrice(breakevenPrice)}`
        : `BE $${fmtPrice(breakevenPrice)}`
      : null;
  const snipeTpTagText =
    snipeTargetTpY !== null && snipeTarget?.tpPrice != null
      ? `${snipeTarget.mode} TP ${snipeTarget.tpRoePct !== null ? `+${snipeTarget.tpRoePct}% ` : ''}${fmtPrice(snipeTarget.tpPrice)}`
      : null;
  const snipeSlTagText =
    snipeTargetSlY !== null && snipeTarget?.slPrice != null
      ? `${snipeTarget.mode} SL ${snipeTarget.slRoePct !== null ? `${snipeTarget.slRoePct}% ` : ''}${fmtPrice(snipeTarget.slPrice)}`
      : null;

  useLayoutEffect(() => {
    const measure = () => {
      const plotEl = plotRef.current;
      if (!plotEl) return;
      const plotRect = plotEl.getBoundingClientRect();
      if (plotRect.width <= 0) return;
      const scaleX = plotW / plotRect.width;
      const read = (el: HTMLSpanElement | null) => {
        if (!el) return undefined;
        const r = el.getBoundingClientRect();
        if (r.width <= 0) return undefined;
        return {
          left: (r.left - plotRect.left) * scaleX,
          width: r.width * scaleX,
        };
      };
      const next = {
        entry: read(entryTagRef.current),
        breakeven: read(breakevenTagRef.current),
        snipeTp: read(snipeTpTagRef.current),
        snipeSl: read(snipeSlTagRef.current),
      };
      setMeasuredTagBounds((prev) => {
        const same = (
          a?: { left: number; width: number },
          b?: { left: number; width: number },
        ) =>
          (!a && !b) ||
          (!!a &&
            !!b &&
            Math.abs(a.left - b.left) < 0.05 &&
            Math.abs(a.width - b.width) < 0.05);
        if (
          same(prev.entry, next.entry) &&
          same(prev.breakeven, next.breakeven) &&
          same(prev.snipeTp, next.snipeTp) &&
          same(prev.snipeSl, next.snipeSl)
        ) {
          return prev;
        }
        return next;
      });
    };
    measure();
    const plotEl = plotRef.current;
    if (!plotEl || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(plotEl);
    return () => ro.disconnect();
  }, [entryTagText, breakevenTagText, snipeTpTagText, snipeSlTagText, beTagOffsetRight, plotW]);

  const entryTagLeft = measuredTagBounds.entry?.left ?? LEVEL_TAG_LEFT_X;
  const entryTagWidth =
    measuredTagBounds.entry?.width ??
    (entryTagText !== null ? estimateLevelTagWidth(entryTagText, 'entry') : 0);

  const breakevenTagWidth =
    measuredTagBounds.breakeven?.width ??
    (breakevenTagText !== null ? estimateLevelTagWidth(breakevenTagText) : 0);
  const breakevenTagLeft =
    measuredTagBounds.breakeven?.left ??
    (beTagOffsetRight ? plotW - LEVEL_TAG_LEFT_X - breakevenTagWidth : LEVEL_TAG_LEFT_X);

  const snipeTpTagLeft = measuredTagBounds.snipeTp?.left ?? LEVEL_TAG_LEFT_X;
  const snipeTpTagWidth =
    measuredTagBounds.snipeTp?.width ??
    (snipeTpTagText !== null ? estimateLevelTagWidth(snipeTpTagText) : 0);

  const snipeSlTagLeft = measuredTagBounds.snipeSl?.left ?? LEVEL_TAG_LEFT_X;
  const snipeSlTagWidth =
    measuredTagBounds.snipeSl?.width ??
    (snipeSlTagText !== null ? estimateLevelTagWidth(snipeSlTagText) : 0);

  const entryLineX1 = Math.min(plotW, entryTagLeft + entryTagWidth + LEVEL_TAG_EDGE_GAP);
  const breakevenLineX1 = beTagOffsetRight
    ? 0
    : Math.min(plotW, breakevenTagLeft + breakevenTagWidth + LEVEL_TAG_EDGE_GAP);
  const breakevenLineX2 = beTagOffsetRight
    ? Math.max(0, breakevenTagLeft - LEVEL_TAG_EDGE_GAP)
    : plotW;
  const snipeTpLineX1 = Math.min(plotW, snipeTpTagLeft + snipeTpTagWidth + LEVEL_TAG_EDGE_GAP);
  const snipeSlLineX1 = Math.min(plotW, snipeSlTagLeft + snipeSlTagWidth + LEVEL_TAG_EDGE_GAP);

  const timeTicks = [0.08, 0.29, 0.5, 0.71, 0.92].map((f) => {
    const gIdx = Math.max(
      0,
      Math.min(allCandles.length - 1, Math.floor(chartViewport.leftEdge + f * chartViewport.visibleCount)),
    );
    const cx = Math.max(0, Math.min(plotW, xForGlobalIdx(gIdx)));
    return {
      leftPct: `${Math.max(5, Math.min(95, (cx / plotW) * 100)).toFixed(2)}%`,
      label: fmtTimeShort(allCandles[gIdx]?.timestamp ?? ''),
    };
  });

  wheelBarCountRef.current = allCandles.length;

  // Mouse wheel zoom anchored at the cursor's time position.
  useEffect(() => {
    const el = plotRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      const target = e.target as Element | null;
      if (target?.closest?.('.om-ind-control, .om-live-btn')) return;
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const rectWidth = rect.width > 0 ? rect.width : plotW;
      const rectLeft = rect.left || 0;
      const anchorFraction = (e.clientX - rectLeft) / rectWidth;
      const delta = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      const factor = Math.exp(delta * 0.0015);
      const barCount = wheelBarCountRef.current;
      setViewport((prev) => zoomChartViewport(prev, barCount, anchorFraction, factor));
      setHover(null);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  const resetViewportToLive = () => {
    setViewport(resetLiveChartViewport());
    setHover(null);
  };

  const handlePlotMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (dragPanCleanupRef.current !== null || allCandles.length === 0) return;
    const el = plotRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const rectWidth = rect.width > 0 ? rect.width : plotW;
    const rectHeight = rect.height > 0 ? rect.height : plotH;
    const rectLeft = rect.left || 0;
    const rectTop = rect.top || 0;
    const x = Math.max(0, Math.min(plotW, ((e.clientX - rectLeft) / rectWidth) * plotW));
    const y = Math.max(0, Math.min(plotH, ((e.clientY - rectTop) / rectHeight) * plotH));
    const rawIdx =
      chartViewport.leftEdge + (x / plotW) * chartViewport.visibleCount - 0.5;
    const candleIndex = Math.max(0, Math.min(allCandles.length - 1, Math.round(rawIdx)));
    const rawPrice = minP + (1 - (y - padTop) / innerH) * rangeP;
    const price = Math.max(minP, Math.min(maxP, rawPrice));
    const candle = allCandles[candleIndex];
    setHover({
      x,
      y,
      price,
      timeLabel: fmtTimeShort(candle.timestamp),
      candleIndex,
    });
  };

  const handlePlotMouseLeave = () => {
    setHover(null);
  };

  const handlePlotMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0 || allCandles.length === 0) return;
    const target = e.target as Element | null;
    if (target?.closest?.('.om-ind-control, .om-live-btn')) return;
    const el = plotRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const rectWidth = rect.width > 0 ? rect.width : plotW;
    const startX = e.clientX;
    const startViewport = viewport;
    const startRightEdge = chartViewport.rightEdge;
    const barCount = allCandles.length;
    const pixelsPerBar = rectWidth / Math.max(1e-6, chartViewport.visibleCount);
    const onMove = (ev: MouseEvent) => {
      const dx = ev.clientX - startX;
      if (Math.abs(dx) > 1) setHover(null);
      const deltaBars = -dx / Math.max(1e-6, pixelsPerBar);
      setViewport(
        panChartViewportTo(startViewport, barCount, startRightEdge + deltaBars),
      );
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      dragPanCleanupRef.current = null;
      setIsPanning(false);
    };
    dragPanCleanupRef.current = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    setIsPanning(true);
    setHover(null);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  const handlePlotDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const target = e.target as Element | null;
    if (target?.closest?.('.om-ind-control, .om-live-btn')) return;
    e.preventDefault();
    resetViewportToLive();
  };

  const handlePriceAxisMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const startY = e.clientY;
    const startZoom = clampYAxisZoom(yAxisZoom);
    const onMove = (ev: MouseEvent) => {
      const dy = ev.clientY - startY;
      setYAxisZoom(clampYAxisZoom(startZoom * Math.exp(-dy * 0.006)));
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      dragYCleanupRef.current = null;
      setIsYAxisDragging(false);
    };
    dragYCleanupRef.current = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    setIsYAxisDragging(true);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  const handlePriceAxisDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    setYAxisZoom(1);
    setIsYAxisDragging(false);
  };

  return (
    <div className={`om-chart-grid${indicators.cvd ? '' : ' is-no-cvd'}`} data-testid="arena-price-chart">
      {/* Main Plot Area (SVG graphics + crisp HTML overlays) */}
      <div
        ref={plotRef}
        className={`om-plot-area${isPanning ? ' is-panning' : ''}`}
        data-testid="arena-plot-area"
        data-viewport-mode={chartViewport.mode}
        data-visible-count={chartViewport.visibleCount.toFixed(2)}
        data-left-edge={chartViewport.leftEdge.toFixed(3)}
        onMouseDown={handlePlotMouseDown}
        onMouseMove={handlePlotMouseMove}
        onMouseLeave={handlePlotMouseLeave}
        onDoubleClick={handlePlotDoubleClick}
      >
        <div className="om-chart-legend" aria-hidden="true">
          {round.position_side !== 'FLAT' && (
            <div className="om-legend-title">
              <em className={round.position_side === 'LONG' ? 'om-up' : 'om-down'}>
                {round.position_side} {round.effective_leverage}x{isAvgCost ? ` · x${round.position_stacks}` : ''}
              </em>
            </div>
          )}
          <div className="om-legend-ohlc">
            <span>O <b>{fmtPrice(displayCandle.open)}</b></span>
            <span>H <b>{fmtPrice(displayCandle.high)}</b></span>
            <span>L <b>{fmtPrice(displayCandle.low)}</b></span>
            <span>C <b>{fmtPrice(displayCandle.close)}</b></span>
            <span className={isBarUp ? 'om-up' : 'om-down'}>
              {`${isBarUp ? '+' : ''}${changeVal.toFixed(2)} (${isBarUp ? '+' : ''}${changePct.toFixed(2)}%)`}
            </span>
          </div>
          <div className="om-legend-vol">
            {indicators.volume && (
              <>
                <span>VOL <b>{displayCandle.volume.toFixed(2)}</b></span>
                <span>MA <b className="om-ma-val">{latestVolMa.toFixed(2)}</b></span>
              </>
            )}
            {indicators.vwap && (
              <span>
                VWAP 60S <b className="om-vwap-val">${fmtPrice(latestVwap)}</b>{' '}
                <em className={vwapDiffBps >= 0 ? 'om-up' : 'om-down'}>
                  {`${vwapDiffBps >= 0 ? '+' : ''}${vwapDiffBps.toFixed(1)}bp`}
                </em>
              </span>
            )}
            {indicators.smc && smcResult && (
              <span className="om-smc-legend-pill">
                SMC{' '}
                <em className={smcResult.internalTrendBias >= 0 ? 'om-up' : 'om-down'}>
                  INT {smcResult.internalTrendBias > 0 ? 'BULL' : smcResult.internalTrendBias < 0 ? 'BEAR' : 'NEUT'}
                </em>
                {' · '}
                <em className={smcResult.swingTrendBias >= 0 ? 'om-up' : 'om-down'}>
                  SWG {smcResult.swingTrendBias > 0 ? 'BULL' : smcResult.swingTrendBias < 0 ? 'BEAR' : 'NEUT'}
                </em>
              </span>
            )}
            {indicators.heatmap && <span className="om-heatmap-tag">HEATMAP // SIM</span>}
          </div>
          {((showAgentIndicators && agentIndicatorSeries.length > 0) || customOscillatorReadouts.length > 0) && (
            <div className="om-signal-pills-row" data-testid="agent-formula-pills">
              {showAgentIndicators &&
                agentIndicatorSeries.map((s) => (
                  <span key={`ag-pill-${s.name}`} className="om-signal-pill is-agent">
                    <i className="om-signal-dot" style={{ backgroundColor: s.color }} />
                    <em>AGENT</em>
                    <strong>{s.name}</strong>
                    <b>
                      {s.overlay
                        ? `$${s.latest.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                        : s.latest.toFixed(2)}
                    </b>
                  </span>
                ))}
              {customOscillatorReadouts.map((ev) => (
                <span key={`fx-pill-${ev.spec.id}`} className="om-signal-pill is-formula">
                  <i className="om-signal-dot" style={{ backgroundColor: ev.spec.color }} />
                  <em>FX</em>
                  <strong>{ev.label}</strong>
                  <b>{ev.latestMid !== null ? ev.latestMid.toFixed(2) : '--'}</b>
                </span>
              ))}
            </div>
          )}
        </div>

        {toolbarRightEl
          ? createPortal(
        <div className={`om-ind-control${toolbarRightEl ? ' is-in-toolbar' : ''}`} ref={menuRef}>
          <div className="om-ind-toolbar">
            <button
              type="button"
              className={`om-ind-btn${menuOpen ? ' is-open' : ''}`}
              data-testid="chart-indicators-btn"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <span>INDICATORS</span>
              <b>{activeIndicatorCount + activeCustomCount}/{INDICATOR_META.length + customIndicators.length}</b>
            </button>
          </div>
          {menuOpen && (
            <div className="om-ind-popover" role="menu" data-testid="chart-indicators-menu">
              <div className="om-ind-popover-head">
                <span>BUILT-IN INDICATORS</span>
                <button
                  type="button"
                  className="om-ind-reset"
                  onClick={() => {
                    setIndicators(DEFAULT_INDICATORS);
                    try {
                      window.localStorage.setItem(INDICATORS_STORAGE_KEY, JSON.stringify(DEFAULT_INDICATORS));
                    } catch {
                      // Ignore storage errors.
                    }
                  }}
                >
                  RESET
                </button>
              </div>
              {INDICATOR_META.map((item) => {
                const enabled = indicators[item.key];
                return (
                  <button
                    key={item.key}
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={enabled}
                    data-testid={`ind-toggle-${item.key}`}
                    className={`om-ind-row${enabled ? ' is-on' : ''}`}
                    onClick={() => toggleIndicator(item.key)}
                  >
                    <span className="om-ind-row-text">
                      <span className="om-ind-row-title">
                        <strong>{item.label}</strong>
                        <em className={item.tag === 'SIM' ? 'is-sim' : 'is-real'}>{item.tag}</em>
                      </span>
                      <small>{item.desc}</small>
                    </span>
                    <span className={`om-ind-switch${enabled ? ' is-on' : ''}`}>
                      {enabled ? 'ON' : 'OFF'}
                    </span>
                  </button>
                );
              })}

              <div className="om-ind-custom-section" data-testid="custom-indicators-section">
                <div className="om-ind-popover-head om-ind-custom-head">
                  <span>CUSTOM INDICATORS</span>
                  <button
                    type="button"
                    className="om-ind-reset"
                    onClick={() => {
                      const next = [...DEFAULT_CUSTOM_INDICATORS];
                      setCustomIndicators(next);
                      saveCustomIndicators(next);
                    }}
                  >
                    RESET
                  </button>
                </div>

                <div className="om-ind-custom-builder">
                  <select
                    aria-label="Indicator Type"
                    className="om-ind-custom-select"
                    data-testid="custom-ind-kind"
                    value={newIndKind}
                    onChange={(e) => setNewIndKind(e.target.value as CustomIndicatorKind)}
                  >
                    <option value="EMA">EMA</option>
                    <option value="SMA">SMA</option>
                    <option value="BBANDS">BBANDS</option>
                    <option value="DONCHIAN">DONCHIAN</option>
                    <option value="FORMULA">FORMULA</option>
                  </select>
                  {newIndKind === 'FORMULA' ? (
                    <input
                      aria-label="Formula Label"
                      type="text"
                      maxLength={24}
                      placeholder="Label"
                      className="om-ind-custom-period"
                      data-testid="custom-ind-name"
                      value={newIndName}
                      onChange={(e) => setNewIndName(e.target.value)}
                    />
                  ) : (
                    <input
                      aria-label="Indicator Period"
                      type="number"
                      min={2}
                      max={200}
                      className="om-ind-custom-period"
                      data-testid="custom-ind-period"
                      value={newIndPeriod}
                      onChange={(e) => setNewIndPeriod(e.target.value)}
                    />
                  )}
                  <button
                    type="button"
                    className="om-ind-custom-add"
                    data-testid="custom-ind-add"
                    disabled={newIndKind === 'FORMULA' && !formulaCheck.ok}
                    onClick={addCustomIndicator}
                  >
                    + ADD
                  </button>
                </div>

                {newIndKind === 'FORMULA' && (
                  <div className="om-ind-formula-box" data-testid="custom-formula-editor">
                    <input
                      aria-label="Formula Expression"
                      type="text"
                      maxLength={160}
                      spellCheck={false}
                      placeholder="ema(hlc3, 14) + 1.5 * stdev(close, 20)"
                      className={`om-ind-formula-input${formulaCheck.ok ? '' : ' is-invalid'}`}
                      data-testid="custom-ind-formula"
                      value={newIndFormula}
                      onChange={(e) => setNewIndFormula(e.target.value)}
                    />
                    <div className="om-ind-formula-status">
                      {formulaCheck.ok ? (
                        <span className="is-ok">✓ vars: close/hlc3/vwap/flow · fn: ema/sma/rsi/stdev/highest/lowest/shift</span>
                      ) : (
                        <span className="is-err">✕ {formulaCheck.error}</span>
                      )}
                    </div>
                    <div className="om-ind-preset-row">
                      {FORMULA_PRESETS.map((preset) => (
                        <button
                          key={preset.name}
                          type="button"
                          className="om-ind-preset-chip"
                          onClick={() => {
                            setNewIndName(preset.name);
                            setNewIndFormula(preset.formula);
                          }}
                        >
                          {preset.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div className="om-ind-custom-colors" role="radiogroup" aria-label="Indicator Color">
                  {CUSTOM_INDICATOR_COLORS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      className={`om-ind-color-dot${newIndColor === hex ? ' is-selected' : ''}`}
                      style={{ backgroundColor: hex }}
                      aria-label={`Color ${hex}`}
                      aria-checked={newIndColor === hex}
                      onClick={() => setNewIndColor(hex)}
                    />
                  ))}
                </div>

                <div className="om-ind-custom-list">
                  {evaluatedCustomIndicators.map((ev) => {
                    const { spec, label, latestMid } = ev;
                    return (
                      <div
                        key={spec.id}
                        className={`om-ind-custom-row${spec.enabled ? ' is-on' : ''}`}
                        data-testid={`custom-ind-row-${spec.id}`}
                      >
                        <button
                          type="button"
                          className="om-ind-custom-toggle"
                          onClick={() => toggleCustomIndicator(spec.id)}
                        >
                          <span className="om-ind-custom-swatch" style={{ backgroundColor: spec.color }} />
                          <span className="om-ind-custom-label">
                            <strong>{label}</strong>
                            {spec.enabled && latestMid !== null && (
                              <small>
                                {ev.isPriceScale
                                  ? `$${latestMid.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                                  : latestMid.toFixed(2)}
                              </small>
                            )}
                          </span>
                          <span className={`om-ind-switch${spec.enabled ? ' is-on' : ''}`}>
                            {spec.enabled ? 'ON' : 'OFF'}
                          </span>
                        </button>
                        <button
                          type="button"
                          className="om-ind-custom-del"
                          aria-label={`Remove ${formatCustomIndicatorLabel(spec)}`}
                          onClick={() => removeCustomIndicator(spec.id)}
                        >
                          ×
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="om-ind-agent-section" data-testid="agent-indicators-section">
                <div className="om-ind-popover-head om-ind-custom-head">
                  <span>AGENT LIVE STREAM ({agentIndicatorSeries.length})</span>
                  <button
                    type="button"
                    className={`om-ind-switch${showAgentIndicators ? ' is-on' : ''}`}
                    data-testid="agent-ind-toggle"
                    onClick={() => setShowAgentIndicators((prev) => !prev)}
                  >
                    {showAgentIndicators ? 'ON' : 'OFF'}
                  </button>
                </div>
                {agentIndicatorSeries.length === 0 ? (
                  <div className="om-ind-agent-empty">
                    No Agent indicators yet — push via SDK <code>register_indicator()</code> or WS <code>indicators</code>.
                  </div>
                ) : (
                  <div className="om-ind-custom-list">
                    {agentIndicatorSeries.map((s) => (
                      <div key={`ag-row-${s.name}`} className="om-ind-agent-row">
                        <span className="om-ind-custom-swatch" style={{ backgroundColor: s.color }} />
                        <span className="om-ind-custom-label">
                          <strong>{s.name}</strong>
                          <small>
                            {s.overlay
                              ? `$${s.latest.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                              : s.latest.toFixed(2)}
                          </small>
                        </span>
                        <span className="om-ind-agent-badge">{s.overlay ? 'CHART' : 'HUD'}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
            ,
            toolbarRightEl,
          )
          : (
        <div className={`om-ind-control${toolbarRightEl ? ' is-in-toolbar' : ''}`} ref={menuRef}>
          <div className="om-ind-toolbar">
            <button
              type="button"
              className={`om-ind-btn${menuOpen ? ' is-open' : ''}`}
              data-testid="chart-indicators-btn"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <span>INDICATORS</span>
              <b>{activeIndicatorCount + activeCustomCount}/{INDICATOR_META.length + customIndicators.length}</b>
            </button>
          </div>
          {menuOpen && (
            <div className="om-ind-popover" role="menu" data-testid="chart-indicators-menu">
              <div className="om-ind-popover-head">
                <span>BUILT-IN INDICATORS</span>
                <button
                  type="button"
                  className="om-ind-reset"
                  onClick={() => {
                    setIndicators(DEFAULT_INDICATORS);
                    try {
                      window.localStorage.setItem(INDICATORS_STORAGE_KEY, JSON.stringify(DEFAULT_INDICATORS));
                    } catch {
                      // Ignore storage errors.
                    }
                  }}
                >
                  RESET
                </button>
              </div>
              {INDICATOR_META.map((item) => {
                const enabled = indicators[item.key];
                return (
                  <button
                    key={item.key}
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={enabled}
                    data-testid={`ind-toggle-${item.key}`}
                    className={`om-ind-row${enabled ? ' is-on' : ''}`}
                    onClick={() => toggleIndicator(item.key)}
                  >
                    <span className="om-ind-row-text">
                      <span className="om-ind-row-title">
                        <strong>{item.label}</strong>
                        <em className={item.tag === 'SIM' ? 'is-sim' : 'is-real'}>{item.tag}</em>
                      </span>
                      <small>{item.desc}</small>
                    </span>
                    <span className={`om-ind-switch${enabled ? ' is-on' : ''}`}>
                      {enabled ? 'ON' : 'OFF'}
                    </span>
                  </button>
                );
              })}

              <div className="om-ind-custom-section" data-testid="custom-indicators-section">
                <div className="om-ind-popover-head om-ind-custom-head">
                  <span>CUSTOM INDICATORS</span>
                  <button
                    type="button"
                    className="om-ind-reset"
                    onClick={() => {
                      const next = [...DEFAULT_CUSTOM_INDICATORS];
                      setCustomIndicators(next);
                      saveCustomIndicators(next);
                    }}
                  >
                    RESET
                  </button>
                </div>

                <div className="om-ind-custom-builder">
                  <select
                    aria-label="Indicator Type"
                    className="om-ind-custom-select"
                    data-testid="custom-ind-kind"
                    value={newIndKind}
                    onChange={(e) => setNewIndKind(e.target.value as CustomIndicatorKind)}
                  >
                    <option value="EMA">EMA</option>
                    <option value="SMA">SMA</option>
                    <option value="BBANDS">BBANDS</option>
                    <option value="DONCHIAN">DONCHIAN</option>
                    <option value="FORMULA">FORMULA</option>
                  </select>
                  {newIndKind === 'FORMULA' ? (
                    <input
                      aria-label="Formula Label"
                      type="text"
                      maxLength={24}
                      placeholder="Label"
                      className="om-ind-custom-period"
                      data-testid="custom-ind-name"
                      value={newIndName}
                      onChange={(e) => setNewIndName(e.target.value)}
                    />
                  ) : (
                    <input
                      aria-label="Indicator Period"
                      type="number"
                      min={2}
                      max={200}
                      className="om-ind-custom-period"
                      data-testid="custom-ind-period"
                      value={newIndPeriod}
                      onChange={(e) => setNewIndPeriod(e.target.value)}
                    />
                  )}
                  <button
                    type="button"
                    className="om-ind-custom-add"
                    data-testid="custom-ind-add"
                    disabled={newIndKind === 'FORMULA' && !formulaCheck.ok}
                    onClick={addCustomIndicator}
                  >
                    + ADD
                  </button>
                </div>

                {newIndKind === 'FORMULA' && (
                  <div className="om-ind-formula-box" data-testid="custom-formula-editor">
                    <input
                      aria-label="Formula Expression"
                      type="text"
                      maxLength={160}
                      spellCheck={false}
                      placeholder="ema(hlc3, 14) + 1.5 * stdev(close, 20)"
                      className={`om-ind-formula-input${formulaCheck.ok ? '' : ' is-invalid'}`}
                      data-testid="custom-ind-formula"
                      value={newIndFormula}
                      onChange={(e) => setNewIndFormula(e.target.value)}
                    />
                    <div className="om-ind-formula-status">
                      {formulaCheck.ok ? (
                        <span className="is-ok">✓ vars: close/hlc3/vwap/flow · fn: ema/sma/rsi/stdev/highest/lowest/shift</span>
                      ) : (
                        <span className="is-err">✕ {formulaCheck.error}</span>
                      )}
                    </div>
                    <div className="om-ind-preset-row">
                      {FORMULA_PRESETS.map((preset) => (
                        <button
                          key={preset.name}
                          type="button"
                          className="om-ind-preset-chip"
                          onClick={() => {
                            setNewIndName(preset.name);
                            setNewIndFormula(preset.formula);
                          }}
                        >
                          {preset.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div className="om-ind-custom-colors" role="radiogroup" aria-label="Indicator Color">
                  {CUSTOM_INDICATOR_COLORS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      className={`om-ind-color-dot${newIndColor === hex ? ' is-selected' : ''}`}
                      style={{ backgroundColor: hex }}
                      aria-label={`Color ${hex}`}
                      aria-checked={newIndColor === hex}
                      onClick={() => setNewIndColor(hex)}
                    />
                  ))}
                </div>

                <div className="om-ind-custom-list">
                  {evaluatedCustomIndicators.map((ev) => {
                    const { spec, label, latestMid } = ev;
                    return (
                      <div
                        key={spec.id}
                        className={`om-ind-custom-row${spec.enabled ? ' is-on' : ''}`}
                        data-testid={`custom-ind-row-${spec.id}`}
                      >
                        <button
                          type="button"
                          className="om-ind-custom-toggle"
                          onClick={() => toggleCustomIndicator(spec.id)}
                        >
                          <span className="om-ind-custom-swatch" style={{ backgroundColor: spec.color }} />
                          <span className="om-ind-custom-label">
                            <strong>{label}</strong>
                            {spec.enabled && latestMid !== null && (
                              <small>
                                {ev.isPriceScale
                                  ? `$${latestMid.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                                  : latestMid.toFixed(2)}
                              </small>
                            )}
                          </span>
                          <span className={`om-ind-switch${spec.enabled ? ' is-on' : ''}`}>
                            {spec.enabled ? 'ON' : 'OFF'}
                          </span>
                        </button>
                        <button
                          type="button"
                          className="om-ind-custom-del"
                          aria-label={`Remove ${formatCustomIndicatorLabel(spec)}`}
                          onClick={() => removeCustomIndicator(spec.id)}
                        >
                          ×
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="om-ind-agent-section" data-testid="agent-indicators-section">
                <div className="om-ind-popover-head om-ind-custom-head">
                  <span>AGENT LIVE STREAM ({agentIndicatorSeries.length})</span>
                  <button
                    type="button"
                    className={`om-ind-switch${showAgentIndicators ? ' is-on' : ''}`}
                    data-testid="agent-ind-toggle"
                    onClick={() => setShowAgentIndicators((prev) => !prev)}
                  >
                    {showAgentIndicators ? 'ON' : 'OFF'}
                  </button>
                </div>
                {agentIndicatorSeries.length === 0 ? (
                  <div className="om-ind-agent-empty">
                    No Agent indicators yet — push via SDK <code>register_indicator()</code> or WS <code>indicators</code>.
                  </div>
                ) : (
                  <div className="om-ind-custom-list">
                    {agentIndicatorSeries.map((s) => (
                      <div key={`ag-row-${s.name}`} className="om-ind-agent-row">
                        <span className="om-ind-custom-swatch" style={{ backgroundColor: s.color }} />
                        <span className="om-ind-custom-label">
                          <strong>{s.name}</strong>
                          <small>
                            {s.overlay
                              ? `$${s.latest.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                              : s.latest.toFixed(2)}
                          </small>
                        </span>
                        <span className="om-ind-agent-badge">{s.overlay ? 'CHART' : 'HUD'}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
          )}

        {indicators.smc && smcResult && (
          <div className="om-smc-labels-layer" aria-hidden="true" data-testid="smc-labels-layer">
            {smcResult.premiumDiscountZones.map((zone) => {
              if (zone.top < minP || zone.bottom > maxP) return null;
              const clampedP = Math.max(minP, Math.min(maxP, zone.labelPrice));
              const lx =
                zone.kind === 'Equilibrium'
                  ? plotW - 8
                  : Math.max(40, Math.min(plotW - 48, 0.5 * (Math.max(0, xForGlobalIdx(zone.startIndex)) + latestX)));
              return (
                <span
                  key={`smcz-lbl-${zone.kind}`}
                  className={`om-smc-lbl om-smc-zone-lbl is-${zone.kind.toLowerCase()}`}
                  style={{ left: xPct(lx), top: yPct(yForPrice(clampedP)), color: zone.color }}
                >
                  {zone.kind}
                </span>
              );
            })}
            {smcResult.mtfLevels.map((lvl) => {
              if (lvl.price < minP || lvl.price > maxP) return null;
              return (
                <span
                  key={`smcmtf-lbl-${lvl.id}`}
                  className="om-smc-lbl om-smc-right-lbl"
                  style={{ left: xPct(plotW - 6), top: yPct(yForPrice(lvl.price)), color: lvl.color }}
                >
                  {lvl.tag}
                </span>
              );
            })}
            {smcResult.trailingSwings.map((sw) => {
              if (sw.price < minP || sw.price > maxP) return null;
              return (
                <span
                  key={`smctrail-lbl-${sw.kind}`}
                  className={`om-smc-lbl om-smc-trail-lbl is-${sw.kind}`}
                  style={{ left: xPct(plotW - 6), top: yPct(yForPrice(sw.price)), color: sw.color }}
                >
                  {sw.tag}
                </span>
              );
            })}
            {smcResult.structures.map((st) => {
              if (st.x2Index < visibleStart || st.price < minP || st.price > maxP) return null;
              const x1 = Math.max(0, xForGlobalIdx(st.x1Index));
              const x2 = Math.min(plotW, xForGlobalIdx(st.x2Index));
              if (x2 - x1 < 4) return null;
              return (
                <span
                  key={`smcst-lbl-${st.id}`}
                  className={`om-smc-lbl om-smc-struct-lbl size-${st.labelSize.toLowerCase()} ${
                    st.bias === 'bullish' ? 'above' : 'below'
                  }`}
                  style={{ left: xPct(0.5 * (x1 + x2)), top: yPct(yForPrice(st.price)), color: st.color }}
                >
                  {st.tag}
                </span>
              );
            })}
            {smcResult.equalHighsLows.map((eq) => {
              if (eq.x2Index < visibleStart) return null;
              const midP = 0.5 * (eq.y1 + eq.y2);
              if (midP < minP || midP > maxP) return null;
              const x1 = Math.max(0, xForGlobalIdx(eq.x1Index));
              const x2 = Math.min(plotW, xForGlobalIdx(eq.x2Index));
              return (
                <span
                  key={`smceq-lbl-${eq.id}`}
                  className={`om-smc-lbl om-smc-struct-lbl size-${eq.labelSize.toLowerCase()} ${
                    eq.bias === 'bearish' ? 'above' : 'below'
                  }`}
                  style={{ left: xPct(0.5 * (x1 + x2)), top: yPct(yForPrice(midP)), color: eq.color }}
                >
                  {eq.tag}
                </span>
              );
            })}
            {smcResult.swingPoints.map((sp) => {
              if (sp.barIndex < visibleStart || sp.price < minP || sp.price > maxP) return null;
              return (
                <span
                  key={`smcsp-lbl-${sp.id}`}
                  className={`om-smc-lbl om-smc-swing-pt ${sp.bias === 'bearish' ? 'above' : 'below'}`}
                  style={{ left: xPct(xForGlobalIdx(sp.barIndex)), top: yPct(yForPrice(sp.price)), color: sp.color }}
                >
                  {sp.tag}
                </span>
              );
            })}
          </div>
        )}

        {latestVisible && (
        <div
          className={`sniper-reticle ${reticleState}`}
          style={{ left: latestXPct, top: latestYPct }}
          aria-hidden="true"
        >
          <span className="sniper-ring-outer" />
          <span className="sniper-ring-inner" />
          <span className="sniper-cross-h" />
          <span className="sniper-cross-v" />
          <span className="sniper-core" />
          <span className="sniper-tag">
            {laserShot
              ? `HIT // ${laserShot.side}`
              : round.position_side === 'FLAT'
                ? (activeFireControl?.reticleLabel ?? 'AIM // READY')
                : activeFireControl?.exitAlert
                  ? activeFireControl.exitAlert.label
                  : `LOCK // ${round.position_side}`}
          </span>
          {laserShot && (
            <span key={laserShot.id} className="sniper-hit-fx">
              <span className="sniper-hitmarker">
                <i className="hit-tick hit-tl" />
                <i className="hit-tick hit-tr" />
                <i className="hit-tick hit-bl" />
                <i className="hit-tick hit-br" />
              </span>
              <span className="sniper-shockwave" />
              <span className="sniper-shockwave-inner" />
            </span>
          )}
        </div>
        )}

        {latestVisible && hitCallouts.map((callout, idx) => (
          <div
            key={callout.id}
            className={`sniper-callout callout-${callout.tone}`}
            style={{
              left: latestXPct,
              top: yPct(yForPrice(callout.price) - idx * 20),
            }}
            aria-hidden="true"
          >
            <strong>{callout.text}</strong>
            <span>{callout.sub}</span>
          </div>
        ))}

        {combatFxEnabled &&
          smcResult &&
          [
            ...[...smcResult.swingOrderBlocks, ...smcResult.internalOrderBlocks].map((ob) => ({
              id: ob.id,
              bias: ob.bias,
              top: ob.top,
              bottom: ob.bottom,
              startIndex: ob.startIndex,
              endX: Math.min(plotW - 4, Math.max(Math.max(0, xForGlobalIdx(ob.startIndex) - candleW * 0.5) + slotW, latestX + slotW * 1.25)),
              fillPct: ob.fillPct,
              impulseUsd: ob.impulseUsd,
              eatenUsd: ob.eatenUsd,
            })),
            ...smcResult.fairValueGaps.map((fvg) => ({
              id: fvg.id,
              bias: fvg.bias,
              top: fvg.top,
              bottom: fvg.bottom,
              startIndex: fvg.startIndex,
              endX: Math.min(plotW - 4, Math.max(Math.max(0, xForGlobalIdx(fvg.startIndex) - candleW * 0.5) + slotW, latestX + slotW * 1.25)),
              fillPct: fvg.fillPct,
              impulseUsd: fvg.impulseUsd,
              eatenUsd: fvg.eatenUsd,
            })),
          ].map((zone) => {
            if (zone.startIndex < visibleStart - 2 || zone.top < minP || zone.bottom > maxP) return null;
            const rawX1 = xForGlobalIdx(zone.startIndex) - candleW * 0.5;
            if (zone.endX < 0 || rawX1 > plotW) return null;
            const yTop = Math.max(0, Math.min(plotH, yForPrice(zone.top)));
            const yBot = Math.max(0, Math.min(plotH, yForPrice(zone.bottom)));
            const h = Math.abs(yBot - yTop);
            if (h < 4) return null;
            const displayUsd = zone.fillPct >= 0.04 && zone.eatenUsd >= 100 ? zone.eatenUsd : zone.impulseUsd;
            if (displayUsd < 10) return null;
            const hpPct = Math.max(1, Math.round((1 - zone.fillPct) * 100));
            const yBadge =
              h < 14
                ? (yTop + yBot) * 0.5
                : zone.bias === 'bearish'
                  ? Math.min(yTop, yBot) + 7
                  : Math.max(yTop, yBot) - 7;
            const label =
              zone.fillPct >= 0.04
                ? `HP ${hpPct}% · $${fmtNotionalUsd(displayUsd)}`
                : `$${fmtNotionalUsd(displayUsd)}`;
            return (
              <span
                key={`hp-${zone.id}`}
                className={`smc-fvg-hp-tag is-${zone.bias}`}
                style={{ left: xPct(Math.max(24, zone.endX - 3)), top: yPct(yBadge) }}
                aria-hidden="true"
              >
                {label}
              </span>
            );
          })}

        {combatFxEnabled &&
          combatPopups.map((ev, idx) => {
            const sign = ev.bias === 'bullish' ? '+' : '-';
            const tag =
              ev.kind === 'FVG_CLEARED'
                ? 'FVG CLEARED'
                : ev.kind === 'OB_BROKEN'
                  ? 'OB BROKEN'
                  : 'OB DEFENDED';
            const xPos = xPct(Math.min(plotW - 44, Math.max(44, xForGlobalIdx(ev.barIndex))));
            const yPos = yPct(yForPrice(ev.price) - idx * 24);
            return (
              <div
                key={ev.id}
                className={`smc-combat-float is-${ev.bias}${ev.kind === 'OB_BROKEN' ? ' is-heavy' : ''}${ev.kind === 'OB_DEFENDED' ? ' is-defend' : ''}`}
                style={{ left: xPos, top: yPos }}
                aria-hidden="true"
              >
                <strong>
                  {sign}
                  {fmtNotionalUsd(ev.notionalUsd)} USDT
                </strong>
                <span>{tag}</span>
              </div>
            );
          })}

        <svg
          className="om-chart-svg"
          viewBox={`0 0 ${plotW} ${plotH}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`${round.symbol} perpetual ${timeframe === '1m' ? '1m' : '1s'} live candlestick chart`}
        >
          {priceTicks.map((t, idx) => (
            <line
              key={`pt-${idx}`}
              x1={0}
              y1={t.y}
              x2={plotW}
              y2={t.y}
              stroke="rgba(50, 59, 63, 0.38)"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}

          {indicators.heatmap && heatmapBands.map((band, bIdx) => (
            <g key={`hm-${bIdx}`}>
              {band.cells.map((cell, cIdx) => (
                <rect
                  key={`hmc-${bIdx}-${cIdx}`}
                  x={cell.x.toFixed(1)}
                  y={(band.y - 2.2).toFixed(1)}
                  width={Math.max(3.5, (plotW / 72) * 0.62).toFixed(1)}
                  height="4.4"
                  rx="2"
                  fill={cell.fill}
                  fillOpacity={cell.opacity}
                />
              ))}
            </g>
          ))}

          {indicators.smc && smcResult && (
            <g className="om-smc-svg-layer" data-testid="smc-svg-layer">
              {smcResult.premiumDiscountZones.map((zone) => {
                if (zone.top < minP || zone.bottom > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(zone.startIndex) - candleW * 0.5);
                const x2 = Math.min(plotW - 4, Math.max(x1 + 8, latestX + slotW * 2));
                const yTop = Math.max(0, Math.min(plotH, yForPrice(zone.top)));
                const yBot = Math.max(0, Math.min(plotH, yForPrice(zone.bottom)));
                const h = Math.max(1.5, Math.abs(yBot - yTop));
                return (
                  <g key={`smcz-${zone.kind}`}>
                    <rect
                      x={x1.toFixed(1)}
                      y={Math.min(yTop, yBot).toFixed(1)}
                      width={Math.max(4, x2 - x1).toFixed(1)}
                      height={h.toFixed(1)}
                      fill={zone.color}
                      fillOpacity="0.14"
                    />
                    {zone.kind === 'Equilibrium' && (
                      <line
                        x1={x1.toFixed(1)}
                        y1={((yTop + yBot) * 0.5).toFixed(1)}
                        x2={x2.toFixed(1)}
                        y2={((yTop + yBot) * 0.5).toFixed(1)}
                        stroke={zone.color}
                        strokeOpacity="0.5"
                        strokeWidth="1"
                        strokeDasharray="3 3"
                        vectorEffect="non-scaling-stroke"
                      />
                    )}
                  </g>
                );
              })}
              {[...smcResult.swingOrderBlocks, ...smcResult.internalOrderBlocks].map((ob) => {
                if (ob.startIndex < visibleStart - 2 || ob.top < minP || ob.bottom > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(ob.startIndex) - candleW * 0.5);
                const x2 = Math.min(plotW - 4, Math.max(x1 + slotW, latestX + slotW * 1.25));
                if (x2 <= x1) return null;
                const yTop = Math.max(0, Math.min(plotH, yForPrice(ob.top)));
                const yBot = Math.max(0, Math.min(plotH, yForPrice(ob.bottom)));
                if (Math.abs(yBot - yTop) < 4) return null;
                const w = x2 - x1;
                if (combatFxEnabled && ob.fillPct > 0.03) {
                  const yCut = Math.max(0, Math.min(plotH, yForPrice(ob.eatenEdge)));
                  const intactY = ob.bias === 'bearish' ? Math.min(yTop, yCut) : Math.min(yCut, yBot);
                  const intactH = ob.bias === 'bearish' ? Math.abs(yCut - yTop) : Math.abs(yBot - yCut);
                  const eatenY = ob.bias === 'bearish' ? Math.min(yCut, yBot) : Math.min(yTop, yCut);
                  const eatenH = ob.bias === 'bearish' ? Math.abs(yBot - yCut) : Math.abs(yCut - yTop);
                  const cutColor = ob.bias === 'bearish' ? '#c8ff3d' : '#ff5d45';
                  return (
                    <g key={ob.id}>
                      <rect
                        x={x1.toFixed(1)}
                        y={eatenY.toFixed(1)}
                        width={w.toFixed(1)}
                        height={Math.max(1, eatenH).toFixed(1)}
                        fill="none"
                        stroke={ob.color}
                        strokeOpacity="0.16"
                        strokeWidth="0.6"
                        strokeDasharray="2 2"
                        vectorEffect="non-scaling-stroke"
                      />
                      <rect
                        x={x1.toFixed(1)}
                        y={intactY.toFixed(1)}
                        width={w.toFixed(1)}
                        height={Math.max(1.5, intactH).toFixed(1)}
                        fill={ob.color}
                        fillOpacity={ob.bordered ? '0.09' : '0.07'}
                        stroke={ob.bordered ? ob.color : 'none'}
                        strokeOpacity={ob.bordered ? '0.38' : undefined}
                        strokeWidth={ob.bordered ? '1' : undefined}
                        vectorEffect="non-scaling-stroke"
                      />
                      <line
                        x1={x1.toFixed(1)}
                        y1={yCut.toFixed(1)}
                        x2={x2.toFixed(1)}
                        y2={yCut.toFixed(1)}
                        stroke={cutColor}
                        strokeWidth="1"
                        strokeOpacity="0.58"
                        vectorEffect="non-scaling-stroke"
                      />
                    </g>
                  );
                }
                return (
                  <rect
                    key={ob.id}
                    x={x1.toFixed(1)}
                    y={Math.min(yTop, yBot).toFixed(1)}
                    width={w.toFixed(1)}
                    height={Math.max(2.2, Math.abs(yBot - yTop)).toFixed(1)}
                    fill={ob.color}
                    fillOpacity={ob.bordered ? '0.09' : '0.06'}
                    stroke={ob.color}
                    strokeOpacity={ob.bordered ? '0.46' : '0.28'}
                    strokeWidth={ob.bordered ? '1' : '0.75'}
                    vectorEffect="non-scaling-stroke"
                  />
                );
              })}
              {smcResult.fairValueGaps.map((fvg) => {
                if (fvg.startIndex < visibleStart - 2 || fvg.top < minP || fvg.bottom > maxP) return null;
                const rawX1 = xForGlobalIdx(fvg.startIndex) - candleW * 0.5;
                const rawX2 = combatFxEnabled
                  ? latestX + slotW * 1.25
                  : xForGlobalIdx(fvg.endIndex) + candleW * 0.5;
                if (rawX2 < 0 || rawX1 > plotW) return null;
                const x1 = Math.max(0, rawX1);
                const x2 = Math.min(plotW - 4, Math.max(x1 + slotW, rawX2));
                const yTop = Math.max(0, Math.min(plotH, yForPrice(fvg.top)));
                const yMid = Math.max(0, Math.min(plotH, yForPrice(fvg.mid)));
                const yBot = Math.max(0, Math.min(plotH, yForPrice(fvg.bottom)));
                if (Math.abs(yBot - yTop) < 4) return null;
                const w = Math.max(4, x2 - x1);
                if (combatFxEnabled && fvg.fillPct > 0.03) {
                  const yCut = Math.max(0, Math.min(plotH, yForPrice(fvg.eatenEdge)));
                  const intactY = fvg.bias === 'bearish' ? Math.min(yTop, yCut) : Math.min(yCut, yBot);
                  const intactH = fvg.bias === 'bearish' ? Math.abs(yCut - yTop) : Math.abs(yBot - yCut);
                  const eatenY = fvg.bias === 'bearish' ? Math.min(yCut, yBot) : Math.min(yTop, yCut);
                  const eatenH = fvg.bias === 'bearish' ? Math.abs(yBot - yCut) : Math.abs(yCut - yTop);
                  const cutColor = fvg.bias === 'bearish' ? '#c8ff3d' : '#ff5d45';
                  return (
                    <g key={fvg.id}>
                      <rect
                        x={x1.toFixed(1)}
                        y={eatenY.toFixed(1)}
                        width={w.toFixed(1)}
                        height={Math.max(1, eatenH).toFixed(1)}
                        fill="none"
                        stroke={fvg.color}
                        strokeOpacity="0.16"
                        strokeWidth="0.6"
                        strokeDasharray="2 2"
                        vectorEffect="non-scaling-stroke"
                      />
                      <rect
                        x={x1.toFixed(1)}
                        y={intactY.toFixed(1)}
                        width={w.toFixed(1)}
                        height={Math.max(1.5, intactH).toFixed(1)}
                        fill={fvg.color}
                        fillOpacity="0.09"
                        stroke={fvg.color}
                        strokeOpacity="0.36"
                        strokeWidth="0.8"
                        vectorEffect="non-scaling-stroke"
                      />
                      <line
                        x1={x1.toFixed(1)}
                        y1={yCut.toFixed(1)}
                        x2={x2.toFixed(1)}
                        y2={yCut.toFixed(1)}
                        stroke={cutColor}
                        strokeWidth="1"
                        strokeOpacity="0.62"
                        vectorEffect="non-scaling-stroke"
                      />
                    </g>
                  );
                }
                return (
                  <g key={fvg.id}>
                    <rect
                      x={x1.toFixed(1)}
                      y={Math.min(yTop, yMid).toFixed(1)}
                      width={w.toFixed(1)}
                      height={Math.max(1, Math.abs(yMid - yTop)).toFixed(1)}
                      fill={fvg.color}
                      fillOpacity="0.08"
                      stroke={fvg.color}
                      strokeOpacity="0.32"
                      strokeWidth="0.8"
                      vectorEffect="non-scaling-stroke"
                    />
                    <rect
                      x={x1.toFixed(1)}
                      y={Math.min(yMid, yBot).toFixed(1)}
                      width={w.toFixed(1)}
                      height={Math.max(1, Math.abs(yBot - yMid)).toFixed(1)}
                      fill={fvg.color}
                      fillOpacity="0.08"
                      stroke={fvg.color}
                      strokeOpacity="0.32"
                      strokeWidth="0.8"
                      vectorEffect="non-scaling-stroke"
                    />
                  </g>
                );
              })}
              {combatFxEnabled &&
                shatterGhosts.map((ghost) => {
                  if (ghost.top < minP || ghost.bottom > maxP) return null;
                  const x1 = Math.max(0, xForGlobalIdx(ghost.startIndex) - candleW * 0.5);
                  const x2 = Math.min(plotW - 4, Math.max(x1 + slotW, latestX + slotW * 1.25));
                  const yTop = Math.max(0, Math.min(plotH, yForPrice(ghost.top)));
                  const yBot = Math.max(0, Math.min(plotH, yForPrice(ghost.bottom)));
                  const flashColor = ghost.color;
                  const impactX = xForGlobalIdx(ghost.barIndex);
                  const { shards, cracks } = buildGlassShatter(
                    ghost.id,
                    x1,
                    Math.min(yTop, yBot),
                    Math.max(22, x2 - x1),
                    Math.max(10, Math.abs(yBot - yTop)),
                    impactX,
                    ghost.bias === 'bullish',
                  );
                  return (
                    <g key={`shatter-${ghost.id}`} className="smc-shatter-group">
                      {shards.map((shard, sIdx) => (
                        <polygon
                          key={`shard-${sIdx}`}
                          className="smc-shatter-shard"
                          points={shard.points}
                          fill={flashColor}
                          fillOpacity={(shard.fillOpacity * 0.62).toFixed(2)}
                          stroke={flashColor}
                          strokeWidth="0.85"
                          strokeOpacity="0.46"
                          vectorEffect="non-scaling-stroke"
                          style={
                            {
                              '--cx': `${shard.crackDx.toFixed(1)}px`,
                              '--cy': `${shard.crackDy.toFixed(1)}px`,
                              '--sx': `${shard.dx.toFixed(1)}px`,
                              '--sy': `${shard.dy.toFixed(1)}px`,
                              '--sr': `${shard.rot.toFixed(1)}deg`,
                              animationDelay: `${shard.delayMs}ms`,
                            } as React.CSSProperties
                          }
                        />
                      ))}
                      {cracks.map((pts, cIdx) => (
                        <polyline
                          key={`crack-${cIdx}`}
                          className="smc-shatter-crack"
                          points={pts}
                          fill="none"
                          stroke={flashColor}
                          strokeOpacity="0.54"
                          strokeWidth="0.85"
                          strokeLinejoin="miter"
                          vectorEffect="non-scaling-stroke"
                        />
                      ))}
                    </g>
                  );
                })}
              {smcResult.mtfLevels.map((lvl) => {
                if (lvl.price < minP || lvl.price > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(lvl.startIndex));
                const y = yForPrice(lvl.price);
                return (
                  <line
                    key={lvl.id}
                    x1={x1.toFixed(1)}
                    y1={y.toFixed(1)}
                    x2={(plotW - 4).toFixed(1)}
                    y2={y.toFixed(1)}
                    stroke={lvl.color}
                    strokeWidth="1.15"
                    strokeOpacity="0.78"
                    strokeDasharray={dashForSmcStyle(lvl.style)}
                    vectorEffect="non-scaling-stroke"
                  />
                );
              })}
              {smcResult.trailingSwings.map((sw) => {
                if (sw.price < minP || sw.price > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(sw.startIndex));
                const y = yForPrice(sw.price);
                return (
                  <line
                    key={`trail-${sw.kind}`}
                    x1={x1.toFixed(1)}
                    y1={y.toFixed(1)}
                    x2={(plotW - 4).toFixed(1)}
                    y2={y.toFixed(1)}
                    stroke={sw.color}
                    strokeWidth="1.2"
                    strokeOpacity="0.82"
                    vectorEffect="non-scaling-stroke"
                  />
                );
              })}
              {smcResult.structures.map((st) => {
                if (st.x2Index < visibleStart || st.price < minP || st.price > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(st.x1Index));
                const x2 = Math.min(plotW, xForGlobalIdx(st.x2Index));
                if (x2 <= x1) return null;
                const y = yForPrice(st.price);
                return (
                  <line
                    key={st.id}
                    x1={x1.toFixed(1)}
                    y1={y.toFixed(1)}
                    x2={x2.toFixed(1)}
                    y2={y.toFixed(1)}
                    stroke={st.color}
                    strokeWidth={st.internal ? '1.1' : '1.45'}
                    strokeOpacity={st.internal ? '0.84' : '0.95'}
                    strokeDasharray={dashForSmcStyle(st.lineStyle)}
                    vectorEffect="non-scaling-stroke"
                  />
                );
              })}
              {smcResult.equalHighsLows.map((eq) => {
                if (eq.x2Index < visibleStart) return null;
                if ((eq.y1 < minP && eq.y2 < minP) || (eq.y1 > maxP && eq.y2 > maxP)) return null;
                const x1 = Math.max(0, xForGlobalIdx(eq.x1Index));
                const x2 = Math.min(plotW, xForGlobalIdx(eq.x2Index));
                if (x2 <= x1) return null;
                return (
                  <line
                    key={eq.id}
                    x1={x1.toFixed(1)}
                    y1={yForPrice(eq.y1).toFixed(1)}
                    x2={x2.toFixed(1)}
                    y2={yForPrice(eq.y2).toFixed(1)}
                    stroke={eq.color}
                    strokeWidth="1.2"
                    strokeDasharray="2 3"
                    vectorEffect="non-scaling-stroke"
                  />
                );
              })}
            </g>
          )}

          {indicators.volume && candles.map((c, idx) => {
            if (c.volume <= 0) return null;
            const cx = startOffset + (idx + 0.5) * slotW;
            const vh = Math.max(2, (c.volume / maxVol) * volMaxH);
            const color = c.isBull ? 'rgba(200, 255, 61, 0.26)' : 'rgba(255, 93, 69, 0.28)';
            return (
              <rect
                key={`v-${idx}`}
                x={(cx - candleW / 2).toFixed(1)}
                y={(volBaseY - vh).toFixed(1)}
                width={candleW.toFixed(1)}
                height={vh.toFixed(1)}
                fill={color}
              />
            );
          })}

          {indicators.volume && volMaPath && (
            <path
              d={volMaPath}
              fill="none"
              stroke="#ffd74a"
              strokeWidth="1.35"
              strokeOpacity="0.88"
              vectorEffect="non-scaling-stroke"
            />
          )}

          {indicators.vwap && vwapPath && (
            <path
              d={vwapPath}
              fill="none"
              stroke="#ffd74a"
              strokeWidth="1.35"
              strokeOpacity="0.72"
              strokeDasharray="4 3"
              vectorEffect="non-scaling-stroke"
            />
          )}

          {customIndicatorOverlays.length > 0 && (
            <g className="om-custom-indicators-layer" data-testid="custom-indicators-svg">
              {customIndicatorOverlays.map(({ ev, midPath, upperPath, lowerPath }) => (
                <g key={ev.spec.id}>
                  {upperPath && (
                    <path
                      d={upperPath}
                      fill="none"
                      stroke={ev.spec.color}
                      strokeWidth="1.1"
                      strokeOpacity="0.56"
                      strokeDasharray="3 3"
                      vectorEffect="non-scaling-stroke"
                    />
                  )}
                  {lowerPath && (
                    <path
                      d={lowerPath}
                      fill="none"
                      stroke={ev.spec.color}
                      strokeWidth="1.1"
                      strokeOpacity="0.56"
                      strokeDasharray="3 3"
                      vectorEffect="non-scaling-stroke"
                    />
                  )}
                  {midPath && (
                    <path
                      d={midPath}
                      fill="none"
                      stroke={ev.spec.color}
                      strokeWidth={ev.spec.kind === 'BBANDS' || ev.spec.kind === 'DONCHIAN' ? '1.2' : '1.45'}
                      strokeOpacity="0.9"
                      vectorEffect="non-scaling-stroke"
                    />
                  )}
                </g>
              ))}
            </g>
          )}

          {agentOverlayPaths.length > 0 && (
            <g className="om-agent-indicators-layer" data-testid="agent-indicators-svg">
              {agentOverlayPaths.map(({ series, path, lastPt }) => (
                <g key={`ag-svg-${series.name}`}>
                  <path
                    d={path}
                    fill="none"
                    stroke={series.color}
                    strokeWidth="1.65"
                    strokeOpacity="0.95"
                    strokeDasharray="6 2"
                    vectorEffect="non-scaling-stroke"
                  />
                  {lastPt && (
                    <circle
                      cx={lastPt.x.toFixed(1)}
                      cy={lastPt.y.toFixed(1)}
                      r="3"
                      fill={series.color}
                      stroke="#090d12"
                      strokeWidth="1"
                    />
                  )}
                </g>
              ))}
            </g>
          )}

          {entryY !== null && entryLineX1 < plotW && (
            <g className="arena-cost-line-group">
              <line
                className="arena-cost-line-core"
                data-testid="arena-entry-line"
                x1={entryLineX1.toFixed(1)}
                y1={entryY}
                x2={plotW}
                y2={entryY}
                stroke={costLineColor}
                strokeWidth={isAvgCost ? '1.8' : '1.5'}
                strokeOpacity="0.72"
                strokeDasharray={isAvgCost ? '8 3' : '6 4'}
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}
          {breakevenY !== null && breakevenLineX2 > breakevenLineX1 && (
            <g className="arena-breakeven-line-group">
              <line
                className={`arena-breakeven-line${breakevenInProfit ? ' is-profit' : ''}`}
                data-testid="arena-breakeven-line"
                x1={breakevenLineX1.toFixed(1)}
                y1={breakevenY}
                x2={breakevenLineX2.toFixed(1)}
                y2={breakevenY}
                stroke={breakevenInProfit ? '#28ff8a' : '#ffd74a'}
                strokeWidth="1.6"
                strokeDasharray="3 3"
                strokeOpacity={breakevenInProfit ? '0.95' : '0.72'}
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}
          {snipeTargetTpY !== null && snipeTpLineX1 < plotW && (
            <line
              className="arena-snipe-target-line is-tp"
              data-testid="arena-snipe-tp-line"
              x1={snipeTpLineX1.toFixed(1)}
              y1={snipeTargetTpY}
              x2={plotW}
              y2={snipeTargetTpY}
              stroke="#38bdf8"
              strokeWidth="1.35"
              strokeDasharray="7 4"
              strokeOpacity="0.85"
              vectorEffect="non-scaling-stroke"
            />
          )}
          {snipeTargetSlY !== null && snipeSlLineX1 < plotW && (
            <line
              className="arena-snipe-target-line is-sl"
              data-testid="arena-snipe-sl-line"
              x1={snipeSlLineX1.toFixed(1)}
              y1={snipeTargetSlY}
              x2={plotW}
              y2={snipeTargetSlY}
              stroke="#ffb347"
              strokeWidth="1.35"
              strokeDasharray="7 4"
              strokeOpacity="0.85"
              vectorEffect="non-scaling-stroke"
            />
          )}

          <line
            x1={0}
            y1={latestY}
            x2={plotW}
            y2={latestY}
            stroke={latestCandle.isBull ? 'rgba(200, 255, 61, 0.55)' : 'rgba(255, 93, 69, 0.55)'}
            strokeWidth="1"
            strokeDasharray="2 3"
            vectorEffect="non-scaling-stroke"
          />

          {candles.map((c, idx) => {
            const cx = startOffset + (idx + 0.5) * slotW;
            const yHigh = yForPrice(c.high);
            const yLow = yForPrice(c.low);
            const yOpen = yForPrice(c.open);
            const yClose = yForPrice(c.close);
            const bodyTop = Math.min(yOpen, yClose);
            const bodyH = Math.max(1.8, Math.abs(yClose - yOpen));
            const smcCandleColor =
              indicators.smc && smcConfig.showTrend ? smcResult?.candleColors[visibleStart + idx] ?? null : null;
            const color = smcCandleColor ?? (c.isBull ? '#c8ff3d' : '#ff5d45');
            return (
              <g key={`k-${idx}`} data-candle={c.isBull ? 'bull' : 'bear'}>
                <line
                  x1={cx.toFixed(1)}
                  y1={yHigh.toFixed(1)}
                  x2={cx.toFixed(1)}
                  y2={yLow.toFixed(1)}
                  stroke={color}
                  strokeWidth="1.2"
                  vectorEffect="non-scaling-stroke"
                />
                <rect
                  x={(cx - candleW / 2).toFixed(1)}
                  y={bodyTop.toFixed(1)}
                  width={candleW.toFixed(1)}
                  height={bodyH.toFixed(1)}
                  fill={color}
                  rx="0.5"
                />
              </g>
            );
          })}

          {hover && (
            <g className="om-crosshair" data-testid="chart-crosshair" aria-hidden="true">
              <line
                x1={hover.x.toFixed(1)}
                y1={0}
                x2={hover.x.toFixed(1)}
                y2={plotH}
                stroke="rgba(233, 231, 222, 0.6)"
                strokeWidth="1"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
              />
              <line
                x1={0}
                y1={hover.y.toFixed(1)}
                x2={plotW}
                y2={hover.y.toFixed(1)}
                stroke="rgba(233, 231, 222, 0.6)"
                strokeWidth="1"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}

        </svg>

        {/* Level tags render after the main SVG so they stay strictly above every dashed level line. */}
        <div className="arena-level-tags-layer" data-testid="arena-level-tags-layer">
          {entryTagText !== null && entryY !== null && (
            <span
              ref={entryTagRef}
              key={`cost-${round.position_stacks ?? 1}`}
              className={`arena-level-tag tag-entry${isLongPos ? ' is-long' : isShortPos ? ' is-short' : ''}${isAvgCost ? ' tag-cost' : ''}`}
              data-testid="arena-entry-tag"
              data-label-align="left"
              data-label-x={entryTagLeft.toFixed(1)}
              data-label-width={entryTagWidth.toFixed(1)}
              style={{ top: yPct(entryY) }}
            >
              {entryTagText}
            </span>
          )}
          {breakevenTagText !== null && breakevenY !== null && (
            <span
              ref={breakevenTagRef}
              className={`arena-level-tag tag-be${breakevenInProfit ? ' is-profit' : ''}${beTagOffsetRight ? ' is-offset-right' : ''}`}
              data-testid="arena-breakeven-tag"
              data-label-align={beTagOffsetRight ? 'right' : 'left'}
              data-label-x={breakevenTagLeft.toFixed(1)}
              data-label-width={breakevenTagWidth.toFixed(1)}
              style={{ top: yPct(breakevenY) }}
            >
              {breakevenTagText}
            </span>
          )}
          {snipeTpTagText !== null && snipeTargetTpY !== null && (
            <span
              ref={snipeTpTagRef}
              className="arena-level-tag tag-snipe-tp"
              data-testid="arena-snipe-tp-tag"
              data-label-align="left"
              data-label-x={snipeTpTagLeft.toFixed(1)}
              data-label-width={snipeTpTagWidth.toFixed(1)}
              style={{ top: yPct(snipeTargetTpY) }}
            >
              {snipeTpTagText}
            </span>
          )}
          {snipeSlTagText !== null && snipeTargetSlY !== null && (
            <span
              ref={snipeSlTagRef}
              className="arena-level-tag tag-snipe-sl"
              data-testid="arena-snipe-sl-tag"
              data-label-align="left"
              data-label-x={snipeSlTagLeft.toFixed(1)}
              data-label-width={snipeSlTagWidth.toFixed(1)}
              style={{ top: yPct(snipeTargetSlY) }}
            >
              {snipeSlTagText}
            </span>
          )}
        </div>

        {chartViewport.mode === 'manual' && (
          <button
            type="button"
            className="om-live-btn"
            data-testid="chart-live-btn"
            onClick={(e) => {
              e.stopPropagation();
              resetViewportToLive();
            }}
            onMouseDown={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}
          >
            LIVE ⇥
          </button>
        )}
      </div>

      {/* Crisp Native HTML Right Price Axis (Zero Distortion) */}
      <div
        ref={priceAxisRef}
        className={`om-price-axis${isYAxisDragging ? ' is-dragging' : ''}`}
        data-testid="chart-price-axis"
        data-y-zoom={effectiveYAxisZoom.toFixed(3)}
        role="group"
        aria-label="Price axis scale"
        onMouseDown={handlePriceAxisMouseDown}
        onDoubleClick={handlePriceAxisDoubleClick}
      >
        {priceTicks.map((t, idx) => (
          <span
            key={`pa-${idx}`}
            className={`om-price-tick${t.isMajor ? ' is-major' : ''}`}
            style={{ top: t.topPct }}
          >
            {fmtPrice(t.price)}
          </span>
        ))}
        <span
          className={`om-axis-live-pill ${latestCandle.isBull ? 'is-bull' : 'is-bear'}`}
          style={{ top: latestYPct }}
        >
          {fmtPrice(lastPrice)}
        </span>
        {hover && (
          <span
            className="om-axis-crosshair-label"
            data-testid="chart-crosshair-price"
            style={{ top: yPct(hover.y) }}
          >
            {fmtPrice(hover.price)}
          </span>
        )}
      </div>

      {/* OpenMarket-Style CVD Sub-Pane (Smooth Dual-Color Area vs EMA Baseline) */}
      {indicators.cvd && (
      <>
      <div className="om-cvd-pane" data-testid="arena-cvd-pane">
        <div className="om-cvd-legend" aria-hidden="true">
          <strong>CVD // 1S</strong>
          <span className={latestCvdBull ? 'om-up' : 'om-down'}>{fmtCompactDelta(latestCvdItem.cvd)}</span>
          <span className="om-cvd-ema-lbl">EMA {fmtCompactDelta(latestCvdItem.ema)}</span>
          {cvdDivergence && (
            <em className={`om-cvd-div ${cvdDivergence === 'BULL DIV' ? 'om-up' : 'om-down'}`}>
              {cvdDivergence}
            </em>
          )}
        </div>
        <svg
          className="om-chart-svg"
          viewBox={`0 0 ${plotW} ${cvdH}`}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="cvdGradUp" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#c8ff3d" stopOpacity="0.32" />
              <stop offset="100%" stopColor="#c8ff3d" stopOpacity="0.03" />
            </linearGradient>
            <linearGradient id="cvdGradDown" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#ff5d45" stopOpacity="0.04" />
              <stop offset="100%" stopColor="#ff5d45" stopOpacity="0.34" />
            </linearGradient>
            <clipPath id="cvdClipUp">
              <path d={emaClipAbove} />
            </clipPath>
            <clipPath id="cvdClipDown">
              <path d={emaClipBelow} />
            </clipPath>
          </defs>

          <line
            x1={0}
            y1={cvdZeroY}
            x2={plotW}
            y2={cvdZeroY}
            stroke="rgba(137, 145, 148, 0.28)"
            strokeWidth="1"
            strokeDasharray="3 3"
            vectorEffect="non-scaling-stroke"
          />

          {emaLinePath && (
            <path
              d={emaLinePath}
              fill="none"
              stroke="rgba(233, 231, 222, 0.28)"
              strokeWidth="1"
              strokeDasharray="3 3"
              vectorEffect="non-scaling-stroke"
            />
          )}

          {cvdAreaPath && (
            <g clipPath="url(#cvdClipUp)">
              <path d={cvdAreaPath} fill="url(#cvdGradUp)" />
              <path
                d={cvdLinePath}
                fill="none"
                stroke="#c8ff3d"
                strokeWidth="1.75"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}

          {cvdAreaPath && (
            <g clipPath="url(#cvdClipDown)">
              <path d={cvdAreaPath} fill="url(#cvdGradDown)" />
              <path
                d={cvdLinePath}
                fill="none"
                stroke="#ff5d45"
                strokeWidth="1.75"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}
        </svg>
      </div>

      {/* Native HTML Right CVD Axis (Aligned 1:1 with Price Axis) */}
      <div className="om-cvd-axis" aria-hidden="true">
        {cvdTicks.map((t, idx) => (
          <span key={`ct-${idx}`} className="om-price-tick" style={{ top: t.topPct }}>
            {t.val === 0 ? '0' : fmtCompactDelta(t.val)}
          </span>
        ))}
        <span
          className="om-cvd-ema-pill"
          style={{ top: cvdYPct(yForCvd(latestCvdItem.ema)) }}
        >
          {fmtCompactDelta(latestCvdItem.ema)}
        </span>
        <span
          className={`om-axis-live-pill ${latestCvdBull ? 'is-bull' : 'is-bear'}`}
          style={{ top: cvdYPct(yForCvd(latestCvdItem.cvd)) }}
        >
          {fmtCompactDelta(latestCvdItem.cvd)}
        </span>
      </div>

      </>
      )}

      {/* Crisp Native HTML Bottom Time Axis (Zero Distortion) */}
      <div className="om-time-axis" aria-hidden="true">
        {timeTicks.map((t, idx) => (
          <span key={`ta-${idx}`} className="om-time-tick" style={{ left: t.leftPct }}>
            {t.label}
          </span>
        ))}
        {hover && (
          <span
            className="om-time-crosshair-label"
            data-testid="chart-crosshair-time"
            style={{ left: `${Math.max(5, Math.min(95, (hover.x / plotW) * 100)).toFixed(2)}%` }}
          >
            {hover.timeLabel}
          </span>
        )}
      </div>
      <div className="om-axis-corner" aria-hidden="true">{timeframe === '1m' ? '1m' : '1s'}</div>
    </div>
  );
}
