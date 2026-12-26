import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ArenaApiClient,
  ArenaApiError,
  type ArenaActionType,
  type ArenaAgentPolicy,
  type ArenaCandle,
  type ArenaConditionalTriggers,
  fetchArenaMarkets,
  type ArenaMarketSummary,
  type ArenaRoundSnapshot,
} from '../api/arena-client.ts';
import {
  SettingsModal,
  type SettingsTab,
} from './SettingsModal.tsx';
import { TopbarMenu } from './TopbarMenu.tsx';
import {
  SystemErrorModal,
  type SystemErrorInfo,
} from '../components/SystemErrorModal.tsx';
import { arenaSfx } from './arena-sfx.ts';
import { computeFireControl } from './fire-control.ts';
import { OpenMarketChart } from './OpenMarketChart.tsx';
import {
  readStoredSmcConfig,
  writeStoredSmcConfig,
  type SmcConfig,
} from './smart-money-concepts.ts';
import './openmarket-arena.css';

export interface PerpetualArenaProps {
  readonly client: ArenaApiClient;
  readonly accessToken: string | null;
  readonly userEmail?: string | null;
  readonly symbol: string;
  readonly onSelectSymbol?: (nextSymbol: string) => void;
  readonly onUnauthorized: () => void;
  readonly onOpenLogin?: () => void;
  readonly onLogout?: () => void;
}

const fmtPrice = (val: number) =>
  val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const fmtSignedUsd = (val: number) => `${val >= 0 ? '+' : '-'}$${Math.abs(val).toFixed(2)}`;

type SnipeTargetMode = 'QUICK' | 'HEADSHOT' | 'MAX';

const SNIPE_TARGET_MODES: readonly {
  readonly mode: SnipeTargetMode;
  readonly name: string;
  readonly hint: string;
  readonly tpRoePct: number | null;
  readonly slRoePct: number | null;
}[] = [
  { mode: 'QUICK', name: 'QUICK', hint: 'QUICK: TP +15% / SL -15%', tpRoePct: 15, slRoePct: -15 },
  { mode: 'HEADSHOT', name: 'HEADSHOT', hint: 'HEADSHOT: TP +30% / SL -20%', tpRoePct: 30, slRoePct: -20 },
  { mode: 'MAX', name: 'MAX', hint: 'MAX: Free target', tpRoePct: null, slRoePct: null },
];

const SKILL_DISPLAY_NAMES: Readonly<Record<string, string>> = {
  OVERDRIVE: 'OVERDRIVE',
  AEGIS: 'AEGIS',
  FLIP: 'FLIP',
  LOCK: 'LOCK',
};

function pickSettlementQuip(round: ArenaRoundSnapshot): string {
  const key = `${round.round_id}:${round.round_number}`;
  let h = 2166136261 >>> 0;
  for (let i = 0; i < key.length; i++) {
    h ^= key.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }

  if (round.status === 'WIN') {
    if (round.end_reason === 'TARGET_HIT') {
      const pool = [
        "Clean headshot. The orderbook didn't even see you coming.",
        '100% target bagged. Market makers would like a word with you.',
        'Surgical snipe. Take a bow and reload the clip.',
      ];
      return pool[h % pool.length];
    }
    if (round.stats.win_streak >= 3) {
      const pool = [
        "You're on a heater — liquidity pools are filing a restraining order.",
        'Hot hand unlocked. Somebody check this sniper scope.',
        'Another green print. Making 100x look suspiciously relaxing.',
      ];
      return pool[h % pool.length];
    }
    if (round.net_pnl < Math.max(0.5, round.initial_margin * 0.15)) {
      const pool = [
        'Coffee money secured. Hey, green is green.',
        'Barely grazed it, still counts in the win column.',
        'Pocket change looted before the buzzer. Smooth.',
      ];
      return pool[h % pool.length];
    }
    const pool = [
      'Market makers just paid for your coffee. Smooth exit.',
      '60 seconds, clean loot, zero sweat. Nice work.',
      'Bagged and tagged before the bell. Wallet approves.',
      'In, out, paid. Exactly how a 60s snipe should look.',
    ];
    return pool[h % pool.length];
  }

  if (round.end_reason === 'LIQUIDATED') {
    const pool = [
      'Leverage giveth, leverage taketh away. Dust off the scope.',
      'Wicked out by a rogue candle. Revenge round?',
      'Margin vanished at light speed. Fresh clip is ready below.',
    ];
    return pool[h % pool.length];
  }
  if (round.trade_count === 0) {
    return '60 seconds of intense staring contest. Pull the trigger next round!';
  }
  const pool = [
    'Market borrowed your lunch money. Go get it back.',
    'Wrong side of the 1s chop. Shake it off and re-aim.',
    'Close, no cigar. Next 60 seconds look way juicier.',
    'Tuition paid to the orderbook gods. Ready when you are.',
  ];
  return pool[h % pool.length];
}

function splitActorPrefix(msg: string): { actor: string | null; kind: 's1' | 's2' | 'other'; body: string } {
  if (!msg.startsWith('[')) {
    return { actor: null, kind: 'other', body: msg };
  }
  const closeIdx = msg.indexOf('] ');
  if (closeIdx <= 1 || closeIdx > 46) {
    return { actor: null, kind: 'other', body: msg };
  }
  const actor = msg.slice(1, closeIdx);
  const upper = actor.toUpperCase();
  const kind: 's1' | 's2' | 'other' =
    upper.includes('S2') || upper.includes('GEMINI') || upper.includes('MCP')
      ? 's2'
      : upper.includes('S1') || upper.includes('MICROFM') || upper.includes('AGENT')
        ? 's1'
        : 'other';
  return { actor, kind, body: msg.slice(closeIdx + 2) };
}

export function PerpetualArena({
  client,
  accessToken,
  userEmail,
  symbol,
  onSelectSymbol,
  onUnauthorized,
  onOpenLogin,
  onLogout,
}: PerpetualArenaProps) {
  const [round, setRound] = useState<ArenaRoundSnapshot | null>(null);
  const [marginChoice, setMarginChoice] = useState<1 | 5 | 10>(10);
  const [leverageChoice, setLeverageChoice] = useState<50 | 100 | 200>(100);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [arenaError, setArenaError] = useState<SystemErrorInfo | null>(null);
  const [sfxMuted, setSfxMuted] = useState<boolean>(() => arenaSfx.isMuted());
  const [agentPolicy, setAgentPolicy] = useState<ArenaAgentPolicy | null>(null);
  const [agentTriggers, setAgentTriggers] = useState<ArenaConditionalTriggers | null>(null);
  const [settingsTab, setSettingsTab] = useState<SettingsTab | null>(null);
  const [lastSettingsTab, setLastSettingsTab] = useState<SettingsTab>('account');
  const [smcConfig, setSmcConfig] = useState<SmcConfig>(() => readStoredSmcConfig());
  const [chartTimeframe, setChartTimeframe] = useState<'1s' | '1m'>('1s');
  const [minuteCandles, setMinuteCandles] = useState<readonly ArenaCandle[]>([]);
  const [minuteLoading, setMinuteLoading] = useState(false);
  const [candleReloadNonce, setCandleReloadNonce] = useState(0);
  const [targetMode, setTargetMode] = useState<SnipeTargetMode>('QUICK');
  const [autoBeEnabled, setAutoBeEnabled] = useState(true);
  const autoBeStateRef = useRef<{ key: string; armed: boolean }>({ key: '', armed: false });
  const autoCloseInFlightRef = useRef(false);

  const handleSmcConfigChange = useCallback((next: SmcConfig) => {
    setSmcConfig(next);
    writeStoredSmcConfig(next);
  }, []);
  const busyActionRef = useRef<string | null>(null);
  busyActionRef.current = busyAction;
  const [laserShot, setLaserShot] = useState<{ readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null>(null);
  const [hitCallouts, setHitCallouts] = useState<
    readonly {
      readonly id: number;
      readonly text: string;
      readonly sub: string;
      readonly tone: 'long' | 'short' | 'combo' | 'flip' | 'close-up' | 'close-down';
      readonly price: number;
    }[]
  >([]);

  const pushCallout = useCallback(
    (
      text: string,
      sub: string,
      tone: 'long' | 'short' | 'combo' | 'flip' | 'close-up' | 'close-down',
      price: number,
    ) => {
      const id = Date.now() + Math.random();
      setHitCallouts((prev) => [...prev.slice(-4), { id, text, sub, tone, price }]);
      window.setTimeout(() => {
        setHitCallouts((prev) => prev.filter((item) => item.id !== id));
      }, 1050);
    },
    [],
  );
  const laserTimerRef = useRef<number | null>(null);
  const prevStatusRef = useRef<string | null>(null);
  const settledSfxKeyRef = useRef<string | null>(null);
  const roundRef = useRef<ArenaRoundSnapshot | null>(null);
  roundRef.current = round;

  const triggerLaserFx = useCallback((side: 'LONG' | 'SHORT' | 'FLIP') => {
    if (laserTimerRef.current !== null) {
      window.clearTimeout(laserTimerRef.current);
    }
    setLaserShot({ id: Date.now() + Math.random(), side });
    laserTimerRef.current = window.setTimeout(() => {
      setLaserShot(null);
      laserTimerRef.current = null;
    }, 460);
  }, []);

  useEffect(() => {
    return () => {
      if (laserTimerRef.current !== null) {
        window.clearTimeout(laserTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const status = round?.status ?? null;
    const settleKey = round ? `${round.round_id}:${round.round_number}:${status}` : null;
    if (
      round &&
      (status === 'WIN' || status === 'LOSS') &&
      settledSfxKeyRef.current !== settleKey &&
      prevStatusRef.current === 'RUNNING'
    ) {
      settledSfxKeyRef.current = settleKey;
      arenaSfx.playSettlement(status === 'WIN');
    }
    prevStatusRef.current = status;
  }, [round]);

  const toggleSfx = useCallback(() => {
    setSfxMuted((prev) => {
      const next = !prev;
      arenaSfx.setMuted(next);
      return next;
    });
  }, []);

  const handleApiError = useCallback(
    (err: unknown) => {
      const status = err instanceof ArenaApiError ? err.status : null;
      const message = err instanceof Error ? err.message : 'Market connection error.';
      setArenaError({ message, status });
      if (status === 401) {
        onUnauthorized();
      }
    },
    [onUnauthorized],
  );

  const startFreshRound = useCallback(
    async (
      targetSymbol: string,
      targetMargin: 1 | 5 | 10 = marginChoice,
      targetLeverage: 50 | 100 | 200 = leverageChoice,
    ) => {
      if (!accessToken) {
        setRound(null);
        return;
      }
      setBusyAction('START');
      setArenaError(null);
      try {
        const created = await client.startRound(targetSymbol, accessToken, {
          initialMargin: targetMargin,
          baseLeverage: targetLeverage,
        });
        setRound(created);
        setArenaError(null);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusyAction(null);
      }
    },
    [accessToken, client, handleApiError, leverageChoice, marginChoice],
  );

  const isAuthenticated = Boolean(accessToken);

  // Attach to active agent round if running, otherwise start a fresh round.
  // Depend on `accessToken` (not just `isAuthenticated`) so that when an
  // expired JWT fails with 401 and refreshes to a new token while `round === null`,
  // bootstrap retries automatically without restarting an already-loaded round.
  useEffect(() => {
    if (!isAuthenticated || !accessToken) {
      setRound(null);
      setAgentPolicy(null);
      setAgentTriggers(null);
      return;
    }
    if (roundRef.current && roundRef.current.symbol === symbol) {
      return;
    }
    if (typeof client.getActiveRound === 'function') {
      let cancelled = false;
      void client
        .getActiveRound(accessToken, false)
        .then((res) => {
          if (cancelled) return;
          setArenaError(null);
          setAgentPolicy(res.policy);
          if (res.triggers) setAgentTriggers(res.triggers);
          if (res.round && res.round.symbol === symbol && res.round.status === 'RUNNING') {
            setRound(res.round);
          } else {
            void startFreshRound(symbol, marginChoice, leverageChoice);
          }
        })
        .catch((err) => {
          if (cancelled) return;
          if (err instanceof ArenaApiError && err.status === 401) {
            handleApiError(err);
            return;
          }
          void startFreshRound(symbol, marginChoice, leverageChoice);
        });
      return () => {
        cancelled = true;
      };
    }
    void startFreshRound(symbol, marginChoice, leverageChoice);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, isAuthenticated, accessToken]);

  // 250ms live market, PnL & external S1/S2 Agent spectator sync loop
  useEffect(() => {
    if (!accessToken || !round) {
      return;
    }
    const hasActiveEndpoint = typeof client.getActiveRound === 'function';
    if (!hasActiveEndpoint && round.status !== 'RUNNING') {
      return;
    }
    let cancelled = false;
    const roundId = round.round_id;
    const timer = window.setInterval(() => {
      if (hasActiveEndpoint) {
        void client
          .getActiveRound(accessToken, false)
          .then((res) => {
            if (cancelled) return;
            setArenaError(null);
            setAgentPolicy(res.policy);
          if (res.triggers) setAgentTriggers(res.triggers);
            const next = res.round;
            if (!next) return;
            const prev = roundRef.current;
            if (
              prev &&
              prev.round_id === next.round_id &&
              next.trade_count > prev.trade_count &&
              busyActionRef.current === null &&
              (next.position_side === 'LONG' || next.position_side === 'SHORT')
            ) {
              const sideNow = next.position_side;
              const flipped = prev.position_side !== 'FLAT' && prev.position_side !== sideNow;
              arenaSfx.playLaserFire(sideNow, next.position_stacks ?? 1);
              triggerLaserFx(flipped ? 'FLIP' : sideNow);
              pushCallout(
                `AGENT ${sideNow} @ $${fmtPrice(next.mark_price)}`,
                `REMOTE MCP · ${next.effective_leverage}x`,
                flipped ? 'flip' : sideNow === 'LONG' ? 'long' : 'short',
                next.mark_price,
              );
            } else if (
              prev &&
              prev.round_id === next.round_id &&
              prev.position_side !== 'FLAT' &&
              next.position_side === 'FLAT' &&
              next.status === 'RUNNING' &&
              busyActionRef.current === null
            ) {
              const pnlDelta = (next.stats.cumulative_pnl - prev.stats.cumulative_pnl) || (next.balance - prev.balance);
              arenaSfx.playClose(pnlDelta >= 0);
            }
            setRound(next);
          })
          .catch((err: unknown) => {
            if (!cancelled) {
              handleApiError(err);
            }
          });
      } else {
        void client
          .getRound(roundId, accessToken)
          .then((next) => {
            if (!cancelled) {
              setRound(next);
              setArenaError(null);
            }
          })
          .catch((err: unknown) => {
            if (!cancelled) {
              handleApiError(err);
            }
          });
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [accessToken, client, handleApiError, pushCallout, round?.round_id, round?.status, triggerLaserFx]);

  const sendAction = useCallback(
    async (action: ArenaActionType) => {
      if (!accessToken) {
        onOpenLogin?.();
        return;
      }
      const active = roundRef.current;
      if (!active || active.status !== 'RUNNING') {
        return;
      }
      if (action === 'LONG' || action === 'SHORT') {
        const isComboAdd = active.position_side === action;
        const nextStacks = isComboAdd ? Math.min(5, (active.position_stacks ?? 1) + 1) : 1;
        arenaSfx.playLaserFire(action, nextStacks);
        triggerLaserFx(action);
        if (isComboAdd) {
          const atCap = (active.position_stacks ?? 1) >= 5;
          const nextTotalMargin = atCap ? active.initial_margin : active.initial_margin + marginChoice;
          pushCallout(
            atCap
              ? `MAX COMBO x5 · @ $${fmtPrice(active.mark_price)}`
              : `COMBO x${nextStacks} · +$${marginChoice} @ $${fmtPrice(active.mark_price)}`,
            `TOTAL $${nextTotalMargin.toFixed(0)} · ${active.effective_leverage}x · 60s RESET`,
            'combo',
            active.mark_price,
          );
        } else {
          pushCallout(
            `SNIPED @ $${fmtPrice(active.mark_price)}`,
            `${action} ${active.effective_leverage}x · 60s`,
            action === 'LONG' ? 'long' : 'short',
            active.mark_price,
          );
        }
      } else if (action === 'FLIP') {
        arenaSfx.playSkill('FLIP');
        triggerLaserFx('FLIP');
        pushCallout(
          `FLIPPED @ $${fmtPrice(active.mark_price)}`,
          '1.2x PIVOT · 60s RESET',
          'flip',
          active.mark_price,
        );
      } else if (action === 'OVERDRIVE') {
        arenaSfx.playSkill('OVERDRIVE');
        pushCallout(
          `OVERDRIVE @ $${fmtPrice(active.mark_price)}`,
          '10s ASYM 2x UPSIDE · +12s',
          'combo',
          active.mark_price,
        );
      } else if (action === 'AEGIS') {
        arenaSfx.playSkill('AEGIS');
        pushCallout(
          'AEGIS // BUNKER',
          '8s LIQ IMMUNE · -65% DD',
          'long',
          active.mark_price,
        );
      } else if (action === 'LOCK') {
        arenaSfx.playSkill('LOCK');
        pushCallout(
          'LOCK // RATCHET',
          '45% PROFIT FLOOR ARMED',
          'close-up',
          active.mark_price,
        );
      } else if (action === 'CLOSE') {
        const upnl = active.unrealized_pnl ?? 0;
        arenaSfx.playClose(upnl >= 0);
        pushCallout(
          `LOCKED ${fmtSignedUsd(upnl)}`,
          `CLOSED @ $${fmtPrice(active.mark_price)}`,
          upnl >= 0 ? 'close-up' : 'close-down',
          active.mark_price,
        );
      } else {
        arenaSfx.playSkill(action);
      }
      setBusyAction(action);
      setArenaError(null);
      try {
        const updated = await client.submitAction(active.round_id, action, accessToken);
        setRound(updated);
        setArenaError(null);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusyAction(null);
      }
    },
    [accessToken, client, handleApiError, marginChoice, onOpenLogin, pushCallout, triggerLaserFx],
  );

  const activeTargetSpec =
    SNIPE_TARGET_MODES.find((item) => item.mode === targetMode) ?? SNIPE_TARGET_MODES[0];

  // 1M candles fetch for chart timeframe switch
  useEffect(() => {
    if (chartTimeframe !== '1m') {
      setMinuteLoading(false);
      return;
    }
    if (!accessToken) {
      setMinuteCandles([]);
      return;
    }
    let cancelled = false;
    const loadMinuteCandles = async () => {
      const candleClient = client as ArenaApiClient & {
        getCandles?: (sym: string, tf?: string, limit?: number) => Promise<ArenaCandle[]>;
      };
      if (typeof candleClient.getCandles !== 'function') {
        return;
      }
      setMinuteLoading(true);
      try {
        const rows = await candleClient.getCandles(symbol, '1m', 120);
        if (!cancelled) {
          setMinuteCandles(Array.isArray(rows) ? rows : []);
        }
      } catch (err) {
        if (!cancelled) {
          if (err instanceof ArenaApiError && err.status === 401) {
            handleApiError(err);
          }
        }
      } finally {
        if (!cancelled) {
          setMinuteLoading(false);
        }
      }
    };
    void loadMinuteCandles();
    const timer = window.setInterval(() => {
      void loadMinuteCandles();
    }, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [accessToken, candleReloadNonce, chartTimeframe, client, handleApiError, symbol]);

  // Merge live 1s latest tick into latest 1M candle so chart stays realtime
  const mergedMinuteCandles = useMemo(() => {
    if (chartTimeframe !== '1m' || minuteCandles.length === 0) {
      return undefined;
    }
    const history = round?.history ?? [];
    const latest = history[history.length - 1];
    if (!latest) {
      return minuteCandles;
    }
    const latestPrice = latest.close ?? latest.price ?? round?.mark_price;
    if (!Number.isFinite(latestPrice)) {
      return minuteCandles;
    }
    const last = minuteCandles[minuteCandles.length - 1];
    const mergedLast: ArenaCandle = {
      ...last,
      high: Math.max(last.high, latestPrice, latest.high ?? latestPrice),
      low: Math.min(last.low, latestPrice, latest.low ?? latestPrice),
      close: latestPrice,
      flow: latest.flow ?? last.flow,
    };
    return [...minuteCandles.slice(0, -1), mergedLast];
  }, [chartTimeframe, minuteCandles, round?.history, round?.mark_price]);

  // Snipe target TP/SL visual levels derived from selected ROE target and leverage
  const snipeTarget = useMemo(() => {
    const spec = activeTargetSpec;
    const entry = round?.entry_price ?? null;
    const side = round?.position_side ?? 'FLAT';
    if (spec.mode === 'MAX' || side === 'FLAT' || entry === null || entry <= 0) {
      return {
        mode: spec.mode,
        tpPrice: null as number | null,
        slPrice: null as number | null,
        tpRoePct: spec.tpRoePct,
        slRoePct: spec.slRoePct,
      };
    }
    const lev = Math.max(1, round?.effective_leverage ?? leverageChoice);
    const dir = side === 'LONG' ? 1 : -1;
    const tpPrice =
      spec.tpRoePct !== null ? entry * (1 + (dir * (spec.tpRoePct / 100)) / lev) : null;
    const slPrice =
      spec.slRoePct !== null ? entry * (1 + (dir * (spec.slRoePct / 100)) / lev) : null;
    return {
      mode: spec.mode,
      tpPrice,
      slPrice,
      tpRoePct: spec.tpRoePct,
      slRoePct: spec.slRoePct,
    };
  }, [activeTargetSpec, leverageChoice, round?.effective_leverage, round?.entry_price, round?.position_side]);

  // Auto-BE + snipe target auto close (client-side tactical assist on authoritative snapshot)
  useEffect(() => {
    const active = round;
    if (!active || active.status !== 'RUNNING' || active.position_side === 'FLAT') {
      autoBeStateRef.current = { key: '', armed: false };
      autoCloseInFlightRef.current = false;
      return;
    }
    const marginBase = Math.max(0.01, active.initial_margin || 1);
    const inconsistentFixture =
      Math.abs(active.unrealized_pnl) > 0 &&
      Math.abs(active.net_pnl) === 0 &&
      Math.abs(active.equity - active.initial_margin) < 0.01;
    const netUsd = inconsistentFixture ? active.unrealized_pnl : active.net_pnl;
    const roePct = (netUsd / marginBase) * 100;
    const effLev = Math.max(1, active.effective_leverage ?? leverageChoice);
    const takerRate = active.taker_fee_rate ?? 0.00015;
    const rtFeeBps = Math.max(0, takerRate) * 2 * 10000;
    const safeRoePct = Math.max(8, (rtFeeBps * effLev) / 100 * 2.5);
    const posKey = `${active.round_id}:${active.round_number}:${active.position_side}:${active.entry_price ?? 0}:${active.position_stacks ?? 1}`;
    if (autoBeStateRef.current.key !== posKey) {
      autoBeStateRef.current = { key: posKey, armed: false };
    }
    if (!autoBeEnabled) {
      autoBeStateRef.current.armed = false;
    } else if (roePct >= safeRoePct) {
      autoBeStateRef.current.armed = true;
    }
    const spec = SNIPE_TARGET_MODES.find((item) => item.mode === targetMode) ?? SNIPE_TARGET_MODES[0];
    const hitTargetTp = spec.tpRoePct !== null && roePct >= spec.tpRoePct;
    const hitTargetSl = spec.slRoePct !== null && roePct <= spec.slRoePct;
    const autoBeTrailHit =
      autoBeEnabled && autoBeStateRef.current.armed && roePct <= 2;
    if (
      !(hitTargetTp || hitTargetSl || autoBeTrailHit) ||
      busyAction !== null ||
      autoCloseInFlightRef.current
    ) {
      return;
    }
    autoCloseInFlightRef.current = true;
    void sendAction('CLOSE').finally(() => {
      autoCloseInFlightRef.current = false;
    });
  }, [autoBeEnabled, busyAction, leverageChoice, round, sendAction, targetMode]);

  // Instant keyboard controls (A/Up=LONG, S/Down=SHORT, X/Space=CLOSE, 1-4=Skills, Enter=Next Round)
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (settingsTab !== null || arenaError !== null) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) {
        return;
      }
      const active = roundRef.current;
      if (!active) return;

      if (active.status !== 'RUNNING') {
        if (event.key === 'Enter') {
          event.preventDefault();
          void startFreshRound(symbol, marginChoice, leverageChoice);
        }
        return;
      }

      const key = event.key.toLowerCase();
      if (key === 'a' || event.key === 'ArrowUp') {
        event.preventDefault();
        void sendAction('LONG');
      } else if (key === 's' || key === 'b' || event.key === 'ArrowDown') {
        event.preventDefault();
        void sendAction('SHORT');
      } else if (key === 'x' || key === ' ') {
        event.preventDefault();
        void sendAction('CLOSE');
      } else if (key === '1') {
        void sendAction('OVERDRIVE');
      } else if (key === '2') {
        void sendAction('AEGIS');
      } else if (key === '3') {
        void sendAction('FLIP');
      } else if (key === '4') {
        void sendAction('LOCK');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [arenaError, sendAction, settingsTab, startFreshRound, symbol]);

  const isRunning = round?.status === 'RUNNING';

  const fireControl = useMemo(
    () => computeFireControl(round, leverageChoice),
    [round, leverageChoice],
  );
  const margin = round?.initial_margin ?? marginChoice;
  const winEquity = margin * 2;
  const equity = round?.equity ?? margin;
  const equityPct = Math.max(0, Math.min(100, winEquity > 0 ? (equity / winEquity) * 100 : 50));
  const netPnl = round?.net_pnl ?? 0;
  const remaining = round?.remaining_seconds ?? 60;
  const side = round?.position_side ?? 'FLAT';
  const stacks = round?.position_stacks ?? (side === 'FLAT' ? 0 : 1);
  const timerActive = round?.timer_active ?? (isRunning && side !== 'FLAT');
  const timerTone = !timerActive
    ? 'timer-standby'
    : remaining <= 5
      ? 'timer-critical'
      : remaining <= 15
        ? 'timer-warn'
        : 'timer-ok';
  const lev = round?.effective_leverage ?? leverageChoice;
  const canConfigure = !isRunning || side === 'FLAT';

  const handleSelectMargin = (nextMargin: 1 | 5 | 10) => {
    setMarginChoice(nextMargin);
    if (isRunning && side === 'FLAT') {
      void startFreshRound(symbol, nextMargin, leverageChoice);
    }
  };

  const handleSelectLeverage = (nextLev: 50 | 100 | 200) => {
    setLeverageChoice(nextLev);
    if (isRunning && side === 'FLAT') {
      void startFreshRound(symbol, marginChoice, nextLev);
    }
  };

  const [marketModalOpen, setMarketModalOpen] = useState(false);
  const [markets, setMarkets] = useState<ArenaMarketSummary[]>([]);
  const [marketsLoading, setMarketsLoading] = useState(false);
  const [toolbarRightEl, setToolbarRightEl] = useState<HTMLDivElement | null>(null);

  const FALLBACK_MARKETS: ArenaMarketSummary[] = [
    { symbol: 'ETH-USDT', category: 'CRYPTO', fee_group: 'A', taker_fee_rate: 0.00015, taker_fee_bps: 1.5, round_trip_fee_bps: 3.0, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'SOL-USDT', category: 'CRYPTO', fee_group: 'A', taker_fee_rate: 0.00015, taker_fee_bps: 1.5, round_trip_fee_bps: 3.0, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'SUI-USDT', category: 'CRYPTO', fee_group: 'B', taker_fee_rate: 0.0002, taker_fee_bps: 2.0, round_trip_fee_bps: 4.0, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'HYPE-USDT', category: 'CRYPTO', fee_group: 'B', taker_fee_rate: 0.0002, taker_fee_bps: 2.0, round_trip_fee_bps: 4.0, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'NVDA-USDT', category: 'RWA', fee_group: 'C', taker_fee_rate: 0.000065, taker_fee_bps: 0.65, round_trip_fee_bps: 1.3, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'TSLA-USDT', category: 'RWA', fee_group: 'C', taker_fee_rate: 0.000065, taker_fee_bps: 0.65, round_trip_fee_bps: 1.3, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'MSTR-USDT', category: 'RWA', fee_group: 'C', taker_fee_rate: 0.000065, taker_fee_bps: 0.65, round_trip_fee_bps: 1.3, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
    { symbol: 'MU-USDT', category: 'RWA', fee_group: 'C', taker_fee_rate: 0.000065, taker_fee_bps: 0.65, round_trip_fee_bps: 1.3, mark_price: null, change_60s_pct: null, vol_60s_bps: null, volume_60s_usdt: null, available: true },
  ];

  const loadMarkets = async () => {
    if (!accessToken) {
      setMarkets(FALLBACK_MARKETS);
      return;
    }
    setMarketsLoading(true);
    try {
      const list = await fetchArenaMarkets(accessToken, client.baseUrl);
      setMarkets(list.length > 0 ? list : FALLBACK_MARKETS);
    } catch {
      setMarkets(FALLBACK_MARKETS);
    } finally {
      setMarketsLoading(false);
    }
  };

  const handleErrorReset = useCallback(() => {
    setArenaError(null);
    setBusyAction(null);
    setMarketModalOpen(false);
    setMinuteLoading(false);
    autoBeStateRef.current = { key: '', armed: false };
    autoCloseInFlightRef.current = false;
    setCandleReloadNonce((n) => n + 1);
    if (!accessToken) {
      return;
    }
    void (async () => {
      try {
        if (typeof client.getActiveRound === 'function') {
          const res = await client.getActiveRound(accessToken, false);
          setAgentPolicy(res.policy);
          if (res.triggers) setAgentTriggers(res.triggers);
          if (res.round && res.round.symbol === symbol && res.round.status === 'RUNNING') {
            setRound(res.round);
            setArenaError(null);
            return;
          }
        }
        const current = roundRef.current;
        if (current && current.symbol === symbol && typeof client.getRound === 'function') {
          const refreshed = await client.getRound(current.round_id, accessToken);
          setRound(refreshed);
          setArenaError(null);
          return;
        }
        await startFreshRound(symbol, marginChoice, leverageChoice);
      } catch (err) {
        handleApiError(err);
      }
    })();
  }, [accessToken, client, handleApiError, leverageChoice, marginChoice, startFreshRound, symbol]);

  useEffect(() => {
    if (!marketModalOpen) return;
    void loadMarkets();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMarketModalOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [marketModalOpen, accessToken]);

  const handleSelectSymbol = (nextSym: string) => {
    if (isRunning && side !== 'FLAT') return;
    setMarketModalOpen(false);
    if (nextSym === symbol) return;
    onSelectSymbol?.(nextSym);
    if (accessToken) {
      void startFreshRound(nextSym, marginChoice, leverageChoice);
    }
  };

  const fmtCompactVol = (val: number | null): string => {
    if (val === null || !Number.isFinite(val)) return '--';
    if (val >= 1_000_000) return `$${(val / 1_000_000).toFixed(2)}M`;
    if (val >= 1_000) return `$${(val / 1_000).toFixed(1)}K`;
    return `$${val.toFixed(0)}`;
  };

  const fmtMarkPx = (val: number | null): string => {
    if (val === null || !Number.isFinite(val)) return '--';
    if (val >= 100) return val.toFixed(2);
    if (val >= 1) return val.toFixed(3);
    return val.toFixed(4);
  };

  const displayMarkets = markets.length > 0 ? markets : FALLBACK_MARKETS;
  const activeFeeGrp = round?.fee_group ?? (['ETH-USDT', 'SOL-USDT', 'BTC-USDT'].includes(symbol) ? 'A' : ['NVDA-USDT', 'TSLA-USDT', 'MSTR-USDT', 'MU-USDT'].includes(symbol) ? 'C' : 'B');
  const activeFeeBp = ((round?.taker_fee_rate ?? (activeFeeGrp === 'A' ? 0.00015 : activeFeeGrp === 'C' ? 0.000065 : 0.0002)) * 10000).toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  const pairSwitchLocked = isRunning && side !== 'FLAT';

  return (
    <main className="arena-shell" data-testid="perpetual-arena">
      <header className="arena-topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>SNIPED</span>
        </div>
        <div className="arena-topbar-right">
          <TopbarMenu
            isOpen={settingsTab !== null}
            onToggle={() =>
              setSettingsTab((prev) => (prev !== null ? null : lastSettingsTab))
            }
          />
        </div>
      </header>

      <div className="arena-workspace">
        <section className="arena-left">
          {/* Core 10 USDT Equity Gauge + 60s Clock + Position Summary */}
          <div className="arena-hud">
            <div className="arena-equity-box">
              <div className="arena-hud-row">
                <span>MARGIN EQUITY ($0 LIQ → ${winEquity.toFixed(0)} WIN)</span>
                <strong className={netPnl >= 0 ? 'txt-up' : 'txt-down'}>
                  ${equity.toFixed(2)} ({fmtSignedUsd(netPnl)})
                </strong>
              </div>
              <div className="arena-equity-track">
                <span className="arena-equity-mid" />
                <div
                  className={`arena-equity-fill ${netPnl >= 0 ? 'fill-up' : 'fill-down'}`}
                  style={{ width: `${equityPct}%` }}
                />
              </div>
              <div className="arena-hud-sub">
                <span>LIQ $0.00</span>
                <span>START ${margin.toFixed(2)}</span>
                <span>WIN ${winEquity.toFixed(2)}</span>
              </div>
            </div>

            <div className={`arena-clock ${timerTone}`}>
              <strong>{remaining.toFixed(1)}s</strong>
            </div>

            <div className="arena-position-box">
              <div className="arena-hud-row">
                <span>ACTIVE POSITION</span>
                <strong className={side === 'LONG' ? 'txt-up' : side === 'SHORT' ? 'txt-down' : ''}>
                  {side === 'FLAT' ? 'FLAT (CASH)' : `${side} ${lev}x${stacks > 1 ? ` · x${stacks}` : ''}`}
                </strong>
              </div>
              <div className="arena-pos-metrics">
                <div>
                  <span>{stacks > 1 ? `AVG COST (x${stacks})` : 'ENTRY'}</span>
                  <strong
                    className={
                      round?.entry_price
                        ? `arena-entry-val${side === 'LONG' ? ' is-long' : side === 'SHORT' ? ' is-short' : ''}${stacks > 1 ? ' is-cost' : ''}`
                        : ''
                    }
                  >
                    {round?.entry_price ? `$${fmtPrice(round.entry_price)}` : '--'}
                  </strong>
                </div>
                <div>
                  <span>UNREALIZED</span>
                  <strong className={(round?.unrealized_pnl ?? 0) >= 0 ? 'txt-up' : 'txt-down'}>
                    {side === 'FLAT' ? '$0.00' : fmtSignedUsd(round?.unrealized_pnl ?? 0)}
                  </strong>
                </div>
                <div>
                  <span>LOCKED BAL</span>
                  <strong>${(round?.balance ?? margin).toFixed(2)}</strong>
                </div>
                <div>
                  <span>ROUND FEE</span>
                  <strong className={(round?.fees_paid ?? 0) > 0 ? 'txt-amber' : ''}>
                    {(round?.fees_paid ?? 0) > 0 ? `-$${(round?.fees_paid ?? 0).toFixed(2)}` : '$0.00'}
                  </strong>
                </div>
              </div>
            </div>
          </div>

          {/* Real-time Perpetual Chart with Entry / BE / snipe TP-SL lines */}
          <section className="arena-chart-panel">
            <div className="arena-chart-toolbar">
              <div className="arena-toolbar-left">
                <button
                  type="button"
                  className="arena-symbol-trigger"
                  data-testid="arena-symbol-trigger"
                  onClick={() => setMarketModalOpen(true)}
                  title="Select Arena Symbol"
                >
                  <span className="arena-symbol-name">{symbol}</span>
                  <span className="arena-fee-badge">{activeFeeBp}bp</span>
                  <span className="arena-symbol-caret" aria-hidden="true">▾</span>
                </button>
                <div className="arena-tf-switch" role="group" aria-label="Chart Timeframe">
                  <button
                    type="button"
                    className={`arena-tf-btn${chartTimeframe === '1s' ? ' is-active' : ''}`}
                    data-testid="chart-tf-1s"
                    aria-pressed={chartTimeframe === '1s'}
                    onClick={() => setChartTimeframe('1s')}
                  >
                    1S
                  </button>
                  <button
                    type="button"
                    className={`arena-tf-btn${chartTimeframe === '1m' ? ' is-active' : ''}`}
                    data-testid="chart-tf-1m"
                    aria-pressed={chartTimeframe === '1m'}
                    onClick={() => setChartTimeframe('1m')}
                  >
                    1M
                  </button>
                </div>
                <span className="arena-tf-loading" aria-live="polite">
                  {chartTimeframe === '1m' && minuteLoading ? 'SYNC...' : ''}
                </span>
                <div className="arena-toolbar-metrics">
                  <span className="arena-toolbar-chip">
                    <em>MARK</em>
                    <strong>{round?.mark_price ? `$${fmtMarkPx(round.mark_price)}` : '--'}</strong>
                  </span>
                  <span className="arena-toolbar-chip">
                    <em>VOL 15S</em>
                    <strong>{fireControl ? `${fireControl.vol15sBps.toFixed(1)}bp` : '--'}</strong>
                  </span>
                </div>
              </div>
              <div className="arena-toolbar-right" ref={setToolbarRightEl} />
            </div>

            {marketModalOpen && (
              <div
                className="arena-market-backdrop"
                role="dialog"
                aria-modal="true"
                aria-label="Select Arena Market"
                onClick={() => setMarketModalOpen(false)}
              >
                <div className="arena-market-modal" onClick={(e) => e.stopPropagation()}>
                  <div className="arena-market-modal-head">
                    <div>
                      <span className="arena-market-kicker">ARENA MARKETS // BITGET PERP</span>
                      <h3>SELECT TRADING ARENA</h3>
                    </div>
                    <div className="arena-market-head-actions">
                      {pairSwitchLocked && (
                        <span className="arena-market-lock-note">CLOSE POSITION TO SWITCH</span>
                      )}
                      <button
                        type="button"
                        className="arena-market-close"
                        onClick={() => setMarketModalOpen(false)}
                        aria-label="Close"
                      >
                        ✕
                      </button>
                    </div>
                  </div>

                  <div className="arena-market-table-wrap">
                    <table className="arena-market-table">
                      <thead>
                        <tr>
                          <th>SYMBOL</th>
                          <th>MARK PRICE</th>
                          <th>60S VOLATILITY</th>
                          <th>60S VOLUME</th>
                          <th>TAKER FEE (1X / RT)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {displayMarkets.map((m) => {
                          const isCurrent = m.symbol === symbol;
                          const chg = m.change_60s_pct;
                          return (
                            <tr
                              key={m.symbol}
                              className={`arena-market-row${isCurrent ? ' is-active' : ''}${pairSwitchLocked && !isCurrent ? ' is-locked' : ''}`}
                              onClick={() => handleSelectSymbol(m.symbol)}
                            >
                              <td>
                                <div className="arena-mkt-sym-cell">
                                  <strong>{m.symbol}</strong>
                                  {isCurrent && <span className="arena-mkt-live-dot" aria-label="Active" />}
                                </div>
                              </td>
                              <td>
                                <div className="arena-mkt-px-cell">
                                  <strong>{m.mark_price !== null ? `$${fmtMarkPx(m.mark_price)}` : '--'}</strong>
                                  {chg !== null && (
                                    <span className={chg >= 0 ? 'txt-up' : 'txt-dn'}>
                                      {chg >= 0 ? '+' : ''}{chg.toFixed(2)}%
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td>
                                <strong className={(m.vol_60s_bps ?? 0) >= 12 ? 'txt-hot' : ''}>
                                  {m.vol_60s_bps !== null ? `${m.vol_60s_bps.toFixed(1)} bp` : '--'}
                                </strong>
                              </td>
                              <td>
                                <strong>{fmtCompactVol(m.volume_60s_usdt)}</strong>
                              </td>
                              <td>
                                <div className="arena-mkt-fee-cell">
                                  <strong>{m.taker_fee_bps} bp</strong>
                                  <span>RT {m.round_trip_fee_bps} bp</span>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                    {marketsLoading && markets.length === 0 && (
                      <div className="arena-market-loading">LOADING MARKET TELEMETRY...</div>
                    )}
                  </div>
                </div>
              </div>
            )}

            <div className="arena-chart-stage">
              {round && round.history.length > 0 ? (
                <OpenMarketChart
                  round={round}
                  laserShot={laserShot}
                  hitCallouts={hitCallouts}
                  fireControl={fireControl}
                  smcConfig={smcConfig}
                  toolbarRightEl={toolbarRightEl}
                  candles={mergedMinuteCandles}
                  timeframe={chartTimeframe}
                  snipeTarget={snipeTarget}
                />
              ) : (
                <div className="arena-chart-empty">
                  {accessToken ? (
                    'LOADING /HOT PERP STREAM...'
                  ) : (
                    <div className="arena-guest-prompt">
                      <span>BITGET PERP // 1S ARENA READY</span>
                      {onOpenLogin && (
                        <button type="button" className="arena-next-btn" onClick={onOpenLogin}>
                          LOGIN TO ENTER ARENA
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}

              {round && round.status !== 'RUNNING' && (
                <div className={`arena-settlement-overlay ${round.status === 'WIN' ? 'is-win' : 'is-loss'}`}>
                  <div className="arena-settle-core">
                    <p className="arena-settle-kicker">
                      ROUND #{String(round.round_number).padStart(2, '0')} · {round.end_reason}
                    </p>
                    <h2>
                      {round.status === 'WIN'
                        ? `VICTORY · ${fmtSignedUsd(round.net_pnl)}`
                        : `ROUND LOST · ${fmtSignedUsd(round.net_pnl)}`}
                    </h2>
                    <p className="arena-settle-quip">{pickSettlementQuip(round)}</p>
                    <div className="arena-settle-metrics">
                      <span>FINAL EQUITY: ${round.equity.toFixed(2)}</span>
                      <span>PEAK PnL: {fmtSignedUsd(round.peak_pnl)}</span>
                      <span>TRADES: {round.trade_count}</span>
                    </div>
                  </div>
                  <div className="arena-settle-footer">
                    <button
                      type="button"
                      className="arena-next-btn"
                      disabled={busyAction !== null}
                      onClick={() => void startFreshRound(symbol, marginChoice, leverageChoice)}
                    >
                      {busyAction === 'START' ? 'LAUNCHING...' : 'NEXT ROUND'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* Execution Tape */}
          <section className="event-surface arena-tape">
            <header>
              <strong>EXECUTION TAPE</strong>
              <span>
                {agentTriggers?.enabled
                  ? `AI TRIGGERS v${agentTriggers.version} · ${
                      agentPolicy?.paused ? 'PAUSED' : agentPolicy?.directional_bias ?? 'BOTH'
                    }`
                  : agentPolicy?.paused
                    ? 'AGENT PAUSED'
                    : 'SERVER AUTHORITATIVE'}
              </span>
            </header>
            <ol>
              {(round?.events ?? []).map((ev) => {
                const parsed = splitActorPrefix(ev.message);
                return (
                  <li className={`tone-${ev.tone}`} key={ev.id}>
                    <time>{ev.timestamp.slice(11, 19)}</time>
                    <span>
                      {parsed.actor && (
                        <em className={`tape-actor-badge is-${parsed.kind}`}>{parsed.actor}</em>
                      )}
                      {parsed.body}
                    </span>
                  </li>
                );
              })}
            </ol>
          </section>
        </section>

        {/* Right Trading Command Stack */}
        <aside className="command-rail arena-rail">
          <header className="command-title">
            <strong>TRADE //<br />LIVE CONTROLLER</strong>
            <span className="command-title-meta">
              <em>{lev}x PERP</em>
              <b>${margin.toFixed(0)} MARGIN</b>
            </span>
          </header>

          <div className="arena-config-bar" role="group" aria-label="Margin and Leverage Selector">
            <div className="arena-param-field">
              <label className="arena-param-label" htmlFor="arena-margin-select">
                MARGIN
              </label>
              <div className="arena-select-wrap">
                <select
                  id="arena-margin-select"
                  className="arena-param-select"
                  data-testid="margin-select"
                  value={marginChoice}
                  disabled={!canConfigure || busyAction !== null}
                  onChange={(event) =>
                    handleSelectMargin(Number(event.target.value) as 1 | 5 | 10)
                  }
                >
                  {([1, 5, 10] as const).map((m) => (
                    <option key={m} value={m}>
                      ${m}
                    </option>
                  ))}
                </select>
                <span className="arena-select-caret" aria-hidden="true">
                  ▾
                </span>
              </div>
            </div>
            <div className="arena-param-field">
              <label className="arena-param-label" htmlFor="arena-leverage-select">
                LEVERAGE
              </label>
              <div className="arena-select-wrap">
                <select
                  id="arena-leverage-select"
                  className="arena-param-select"
                  data-testid="leverage-select"
                  value={leverageChoice}
                  disabled={!canConfigure || busyAction !== null}
                  onChange={(event) =>
                    handleSelectLeverage(Number(event.target.value) as 50 | 100 | 200)
                  }
                >
                  {([50, 100, 200] as const).map((lv) => (
                    <option key={lv} value={lv}>
                      {lv}x
                    </option>
                  ))}
                </select>
                <span className="arena-select-caret" aria-hidden="true">
                  ▾
                </span>
              </div>
            </div>
          </div>

          <div className="arena-target-group" role="group" aria-label="Snipe Target Mode">
            <span className="arena-target-label">TARGET</span>
            <div className="arena-target-grid">
              {SNIPE_TARGET_MODES.map((item) => (
                <button
                  key={item.mode}
                  type="button"
                  className={`arena-target-btn${targetMode === item.mode ? ' is-active' : ''}`}
                  data-testid={`target-mode-${item.mode.toLowerCase()}`}
                  title={item.hint}
                  aria-pressed={targetMode === item.mode}
                  onClick={() => setTargetMode(item.mode)}
                >
                  {item.name}
                </button>
              ))}
              <button
                type="button"
                className={`arena-target-btn arena-autobe-toggle${autoBeEnabled ? ' is-on' : ''}`}
                data-testid="auto-be-toggle"
                title={
                  autoBeEnabled
                    ? 'AUTO-BE: ON · Lock +2% after clearing BE'
                    : 'AUTO-BE: OFF · Lock +2% after clearing BE'
                }
                aria-pressed={autoBeEnabled}
                onClick={() => setAutoBeEnabled((prev) => !prev)}
              >
                <i className="arena-autobe-dot" aria-hidden="true" />
                <span>AUTO-BE</span>
              </button>
            </div>
          </div>

          <div className="primary-command-grid">
            <button
              type="button"
              className={`primary-command command-ascend${side === 'LONG' ? ' is-pos-active' : ''}`}
              disabled={!isRunning || busyAction !== null}
              onClick={() => void sendAction('LONG')}
            >
              <span className="command-key">A</span>
              <span className="command-copy">
                <strong>{side === 'LONG' ? `COMBO x${Math.min(5, stacks + 1)}` : 'LONG //'}</strong>
                {side === 'LONG' ? (
                  <span className="command-combo-meta">
                    {stacks >= 5 ? 'MAX x5 · 60s' : `+$${marginChoice} · ${lev}x`}
                  </span>
                ) : (
                  <span className="command-lev">{lev}x</span>
                )}
              </span>
            </button>

            <button
              type="button"
              className={`primary-command command-descend${side === 'SHORT' ? ' is-pos-active' : ''}`}
              disabled={!isRunning || busyAction !== null}
              onClick={() => void sendAction('SHORT')}
            >
              <span className="command-key">S</span>
              <span className="command-copy">
                <strong>{side === 'SHORT' ? `COMBO x${Math.min(5, stacks + 1)}` : 'SHORT //'}</strong>
                {side === 'SHORT' ? (
                  <span className="command-combo-meta">
                    {stacks >= 5 ? 'MAX x5 · 60s' : `+$${marginChoice} · ${lev}x`}
                  </span>
                ) : (
                  <span className="command-lev">{lev}x</span>
                )}
              </span>
            </button>

            <button
              type="button"
              className={`primary-command command-exfil${
                fireControl.exitAlert?.type === 'CUT_LOSS'
                  ? ' is-cut-alert'
                  : fireControl.exitAlert?.type === 'TAKE_PROFIT'
                    ? ' is-tp-alert'
                    : ''
              }`}
              disabled={!isRunning || side === 'FLAT' || busyAction !== null}
              onClick={() => void sendAction('CLOSE')}
            >
              <span className="command-key">X</span>
              <span>
                <strong>
                  {side === 'FLAT'
                    ? 'CLOSE // FLAT'
                    : `CLOSE // ${fmtSignedUsd(round?.net_pnl ?? 0)}`}
                </strong>
                <small>
                  {fireControl.exitAlert
                    ? `${fireControl.exitAlert.label} · ${fireControl.exitAlert.sub}`
                    : 'LOCK UNREALIZED PnL TO MARGIN'}
                </small>
              </span>
            </button>
          </div>

          <section className="protocol-panel">
            <div className="protocol-heading">
              <strong>TACTICAL SKILLS</strong>
              <span>1 / RND</span>
            </div>
            <div className="protocol-grid">
              {(round?.skills ?? []).map((skill) => {
                const clickable = isRunning && skill.status === 'READY' && busyAction === null;
                const compactSpec =
                  skill.code === 'OVERDRIVE'
                    ? '10s 2x UPSIDE · +12s'
                    : skill.code === 'AEGIS'
                      ? '8s LIQ IMMUNE · -65%'
                      : skill.code === 'FLIP'
                        ? '1.2x PIVOT · 0 SLIP'
                        : '45% FLOOR · RATCHET';
                const statusLabel =
                  skill.status === 'ACTIVE'
                    ? skill.remaining_seconds > 0
                      ? `ACTIVE · ${skill.remaining_seconds.toFixed(1)}s`
                      : 'RATCHET ARMED'
                    : skill.status === 'USED'
                      ? 'EXPENDED'
                      : compactSpec;
                return (
                  <button
                    key={skill.code}
                    type="button"
                    title={skill.description}
                    className={`protocol-button${
                      skill.code === 'LOCK' && fireControl.exitAlert?.recommendLock ? ' is-lock-rec' : ''
                    }`}
                    data-availability={skill.status}
                    disabled={!clickable}
                    onClick={() => void sendAction(skill.code)}
                  >
                    <span className="protocol-btn-top">
                      <strong>
                        {SKILL_DISPLAY_NAMES[skill.code] ?? skill.name.split('//')[0].trim()}
                      </strong>
                      <kbd className="protocol-hotkey">[{skill.hotkey}]</kbd>
                    </span>
                    <small>{statusLabel}</small>
                  </button>
                );
              })}
            </div>
          </section>

          <section className="fire-control">
            <div className="control-heading">
              <span>RISK TELEMETRY</span>
              <small>{lev}x PERP MATH</small>
            </div>
            <div className="control-grid">
              <div className="control-readout">
                <span>LIQ PRICE (-${margin.toFixed(0)})</span>
                <strong className="txt-down">
                  {round?.liquidation_price ? `$${fmtPrice(round.liquidation_price)}` : '--'}
                </strong>
              </div>
              <div className="control-readout">
                <span>TARGET (+${margin.toFixed(0)})</span>
                <strong className="txt-up">
                  {round?.target_price ? `$${fmtPrice(round.target_price)}` : '--'}
                </strong>
              </div>
            </div>
            <div className={`control-vol-strip vol-${fireControl.volRegime.toLowerCase()}`}>
              <div className="control-vol-left">
                <span className="control-vol-kicker">VOL // 15S</span>
                <strong>{round ? `${fireControl.vol15sBps.toFixed(1)} bps` : '--'}</strong>
              </div>
              <div className="control-vol-right">
                <span className="control-vol-badge">
                  <i className="control-vol-lamp" aria-hidden="true" />
                  {fireControl.volRegime}
                </span>
                <small>{fireControl.volHint}</small>
              </div>
            </div>
            <div className="control-vol-strip control-delta-strip">
              <div className="control-vol-left">
                <span className="control-vol-kicker">DELTA // 15S · 1S</span>
                <strong className={fireControl.delta15s >= 0 ? 'txt-up' : 'txt-down'}>
                  {round ? `${fireControl.delta15s >= 0 ? '+' : ''}${(fireControl.delta15s * 100).toFixed(1)}%` : '--'}
                </strong>
              </div>
              <div className="control-vol-right">
                <span
                  className={`control-delta-badge ${
                    fireControl.delta15s >= 0.12
                      ? 'txt-up'
                      : fireControl.delta15s <= -0.12
                        ? 'txt-down'
                        : ''
                  }`}
                >
                  {round ? fireControl.deltaLabel : 'BITGET PERP'}
                </span>
                <small>
                  {round ? `1S ${round.flow >= 0 ? '+' : ''}${(round.flow * 100).toFixed(0)}%` : '--'}
                </small>
              </div>
            </div>
            <div
              className={`control-confluence-strip ${
                fireControl.exitAlert
                  ? fireControl.exitAlert.type === 'CUT_LOSS'
                    ? 'is-short'
                    : 'is-long'
                  : fireControl.strikeAction === 'STRIKE_LONG'
                    ? 'is-long'
                    : fireControl.strikeAction === 'STRIKE_SHORT'
                      ? 'is-short'
                      : 'is-wait'
              }`}
            >
              <div className="conf-lamps">
                {fireControl.lamps.map((lamp) => (
                  <span
                    key={lamp.key}
                    className={`conf-lamp${lamp.active ? ` is-on tone-${lamp.tone}` : ''}`}
                  >
                    <i aria-hidden="true" />
                    {lamp.key}
                  </span>
                ))}
              </div>
              <strong className="conf-verdict">
                {fireControl.exitAlert
                  ? fireControl.exitAlert.label
                  : fireControl.strikeAction === 'STRIKE_LONG'
                    ? `LONG ${fireControl.score}/4`
                    : fireControl.strikeAction === 'STRIKE_SHORT'
                      ? `SHORT ${fireControl.score}/4`
                      : fireControl.strikeAction === 'HOLD_FIRE'
                        ? 'HOLD FIRE'
                        : `WAIT ${fireControl.score}/4`}
              </strong>
            </div>
          </section>

          <section className="arena-session-panel" aria-label="Session Net PnL">
            <div className="session-panel-head">
              <strong>SESSION NET PnL</strong>
              <span>GRP {round?.fee_group ?? 'A'} · {((round?.taker_fee_rate ?? 0.00015) * 10000).toFixed(2).replace(/0+$/, '').replace(/\.$/, '')}bp · {lev}x</span>
            </div>
            <div className="session-panel-rows">
              <div className="session-stat-row is-hero">
                <span>NET PnL</span>
                <strong className={(round?.stats.cumulative_pnl ?? 0) >= 0 ? 'txt-up' : 'txt-down'}>
                  {fmtSignedUsd(round?.stats.cumulative_pnl ?? 0)}
                </strong>
              </div>
              <div className="session-stat-row">
                <span>TAKER FEES</span>
                <strong className="txt-amber">
                  -${Math.abs(round?.stats.cumulative_fees ?? 0).toFixed(2)}
                </strong>
              </div>
              <div className="session-stat-row">
                <span>WIN RATE</span>
                <strong className="session-wr-val">
                  {(round?.stats.rounds_played ?? 0) > 0
                    ? `${Math.round(((round?.stats.wins ?? 0) / (round?.stats.rounds_played ?? 1)) * 100)}%`
                    : '0%'}
                </strong>
              </div>
              <div className="session-stat-row">
                <span>ROUNDS</span>
                <strong>{round?.stats.rounds_played ?? 0}</strong>
              </div>
              <div className="session-stat-row">
                <span>WINS</span>
                <strong className="txt-up">{round?.stats.wins ?? 0}</strong>
              </div>
              <div className="session-stat-row">
                <span>LOSSES</span>
                <strong className="txt-down">{round?.stats.losses ?? 0}</strong>
              </div>
              <div className="session-stat-row">
                <span>WIN STREAK</span>
                <strong className={(round?.stats.win_streak ?? 0) > 0 ? 'txt-up' : ''}>
                  {round?.stats.win_streak ?? 0}
                </strong>
              </div>
            </div>
          </section>

        </aside>
      </div>

      {settingsTab !== null && (
        <SettingsModal
          initialTab={settingsTab}
          client={client}
          accessToken={accessToken}
          userEmail={userEmail}
          stats={round?.stats ?? null}
          policy={agentPolicy}
          triggers={agentTriggers}
          onTriggersUpdated={(next) => setAgentTriggers(next)}
          smcConfig={smcConfig}
          onSmcConfigChange={handleSmcConfigChange}
          sfxMuted={sfxMuted}
          onToggleSfx={toggleSfx}
          onPolicyUpdated={setAgentPolicy}
          onTabChange={setLastSettingsTab}
          onOpenLogin={onOpenLogin}
          onLogout={onLogout}
          onClose={() => setSettingsTab(null)}
        />
      )}

      {arenaError !== null && (
        <SystemErrorModal
          error={arenaError}
          onReset={handleErrorReset}
          onDismiss={() => setArenaError(null)}
        />
      )}
    </main>
  );
}

