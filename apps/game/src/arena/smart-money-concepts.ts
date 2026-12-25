/**
 * Smart Money Concepts [LuxAlgo] — Full 1:1 TypeScript port of `Smart Money Concepts.ps`
 */

export type SmcMode = 'Historical' | 'Present';
export type SmcStyle = 'Colored' | 'Monochrome';
export type SmcStructureFilter = 'All' | 'BOS' | 'CHoCH';
export type SmcLabelSize = 'Tiny' | 'Small' | 'Normal';
export type SmcObFilter = 'Atr' | 'Cumulative Mean Range';
export type SmcObMitigation = 'Close' | 'High/Low';
export type SmcLineStyle = 'Solid' | 'Dashed' | 'Dotted';
export type SmcFvgTimeframe = '' | '5s' | '15s' | '1m' | '5m';

export interface SmcConfig {
  readonly mode: SmcMode;
  readonly style: SmcStyle;
  readonly showTrend: boolean;

  readonly showInternals: boolean;
  readonly showInternalBull: SmcStructureFilter;
  readonly internalBullColor: string;
  readonly showInternalBear: SmcStructureFilter;
  readonly internalBearColor: string;
  readonly internalFilterConfluence: boolean;
  readonly internalStructureSize: SmcLabelSize;

  readonly showStructure: boolean;
  readonly showSwingBull: SmcStructureFilter;
  readonly swingBullColor: string;
  readonly showSwingBear: SmcStructureFilter;
  readonly swingBearColor: string;
  readonly swingStructureSize: SmcLabelSize;
  readonly showSwings: boolean;
  readonly swingsLength: number;
  readonly showHighLowSwings: boolean;

  readonly showInternalOrderBlocks: boolean;
  readonly internalOrderBlocksSize: number;
  readonly showSwingOrderBlocks: boolean;
  readonly swingOrderBlocksSize: number;
  readonly orderBlockFilter: SmcObFilter;
  readonly orderBlockMitigation: SmcObMitigation;
  readonly orderBlockMaxAgeBars?: number;
  readonly fvgMaxAgeBars?: number;
  readonly internalBullishOrderBlockColor: string;
  readonly internalBearishOrderBlockColor: string;
  readonly swingBullishOrderBlockColor: string;
  readonly swingBearishOrderBlockColor: string;

  readonly showEqualHighsLows: boolean;
  readonly equalHighsLowsLength: number;
  readonly equalHighsLowsThreshold: number;
  readonly equalHighsLowsSize: SmcLabelSize;

  readonly showFairValueGaps: boolean;
  readonly fairValueGapsThreshold: boolean;
  readonly fairValueGapsTimeframe: SmcFvgTimeframe;
  readonly fairValueGapsBullColor: string;
  readonly fairValueGapsBearColor: string;
  readonly fairValueGapsExtend: number;
  readonly showCombatFx?: boolean;

  readonly showMtf1mLevels: boolean;
  readonly mtf1mLevelsStyle: SmcLineStyle;
  readonly mtf1mLevelsColor: string;
  readonly showDailyLevels: boolean;
  readonly dailyLevelsStyle: SmcLineStyle;
  readonly dailyLevelsColor: string;
  readonly showWeeklyLevels: boolean;
  readonly weeklyLevelsStyle: SmcLineStyle;
  readonly weeklyLevelsColor: string;
  readonly showMonthlyLevels: boolean;
  readonly monthlyLevelsStyle: SmcLineStyle;
  readonly monthlyLevelsColor: string;

  readonly showPremiumDiscountZones: boolean;
  readonly premiumZoneColor: string;
  readonly equilibriumZoneColor: string;
  readonly discountZoneColor: string;
}

export const MONO_BULLISH = '#b2b5be';
export const MONO_BEARISH = '#5d606b';

export const LUXALGO_ORIGINAL_SMC_CONFIG: SmcConfig = {
  mode: 'Historical',
  style: 'Colored',
  showTrend: false,

  showInternals: true,
  showInternalBull: 'All',
  internalBullColor: '#089981',
  showInternalBear: 'All',
  internalBearColor: '#f23645',
  internalFilterConfluence: false,
  internalStructureSize: 'Tiny',

  showStructure: true,
  showSwingBull: 'All',
  swingBullColor: '#089981',
  showSwingBear: 'All',
  swingBearColor: '#f23645',
  swingStructureSize: 'Small',
  showSwings: false,
  swingsLength: 50,
  showHighLowSwings: true,

  showInternalOrderBlocks: true,
  internalOrderBlocksSize: 5,
  showSwingOrderBlocks: false,
  swingOrderBlocksSize: 5,
  orderBlockFilter: 'Atr',
  orderBlockMitigation: 'High/Low',
  orderBlockMaxAgeBars: 0,
  fvgMaxAgeBars: 0,
  internalBullishOrderBlockColor: '#3179f5',
  internalBearishOrderBlockColor: '#f77c80',
  swingBullishOrderBlockColor: '#1848cc',
  swingBearishOrderBlockColor: '#b22833',

  showEqualHighsLows: true,
  equalHighsLowsLength: 3,
  equalHighsLowsThreshold: 0.1,
  equalHighsLowsSize: 'Tiny',

  showFairValueGaps: false,
  fairValueGapsThreshold: true,
  fairValueGapsTimeframe: '',
  fairValueGapsBullColor: '#00ff68',
  fairValueGapsBearColor: '#ff0008',
  fairValueGapsExtend: 1,

  showMtf1mLevels: false,
  mtf1mLevelsStyle: 'Solid',
  mtf1mLevelsColor: '#2157f3',
  showDailyLevels: false,
  dailyLevelsStyle: 'Solid',
  dailyLevelsColor: '#2157f3',
  showWeeklyLevels: false,
  weeklyLevelsStyle: 'Solid',
  weeklyLevelsColor: '#2157f3',
  showMonthlyLevels: false,
  monthlyLevelsStyle: 'Solid',
  monthlyLevelsColor: '#2157f3',

  showPremiumDiscountZones: false,
  premiumZoneColor: '#f23645',
  equilibriumZoneColor: '#878b94',
  discountZoneColor: '#089981',
};

export const DEFAULT_SMC_CONFIG: SmcConfig = {
  ...LUXALGO_ORIGINAL_SMC_CONFIG,
  internalBullColor: '#c8ff3d',
  internalBearColor: '#ff5d45',
  swingBullColor: '#c8ff3d',
  swingBearColor: '#ff5d45',
  showSwings: true,
  swingsLength: 30,
  showSwingOrderBlocks: true,
  internalBullishOrderBlockColor: '#c8ff3d',
  internalBearishOrderBlockColor: '#ff5d45',
  swingBullishOrderBlockColor: '#c8ff3d',
  swingBearishOrderBlockColor: '#ff5d45',
  showFairValueGaps: true,
  fairValueGapsBullColor: '#c8ff3d',
  fairValueGapsBearColor: '#ff5d45',
  orderBlockMaxAgeBars: 45,
  fvgMaxAgeBars: 30,
  fairValueGapsExtend: 6,
  showCombatFx: true,
  showMtf1mLevels: true,
  mtf1mLevelsStyle: 'Dashed',
  mtf1mLevelsColor: '#ffd74a',
  showPremiumDiscountZones: true,
  premiumZoneColor: '#ff5d45',
  equilibriumZoneColor: '#899194',
  discountZoneColor: '#c8ff3d',
};

export interface SmcInputBar {
  readonly open: number;
  readonly high: number;
  readonly low: number;
  readonly close: number;
  readonly volume?: number;
  readonly flow?: number;
  readonly timestamp: string;
}

export interface SmcStructureLine {
  readonly id: string;
  readonly internal: boolean;
  readonly bias: 'bullish' | 'bearish';
  readonly tag: 'BOS' | 'CHoCH';
  readonly x1Index: number;
  readonly x2Index: number;
  readonly labelIndex: number;
  readonly price: number;
  readonly color: string;
  readonly lineStyle: SmcLineStyle;
  readonly labelSize: SmcLabelSize;
}

export interface SmcSwingPointLabel {
  readonly id: string;
  readonly tag: 'HH' | 'HL' | 'LH' | 'LL';
  readonly bias: 'bullish' | 'bearish';
  readonly barIndex: number;
  readonly price: number;
  readonly color: string;
}

export interface SmcEqualHighLow {
  readonly id: string;
  readonly tag: 'EQH' | 'EQL';
  readonly bias: 'bullish' | 'bearish';
  readonly x1Index: number;
  readonly y1: number;
  readonly x2Index: number;
  readonly y2: number;
  readonly labelIndex: number;
  readonly color: string;
  readonly labelSize: SmcLabelSize;
}

export interface SmcOrderBlockBox {
  readonly id: string;
  readonly internal: boolean;
  readonly bias: 'bullish' | 'bearish';
  readonly startIndex: number;
  readonly top: number;
  readonly bottom: number;
  readonly color: string;
  readonly bordered: boolean;
  readonly impulseUsd: number;
  readonly eatenUsd: number;
  readonly fillPct: number;
  readonly eatenEdge: number;
}

export interface SmcFairValueGapBox {
  readonly id: string;
  readonly bias: 'bullish' | 'bearish';
  readonly startIndex: number;
  readonly endIndex: number;
  readonly top: number;
  readonly mid: number;
  readonly bottom: number;
  readonly color: string;
  readonly impulseUsd: number;
  readonly eatenUsd: number;
  readonly fillPct: number;
  readonly eatenEdge: number;
}

export interface SmcCombatEvent {
  readonly id: string;
  readonly zoneId: string;
  readonly kind: 'FVG_CLEARED' | 'OB_BROKEN' | 'OB_DEFENDED';
  readonly bias: 'bullish' | 'bearish';
  readonly barIndex: number;
  readonly price: number;
  readonly notionalUsd: number;
  readonly top: number;
  readonly bottom: number;
  readonly startIndex: number;
  readonly endIndex: number;
  readonly color: string;
}

export interface SmcTrailingSwingLevel {
  readonly kind: 'top' | 'bottom';
  readonly tag: 'Strong High' | 'Weak High' | 'Strong Low' | 'Weak Low';
  readonly startIndex: number;
  readonly price: number;
  readonly color: string;
}

export interface SmcZoneBox {
  readonly kind: 'Premium' | 'Equilibrium' | 'Discount';
  readonly startIndex: number;
  readonly endIndex: number;
  readonly top: number;
  readonly bottom: number;
  readonly labelIndex: number;
  readonly labelPrice: number;
  readonly color: string;
}

export interface SmcMtfLevelLine {
  readonly id: string;
  readonly tag: string;
  readonly startIndex: number;
  readonly price: number;
  readonly color: string;
  readonly style: SmcLineStyle;
}

export interface SmcComputationResult {
  readonly structures: readonly SmcStructureLine[];
  readonly swingPoints: readonly SmcSwingPointLabel[];
  readonly equalHighsLows: readonly SmcEqualHighLow[];
  readonly internalOrderBlocks: readonly SmcOrderBlockBox[];
  readonly swingOrderBlocks: readonly SmcOrderBlockBox[];
  readonly fairValueGaps: readonly SmcFairValueGapBox[];
  readonly trailingSwings: readonly SmcTrailingSwingLevel[];
  readonly premiumDiscountZones: readonly SmcZoneBox[];
  readonly mtfLevels: readonly SmcMtfLevelLine[];
  readonly candleColors: readonly (string | null)[];
  readonly internalTrendBias: 1 | -1 | 0;
  readonly swingTrendBias: 1 | -1 | 0;
  readonly combatEvents: readonly SmcCombatEvent[];
}

interface MutablePivot {
  currentLevel: number | null;
  lastLevel: number | null;
  crossed: boolean;
  barTime: number;
  barIndex: number;
}

interface MutableOrderBlock {
  readonly id: string;
  readonly barHigh: number;
  readonly barLow: number;
  readonly barIndex: number;
  readonly createdAtBar: number;
  readonly bias: 1 | -1;
  readonly impulseUsd: number;
  eatenUsd: number;
  fillPct: number;
  eatenEdge: number;
  lastDefendBar: number;
}

interface MutableFvg {
  readonly id: string;
  readonly top: number;
  readonly bottom: number;
  readonly bias: 1 | -1;
  readonly startIndex: number;
  readonly endIndex: number;
  readonly createdAtBar: number;
  readonly color: string;
  readonly impulseUsd: number;
  eatenUsd: number;
  fillPct: number;
  eatenEdge: number;
}

interface LegTracker {
  leg: 0 | 1;
}

const BULLISH_LEG = 1 as const;
const BEARISH_LEG = 0 as const;
const BULLISH = 1 as const;
const BEARISH = -1 as const;

function parseTimeMs(iso: string, fallbackIdx: number): number {
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : fallbackIdx * 1000;
}

function stepLeg(
  tracker: LegTracker,
  bars: readonly SmcInputBar[],
  i: number,
  size: number,
  allowPlateauTie = false,
): { readonly newPivot: boolean; readonly pivotLow: boolean; readonly pivotHigh: boolean } {
  if (i < size) {
    return { newPivot: false, pivotLow: false, pivotHigh: false };
  }
  const candHigh = bars[i - size].high;
  const candLow = bars[i - size].low;
  let highestRecent = -Infinity;
  let lowestRecent = Infinity;
  for (let k = i - size + 1; k <= i; k++) {
    if (bars[k].high > highestRecent) highestRecent = bars[k].high;
    if (bars[k].low < lowestRecent) lowestRecent = bars[k].low;
  }
  const prevLeg = tracker.leg;
  if (candHigh > highestRecent) {
    tracker.leg = BEARISH_LEG;
  } else if (candLow < lowestRecent) {
    tracker.leg = BULLISH_LEG;
  } else if (allowPlateauTie) {
    if (
      prevLeg === BULLISH_LEG &&
      candHigh === highestRecent &&
      lowestRecent < candLow &&
      bars[i].close < candHigh
    ) {
      tracker.leg = BEARISH_LEG;
    } else if (
      prevLeg === BEARISH_LEG &&
      candLow === lowestRecent &&
      highestRecent > candHigh &&
      bars[i].close > candLow
    ) {
      tracker.leg = BULLISH_LEG;
    }
  }
  const diff = tracker.leg - prevLeg;
  return {
    newPivot: diff !== 0,
    pivotLow: diff === 1,
    pivotHigh: diff === -1,
  };
}

function matchesStructureFilter(filter: SmcStructureFilter, tag: 'BOS' | 'CHoCH'): boolean {
  if (filter === 'All') return true;
  return filter === tag;
}

function timeframeBucketId(timeMs: number, tf: '1m' | 'D' | 'W' | 'M'): number {
  if (tf === '1m') return Math.floor(timeMs / 60_000);
  const d = new Date(timeMs);
  if (tf === 'D') {
    return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) / 86_400_000;
  }
  if (tf === 'W') {
    const dayFloor = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    const dow = (d.getUTCDay() + 6) % 7;
    return (dayFloor - dow * 86_400_000) / (7 * 86_400_000);
  }
  return d.getUTCFullYear() * 12 + d.getUTCMonth();
}

function computeMtfPair(
  bars: readonly SmcInputBar[],
  timesMs: readonly number[],
  tf: '1m' | 'D' | 'W' | 'M',
  prefix: string,
  style: SmcLineStyle,
  color: string,
): SmcMtfLevelLine[] {
  if (bars.length < 4) return [];
  const lastBucket = timeframeBucketId(timesMs[timesMs.length - 1], tf);
  let currStart = timesMs.length - 1;
  while (currStart > 0 && timeframeBucketId(timesMs[currStart - 1], tf) === lastBucket) {
    currStart--;
  }

  let leftIdx = 0;
  let rightIdx = currStart;
  if (currStart > 0) {
    const prevBucket = timeframeBucketId(timesMs[currStart - 1], tf);
    leftIdx = currStart - 1;
    while (leftIdx > 0 && timeframeBucketId(timesMs[leftIdx - 1], tf) === prevBucket) {
      leftIdx--;
    }
  } else {
    leftIdx = 0;
    rightIdx = Math.max(1, Math.floor(bars.length / 2));
  }

  let topVal = -Infinity;
  let topIdx = leftIdx;
  let botVal = Infinity;
  let botIdx = leftIdx;
  for (let k = leftIdx; k < rightIdx; k++) {
    if (bars[k].high > topVal) {
      topVal = bars[k].high;
      topIdx = k;
    }
    if (bars[k].low < botVal) {
      botVal = bars[k].low;
      botIdx = k;
    }
  }
  if (!Number.isFinite(topVal) || !Number.isFinite(botVal)) return [];

  return [
    {
      id: `mtf-${prefix}-h`,
      tag: `P${prefix}H`,
      startIndex: topIdx,
      price: topVal,
      color,
      style,
    },
    {
      id: `mtf-${prefix}-l`,
      tag: `P${prefix}L`,
      startIndex: botIdx,
      price: botVal,
      color,
      style,
    },
  ];
}

export function computeSmartMoneyConcepts(
  bars: readonly SmcInputBar[],
  config: SmcConfig,
): SmcComputationResult {
  const n = bars.length;
  if (n === 0) {
    return {
      structures: [],
      swingPoints: [],
      equalHighsLows: [],
      internalOrderBlocks: [],
      swingOrderBlocks: [],
      fairValueGaps: [],
      trailingSwings: [],
      premiumDiscountZones: [],
      mtfLevels: [],
      candleColors: [],
      internalTrendBias: 0,
      swingTrendBias: 0,
      combatEvents: [],
    };
  }

  const isMono = config.style === 'Monochrome';
  const swingBullishColor = isMono ? MONO_BULLISH : config.swingBullColor;
  const swingBearishColor = isMono ? MONO_BEARISH : config.swingBearColor;
  const internalBullishColor = isMono ? MONO_BULLISH : config.internalBullColor;
  const internalBearishColor = isMono ? MONO_BEARISH : config.internalBearColor;
  const fvgBullColor = isMono ? MONO_BULLISH : config.fairValueGapsBullColor;
  const fvgBearColor = isMono ? MONO_BEARISH : config.fairValueGapsBearColor;
  const premiumColor = isMono ? MONO_BEARISH : config.premiumZoneColor;
  const discountColor = isMono ? MONO_BULLISH : config.discountZoneColor;

  const swingHigh: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };
  const swingLow: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };
  const internalHigh: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };
  const internalLow: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };
  const equalHigh: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };
  const equalLow: MutablePivot = { currentLevel: null, lastLevel: null, crossed: false, barTime: 0, barIndex: 0 };

  let swingTrendBias: 1 | -1 | 0 = 0;
  let internalTrendBias: 1 | -1 | 0 = 0;

  const swingLegTracker: LegTracker = { leg: 0 };
  const internalLegTracker: LegTracker = { leg: 0 };
  const equalLegTracker: LegTracker = { leg: 0 };

  const trailing = {
    top: null as number | null,
    bottom: null as number | null,
    barTime: 0,
    barIndex: 0,
    lastTopTime: 0,
    lastTopIndex: 0,
    lastBottomTime: 0,
    lastBottomIndex: 0,
  };

  const parsedHighs: number[] = [];
  const parsedLows: number[] = [];
  const timesMs: number[] = [];

  const swingOrderBlocks: MutableOrderBlock[] = [];
  const internalOrderBlocks: MutableOrderBlock[] = [];
  const activeFvgs: MutableFvg[] = [];
  const combatEvents: SmcCombatEvent[] = [];
  const barNotionalUsd = (b: SmcInputBar | undefined): number => {
    if (!b) return 0;
    const vol = b.volume !== undefined ? Math.max(0, b.volume) : Math.abs(b.flow ?? 0) * 10;
    return vol * b.close;
  };
  const opposingNotionalUsd = (b: SmcInputBar, attackerIsBull: boolean): number => {
    const total = barNotionalUsd(b);
    if (total <= 0) return 0;
    if (b.flow !== undefined) {
      const alignedFlow = attackerIsBull ? Math.max(0, b.flow) : Math.max(0, -b.flow);
      if (alignedFlow > 0) {
        return Math.max(alignedFlow * b.close, total * 0.55);
      }
    }
    const barBull = b.close >= b.open;
    return barBull === attackerIsBull ? total * 0.7 : total * 0.35;
  };

  const historicalStructures: SmcStructureLine[] = [];
  const presentStructureBySlot: Record<'ibull' | 'ibear' | 'sbull' | 'sbear', SmcStructureLine | null> = {
    ibull: null,
    ibear: null,
    sbull: null,
    sbear: null,
  };

  let swingPoints: SmcSwingPointLabel[] = [];
  const historicalEquals: SmcEqualHighLow[] = [];
  let presentEqh: SmcEqualHighLow | null = null;
  let presentEql: SmcEqualHighLow | null = null;

  const candleColors: (string | null)[] = new Array(n).fill(null);

  const swingsLen = Math.max(5, Math.min(150, Math.round(config.swingsLength)));
  const eqLen = Math.max(1, Math.min(50, Math.round(config.equalHighsLowsLength)));

  let cumTr = 0;
  let atrRma = 0;
  let cumAbsFvgDelta = 0;

  const fvgTfSec =
    config.fairValueGapsTimeframe === '5s'
      ? 5
      : config.fairValueGapsTimeframe === '15s'
        ? 15
        : config.fairValueGapsTimeframe === '1m'
          ? 60
          : config.fairValueGapsTimeframe === '5m'
            ? 300
            : 0;
  interface HtfCandle {
    bucket: number;
    open: number;
    high: number;
    low: number;
    close: number;
    startIndex: number;
  }
  const completedHtf: HtfCandle[] = [];
  let formingHtf: HtfCandle | null = null;

  const internalObMaxAge = Math.max(0, Math.round(config.orderBlockMaxAgeBars ?? 0));
  const swingObMaxAge = internalObMaxAge > 0 ? Math.round(internalObMaxAge * 1.35) : 0;
  const fvgMaxAge = Math.max(0, Math.round(config.fvgMaxAgeBars ?? 0));
  const micro1sMode = internalObMaxAge > 0;

  const isMitigatedBetween = (
    top: number,
    bot: number,
    bias: 1 | -1,
    fromIdx: number,
    toIdxInclusive: number,
  ): boolean => {
    for (let m = fromIdx; m <= toIdxInclusive; m++) {
      const b = bars[m];
      if (!b) continue;
      if (bias === BEARISH) {
        const src = config.orderBlockMitigation === 'Close' ? b.close : b.high;
        if (src > top) return true;
      } else {
        const src = config.orderBlockMitigation === 'Close' ? b.close : b.low;
        if (src < bot) return true;
      }
    }
    return false;
  };

  const commitOrderBlock = (
    parsedIndex: number,
    rawTop: number,
    rawBot: number,
    internal: boolean,
    bias: 1 | -1,
    currentIdx: number,
    atrNow: number,
    clampBoundary?: number,
  ) => {
    let obTop = Math.max(rawTop, rawBot);
    let obBot = Math.min(rawTop, rawBot);

    if (micro1sMode) {
      const refPrice = bars[currentIdx]?.close ?? obTop;
      const minThick = Math.max(atrNow * 0.45, refPrice * 0.00008);
      if (obTop - obBot < minThick) {
        const cStart = Math.max(0, parsedIndex - 1);
        const cEnd = Math.min(Math.max(0, currentIdx - 1), parsedIndex + 1);
        for (let k = cStart; k <= cEnd; k++) {
          if (bias === BULLISH) {
            obTop = Math.max(obTop, Math.min(bars[k].high, bars[currentIdx].close));
          } else {
            obBot = Math.min(obBot, Math.max(bars[k].low, bars[currentIdx].close));
          }
        }
      }
      if (obTop - obBot < minThick) {
        if (bias === BULLISH) {
          obTop = obBot + minThick;
        } else {
          obBot = obTop - minThick;
        }
      }
      if (clampBoundary !== undefined) {
        if (bias === BULLISH && clampBoundary > obBot + minThick * 0.35) {
          obTop = Math.min(obTop, clampBoundary);
        } else if (bias === BEARISH && clampBoundary < obTop - minThick * 0.35) {
          obBot = Math.max(obBot, clampBoundary);
        }
      }
    }

    if (obTop <= obBot && micro1sMode) return;
    if (micro1sMode && isMitigatedBetween(obTop, obBot, bias, parsedIndex + 1, currentIdx)) {
      return;
    }

    let clusterUsd = 0;
    const uStart = Math.max(0, parsedIndex - 1);
    const uEnd = Math.min(bars.length - 1, Math.min(currentIdx, parsedIndex + 1));
    for (let k = uStart; k <= uEnd; k++) {
      clusterUsd += barNotionalUsd(bars[k]);
    }
    const impulseUsd = micro1sMode ? Math.max(barNotionalUsd(bars[parsedIndex]), clusterUsd) : Math.max(barNotionalUsd(bars[parsedIndex]), clusterUsd * 0.5);

    const target = internal ? internalOrderBlocks : swingOrderBlocks;
    if (micro1sMode) {
      const newH = Math.max(1e-9, obTop - obBot);
      const dupIdx = target.findIndex((existing) => {
        if (existing.bias !== bias) return false;
        const interTop = Math.min(existing.barHigh, obTop);
        const interBot = Math.max(existing.barLow, obBot);
        const inter = interTop - interBot;
        if (inter <= 0) return false;
        const minH = Math.max(1e-9, Math.min(existing.barHigh - existing.barLow, newH));
        return inter / minH >= 0.55;
      });
      if (dupIdx >= 0) {
        return;
      }
    }

    const ob: MutableOrderBlock = {
      id: `${internal ? 'iob' : 'sob'}-${bias === BULLISH ? 'bull' : 'bear'}-${timesMs[parsedIndex] ?? parsedIndex}`,
      barHigh: obTop,
      barLow: obBot,
      barIndex: parsedIndex,
      createdAtBar: currentIdx,
      bias,
      impulseUsd,
      eatenUsd: 0,
      fillPct: 0,
      eatenEdge: bias === BEARISH ? obBot : obTop,
      lastDefendBar: -999,
    };
    if (target.length >= 100) {
      target.pop();
    }
    target.unshift(ob);
  };

  const storeOrderBlock = (
    pivot: MutablePivot,
    internal: boolean,
    bias: 1 | -1,
    currentIdx: number,
    atrNow = 0,
  ) => {
    const rawStart = Math.max(0, Math.min(pivot.barIndex, currentIdx));
    const maxLookback = micro1sMode ? (internal ? 28 : 56) : currentIdx + 1;
    const start = Math.max(rawStart, currentIdx - maxLookback);
    const endExclusive = Math.max(start + 1, currentIdx);
    let parsedIndex = -1;

    if (bias === BEARISH) {
      let maxVal = -Infinity;
      for (let k = start; k < endExclusive; k++) {
        const cTop = Math.max(parsedHighs[k], parsedLows[k]);
        const cBot = Math.min(parsedHighs[k], parsedLows[k]);
        if (micro1sMode && isMitigatedBetween(cTop, cBot, BEARISH, k + 1, currentIdx)) {
          continue;
        }
        if (parsedHighs[k] > maxVal || (micro1sMode && parsedHighs[k] === maxVal)) {
          maxVal = parsedHighs[k];
          parsedIndex = k;
        }
      }
    } else {
      let minVal = Infinity;
      for (let k = start; k < endExclusive; k++) {
        const cTop = Math.max(parsedHighs[k], parsedLows[k]);
        const cBot = Math.min(parsedHighs[k], parsedLows[k]);
        if (micro1sMode && isMitigatedBetween(cTop, cBot, BULLISH, k + 1, currentIdx)) {
          continue;
        }
        if (parsedLows[k] < minVal || (micro1sMode && parsedLows[k] === minVal)) {
          minVal = parsedLows[k];
          parsedIndex = k;
        }
      }
    }

    if (parsedIndex < 0) {
      if (micro1sMode) return;
      parsedIndex = start;
    }

    const obTop = Math.max(parsedHighs[parsedIndex], parsedLows[parsedIndex]);
    const obBot = Math.min(parsedHighs[parsedIndex], parsedLows[parsedIndex]);
    commitOrderBlock(parsedIndex, obTop, obBot, internal, bias, currentIdx, atrNow);
  };

  for (let i = 0; i < n; i++) {
    const bar = bars[i];
    const tMs = parseTimeMs(bar.timestamp, i);
    timesMs.push(tMs);

    const prevClose = i > 0 ? bars[i - 1].close : bar.close;
    const tr =
      i === 0
        ? bar.high - bar.low
        : Math.max(bar.high - bar.low, Math.abs(bar.high - prevClose), Math.abs(bar.low - prevClose));
    cumTr += tr;
    if (i < 200) {
      atrRma = cumTr / (i + 1);
    } else {
      atrRma = (atrRma * 199 + tr) / 200;
    }
    const atrMeasure = atrRma;
    const cumMeanRange = i === 0 ? tr : cumTr / i;
    const volatilityMeasure = config.orderBlockFilter === 'Atr' ? atrMeasure : cumMeanRange;
    const highVolatilityBar = volatilityMeasure > 0 && bar.high - bar.low >= 2 * volatilityMeasure;
    parsedHighs.push(highVolatilityBar ? bar.low : bar.high);
    parsedLows.push(highVolatilityBar ? bar.high : bar.low);

    if (config.showHighLowSwings || config.showPremiumDiscountZones) {
      if (trailing.top !== null && bar.high >= trailing.top) {
        trailing.top = bar.high;
        trailing.lastTopTime = tMs;
        trailing.lastTopIndex = i;
      }
      if (trailing.bottom !== null && bar.low <= trailing.bottom) {
        trailing.bottom = bar.low;
        trailing.lastBottomTime = tMs;
        trailing.lastBottomIndex = i;
      }
    }

    if (config.showFairValueGaps) {
      for (let fIdx = activeFvgs.length - 1; fIdx >= 0; fIdx--) {
        const fvg = activeFvgs[fIdx];
        if (fvgMaxAge > 0 && i - fvg.createdAtBar > fvgMaxAge) {
          activeFvgs.splice(fIdx, 1);
          continue;
        }
        const height = Math.max(1e-9, fvg.top - fvg.bottom);
        if (fvg.bias === BEARISH) {
          if (bar.high > fvg.bottom) {
            const pen = Math.min(fvg.top, bar.high);
            if (pen > fvg.eatenEdge) {
              fvg.eatenEdge = pen;
              fvg.fillPct = Math.max(0, Math.min(1, (fvg.eatenEdge - fvg.bottom) / height));
            }
            fvg.eatenUsd += opposingNotionalUsd(bar, true);
          }
          if (bar.high > fvg.top) {
            if (i > fvg.startIndex + 1) {
              combatEvents.push({
                id: `fvg-clear-${fvg.id}`,
                zoneId: fvg.id,
                kind: 'FVG_CLEARED',
              bias: 'bullish',
              barIndex: i,
              price: fvg.top,
              notionalUsd: Math.max(fvg.eatenUsd, fvg.impulseUsd),
              top: fvg.top,
              bottom: fvg.bottom,
              startIndex: fvg.startIndex,
              endIndex: Math.max(i, fvg.endIndex),
                color: fvg.color,
              });
            }
            activeFvgs.splice(fIdx, 1);
          }
        } else {
          if (bar.low < fvg.top) {
            const pen = Math.max(fvg.bottom, bar.low);
            if (pen < fvg.eatenEdge) {
              fvg.eatenEdge = pen;
              fvg.fillPct = Math.max(0, Math.min(1, (fvg.top - fvg.eatenEdge) / height));
            }
            fvg.eatenUsd += opposingNotionalUsd(bar, false);
          }
          if (bar.low < fvg.bottom) {
            if (i > fvg.startIndex + 1) {
              combatEvents.push({
                id: `fvg-clear-${fvg.id}`,
                zoneId: fvg.id,
                kind: 'FVG_CLEARED',
              bias: 'bearish',
              barIndex: i,
              price: fvg.bottom,
              notionalUsd: Math.max(fvg.eatenUsd, fvg.impulseUsd),
              top: fvg.top,
              bottom: fvg.bottom,
              startIndex: fvg.startIndex,
              endIndex: Math.max(i, fvg.endIndex),
                color: fvg.color,
              });
            }
            activeFvgs.splice(fIdx, 1);
          }
        }
      }
    }

    // Swing pivots
    {
      const step = stepLeg(swingLegTracker, bars, i, swingsLen, micro1sMode);
      if (step.newPivot) {
        const pIdx = i - swingsLen;
        if (step.pivotLow) {
          const lvl = bars[pIdx].low;
          swingLow.lastLevel = swingLow.currentLevel;
          swingLow.currentLevel = lvl;
          swingLow.crossed = false;
          swingLow.barTime = timesMs[pIdx];
          swingLow.barIndex = pIdx;

          trailing.bottom = lvl;
          trailing.barTime = timesMs[pIdx];
          trailing.barIndex = pIdx;
          trailing.lastBottomTime = timesMs[pIdx];
          trailing.lastBottomIndex = pIdx;

          if (config.showSwings && swingLow.lastLevel !== null) {
            const lbl: SmcSwingPointLabel = {
              id: `sw-l-${pIdx}`,
              tag: lvl < swingLow.lastLevel ? 'LL' : 'HL',
              bias: 'bullish',
              barIndex: pIdx,
              price: lvl,
              color: swingBullishColor,
            };
            swingPoints = config.mode === 'Present' ? [lbl] : [...swingPoints, lbl];
          }
        } else if (step.pivotHigh) {
          const lvl = bars[pIdx].high;
          swingHigh.lastLevel = swingHigh.currentLevel;
          swingHigh.currentLevel = lvl;
          swingHigh.crossed = false;
          swingHigh.barTime = timesMs[pIdx];
          swingHigh.barIndex = pIdx;

          trailing.top = lvl;
          trailing.barTime = timesMs[pIdx];
          trailing.barIndex = pIdx;
          trailing.lastTopTime = timesMs[pIdx];
          trailing.lastTopIndex = pIdx;

          if (config.showSwings && swingHigh.lastLevel !== null) {
            const lbl: SmcSwingPointLabel = {
              id: `sw-h-${pIdx}`,
              tag: lvl > swingHigh.lastLevel ? 'HH' : 'LH',
              bias: 'bearish',
              barIndex: pIdx,
              price: lvl,
              color: swingBearishColor,
            };
            swingPoints = config.mode === 'Present' ? [lbl] : [...swingPoints, lbl];
          }
        }
      }
    }

    // Internal 5-bar pivots
    {
      const step = stepLeg(internalLegTracker, bars, i, 5, micro1sMode);
      if (step.newPivot) {
        const pIdx = i - 5;
        if (step.pivotLow) {
          internalLow.lastLevel = internalLow.currentLevel;
          internalLow.currentLevel = bars[pIdx].low;
          internalLow.crossed = false;
          internalLow.barTime = timesMs[pIdx];
          internalLow.barIndex = pIdx;
        } else if (step.pivotHigh) {
          internalHigh.lastLevel = internalHigh.currentLevel;
          internalHigh.currentLevel = bars[pIdx].high;
          internalHigh.crossed = false;
          internalHigh.barTime = timesMs[pIdx];
          internalHigh.barIndex = pIdx;
        }
      }
    }

    // EQH / EQL pivots
    if (config.showEqualHighsLows) {
      const step = stepLeg(equalLegTracker, bars, i, eqLen);
      if (step.newPivot) {
        const pIdx = i - eqLen;
        if (step.pivotLow) {
          const lvl = bars[pIdx].low;
          if (
            equalLow.currentLevel !== null &&
            Math.abs(equalLow.currentLevel - lvl) < config.equalHighsLowsThreshold * atrMeasure
          ) {
            const item: SmcEqualHighLow = {
              id: `eql-${equalLow.barIndex}-${pIdx}`,
              tag: 'EQL',
              bias: 'bullish',
              x1Index: equalLow.barIndex,
              y1: equalLow.currentLevel,
              x2Index: pIdx,
              y2: lvl,
              labelIndex: Math.round(0.5 * (equalLow.barIndex + pIdx)),
              color: swingBullishColor,
              labelSize: config.equalHighsLowsSize,
            };
            if (config.mode === 'Present') {
              presentEql = item;
            } else {
              historicalEquals.push(item);
            }
          }
          equalLow.lastLevel = equalLow.currentLevel;
          equalLow.currentLevel = lvl;
          equalLow.crossed = false;
          equalLow.barTime = timesMs[pIdx];
          equalLow.barIndex = pIdx;
        } else if (step.pivotHigh) {
          const lvl = bars[pIdx].high;
          if (
            equalHigh.currentLevel !== null &&
            Math.abs(equalHigh.currentLevel - lvl) < config.equalHighsLowsThreshold * atrMeasure
          ) {
            const item: SmcEqualHighLow = {
              id: `eqh-${equalHigh.barIndex}-${pIdx}`,
              tag: 'EQH',
              bias: 'bearish',
              x1Index: equalHigh.barIndex,
              y1: equalHigh.currentLevel,
              x2Index: pIdx,
              y2: lvl,
              labelIndex: Math.round(0.5 * (equalHigh.barIndex + pIdx)),
              color: swingBearishColor,
              labelSize: config.equalHighsLowsSize,
            };
            if (config.mode === 'Present') {
              presentEqh = item;
            } else {
              historicalEquals.push(item);
            }
          }
          equalHigh.lastLevel = equalHigh.currentLevel;
          equalHigh.currentLevel = lvl;
          equalHigh.crossed = false;
          equalHigh.barTime = timesMs[pIdx];
          equalHigh.barIndex = pIdx;
        }
      }
    }

    const bullishBar = config.internalFilterConfluence
      ? bar.high - Math.max(bar.close, bar.open) > Math.min(bar.close, bar.open - bar.low)
      : true;
    const bearishBar = config.internalFilterConfluence
      ? bar.high - Math.max(bar.close, bar.open) < Math.min(bar.close, bar.open - bar.low)
      : true;

    // Internal BOS / CHoCH & Internal Order Blocks
    if (config.showInternals || config.showInternalOrderBlocks || config.showTrend) {
      if (
        i > 0 &&
        internalHigh.currentLevel !== null &&
        !internalHigh.crossed &&
        internalHigh.currentLevel !== swingHigh.currentLevel &&
        bullishBar &&
        prevClose <= internalHigh.currentLevel &&
        bar.close > internalHigh.currentLevel
      ) {
        const tag: 'BOS' | 'CHoCH' = internalTrendBias === BEARISH ? 'CHoCH' : 'BOS';
        internalHigh.crossed = true;
        internalTrendBias = BULLISH;
        if (config.showInternals && matchesStructureFilter(config.showInternalBull, tag)) {
          const line: SmcStructureLine = {
            id: `istruct-bull-${internalHigh.barIndex}-${i}`,
            internal: true,
            bias: 'bullish',
            tag,
            x1Index: internalHigh.barIndex,
            x2Index: i,
            labelIndex: Math.round(0.5 * (internalHigh.barIndex + i)),
            price: internalHigh.currentLevel,
            color: internalBullishColor,
            lineStyle: 'Dashed',
            labelSize: config.internalStructureSize,
          };
          if (config.mode === 'Present') {
            presentStructureBySlot.ibull = line;
          } else {
            historicalStructures.push(line);
          }
        }
        if (config.showInternalOrderBlocks) {
          storeOrderBlock(internalHigh, true, BULLISH, i, atrMeasure);
        }
      }

      if (
        i > 0 &&
        internalLow.currentLevel !== null &&
        !internalLow.crossed &&
        internalLow.currentLevel !== swingLow.currentLevel &&
        bearishBar &&
        prevClose >= internalLow.currentLevel &&
        bar.close < internalLow.currentLevel
      ) {
        const tag: 'BOS' | 'CHoCH' = internalTrendBias === BULLISH ? 'CHoCH' : 'BOS';
        internalLow.crossed = true;
        internalTrendBias = BEARISH;
        if (config.showInternals && matchesStructureFilter(config.showInternalBear, tag)) {
          const line: SmcStructureLine = {
            id: `istruct-bear-${internalLow.barIndex}-${i}`,
            internal: true,
            bias: 'bearish',
            tag,
            x1Index: internalLow.barIndex,
            x2Index: i,
            labelIndex: Math.round(0.5 * (internalLow.barIndex + i)),
            price: internalLow.currentLevel,
            color: internalBearishColor,
            lineStyle: 'Dashed',
            labelSize: config.internalStructureSize,
          };
          if (config.mode === 'Present') {
            presentStructureBySlot.ibear = line;
          } else {
            historicalStructures.push(line);
          }
        }
        if (config.showInternalOrderBlocks) {
          storeOrderBlock(internalLow, true, BEARISH, i, atrMeasure);
        }
      }
    }

    // Swing BOS / CHoCH & Swing Order Blocks
    if (config.showStructure || config.showSwingOrderBlocks || config.showHighLowSwings) {
      if (
        i > 0 &&
        swingHigh.currentLevel !== null &&
        !swingHigh.crossed &&
        prevClose <= swingHigh.currentLevel &&
        bar.close > swingHigh.currentLevel
      ) {
        const tag: 'BOS' | 'CHoCH' = swingTrendBias === BEARISH ? 'CHoCH' : 'BOS';
        swingHigh.crossed = true;
        swingTrendBias = BULLISH;
        if (config.showStructure && matchesStructureFilter(config.showSwingBull, tag)) {
          const line: SmcStructureLine = {
            id: `sstruct-bull-${swingHigh.barIndex}-${i}`,
            internal: false,
            bias: 'bullish',
            tag,
            x1Index: swingHigh.barIndex,
            x2Index: i,
            labelIndex: Math.round(0.5 * (swingHigh.barIndex + i)),
            price: swingHigh.currentLevel,
            color: swingBullishColor,
            lineStyle: 'Solid',
            labelSize: config.swingStructureSize,
          };
          if (config.mode === 'Present') {
            presentStructureBySlot.sbull = line;
          } else {
            historicalStructures.push(line);
          }
        }
        if (config.showSwingOrderBlocks) {
          storeOrderBlock(swingHigh, false, BULLISH, i, atrMeasure);
        }
      }

      if (
        i > 0 &&
        swingLow.currentLevel !== null &&
        !swingLow.crossed &&
        prevClose >= swingLow.currentLevel &&
        bar.close < swingLow.currentLevel
      ) {
        const tag: 'BOS' | 'CHoCH' = swingTrendBias === BULLISH ? 'CHoCH' : 'BOS';
        swingLow.crossed = true;
        swingTrendBias = BEARISH;
        if (config.showStructure && matchesStructureFilter(config.showSwingBear, tag)) {
          const line: SmcStructureLine = {
            id: `sstruct-bear-${swingLow.barIndex}-${i}`,
            internal: false,
            bias: 'bearish',
            tag,
            x1Index: swingLow.barIndex,
            x2Index: i,
            labelIndex: Math.round(0.5 * (swingLow.barIndex + i)),
            price: swingLow.currentLevel,
            color: swingBearishColor,
            lineStyle: 'Solid',
            labelSize: config.swingStructureSize,
          };
          if (config.mode === 'Present') {
            presentStructureBySlot.sbear = line;
          } else {
            historicalStructures.push(line);
          }
        }
        if (config.showSwingOrderBlocks) {
          storeOrderBlock(swingLow, false, BEARISH, i, atrMeasure);
        }
      }
    }

    // Order Block mitigation & combat telemetry
    const bearMitSrc = config.orderBlockMitigation === 'Close' ? bar.close : bar.high;
    const bullMitSrc = config.orderBlockMitigation === 'Close' ? bar.close : bar.low;
    const stepObList = (list: MutableOrderBlock[], internal: boolean) => {
      const visibleLimit = Math.max(
        0,
        Math.round(internal ? config.internalOrderBlocksSize : config.swingOrderBlocksSize),
      );
      const maxAge = internal ? internalObMaxAge : swingObMaxAge;
      for (let idx = list.length - 1; idx >= 0; idx--) {
        const ob = list[idx];
        if (maxAge > 0 && i - ob.createdAtBar > maxAge) {
          list.splice(idx, 1);
          continue;
        }
        const isVisibleOnChart = idx < visibleLimit && i > ob.createdAtBar;
        const height = Math.max(1e-9, ob.barHigh - ob.barLow);
        const obColor = isMono
          ? ob.bias === BEARISH
            ? MONO_BEARISH
            : MONO_BULLISH
          : internal
            ? ob.bias === BEARISH
              ? config.internalBearishOrderBlockColor
              : config.internalBullishOrderBlockColor
            : ob.bias === BEARISH
              ? config.swingBearishOrderBlockColor
              : config.swingBullishOrderBlockColor;

        if (ob.bias === BEARISH) {
          if (bar.high > ob.barLow) {
            const pen = Math.min(ob.barHigh, bar.high);
            if (pen > ob.eatenEdge) {
              ob.eatenEdge = pen;
              ob.fillPct = Math.max(0, Math.min(1, (ob.eatenEdge - ob.barLow) / height));
            }
            ob.eatenUsd += opposingNotionalUsd(bar, true);
          }
          if (bearMitSrc > ob.barHigh) {
            if (isVisibleOnChart) {
              combatEvents.push({
                id: `ob-break-${ob.id}-${tMs}`,
                zoneId: ob.id,
                kind: 'OB_BROKEN',
              bias: 'bullish',
              barIndex: i,
              price: ob.barHigh,
              notionalUsd: Math.max(ob.eatenUsd, ob.impulseUsd),
              top: ob.barHigh,
              bottom: ob.barLow,
              startIndex: ob.barIndex,
              endIndex: i,
                color: obColor,
              });
            }
            list.splice(idx, 1);
          } else if (
            isVisibleOnChart &&
            bar.high >= ob.barLow &&
            bar.close < ob.barLow &&
            (bar.flow ?? 0) < 0 &&
            i - ob.lastDefendBar >= 5
          ) {
            ob.lastDefendBar = i;
            combatEvents.push({
              id: `ob-defend-${ob.id}-${tMs}`,
              zoneId: ob.id,
              kind: 'OB_DEFENDED',
              bias: 'bearish',
              barIndex: i,
              price: ob.barLow,
              notionalUsd: opposingNotionalUsd(bar, false),
              top: ob.barHigh,
              bottom: ob.barLow,
              startIndex: ob.barIndex,
              endIndex: i,
              color: obColor,
            });
          }
        } else {
          if (bar.low < ob.barHigh) {
            const pen = Math.max(ob.barLow, bar.low);
            if (pen < ob.eatenEdge) {
              ob.eatenEdge = pen;
              ob.fillPct = Math.max(0, Math.min(1, (ob.barHigh - ob.eatenEdge) / height));
            }
            ob.eatenUsd += opposingNotionalUsd(bar, false);
          }
          if (bullMitSrc < ob.barLow) {
            if (isVisibleOnChart) {
              combatEvents.push({
                id: `ob-break-${ob.id}-${tMs}`,
                zoneId: ob.id,
                kind: 'OB_BROKEN',
              bias: 'bearish',
              barIndex: i,
              price: ob.barLow,
              notionalUsd: Math.max(ob.eatenUsd, ob.impulseUsd),
              top: ob.barHigh,
              bottom: ob.barLow,
              startIndex: ob.barIndex,
              endIndex: i,
                color: obColor,
              });
            }
            list.splice(idx, 1);
          } else if (
            isVisibleOnChart &&
            bar.low <= ob.barHigh &&
            bar.close > ob.barHigh &&
            (bar.flow ?? 0) > 0 &&
            i - ob.lastDefendBar >= 5
          ) {
            ob.lastDefendBar = i;
            combatEvents.push({
              id: `ob-defend-${ob.id}-${tMs}`,
              zoneId: ob.id,
              kind: 'OB_DEFENDED',
              bias: 'bullish',
              barIndex: i,
              price: ob.barHigh,
              notionalUsd: opposingNotionalUsd(bar, true),
              top: ob.barHigh,
              bottom: ob.barLow,
              startIndex: ob.barIndex,
              endIndex: i,
              color: obColor,
            });
          }
        }
      }
    };
    if (config.showInternalOrderBlocks) {
      stepObList(internalOrderBlocks, true);
    }
    if (config.showSwingOrderBlocks) {
      stepObList(swingOrderBlocks, false);
    }

    // Fair Value Gaps
    if (config.showFairValueGaps) {
      if (fvgTfSec === 0) {
        if (i >= 2) {
          const last = bars[i - 1];
          const last2 = bars[i - 2];
          const barDeltaPct = last.open > 0 ? (last.close - last.open) / (last.open * 100) : 0;
          cumAbsFvgDelta += Math.abs(barDeltaPct);
          const threshold = config.fairValueGapsThreshold ? (cumAbsFvgDelta / Math.max(1, i)) * 2 : 0;

          if (bar.low > last2.high && last.close > last2.high && barDeltaPct > threshold) {
            activeFvgs.unshift({
              id: `fvg-bull-${timesMs[i - 1] ?? i}`,
              top: bar.low,
              bottom: last2.high,
              bias: BULLISH,
              startIndex: i - 1,
              endIndex: i + Math.max(0, Math.round(config.fairValueGapsExtend)),
              createdAtBar: i,
              color: fvgBullColor,
              impulseUsd: Math.max(barNotionalUsd(last), barNotionalUsd(bar) + barNotionalUsd(last2) * 0.5),
              eatenUsd: 0,
              fillPct: 0,
              eatenEdge: bar.low,
            });
            if (
              micro1sMode &&
              config.showInternalOrderBlocks &&
              last.close - last.open >= Math.max(atrMeasure * 1.05, last.close * 0.00012) &&
              !internalOrderBlocks.some((o) => o.bias === BULLISH && i - o.createdAtBar <= 3)
            ) {
              let baseIdx = i - 2;
              let minL = bars[baseIdx].low;
              for (let k = Math.max(0, i - 4); k <= i - 2; k++) {
                if (bars[k].low <= minL) {
                  minL = bars[k].low;
                  baseIdx = k;
                }
              }
              commitOrderBlock(baseIdx, Math.min(bars[baseIdx].high, last2.high), bars[baseIdx].low, true, BULLISH, i, atrMeasure, last2.high);
            }
          }
          if (bar.high < last2.low && last.close < last2.low && -barDeltaPct > threshold) {
            activeFvgs.unshift({
              id: `fvg-bear-${timesMs[i - 1] ?? i}`,
              top: last2.low,
              bottom: bar.high,
              bias: BEARISH,
              startIndex: i - 1,
              endIndex: i + Math.max(0, Math.round(config.fairValueGapsExtend)),
              createdAtBar: i,
              color: fvgBearColor,
              impulseUsd: Math.max(barNotionalUsd(last), barNotionalUsd(bar) + barNotionalUsd(last2) * 0.5),
              eatenUsd: 0,
              fillPct: 0,
              eatenEdge: bar.high,
            });
            if (
              micro1sMode &&
              config.showInternalOrderBlocks &&
              last.open - last.close >= Math.max(atrMeasure * 1.05, last.close * 0.00012) &&
              !internalOrderBlocks.some((o) => o.bias === BEARISH && i - o.createdAtBar <= 3)
            ) {
              let baseIdx = i - 2;
              let maxH = bars[baseIdx].high;
              for (let k = Math.max(0, i - 4); k <= i - 2; k++) {
                if (bars[k].high >= maxH) {
                  maxH = bars[k].high;
                  baseIdx = k;
                }
              }
              commitOrderBlock(baseIdx, bars[baseIdx].high, Math.max(bars[baseIdx].low, last2.low), true, BEARISH, i, atrMeasure, last2.low);
            }
          }
        }
      } else {
        const bucket = Math.floor(tMs / (fvgTfSec * 1000));
        let newTf = false;
        if (formingHtf === null) {
          formingHtf = { bucket, open: bar.open, high: bar.high, low: bar.low, close: bar.close, startIndex: i };
        } else if (bucket !== formingHtf.bucket) {
          completedHtf.push(formingHtf);
          formingHtf = { bucket, open: bar.open, high: bar.high, low: bar.low, close: bar.close, startIndex: i };
          newTf = true;
        } else {
          formingHtf.high = Math.max(formingHtf.high, bar.high);
          formingHtf.low = Math.min(formingHtf.low, bar.low);
          formingHtf.close = bar.close;
        }

        if (newTf && completedHtf.length >= 2 && formingHtf !== null) {
          const last = completedHtf[completedHtf.length - 1];
          const last2 = completedHtf[completedHtf.length - 2];
          const barDeltaPct = last.open > 0 ? (last.close - last.open) / (last.open * 100) : 0;
          cumAbsFvgDelta += Math.abs(barDeltaPct);
          const threshold = config.fairValueGapsThreshold ? (cumAbsFvgDelta / Math.max(1, i)) * 2 : 0;
          const extendBars = Math.max(0, Math.round(config.fairValueGapsExtend)) * Math.max(1, fvgTfSec);

          if (formingHtf.low > last2.high && last.close > last2.high && barDeltaPct > threshold) {
            activeFvgs.unshift({
              id: `fvg-htf-bull-${tMs}`,
              top: formingHtf.low,
              bottom: last2.high,
              bias: BULLISH,
              startIndex: last.startIndex,
              endIndex: i + extendBars,
              createdAtBar: i,
              color: fvgBullColor,
              impulseUsd: barNotionalUsd(bars[last.startIndex]),
              eatenUsd: 0,
              fillPct: 0,
              eatenEdge: formingHtf.low,
            });
          }
          if (formingHtf.high < last2.low && last.close < last2.low && -barDeltaPct > threshold) {
            activeFvgs.unshift({
              id: `fvg-htf-bear-${tMs}`,
              top: last2.low,
              bottom: formingHtf.high,
              bias: BEARISH,
              startIndex: last.startIndex,
              endIndex: i + extendBars,
              createdAtBar: i,
              color: fvgBearColor,
              impulseUsd: barNotionalUsd(bars[last.startIndex]),
              eatenUsd: 0,
              fillPct: 0,
              eatenEdge: formingHtf.high,
            });
          }
        }
      }
    }

    if (config.showTrend) {
      candleColors[i] = internalTrendBias === BULLISH ? swingBullishColor : swingBearishColor;
    }
  }

  const structures =
    config.mode === 'Present'
      ? Object.values(presentStructureBySlot).filter((x): x is SmcStructureLine => x !== null)
      : historicalStructures;

  const equalHighsLows =
    config.mode === 'Present'
      ? [presentEqh, presentEql].filter((x): x is SmcEqualHighLow => x !== null)
      : historicalEquals;

  const mapOrderBlocks = (
    list: readonly MutableOrderBlock[],
    maxCount: number,
    internal: boolean,
  ): SmcOrderBlockBox[] => {
    const limit = Math.max(1, Math.min(20, Math.round(maxCount)));
    return list.slice(0, limit).map((ob) => {
      const color = isMono
        ? ob.bias === BEARISH
          ? MONO_BEARISH
          : MONO_BULLISH
        : internal
          ? ob.bias === BEARISH
            ? config.internalBearishOrderBlockColor
            : config.internalBullishOrderBlockColor
          : ob.bias === BEARISH
            ? config.swingBearishOrderBlockColor
            : config.swingBullishOrderBlockColor;
      return {
        id: ob.id,
        internal,
        bias: ob.bias === BULLISH ? 'bullish' : 'bearish',
        startIndex: ob.barIndex,
        top: Math.max(ob.barHigh, ob.barLow),
        bottom: Math.min(ob.barHigh, ob.barLow),
        color,
        bordered: !internal,
        impulseUsd: ob.impulseUsd,
        eatenUsd: ob.eatenUsd,
        fillPct: ob.fillPct,
        eatenEdge: ob.eatenEdge,
      };
    });
  };

  const renderedInternalObs = config.showInternalOrderBlocks
    ? mapOrderBlocks(internalOrderBlocks, config.internalOrderBlocksSize, true)
    : [];
  const renderedSwingObs = config.showSwingOrderBlocks
    ? mapOrderBlocks(swingOrderBlocks, config.swingOrderBlocksSize, false)
    : [];

  const renderedFvgs: SmcFairValueGapBox[] = config.showFairValueGaps
    ? activeFvgs.slice(0, 40).map((f) => ({
        id: f.id,
        bias: f.bias === BULLISH ? 'bullish' : 'bearish',
        startIndex: f.startIndex,
        endIndex: f.endIndex,
        top: f.top,
        mid: 0.5 * (f.top + f.bottom),
        bottom: f.bottom,
        color: f.color,
        impulseUsd: f.impulseUsd,
        eatenUsd: f.eatenUsd,
        fillPct: f.fillPct,
        eatenEdge: f.eatenEdge,
      }))
    : [];

  const trailingSwings: SmcTrailingSwingLevel[] = [];
  if (config.showHighLowSwings && trailing.top !== null && trailing.bottom !== null) {
    trailingSwings.push({
      kind: 'top',
      tag: swingTrendBias === BEARISH ? 'Strong High' : 'Weak High',
      startIndex: trailing.lastTopIndex,
      price: trailing.top,
      color: swingBearishColor,
    });
    trailingSwings.push({
      kind: 'bottom',
      tag: swingTrendBias === BULLISH ? 'Strong Low' : 'Weak Low',
      startIndex: trailing.lastBottomIndex,
      price: trailing.bottom,
      color: swingBullishColor,
    });
  }

  const premiumDiscountZones: SmcZoneBox[] = [];
  if (
    config.showPremiumDiscountZones &&
    trailing.top !== null &&
    trailing.bottom !== null &&
    trailing.top > trailing.bottom
  ) {
    const top = trailing.top;
    const bottom = trailing.bottom;
    const lastIdx = n - 1;
    const midIdx = Math.round(0.5 * (trailing.barIndex + lastIdx));
    premiumDiscountZones.push(
      {
        kind: 'Premium',
        startIndex: trailing.barIndex,
        endIndex: lastIdx,
        top,
        bottom: 0.95 * top + 0.05 * bottom,
        labelIndex: midIdx,
        labelPrice: top,
        color: premiumColor,
      },
      {
        kind: 'Equilibrium',
        startIndex: trailing.barIndex,
        endIndex: lastIdx,
        top: 0.525 * top + 0.475 * bottom,
        bottom: 0.525 * bottom + 0.475 * top,
        labelIndex: lastIdx,
        labelPrice: 0.5 * (top + bottom),
        color: config.equilibriumZoneColor,
      },
      {
        kind: 'Discount',
        startIndex: trailing.barIndex,
        endIndex: lastIdx,
        top: 0.95 * bottom + 0.05 * top,
        bottom,
        labelIndex: midIdx,
        labelPrice: bottom,
        color: discountColor,
      },
    );
  }

  const mtfLevels: SmcMtfLevelLine[] = [];
  if (config.showMtf1mLevels) {
    mtfLevels.push(...computeMtfPair(bars, timesMs, '1m', '1M', config.mtf1mLevelsStyle, config.mtf1mLevelsColor));
  }
  if (config.showDailyLevels) {
    mtfLevels.push(...computeMtfPair(bars, timesMs, 'D', 'D', config.dailyLevelsStyle, config.dailyLevelsColor));
  }
  if (config.showWeeklyLevels) {
    mtfLevels.push(...computeMtfPair(bars, timesMs, 'W', 'W', config.weeklyLevelsStyle, config.weeklyLevelsColor));
  }
  if (config.showMonthlyLevels) {
    mtfLevels.push(...computeMtfPair(bars, timesMs, 'M', 'M', config.monthlyLevelsStyle, config.monthlyLevelsColor));
  }

  return {
    structures,
    swingPoints,
    equalHighsLows,
    internalOrderBlocks: renderedInternalObs,
    swingOrderBlocks: renderedSwingObs,
    fairValueGaps: renderedFvgs,
    trailingSwings,
    premiumDiscountZones,
    mtfLevels,
    candleColors,
    internalTrendBias,
    swingTrendBias,
    combatEvents,
  };
}

export const SMC_CONFIG_STORAGE_KEY = 'deep_liquidity.smc_config.v1';

export function readStoredSmcConfig(): SmcConfig {
  try {
    const raw = window.localStorage.getItem(SMC_CONFIG_STORAGE_KEY);
    if (!raw) return DEFAULT_SMC_CONFIG;
    const parsed = JSON.parse(raw) as Partial<SmcConfig>;
    const merged: SmcConfig = { ...DEFAULT_SMC_CONFIG, ...parsed };
    return {
      ...merged,
      internalBullishOrderBlockColor:
        merged.internalBullishOrderBlockColor === '#3179f5'
          ? '#c8ff3d'
          : merged.internalBullishOrderBlockColor,
      internalBearishOrderBlockColor:
        merged.internalBearishOrderBlockColor === '#f77c80'
          ? '#ff5d45'
          : merged.internalBearishOrderBlockColor,
      swingBullishOrderBlockColor:
        merged.swingBullishOrderBlockColor === '#1848cc'
          ? '#c8ff3d'
          : merged.swingBullishOrderBlockColor,
      swingBearishOrderBlockColor:
        merged.swingBearishOrderBlockColor === '#b22833'
          ? '#ff5d45'
          : merged.swingBearishOrderBlockColor,
    };
  } catch {
    return DEFAULT_SMC_CONFIG;
  }
}

export function writeStoredSmcConfig(next: SmcConfig): void {
  try {
    window.localStorage.setItem(SMC_CONFIG_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}
