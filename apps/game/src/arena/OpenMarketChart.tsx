import { useEffect, useMemo, useRef, useState } from 'react';
import type { ArenaRoundSnapshot } from '../api/arena-client.ts';
import type { FireControlTelemetry } from './fire-control.ts';
import { SmcConfigDrawer } from './SmcConfigDrawer.tsx';
import { arenaSfx } from './arena-sfx.ts';
import {
  computeSmartMoneyConcepts,
  DEFAULT_SMC_CONFIG,
  type SmcCombatEvent,
  type SmcConfig,
  type SmcLineStyle,
} from './smart-money-concepts.ts';

function fmtNotionalUsd(usd: number): string {
  const abs = Math.max(0, usd);
  if (abs >= 1_000_000) return `${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${(abs / 1_000).toFixed(1)}K`;
  return `${Math.round(abs)}`;
}

interface ShatterShard {
  readonly points: string;
  readonly dx: number;
  readonly dy: number;
  readonly rot: number;
  readonly delayMs: number;
}

function buildShatterEffect(
  x1: number,
  yTop: number,
  w: number,
  h: number,
  isBullish: boolean,
): { readonly shards: readonly ShatterShard[]; readonly cracks: readonly string[] } {
  const effH = Math.max(6, h);
  const effW = Math.max(18, w);
  const y0 = yTop;
  const y1 = y0 + effH;
  const xC1 = x1 + effW * 0.32;
  const xC2 = x1 + effW * 0.68;
  const xEnd = x1 + effW;
  const yM1 = y0 + effH * 0.44;
  const yM2 = y0 + effH * 0.58;
  const dir = isBullish ? -1 : 1;

  const p = (x: number, y: number) => `${x.toFixed(1)},${y.toFixed(1)}`;
  const shards: ShatterShard[] = [
    {
      points: `${p(x1, y0)} ${p(xC1, y0)} ${p(xC1 - effW * 0.06, yM1)} ${p(x1, yM2)}`,
      dx: -11,
      dy: dir * 38,
      rot: -16,
      delayMs: 0,
    },
    {
      points: `${p(x1, yM2)} ${p(xC1 - effW * 0.06, yM1)} ${p(xC1 + effW * 0.04, y1)} ${p(x1, y1)}`,
      dx: -8,
      dy: dir * 16,
      rot: 13,
      delayMs: 18,
    },
    {
      points: `${p(xC1, y0)} ${p(xC2, y0)} ${p(xC2 - effW * 0.05, yM2)} ${p(xC1 - effW * 0.06, yM1)}`,
      dx: -2,
      dy: dir * 28,
      rot: -9,
      delayMs: 8,
    },
    {
      points: `${p(xC1 - effW * 0.06, yM1)} ${p(xC2 - effW * 0.05, yM2)} ${p(xC2 + effW * 0.03, y1)} ${p(xC1 + effW * 0.04, y1)}`,
      dx: 3,
      dy: dir * 22,
      rot: 11,
      delayMs: 24,
    },
    {
      points: `${p(xC2, y0)} ${p(xEnd, y0)} ${p(xEnd, yM1)} ${p(xC2 - effW * 0.05, yM2)}`,
      dx: 12,
      dy: dir * 34,
      rot: 18,
      delayMs: 12,
    },
    {
      points: `${p(xC2 - effW * 0.05, yM2)} ${p(xEnd, yM1)} ${p(xEnd, y1)} ${p(xC2 + effW * 0.03, y1)}`,
      dx: 9,
      dy: dir * 18,
      rot: -14,
      delayMs: 28,
    },
  ];

  const cracks = [
    `${p(x1 + effW * 0.06, yM2)} ${p(xC1 - effW * 0.06, yM1)} ${p(xC2 - effW * 0.05, yM2)} ${p(xEnd - effW * 0.04, yM1)}`,
    `${p(xC1, y0)} ${p(xC1 - effW * 0.06, yM1)} ${p(xC1 + effW * 0.04, y1)}`,
    `${p(xC2, y0)} ${p(xC2 - effW * 0.05, yM2)} ${p(xC2 + effW * 0.03, y1)}`,
  ];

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
const SMC_CONFIG_STORAGE_KEY = 'deep_liquidity.smc_config.v1';
const VISIBLE_BAR_WINDOW = 60;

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

function readStoredSmcConfig(): SmcConfig {
  try {
    const raw = window.localStorage.getItem(SMC_CONFIG_STORAGE_KEY);
    if (!raw) return DEFAULT_SMC_CONFIG;
    const parsed = JSON.parse(raw) as Partial<SmcConfig>;
    const merged: SmcConfig = { ...DEFAULT_SMC_CONFIG, ...parsed };
    // Auto-migrate legacy TradingView blue/pink OB defaults to SNIPED Obsidian palette
    return {
      ...merged,
      internalBullishOrderBlockColor:
        merged.internalBullishOrderBlockColor === '#3179f5' ? '#c8ff3d' : merged.internalBullishOrderBlockColor,
      internalBearishOrderBlockColor:
        merged.internalBearishOrderBlockColor === '#f77c80' ? '#ff5d45' : merged.internalBearishOrderBlockColor,
      swingBullishOrderBlockColor:
        merged.swingBullishOrderBlockColor === '#1848cc' ? '#c8ff3d' : merged.swingBullishOrderBlockColor,
      swingBearishOrderBlockColor:
        merged.swingBearishOrderBlockColor === '#b22833' ? '#ff5d45' : merged.swingBearishOrderBlockColor,
    };
  } catch {
    return DEFAULT_SMC_CONFIG;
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
}: {
  readonly round: ArenaRoundSnapshot;
  readonly laserShot: { readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null;
  readonly hitCallouts: readonly HitCalloutItem[];
  readonly fireControl?: FireControlTelemetry;
}) {
  const [indicators, setIndicators] = useState<ChartIndicatorsState>(() => readStoredIndicators());
  const [smcConfig, setSmcConfig] = useState<SmcConfig>(() => readStoredSmcConfig());
  const [menuOpen, setMenuOpen] = useState(false);
  const [smcConfigOpen, setSmcConfigOpen] = useState(false);
  const [combatPopups, setCombatPopups] = useState<readonly SmcCombatEvent[]>([]);
  const [shatterGhosts, setShatterGhosts] = useState<readonly SmcCombatEvent[]>([]);
  const seenCombatIdsRef = useRef<Set<string>>(new Set());
  const prevVisibleZoneIdsRef = useRef<Set<string>>(new Set());
  const combatRoundRef = useRef<string>('');
  const combatTimersRef = useRef<number[]>([]);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const updateSmcConfig = (next: SmcConfig) => {
    setSmcConfig(next);
    try {
      window.localStorage.setItem(SMC_CONFIG_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage errors in restricted contexts.
    }
  };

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

  useEffect(() => {
    if (!menuOpen && !smcConfigOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
        setSmcConfigOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setMenuOpen(false); setSmcConfigOpen(false); }
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [menuOpen, smcConfigOpen]);

  const activeIndicatorCount = INDICATOR_META.filter((item) => indicators[item.key]).length;

  // Pure plot coordinate space (right price axis & bottom time axis are native HTML so text NEVER distorts)
  const plotW = 900;
  const plotH = 500;
  const padTop = 18;
  const padBottom = 8;
  const innerH = plotH - padTop - padBottom;

  const history = round.history;
  const allCandles = useMemo(
    () =>
      history.map((pt, idx) => {
        const prevClose = idx > 0 ? (history[idx - 1].close ?? history[idx - 1].price) : pt.price;
        const close = pt.close ?? pt.price;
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
    [history],
  );

  const smcResult = useMemo(
    () => (indicators.smc ? computeSmartMoneyConcepts(allCandles, smcConfig) : null),
    [allCandles, indicators.smc, smcConfig],
  );

  const combatFxEnabled = indicators.smc && smcConfig.showCombatFx !== false;

  // Cleanup pending combat FX timers on unmount
  useEffect(() => {
    return () => {
      for (const t of combatTimersRef.current) {
        window.clearTimeout(t);
      }
      combatTimersRef.current = [];
    };
  }, []);

  // Trigger live-only SMC combat callouts, zone shatter ghosts & subtle SFX (strictly for zones visible on the previous frame)
  useEffect(() => {
    if (!smcResult) {
      prevVisibleZoneIdsRef.current = new Set();
      return;
    }
    const winStart = Math.max(0, allCandles.length - VISIBLE_BAR_WINDOW);
    const currentVisibleIds = new Set<string>([
      ...smcResult.swingOrderBlocks.filter((ob) => ob.startIndex >= winStart).map((ob) => ob.id),
      ...smcResult.internalOrderBlocks.filter((ob) => ob.startIndex >= winStart).map((ob) => ob.id),
      ...smcResult.fairValueGaps.filter((fvg) => fvg.endIndex >= winStart).map((fvg) => fvg.id),
    ]);
    if (combatRoundRef.current !== round.round_id) {
      combatRoundRef.current = round.round_id;
      seenCombatIdsRef.current = new Set(smcResult.combatEvents.map((e) => e.id));
      prevVisibleZoneIdsRef.current = currentVisibleIds;
      for (const t of combatTimersRef.current) {
        window.clearTimeout(t);
      }
      combatTimersRef.current = [];
      setCombatPopups([]);
      setShatterGhosts([]);
      return;
    }
    const prevVisibleIds = prevVisibleZoneIdsRef.current;
    prevVisibleZoneIdsRef.current = currentVisibleIds;

    if (!combatFxEnabled) {
      for (const ev of smcResult.combatEvents) {
        seenCombatIdsRef.current.add(ev.id);
      }
      return;
    }
    const latestIdx = allCandles.length - 1;
    // Deduplicate same-bar events and strictly require the broken zone to have been visibly rendered on the previous frame
    const dedupMap = new Map<string, SmcCombatEvent>();
    for (const ev of smcResult.combatEvents) {
      if (seenCombatIdsRef.current.has(ev.id)) continue;
      seenCombatIdsRef.current.add(ev.id);
      if (ev.barIndex < latestIdx - 2) continue;
      const wasVisible = prevVisibleIds.has(ev.zoneId);
      if (ev.kind === 'FVG_CLEARED' || ev.kind === 'OB_BROKEN') {
        if (!wasVisible) continue;
      } else if (!wasVisible && !currentVisibleIds.has(ev.zoneId)) {
        continue;
      }
      const key = `${ev.kind}:${ev.bias}:${ev.barIndex}`;
      const existing = dedupMap.get(key);
      if (!existing || ev.notionalUsd > existing.notionalUsd) {
        dedupMap.set(key, ev);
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
    }, 780);
    combatTimersRef.current.push(popupTimer);

    if (shatterFresh.length > 0) {
      const ghostTimer = window.setTimeout(() => {
        setShatterGhosts((prev) => prev.filter((item) => !freshIds.has(item.id)));
        combatTimersRef.current = combatTimersRef.current.filter((id) => id !== ghostTimer);
      }, 480);
      combatTimersRef.current.push(ghostTimer);
    }
  }, [allCandles.length, combatFxEnabled, round.round_id, smcResult]);

  const visibleStart = Math.max(0, allCandles.length - VISIBLE_BAR_WINDOW);
  const candles = allCandles.slice(visibleStart);

  const lastCandle = candles[candles.length - 1];
  const lastPrice = round.mark_price;
  const scaleValues = candles.flatMap((c) => [c.high, c.low]);
  if (round.entry_price !== null) scaleValues.push(round.entry_price);
  const sMin = Math.min(...scaleValues);
  const sMax = Math.max(...scaleValues);
  const spread = sMax - sMin;
  const padPrice = spread > 0 ? spread * 0.24 : Math.max(0.1, lastPrice * 0.0008);
  const minP = sMin - padPrice;
  const maxP = sMax + padPrice;
  const rangeP = Math.max(1e-9, maxP - minP);

  const yForPrice = (p: number) => padTop + (1 - (p - minP) / rangeP) * innerH;
  const yPct = (y: number) => `${Math.max(3, Math.min(97, (y / plotH) * 100)).toFixed(2)}%`;

  const changeVal = lastCandle.close - lastCandle.open;
  const changePct = lastCandle.open > 0 ? (changeVal / lastCandle.open) * 100 : 0;
  const isBarUp = changeVal >= 0;

  const slotCount = Math.max(candles.length + 6, 66);
  const slotW = plotW / slotCount;
  const candleW = Math.max(3, Math.min(9, slotW * 0.62));
  const startOffset = (slotCount - 6 - candles.length) * slotW;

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
  const latestVolMa = volMaPoints[volMaPoints.length - 1]?.avg ?? lastCandle.volume;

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
    if (lastCandle.low <= prevMinP && latestCvdItem.cvd > prevMinCvd && latestCvdBull) {
      cvdDivergence = 'BULL DIV';
    } else if (lastCandle.high >= prevMaxP && latestCvdItem.cvd < prevMaxCvd && !latestCvdBull) {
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
    const colCount = Math.min(72, slotCount);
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
      for (let c = 0; c < colCount - 4; c++) {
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

  const latestX = startOffset + (candles.length - 0.5) * slotW;
  const latestY = yForPrice(lastPrice);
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
          : activeFireControl?.strikeAction === 'STRIKE_LONG'
            ? 'reticle-strike-long'
            : activeFireControl?.strikeAction === 'STRIKE_SHORT'
              ? 'reticle-strike-short'
              : 'reticle-aiming';

  const entryY = round.entry_price !== null ? yForPrice(round.entry_price) : null;
  const isAvgCost = (round.position_stacks ?? 0) > 1;
  const isLongPos = round.position_side === 'LONG';
  const isShortPos = round.position_side === 'SHORT';
  const sidePrefix = isLongPos ? 'LONG // ' : isShortPos ? 'SHORT // ' : '';
  const costLineColor = isLongPos ? '#c8ff3d' : isShortPos ? '#ff5d45' : '#e9e7de';
  const tpY =
    round.target_price !== null && round.target_price >= minP && round.target_price <= maxP
      ? yForPrice(round.target_price)
      : null;
  const liqY =
    round.liquidation_price !== null &&
    round.liquidation_price >= minP &&
    round.liquidation_price <= maxP
      ? yForPrice(round.liquidation_price)
      : null;

  const timeTicks = [0.1, 0.3, 0.5, 0.7, 0.9].map((f) => {
    const cIdx = Math.min(candles.length - 1, Math.max(0, Math.floor(f * (candles.length - 1))));
    const cx = startOffset + (cIdx + 0.5) * slotW;
    return {
      leftPct: `${Math.max(5, Math.min(95, (cx / plotW) * 100)).toFixed(2)}%`,
      label: fmtTimeShort(candles[cIdx].timestamp),
    };
  });

  return (
    <div className={`om-chart-grid${indicators.cvd ? '' : ' is-no-cvd'}`} data-testid="arena-price-chart">
      {/* Main Plot Area (SVG graphics + crisp HTML overlays) */}
      <div className="om-plot-area">
        <div className="om-chart-legend" aria-hidden="true">
          <div className="om-legend-title">
            <strong>{round.symbol}</strong>
            <span>BITGET PERP // 1S</span>
            {round.position_side !== 'FLAT' && (
              <em className={round.position_side === 'LONG' ? 'om-up' : 'om-down'}>
                {round.position_side} {round.effective_leverage}x{isAvgCost ? ` · x${round.position_stacks}` : ''}
              </em>
            )}
          </div>
          <div className="om-legend-ohlc">
            <span>O <b>{fmtPrice(lastCandle.open)}</b></span>
            <span>H <b>{fmtPrice(lastCandle.high)}</b></span>
            <span>L <b>{fmtPrice(lastCandle.low)}</b></span>
            <span>C <b>{fmtPrice(lastCandle.close)}</b></span>
            <span className={isBarUp ? 'om-up' : 'om-down'}>
              {`${isBarUp ? '+' : ''}${changeVal.toFixed(2)} (${isBarUp ? '+' : ''}${changePct.toFixed(2)}%)`}
            </span>
          </div>
          <div className="om-legend-vol">
            {indicators.volume && (
              <>
                <span>VOL <b>{lastCandle.volume.toFixed(2)}</b></span>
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
        </div>

        <div className="om-ind-control" ref={menuRef}>
          <div className="om-ind-toolbar">
            {indicators.smc && (
              <button
                type="button"
                className={`om-ind-btn om-smc-cfg-btn${smcConfigOpen ? ' is-open' : ''}`}
                data-testid="smc-config-btn"
                onClick={() => {
                  setSmcConfigOpen((prev) => !prev);
                  setMenuOpen(false);
                }}
              >
                <span>SMC CFG</span>
              </button>
            )}
            <button
              type="button"
              className={`om-ind-btn${menuOpen ? ' is-open' : ''}`}
              data-testid="chart-indicators-btn"
              aria-expanded={menuOpen}
              onClick={() => {
                setMenuOpen((prev) => !prev);
                setSmcConfigOpen(false);
              }}
            >
              <span>INDICATORS</span>
              <b>{activeIndicatorCount}/{INDICATOR_META.length}</b>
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
            </div>
          )}
          {smcConfigOpen && (
            <SmcConfigDrawer
              config={smcConfig}
              onChange={updateSmcConfig}
              onClose={() => setSmcConfigOpen(false)}
            />
          )}
        </div>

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

        {entryY !== null && round.entry_price !== null && (
          <span
            key={`cost-${round.position_stacks ?? 1}`}
            className={`arena-level-tag tag-entry${isLongPos ? ' is-long' : isShortPos ? ' is-short' : ''}${isAvgCost ? ' tag-cost' : ''}`}
            style={{ top: yPct(entryY) }}
          >
            {isAvgCost
              ? `${sidePrefix}AVG COST x${round.position_stacks} · $${fmtPrice(round.entry_price)}`
              : `${sidePrefix}ENTRY $${fmtPrice(round.entry_price)}`}
          </span>
        )}
        {tpY !== null && round.target_price !== null && (
          <span className="arena-level-tag tag-tp" style={{ top: yPct(tpY) }}>
            TP {fmtPrice(round.target_price)}
          </span>
        )}
        {liqY !== null && round.liquidation_price !== null && (
          <span className="arena-level-tag tag-liq" style={{ top: yPct(liqY) }}>
            LIQ {fmtPrice(round.liquidation_price)}
          </span>
        )}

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

        {hitCallouts.map((callout, idx) => (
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
              endX: Math.min(plotW - 4, Math.max(Math.max(0, xForGlobalIdx(ob.startIndex) - candleW * 0.5) + slotW, latestX + slotW * 1.4)),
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
              endX: Math.min(plotW - 4, Math.max(Math.max(0, xForGlobalIdx(fvg.startIndex) - candleW * 0.5) + slotW, xForGlobalIdx(fvg.endIndex) + candleW * 0.5)),
              fillPct: fvg.fillPct,
              impulseUsd: fvg.impulseUsd,
              eatenUsd: fvg.eatenUsd,
            })),
          ].map((zone) => {
            if (zone.top < minP || zone.bottom > maxP) return null;
            const rawX1 = xForGlobalIdx(zone.startIndex) - candleW * 0.5;
            if (zone.endX < 0 || rawX1 > plotW) return null;
            const yTop = Math.max(0, Math.min(plotH, yForPrice(zone.top)));
            const yBot = Math.max(0, Math.min(plotH, yForPrice(zone.bottom)));
            const h = Math.abs(yBot - yTop);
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
          aria-label={`${round.symbol} perpetual 1s live candlestick chart`}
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
                if (ob.top < minP || ob.bottom > maxP) return null;
                const x1 = Math.max(0, xForGlobalIdx(ob.startIndex) - candleW * 0.5);
                const x2 = plotW - 2;
                if (x2 <= x1) return null;
                const yTop = Math.max(0, Math.min(plotH, yForPrice(ob.top)));
                const yBot = Math.max(0, Math.min(plotH, yForPrice(ob.bottom)));
                const w = x2 - x1;
                if (combatFxEnabled && ob.fillPct > 0.03 && ob.fillPct < 0.99) {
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
                if (fvg.top < minP || fvg.bottom > maxP) return null;
                const rawX1 = xForGlobalIdx(fvg.startIndex) - candleW * 0.5;
                const rawX2 = xForGlobalIdx(fvg.endIndex) + candleW * 0.5;
                if (rawX2 < 0 || rawX1 > plotW) return null;
                const x1 = Math.max(0, rawX1);
                const x2 = Math.min(plotW - 2, Math.max(x1 + slotW, rawX2));
                const yTop = Math.max(0, Math.min(plotH, yForPrice(fvg.top)));
                const yMid = Math.max(0, Math.min(plotH, yForPrice(fvg.mid)));
                const yBot = Math.max(0, Math.min(plotH, yForPrice(fvg.bottom)));
                const w = Math.max(4, x2 - x1);
                if (combatFxEnabled && fvg.fillPct > 0.03 && fvg.fillPct < 0.99) {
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
                  const rawRight =
                    ghost.kind === 'OB_BROKEN'
                      ? latestX + slotW * 1.4
                      : xForGlobalIdx(ghost.endIndex) + candleW * 0.5;
                  const x2 = Math.min(plotW - 2, Math.max(x1 + slotW, rawRight));
                  const yTop = Math.max(0, Math.min(plotH, yForPrice(ghost.top)));
                  const yBot = Math.max(0, Math.min(plotH, yForPrice(ghost.bottom)));
                  const flashColor = ghost.color;
                  const { shards, cracks } = buildShatterEffect(
                    x1,
                    Math.min(yTop, yBot),
                    Math.max(16, x2 - x1),
                    Math.max(6, Math.abs(yBot - yTop)),
                    ghost.bias === 'bullish',
                  );
                  return (
                    <g key={`shatter-${ghost.id}`} className="smc-shatter-group">
                      {cracks.map((pts, cIdx) => (
                        <polyline
                          key={`crack-${cIdx}`}
                          className="smc-shatter-crack"
                          points={pts}
                          fill="none"
                          stroke="#f4f4f0"
                          strokeWidth="1.2"
                          strokeLinecap="square"
                          vectorEffect="non-scaling-stroke"
                        />
                      ))}
                      {shards.map((shard, sIdx) => (
                        <polygon
                          key={`shard-${sIdx}`}
                          className="smc-shatter-shard"
                          points={shard.points}
                          fill={flashColor}
                          fillOpacity="0.20"
                          stroke={flashColor}
                          strokeWidth="1.25"
                          strokeOpacity="0.88"
                          vectorEffect="non-scaling-stroke"
                          style={
                            {
                              '--sx': `${shard.dx}px`,
                              '--sy': `${shard.dy}px`,
                              '--sr': `${shard.rot}deg`,
                              animationDelay: `${shard.delayMs}ms`,
                            } as React.CSSProperties
                          }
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

          {entryY !== null && (
            <g className="arena-cost-line-group">
              <line
                className="arena-cost-line-core"
                x1={0}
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
          {tpY !== null && (
            <line x1={0} y1={tpY} x2={plotW} y2={tpY} stroke="#c8ff3d" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          )}
          {liqY !== null && (
            <line x1={0} y1={liqY} x2={plotW} y2={liqY} stroke="#ff5d45" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          )}

          <line
            x1={0}
            y1={latestY}
            x2={plotW}
            y2={latestY}
            stroke={lastCandle.isBull ? 'rgba(200, 255, 61, 0.55)' : 'rgba(255, 93, 69, 0.55)'}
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

        </svg>
      </div>

      {/* Crisp Native HTML Right Price Axis (Zero Distortion) */}
      <div className="om-price-axis" aria-hidden="true">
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
          className={`om-axis-live-pill ${lastCandle.isBull ? 'is-bull' : 'is-bear'}`}
          style={{ top: latestYPct }}
        >
          {fmtPrice(lastPrice)}
        </span>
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
      </div>
      <div className="om-axis-corner" aria-hidden="true">1s</div>
    </div>
  );
}
