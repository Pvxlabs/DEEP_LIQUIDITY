import type { ArenaRoundSnapshot } from '../api/arena-client.ts';

export type VolRegime = 'CALM' | 'ACTIVE' | 'SPIKE';
export type StrikeAction = 'STRIKE_LONG' | 'STRIKE_SHORT' | 'HOLD_FIRE' | 'WAIT';
export type LampTone = 'off' | 'long' | 'short' | 'neutral';

export interface ConfluenceLamp {
  readonly key: 'VWAP' | 'FLOW' | 'VOL' | 'REG';
  readonly active: boolean;
  readonly tone: LampTone;
}

export interface ExitAlert {
  readonly type: 'TAKE_PROFIT' | 'CUT_LOSS';
  readonly label: string;
  readonly sub: string;
  readonly recommendLock: boolean;
}

export interface FireControlTelemetry {
  readonly vwap60s: number;
  readonly vwapDiffBps: number;
  readonly delta15s: number;
  readonly deltaLabel: 'BUY TREND' | 'SELL TREND' | 'BALANCED';
  readonly vol15sBps: number;
  readonly volRegime: VolRegime;
  readonly volHint: string;
  readonly score: number;
  readonly strikeAction: StrikeAction;
  readonly reticleLabel: string;
  readonly strikeReason: string;
  readonly lamps: readonly ConfluenceLamp[];
  readonly exitAlert: ExitAlert | null;
}

export function computeFireControl(
  round: ArenaRoundSnapshot | null,
  fallbackLeverage: number,
): FireControlTelemetry {
  const history = round?.history ?? [];
  if (!round || history.length === 0) {
    return {
      vwap60s: 0,
      vwapDiffBps: 0,
      delta15s: 0,
      deltaLabel: 'BALANCED',
      vol15sBps: 0,
      volRegime: 'CALM',
      volHint: '200x SNIPE',
      score: 0,
      strikeAction: 'WAIT',
      reticleLabel: 'AIM // READY',
      strikeReason: 'WAIT FEED',
      lamps: [
        { key: 'VWAP', active: false, tone: 'off' },
        { key: 'FLOW', active: false, tone: 'off' },
        { key: 'VOL', active: false, tone: 'off' },
        { key: 'REG', active: false, tone: 'off' },
      ],
      exitAlert: null,
    };
  }

  // 1. 60s Rolling VWAP
  const win60 = history.slice(-60);
  let pvSum = 0;
  let vSum60 = 0;
  for (const pt of win60) {
    const close = pt.close ?? pt.price;
    const high = pt.high ?? close;
    const low = pt.low ?? close;
    const vol = pt.volume !== undefined ? Math.max(0, pt.volume) : Math.max(0.05, Math.abs(pt.flow) * 10);
    pvSum += ((high + low + close) / 3) * vol;
    vSum60 += vol;
  }
  const vwap60s = vSum60 > 0 ? pvSum / vSum60 : round.mark_price;
  const vwapDiffBps = vwap60s > 0 ? ((round.mark_price - vwap60s) / vwap60s) * 10000 : 0;

  // 2. 15s Rolling Delta & 15s Realized Volatility
  const win15 = history.slice(-15);
  let weightedFlow = 0;
  let totalVol15 = 0;
  let winHigh = -Infinity;
  let winLow = Infinity;
  for (const pt of win15) {
    const vol = pt.volume !== undefined ? Math.max(0, pt.volume) : Math.max(0.05, Math.abs(pt.flow) * 10);
    weightedFlow += pt.flow * vol;
    totalVol15 += vol;
    const hi = pt.high ?? pt.price;
    const lo = pt.low ?? pt.price;
    if (hi > winHigh) winHigh = hi;
    if (lo < winLow) winLow = lo;
  }
  const delta15s = totalVol15 > 0 ? weightedFlow / totalVol15 : round.flow;
  const deltaLabel: 'BUY TREND' | 'SELL TREND' | 'BALANCED' =
    delta15s >= 0.12 ? 'BUY TREND' : delta15s <= -0.12 ? 'SELL TREND' : 'BALANCED';

  const refPrice = round.mark_price || win15[win15.length - 1].price;
  const vol15sBps =
    refPrice > 0 && Number.isFinite(winHigh) && Number.isFinite(winLow)
      ? ((winHigh - winLow) / refPrice) * 10000
      : 0;

  const activeLev = round.effective_leverage ?? fallbackLeverage;
  const liqDistBps = activeLev > 0 ? 10000 / activeLev : 100;
  const volRegime: VolRegime =
    vol15sBps >= 25 || vol15sBps >= liqDistBps * 0.35
      ? 'SPIKE'
      : vol15sBps >= 10
        ? 'ACTIVE'
        : 'CALM';
  const volHint =
    volRegime === 'SPIKE'
      ? '50x / AEGIS'
      : volRegime === 'ACTIVE'
        ? '100x OPTIMAL'
        : '200x SNIPE';

  // 3. Volume Expansion (recent 2-bar average vs 7-bar MA)
  const win7 = history.slice(-7);
  const maVol7 =
    win7.reduce((acc, pt) => acc + Math.max(0.05, pt.volume ?? Math.abs(pt.flow) * 10), 0) /
    Math.max(1, win7.length);
  const recent2 = history.slice(-2);
  const recentVol =
    recent2.reduce((acc, pt) => acc + Math.max(0.05, pt.volume ?? Math.abs(pt.flow) * 10), 0) /
    Math.max(1, recent2.length);
  const volExpanded = maVol7 > 0 && recentVol >= maVol7 * 1.15;

  // 4. Confluence Evaluation (Model A: Trend Ignition vs Model B: Extreme Reversion)
  const flow1s = round.flow;
  const isTrendLongFlow = delta15s >= 0.14 && flow1s >= 0.15;
  const isTrendShortFlow = delta15s <= -0.14 && flow1s <= -0.15;
  const isRevertLong = vwapDiffBps <= -8.0 && flow1s >= 0.18;
  const isRevertShort = vwapDiffBps >= 8.0 && flow1s <= -0.18;

  let candidateDir: 'long' | 'short' | null = null;
  let mode: 'TREND' | 'REVERT' | null = null;

  if (isRevertLong) {
    candidateDir = 'long';
    mode = 'REVERT';
  } else if (isRevertShort) {
    candidateDir = 'short';
    mode = 'REVERT';
  } else if (isTrendLongFlow) {
    candidateDir = 'long';
    mode = 'TREND';
  } else if (isTrendShortFlow) {
    candidateDir = 'short';
    mode = 'TREND';
  }

  const vwapOk =
    mode === 'REVERT'
      ? Math.abs(vwapDiffBps) >= 8.0
      : candidateDir === 'long'
        ? vwapDiffBps >= -3.5 && vwapDiffBps <= 6.0
        : candidateDir === 'short'
          ? vwapDiffBps <= 3.5 && vwapDiffBps >= -6.0
          : false;
  const flowOk = candidateDir !== null;
  const regOk = mode === 'REVERT' ? true : volRegime !== 'SPIKE';

  const dirTone: LampTone = candidateDir ?? 'neutral';
  const lamps: ConfluenceLamp[] = [
    { key: 'VWAP', active: vwapOk, tone: vwapOk ? dirTone : 'off' },
    { key: 'FLOW', active: flowOk, tone: flowOk ? dirTone : 'off' },
    { key: 'VOL', active: volExpanded, tone: volExpanded ? (candidateDir ?? 'neutral') : 'off' },
    { key: 'REG', active: regOk && candidateDir !== null, tone: regOk && candidateDir !== null ? dirTone : 'off' },
  ];
  const score = lamps.filter((l) => l.active).length;
  const takerFeeRate = round.taker_fee_rate ?? 0.00015;
  const rtFeeBps = Math.max(0, takerFeeRate) * 2 * 10000;
  const feeVolFloorBps = rtFeeBps * 1.6;
  const lowVolNoise = vol15sBps < feeVolFloorBps;

  let strikeAction: StrikeAction = 'WAIT';
  let reticleLabel = 'AIM // READY';
  let strikeReason = 'WAIT CONFLUENCE';

  if (lowVolNoise) {
    strikeAction = 'HOLD_FIRE';
    reticleLabel = 'NOISE // LOW VOL';
    strikeReason = `VOL ${vol15sBps.toFixed(1)}bp < ${feeVolFloorBps.toFixed(1)}bp FEE FLOOR`;
  } else if (candidateDir && flowOk && score >= 3) {
    strikeAction = candidateDir === 'long' ? 'STRIKE_LONG' : 'STRIKE_SHORT';
    reticleLabel = candidateDir === 'long' ? 'LOCKED // LONG' : 'LOCKED // SHORT';
    strikeReason = mode === 'REVERT' ? 'EXTREME REVERT' : 'VWAP + FLOW';
  } else if (score === 2) {
    strikeAction = 'WAIT';
    reticleLabel = 'PRESSURE // READY';
    strikeReason = '2/4 CONFLUENCE · COILING';
  } else if (volRegime === 'SPIKE' || Math.abs(delta15s) < 0.1) {
    strikeAction = 'HOLD_FIRE';
    reticleLabel = 'HOLD FIRE';
    strikeReason = volRegime === 'SPIKE' ? 'SPIKE CHOP' : 'CHOP // WAIT';
  }

  // 5. Active Position Exit / Risk Alert (prevents small-win / big-loss asymmetry)
  let exitAlert: ExitAlert | null = null;
  if (round.status === 'RUNNING' && round.position_side !== 'FLAT') {
    const marginBase = Math.max(0.01, round.initial_margin || 10);
    const pnlRatio = round.unrealized_pnl / marginBase;
    const lockSkill = round.skills.find((sk) => sk.code === 'LOCK');
    const lockReady = lockSkill?.status === 'READY';
    const flowAgainst =
      round.position_side === 'LONG'
        ? delta15s <= -0.15 && flow1s <= -0.2
        : delta15s >= 0.15 && flow1s >= 0.2;

    if (pnlRatio >= 0.12) {
      exitAlert = {
        type: 'TAKE_PROFIT',
        label: lockReady ? 'LOCK PROFIT [4]' : 'SECURE WIN [X]',
        sub: lockReady ? '+12%+ · ARM RATCHET FLOOR' : 'PROFIT ZONE · CLOSE TO BANK',
        recommendLock: Boolean(lockReady),
      };
    } else if (pnlRatio <= -0.35 || (pnlRatio <= -0.25 && flowAgainst)) {
      exitAlert = {
        type: 'CUT_LOSS',
        label: 'CUT LOSS [X]',
        sub: flowAgainst ? 'FLOW AGAINST · AVOID LIQ' : 'DRAWDOWN ALERT · PROTECT MARGIN',
        recommendLock: false,
      };
    }
  }

  return {
    vwap60s,
    vwapDiffBps,
    delta15s,
    deltaLabel,
    vol15sBps,
    volRegime,
    volHint,
    score,
    strikeAction,
    reticleLabel,
    strikeReason,
    lamps,
    exitAlert,
  };
}
