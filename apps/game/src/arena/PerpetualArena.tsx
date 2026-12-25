import { useCallback, useEffect, useRef, useState } from 'react';

import {
  ArenaApiError,
  type ArenaActionType,
  type ArenaApiClient,
  type ArenaRoundSnapshot,
} from '../api/arena-client.ts';
import { arenaSfx } from './arena-sfx.ts';
import { fmtPrice, fmtTimeShort, OpenMarketChart, type HitCalloutItem } from './OpenMarketChart.tsx';
import { OpenMarketOrderBook, OpenMarketTradeTape } from './OpenMarketDockPanels.tsx';
import './openmarket-arena.css';

export interface PerpetualArenaProps {
  readonly client: ArenaApiClient;
  readonly accessToken: string;
  readonly symbol: string;
  readonly onUnauthorized: () => void;
}

function fmtSignedUsd(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toFixed(2)}`;
}

export function PerpetualArena({
  client,
  accessToken,
  symbol,
  onUnauthorized,
}: PerpetualArenaProps) {
  const [round, setRound] = useState<ArenaRoundSnapshot | null>(null);
  const [marginChoice, setMarginChoice] = useState<1 | 5 | 10>(10);
  const [leverageChoice, setLeverageChoice] = useState<100 | 200>(100);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [sfxMuted, setSfxMuted] = useState<boolean>(() => arenaSfx.isMuted());
  const [dockTab, setDockTab] = useState<'tape' | 'log'>('tape');
  const [laserShot, setLaserShot] = useState<{ readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null>(null);
  const [hitCallouts, setHitCallouts] = useState<readonly HitCalloutItem[]>([]);
  const roundRef = useRef<ArenaRoundSnapshot | null>(null);
  const prevStatusRef = useRef<string | null>(null);
  const laserTimerRef = useRef<number | null>(null);
  const calloutSeqRef = useRef(0);
  roundRef.current = round;

  const pushCallout = useCallback(
    (
      text: string,
      sub: string,
      tone: HitCalloutItem['tone'],
      price: number,
    ) => {
      const id = ++calloutSeqRef.current;
      setHitCallouts((prev) => [...prev.slice(-3), { id, text, sub, tone, price }]);
      window.setTimeout(() => {
        setHitCallouts((prev) => prev.filter((item) => item.id !== id));
      }, 1050);
    },
    [],
  );

  const triggerLaserFx = useCallback((side: 'LONG' | 'SHORT' | 'FLIP') => {
    const id = Date.now() + Math.random();
    setLaserShot({ id, side });
    if (laserTimerRef.current !== null) {
      window.clearTimeout(laserTimerRef.current);
    }
    laserTimerRef.current = window.setTimeout(() => {
      setLaserShot(null);
      laserTimerRef.current = null;
    }, 340);
  }, []);

  useEffect(() => {
    return () => {
      if (laserTimerRef.current !== null) {
        window.clearTimeout(laserTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const cur = round?.status ?? null;
    if (prevStatusRef.current === 'RUNNING' && cur === 'WIN') {
      arenaSfx.playSettlement(true);
    } else if (prevStatusRef.current === 'RUNNING' && cur === 'LOSS') {
      arenaSfx.playSettlement(false);
    }
    prevStatusRef.current = cur;
  }, [round?.status]);

  const toggleSfx = () => {
    const next = !sfxMuted;
    setSfxMuted(next);
    arenaSfx.setMuted(next);
  };

  const handleApiError = useCallback(
    (err: unknown) => {
      if (err instanceof ArenaApiError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setErrorText(err instanceof Error ? err.message : 'Market connection error.');
    },
    [onUnauthorized],
  );

  const startFreshRound = useCallback(
    async (
      targetSymbol: string,
      targetMargin: 1 | 5 | 10 = marginChoice,
      targetLeverage: 100 | 200 = leverageChoice,
    ) => {
      setBusyAction('START');
      setErrorText(null);
      try {
        const created = await client.startRound(targetSymbol, accessToken, {
          initialMargin: targetMargin,
          baseLeverage: targetLeverage,
        });
        setRound(created);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusyAction(null);
      }
    },
    [accessToken, client, handleApiError, leverageChoice, marginChoice],
  );

  useEffect(() => {
    void startFreshRound(symbol, marginChoice, leverageChoice);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  useEffect(() => {
    if (!round || round.status !== 'RUNNING') return undefined;
    let cancelled = false;
    let inFlight = false;
    const interval = window.setInterval(async () => {
      if (cancelled || inFlight) return;
      const active = roundRef.current;
      if (!active || active.status !== 'RUNNING') return;
      inFlight = true;
      try {
        const next = await client.getRound(active.round_id, accessToken);
        if (!cancelled) setRound(next);
      } catch (err) {
        if (!cancelled) handleApiError(err);
      } finally {
        inFlight = false;
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [accessToken, client, handleApiError, round?.round_id, round?.status]);

  const sendAction = useCallback(
    async (action: ArenaActionType) => {
      const active = roundRef.current;
      if (!active || active.status !== 'RUNNING') return;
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
        pushCallout(`FLIPPED @ $${fmtPrice(active.mark_price)}`, 'REVERSE · 60s RESET', 'flip', active.mark_price);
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
      setErrorText(null);
      try {
        const updated = await client.submitAction(active.round_id, action, accessToken);
        setRound(updated);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusyAction(null);
      }
    },
    [accessToken, client, handleApiError, marginChoice, pushCallout, triggerLaserFx],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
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
      } else if (key === 's' || event.key === 'ArrowDown') {
        event.preventDefault();
        void sendAction('SHORT');
      } else if (key === 'x' || key === ' ') {
        event.preventDefault();
        void sendAction('CLOSE');
      } else if (key === '1') {
        event.preventDefault();
        void sendAction('OVERDRIVE');
      } else if (key === '2') {
        event.preventDefault();
        void sendAction('AEGIS');
      } else if (key === '3') {
        event.preventDefault();
        void sendAction('FLIP');
      } else if (key === '4') {
        event.preventDefault();
        void sendAction('LOCK');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [leverageChoice, marginChoice, sendAction, startFreshRound, symbol]);

  const isRunning = round?.status === 'RUNNING';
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
  const canConfigure = !isRunning || ((round?.trade_count ?? 0) === 0 && side === 'FLAT');

  const handleSelectMargin = (nextMargin: 1 | 5 | 10) => {
    setMarginChoice(nextMargin);
    if (isRunning && (round?.trade_count ?? 0) === 0 && side === 'FLAT') {
      void startFreshRound(symbol, nextMargin, leverageChoice);
    }
  };

  const handleSelectLeverage = (nextLev: 100 | 200) => {
    setLeverageChoice(nextLev);
    if (isRunning && (round?.trade_count ?? 0) === 0 && side === 'FLAT') {
      void startFreshRound(symbol, marginChoice, nextLev);
    }
  };

  const symbolBase = (round?.symbol ?? symbol).split('-')[0] || 'ETH';
  const symbolPair = (round?.symbol ?? symbol).replace('-', '');

  return (
    <main className="om-arena-shell" data-testid="perpetual-arena">
      <header className="om-topbar">
        <div className="om-topbar-left">
          <div className="om-brand">
            <span className="om-brand-dot" aria-hidden="true" />
            <span>DEEP//LIQUIDITY</span>
          </div>
          <div className="om-symbol-pill">
            <span className="om-coin-icon" aria-hidden="true">{symbolBase.slice(0, 1)}</span>
            <div>
              <small>BITGET.PERP</small>
              <strong>{symbolPair}</strong>
            </div>
          </div>
          <div className="om-tf-pills" aria-label="Timeframe">
            <span className="om-tf is-active">1s</span>
            <span className="om-tf">5s</span>
            <span className="om-tf">15s</span>
            <span className="om-tf">1m</span>
          </div>
          <div className="om-rule-strip">
            <span>MAX HOLD 60s</span>
            <span>MARGIN ${margin.toFixed(0)}</span>
            <span>WIN +${margin.toFixed(0)}</span>
            <span>LIQ -${margin.toFixed(0)}</span>
            <span>{lev}x PERP</span>
          </div>
        </div>

        <div className="om-topbar-right">
          <button
            type="button"
            className={`om-sfx-btn${sfxMuted ? ' is-muted' : ''}`}
            onClick={toggleSfx}
            title={sfxMuted ? 'Unmute laser SFX' : 'Mute laser SFX'}
          >
            {sfxMuted ? 'SFX OFF' : 'SFX ON'}
          </button>
          <div className={`om-status-pill ${isRunning ? 'pill-live' : round?.status === 'WIN' ? 'pill-win' : 'pill-loss'}`}>
            {isRunning
              ? `ROUND #${String(round?.round_number ?? 1).padStart(2, '0')} · ${timerActive ? 'IN POSITION' : 'WAIT ENTRY'}`
              : round?.status === 'WIN'
                ? 'ROUND WIN'
                : round?.status === 'LOSS'
                  ? 'LIQUIDATED / LOSS'
                  : 'CONNECTING...'}
          </div>
        </div>
      </header>

      {errorText && <p className="transport-error">{errorText}</p>}

      <div className="om-workspace">
        <section className="om-chart-column">
          <div className="om-hud-strip">
            <div className="om-equity-cell">
              <div className="om-hud-row">
                <span>MARGIN EQUITY ($0 LIQ → ${winEquity.toFixed(0)} WIN)</span>
                <strong className={netPnl >= 0 ? 'om-up' : 'om-down'}>
                  ${equity.toFixed(2)} ({fmtSignedUsd(netPnl)})
                </strong>
              </div>
              <div className="om-equity-track">
                <span className="om-equity-mid" />
                <div
                  className={`om-equity-fill ${netPnl >= 0 ? 'fill-up' : 'fill-down'}`}
                  style={{ width: `${equityPct}%` }}
                />
              </div>
              <div className="om-hud-sub">
                <span>LIQ $0.00</span>
                <span>START ${margin.toFixed(2)}</span>
                <span>WIN ${winEquity.toFixed(2)}</span>
              </div>
            </div>

            <div className={`om-clock-cell ${timerTone}`}>
              <span>{timerActive ? 'HOLD LEFT' : isRunning ? 'WAIT ENTRY' : 'SETTLED'}</span>
              <strong>{remaining.toFixed(1)}s</strong>
            </div>

            <div className="om-pos-cell">
              <div className="om-hud-row">
                <span>ACTIVE POSITION</span>
                <strong className={side === 'LONG' ? 'om-up' : side === 'SHORT' ? 'om-down' : ''}>
                  {side === 'FLAT' ? 'FLAT (CASH)' : `${side} ${lev}x${stacks > 1 ? ` · x${stacks}` : ''}`}
                </strong>
              </div>
              <div className="om-pos-metrics">
                <div>
                  <span>{stacks > 1 ? `AVG COST (x${stacks})` : 'ENTRY'}</span>
                  <strong className={round?.entry_price ? (stacks > 1 ? 'om-entry-val is-cost' : 'om-entry-val') : ''}>
                    {round?.entry_price ? `$${fmtPrice(round.entry_price)}` : '--'}
                  </strong>
                </div>
                <div>
                  <span>UNREALIZED</span>
                  <strong className={(round?.unrealized_pnl ?? 0) >= 0 ? 'om-up' : 'om-down'}>
                    {side === 'FLAT' ? '$0.00' : fmtSignedUsd(round?.unrealized_pnl ?? 0)}
                  </strong>
                </div>
                <div>
                  <span>LOCKED BAL</span>
                  <strong>${(round?.balance ?? margin).toFixed(2)}</strong>
                </div>
              </div>
            </div>
          </div>

          <div className={`om-chart-stage${laserShot ? ' is-recoil' : ''}`}>
            {round && round.history.length > 0 ? (
              <OpenMarketChart round={round} laserShot={laserShot} hitCallouts={hitCallouts} />
            ) : (
              <div className="arena-chart-empty">LOADING BITGET PERP 1s STREAM...</div>
            )}

            {round && round.status !== 'RUNNING' && (
              <div className={`arena-settlement-overlay ${round.status === 'WIN' ? 'is-win' : 'is-loss'}`}>
                <p className="arena-settle-kicker">
                  ROUND #{String(round.round_number).padStart(2, '0')} · {round.end_reason}
                </p>
                <h2>
                  {round.status === 'WIN' ? 'TARGET CAPTURED' : 'ROUND LOST'} · {fmtSignedUsd(round.net_pnl)}
                </h2>
                <div className="arena-settle-metrics">
                  <span>FINAL EQUITY: ${round.equity.toFixed(2)}</span>
                  <span>PEAK PnL: {fmtSignedUsd(round.peak_pnl)}</span>
                  <span>TRADES: {round.trade_count}</span>
                </div>
                <button
                  type="button"
                  className="arena-next-btn"
                  disabled={busyAction !== null}
                  onClick={() => void startFreshRound(symbol, marginChoice, leverageChoice)}
                >
                  {busyAction === 'START' ? 'LAUNCHING...' : `NEXT ROUND ($${marginChoice} · ${leverageChoice}x) [ENTER]`}
                </button>
              </div>
            )}
          </div>
        </section>

        <aside className="om-right-dock">
          <section className="om-dock-card om-trade-deck">
            <div className="om-dock-head">
              <span>狙击交易台 · TRADE DECK</span>
              <span className="om-dock-meta">{lev}x · ${margin.toFixed(0)}</span>
            </div>

            <div className="om-config-row" aria-label="Margin and Leverage Selector">
              <div className="om-seg-group">
                <span className="om-seg-label">保证金</span>
                <div className="om-seg-pills">
                  {([1, 5, 10] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      className={`om-seg-btn${marginChoice === m ? ' is-active' : ''}`}
                      disabled={!canConfigure || busyAction !== null}
                      onClick={() => handleSelectMargin(m)}
                    >
                      ${m}
                    </button>
                  ))}
                </div>
              </div>
              <div className="om-seg-group">
                <span className="om-seg-label">杠杆</span>
                <div className="om-seg-pills">
                  {([100, 200] as const).map((l) => (
                    <button
                      key={l}
                      type="button"
                      className={`om-seg-btn${leverageChoice === l ? ' is-active' : ''}`}
                      disabled={!canConfigure || busyAction !== null}
                      onClick={() => handleSelectLeverage(l)}
                    >
                      {l}x
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="om-action-grid">
              <button
                type="button"
                className={`om-fire-btn om-fire-long${side === 'LONG' ? ' is-pos-active' : ''}`}
                disabled={!isRunning || busyAction !== null}
                onClick={() => void sendAction('LONG')}
              >
                <span className="om-keycap">A</span>
                <span>
                  <strong>{side === 'LONG' ? `COMBO x${Math.min(5, stacks + 1)} // LONG` : `LONG // ${lev}x`}</strong>
                  <small>{side === 'LONG' ? (stacks >= 5 ? 'MAX x5 · RESET 60s' : `+$${marginChoice} · RESET 60s`) : 'SNIPE LONG · 60s'}</small>
                </span>
              </button>

              <button
                type="button"
                className={`om-fire-btn om-fire-short${side === 'SHORT' ? ' is-pos-active' : ''}`}
                disabled={!isRunning || busyAction !== null}
                onClick={() => void sendAction('SHORT')}
              >
                <span className="om-keycap">S</span>
                <span>
                  <strong>{side === 'SHORT' ? `COMBO x${Math.min(5, stacks + 1)} // SHORT` : `SHORT // ${lev}x`}</strong>
                  <small>{side === 'SHORT' ? (stacks >= 5 ? 'MAX x5 · RESET 60s' : `+$${marginChoice} · RESET 60s`) : 'SNIPE SHORT · 60s'}</small>
                </span>
              </button>
            </div>

            <button
              type="button"
              className="om-close-btn"
              disabled={!isRunning || side === 'FLAT' || busyAction !== null}
              onClick={() => void sendAction('CLOSE')}
            >
              <span className="om-keycap">X</span>
              <span>CLOSE // FLAT · 锁定当前浮盈浮亏</span>
            </button>

            <div className="om-skills-grid">
              {(round?.skills ?? []).map((skill) => {
                const disabled = !isRunning || skill.status !== 'READY' || busyAction !== null;
                return (
                  <button
                    key={skill.code}
                    type="button"
                    className={`om-skill-btn skill-${skill.status.toLowerCase()}`}
                    disabled={disabled}
                    onClick={() => void sendAction(skill.code as ArenaActionType)}
                  >
                    <div className="om-skill-top">
                      <strong>{skill.name}</strong>
                      <span>[{skill.hotkey}]</span>
                    </div>
                    <small>
                      {skill.status === 'ACTIVE' && skill.remaining_seconds > 0
                        ? `ACTIVE ${skill.remaining_seconds.toFixed(1)}s`
                        : skill.status === 'USED'
                          ? 'USED'
                          : skill.description}
                    </small>
                  </button>
                );
              })}
            </div>

            {round && round.status !== 'RUNNING' && (
              <button
                type="button"
                className="arena-next-btn om-next-rail"
                disabled={busyAction !== null}
                onClick={() => void startFreshRound(symbol, marginChoice, leverageChoice)}
              >
                {`NEXT ROUND ($${marginChoice} · ${leverageChoice}x)`}
              </button>
            )}
          </section>

          <OpenMarketOrderBook round={round} />

          <section className="om-dock-card om-tape-card">
            <div className="om-dock-head">
              <span>{dockTab === 'tape' ? '成交带 · 1s FLOW' : '执行日志 · TAPE'}</span>
              <div className="om-mini-tabs">
                <button
                  type="button"
                  className={dockTab === 'tape' ? 'is-active' : ''}
                  onClick={() => setDockTab('tape')}
                >
                  成交
                </button>
                <button
                  type="button"
                  className={dockTab === 'log' ? 'is-active' : ''}
                  onClick={() => setDockTab('log')}
                >
                  日志
                </button>
              </div>
            </div>

            {dockTab === 'tape' ? (
              <OpenMarketTradeTape round={round} />
            ) : (
              <ol className="om-exec-log">
                {(round?.events ?? []).slice().reverse().slice(0, 12).map((ev) => (
                  <li key={ev.id} className={`tape-${ev.tone}`}>
                    <time>{fmtTimeShort(ev.timestamp)}</time>
                    <span>{ev.message}</span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </aside>
      </div>

      <footer className="om-footer">
        <div className="om-footer-left">
          <span className="om-footer-label">SESSION NET PnL</span>
          <strong className={(round?.stats.cumulative_pnl ?? 0) >= 0 ? 'om-up' : 'om-down'}>
            {fmtSignedUsd(round?.stats.cumulative_pnl ?? 0)}
          </strong>
          <span className="om-footer-sep">·</span>
          <span>ROUNDS <b>{round?.stats.rounds_played ?? 0}</b></span>
          <span>WINS <b className="om-up">{round?.stats.wins ?? 0}</b></span>
          <span>LOSSES <b className="om-down">{round?.stats.losses ?? 0}</b></span>
          <span>STREAK <b>{round?.stats.win_streak ?? 0}</b></span>
        </div>
        <div className="om-footer-right">
          <span>LIQ {round?.liquidation_price ? `$${fmtPrice(round.liquidation_price)}` : '--'}</span>
          <span className="om-footer-sep">·</span>
          <span>TP {round?.target_price ? `$${fmtPrice(round.target_price)}` : '--'}</span>
          <span className="om-footer-sep">·</span>
          <span className="om-latency">● LIVE /HOT BITGET PERP · 250ms</span>
        </div>
      </footer>
    </main>
  );
}
