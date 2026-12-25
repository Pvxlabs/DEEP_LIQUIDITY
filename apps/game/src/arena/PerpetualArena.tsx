import { useCallback, useEffect, useRef, useState } from 'react';

import {
  ArenaApiClient,
  ArenaApiError,
  type ArenaActionType,
  type ArenaRoundSnapshot,
} from '../api/arena-client.ts';
import { arenaSfx } from './arena-sfx.ts';

export interface PerpetualArenaProps {
  readonly client: ArenaApiClient;
  readonly accessToken: string;
  readonly symbol: string;
  readonly onUnauthorized: () => void;
}

const fmtPrice = (val: number) =>
  val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const fmtSignedUsd = (val: number) => `${val >= 0 ? '+' : '-'}$${Math.abs(val).toFixed(2)}`;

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
    if (prevStatusRef.current === 'RUNNING' && (status === 'WIN' || status === 'LOSS')) {
      arenaSfx.playSettlement(status === 'WIN');
    }
    prevStatusRef.current = status;
  }, [round?.status]);

  const toggleSfx = useCallback(() => {
    setSfxMuted((prev) => {
      const next = !prev;
      arenaSfx.setMuted(next);
      return next;
    });
  }, []);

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

  // Auto-launch a round on mount or when symbol changes
  useEffect(() => {
    void startFreshRound(symbol, marginChoice, leverageChoice);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  // 250ms live market & PnL sync loop while RUNNING
  useEffect(() => {
    if (!round || round.status !== 'RUNNING') {
      return;
    }
    let cancelled = false;
    const roundId = round.round_id;
    const timer = window.setInterval(() => {
      void client
        .getRound(roundId, accessToken)
        .then((next) => {
          if (!cancelled) {
            setRound(next);
          }
        })
        .catch((err: unknown) => {
          if (!cancelled) {
            handleApiError(err);
          }
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [accessToken, client, handleApiError, round?.round_id, round?.status]);

  const sendAction = useCallback(
    async (action: ArenaActionType) => {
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
          'REVERSE · 60s RESET',
          'flip',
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

  // Instant keyboard controls (A/Up=LONG, S/Down=SHORT, X/Space=CLOSE, 1-4=Skills, Enter=Next Round)
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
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
  }, [sendAction, startFreshRound, symbol]);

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
  const dims = round?.market_dimensions;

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

  return (
    <main className="arena-shell" data-testid="perpetual-arena">
      <header className="arena-topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>DEEP//LIQUIDITY</span>
        </div>
        <div className="arena-rule-strip">
          <span>MAX HOLD 60s</span>
          <span>MARGIN ${margin.toFixed(0)}</span>
          <span>WIN +${margin.toFixed(0)}</span>
          <span>LIQ -${margin.toFixed(0)}</span>
          <span>{lev}x PERP</span>
        </div>
        <div className="arena-topbar-right">
          <button
            type="button"
            className={`arena-sfx-btn${sfxMuted ? ' is-muted' : ''}`}
            onClick={toggleSfx}
            title={sfxMuted ? 'Unmute laser SFX' : 'Mute laser SFX'}
          >
            {sfxMuted ? 'SFX OFF' : 'SFX ON'}
          </button>
          <div className={`arena-status-pill ${isRunning ? 'pill-live' : round?.status === 'WIN' ? 'pill-win' : 'pill-loss'}`}>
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
              <span>{timerActive ? 'HOLD LEFT' : isRunning ? 'WAIT ENTRY' : 'SETTLED'}</span>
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
                  <strong className={round?.entry_price ? (stacks > 1 ? 'arena-entry-val is-cost' : 'arena-entry-val') : ''}>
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
              </div>
            </div>
          </div>

          {/* Real-time Perpetual Chart with Entry / TP / Liq lines */}
          <section className="arena-chart-panel">
            <header className="market-header">
              <div>
                <span>PERPETUAL CONTRACT</span>
                <strong>{round?.symbol ?? symbol} · PERP</strong>
              </div>
              <div>
                <span>MARK PRICE</span>
                <strong>{round ? `$${fmtPrice(round.mark_price)}` : '--'}</strong>
              </div>
              <div>
                <span>ORDER FLOW</span>
                <strong className={(round?.flow ?? 0) >= 0 ? 'txt-up' : 'txt-down'}>
                  {round ? `${round.flow >= 0 ? '+' : ''}${(round.flow * 100).toFixed(1)}%` : '--'}
                </strong>
                <small>{dims ? `${dims.condition} · ${dims.regime}` : 'HOT PERP STREAM'}</small>
              </div>
            </header>

            <div className="market-dimensions">
              {(['trend', 'volatility', 'condition', 'regime', 'pressure'] as const).map((key) => (
                <div className="market-pill" key={key}>
                  <span>{key.toUpperCase()}</span>
                  <strong>{dims ? dims[key] : '--'}</strong>
                </div>
              ))}
            </div>

            <div className={`arena-chart-stage${laserShot ? ' is-recoil' : ''}`}>
              {round && round.history.length > 0 ? (
                <ArenaPriceChart round={round} laserShot={laserShot} hitCallouts={hitCallouts} />
              ) : (
                <div className="arena-chart-empty">LOADING /HOT PERP STREAM...</div>
              )}

              {round && round.status !== 'RUNNING' && (
                <div className={`arena-settlement-overlay ${round.status === 'WIN' ? 'is-win' : 'is-loss'}`}>
                  <p className="arena-settle-kicker">
                    ROUND #{String(round.round_number).padStart(2, '0')} · {round.end_reason}
                  </p>
                  <h2>
                    {round.status === 'WIN'
                      ? `VICTORY · ${fmtSignedUsd(round.net_pnl)}`
                      : `ROUND LOST · ${fmtSignedUsd(round.net_pnl)}`}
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

          {/* Execution Tape */}
          <section className="event-surface arena-tape">
            <header>
              <strong>EXECUTION TAPE</strong>
              <span>SERVER AUTHORITATIVE</span>
            </header>
            <ol>
              {(round?.events ?? []).map((ev) => (
                <li className={`tone-${ev.tone}`} key={ev.id}>
                  <time>{ev.timestamp.slice(11, 19)}</time>
                  <span>{ev.message}</span>
                </li>
              ))}
            </ol>
          </section>
        </section>

        {/* Right Trading Command Stack */}
        <aside className="command-rail arena-rail">
          <header className="command-title">
            <strong>TRADE<br />DECK</strong>
            <span>{lev}x PERP<br />${margin.toFixed(0)} MARGIN</span>
          </header>

          <div className="arena-config-bar" aria-label="Margin and Leverage Selector">
            <div className="arena-seg-group">
              <span className="arena-seg-label">MARGIN</span>
              <div className="arena-seg-pills">
                {([1, 5, 10] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`arena-seg-btn${marginChoice === m ? ' is-active' : ''}`}
                    disabled={!canConfigure || busyAction !== null}
                    onClick={() => handleSelectMargin(m)}
                  >
                    ${m}
                  </button>
                ))}
              </div>
            </div>
            <div className="arena-seg-group">
              <span className="arena-seg-label">LEVERAGE</span>
              <div className="arena-seg-pills">
                {([100, 200] as const).map((lv) => (
                  <button
                    key={lv}
                    type="button"
                    className={`arena-seg-btn${leverageChoice === lv ? ' is-active' : ''}`}
                    disabled={!canConfigure || busyAction !== null}
                    onClick={() => handleSelectLeverage(lv)}
                  >
                    {lv}x
                  </button>
                ))}
              </div>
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
              <span>
                <strong>{side === 'LONG' ? `COMBO x${Math.min(5, stacks + 1)} // LONG` : `LONG // ${lev}x`}</strong>
                <small>{side === 'LONG' ? (stacks >= 5 ? 'MAX x5 · RESET 60s' : `+$${marginChoice} MARGIN · ${lev}x · RESET 60s`) : 'SNIPE LONG · START 60s'}</small>
              </span>
            </button>

            <button
              type="button"
              className={`primary-command command-descend${side === 'SHORT' ? ' is-pos-active' : ''}`}
              disabled={!isRunning || busyAction !== null}
              onClick={() => void sendAction('SHORT')}
            >
              <span className="command-key">S</span>
              <span>
                <strong>{side === 'SHORT' ? `COMBO x${Math.min(5, stacks + 1)} // SHORT` : `SHORT // ${lev}x`}</strong>
                <small>{side === 'SHORT' ? (stacks >= 5 ? 'MAX x5 · RESET 60s' : `+$${marginChoice} MARGIN · ${lev}x · RESET 60s`) : 'SNIPE SHORT · START 60s'}</small>
              </span>
            </button>

            <button
              type="button"
              className="primary-command command-exfil"
              disabled={!isRunning || side === 'FLAT' || busyAction !== null}
              onClick={() => void sendAction('CLOSE')}
            >
              <span className="command-key">X</span>
              <span>
                <strong>
                  {side === 'FLAT'
                    ? 'CLOSE // FLAT'
                    : `CLOSE // ${fmtSignedUsd(round?.unrealized_pnl ?? 0)}`}
                </strong>
                <small>LOCK UNREALIZED PnL TO MARGIN</small>
              </span>
            </button>
          </div>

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
          </section>

          <section className="protocol-panel">
            <div className="protocol-heading">
              <strong>TRADING SKILLS</strong>
              <span>1 USE / ROUND</span>
            </div>
            <div className="protocol-grid">
              {(round?.skills ?? []).map((skill) => {
                const clickable = isRunning && skill.status === 'READY' && busyAction === null;
                const statusLabel =
                  skill.status === 'ACTIVE'
                    ? skill.remaining_seconds > 0
                      ? `ACTIVE · ${skill.remaining_seconds.toFixed(1)}s`
                      : 'ARMED'
                    : skill.status === 'USED'
                      ? 'USED'
                      : skill.description;
                return (
                  <button
                    key={skill.code}
                    type="button"
                    className="protocol-button"
                    data-availability={skill.status}
                    disabled={!clickable}
                    onClick={() => void sendAction(skill.code)}
                  >
                    <strong>{skill.name}</strong>
                    <span>KEY [{skill.hotkey}]</span>
                    <small>{statusLabel}</small>
                  </button>
                );
              })}
            </div>
          </section>

          {round && round.status !== 'RUNNING' && (
            <button
              type="button"
              className="arena-next-btn arena-next-rail"
              disabled={busyAction !== null}
              onClick={() => void startFreshRound(symbol, marginChoice, leverageChoice)}
            >
              {`NEXT ROUND ($${marginChoice} · ${leverageChoice}x)`}
            </button>
          )}
        </aside>
      </div>

      {/* Bottom Cumulative Session Bar */}
      <footer className="score-display arena-footer">
        <div className="score-total">
          <span>SESSION NET PnL</span>
          <strong className={(round?.stats.cumulative_pnl ?? 0) >= 0 ? 'txt-up-dark' : 'txt-down-dark'}>
            {fmtSignedUsd(round?.stats.cumulative_pnl ?? 0)}
          </strong>
          <small>${margin.toFixed(0)} USDT / {lev}x PERP</small>
        </div>
        <div className="score-metrics">
          <div className="score-metric">
            <span>ROUNDS</span>
            <strong>{round?.stats.rounds_played ?? 0}</strong>
          </div>
          <div className="score-metric">
            <span>WINS</span>
            <strong>{round?.stats.wins ?? 0}</strong>
          </div>
          <div className="score-metric">
            <span>LOSSES</span>
            <strong>{round?.stats.losses ?? 0}</strong>
          </div>
          <div className="score-metric">
            <span>WIN STREAK</span>
            <strong>{round?.stats.win_streak ?? 0}</strong>
          </div>
        </div>
      </footer>
    </main>
  );
}

function ArenaPriceChart({
  round,
  laserShot,
  hitCallouts,
}: {
  readonly round: ArenaRoundSnapshot;
  readonly laserShot: { readonly id: number; readonly side: 'LONG' | 'SHORT' | 'FLIP' } | null;
  readonly hitCallouts: readonly {
    readonly id: number;
    readonly text: string;
    readonly sub: string;
    readonly tone: 'long' | 'short' | 'combo' | 'flip' | 'close-up' | 'close-down';
    readonly price: number;
  }[];
}) {
  const width = 720;
  const height = 280;
  const padTop = 34;
  const padBottom = 38;
  const padLeft = 10;
  const padRight = 78;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const history = round.history;
  const candles = history.map((pt, idx) => {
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
      volume: pt.volume ?? Math.abs(pt.flow),
      isBull: close >= open,
    };
  });

  const rawMin = Math.min(...candles.map((c) => c.low));
  const rawMax = Math.max(...candles.map((c) => c.high));
  const lastCandle = candles[candles.length - 1];
  const lastPrice = round.mark_price;
  const firstOpen = candles[0].open;

  // Include entry price in vertical scale so the Entry line is always clearly anchored
  const scaleValues = candles.flatMap((c) => [c.high, c.low]);
  if (round.entry_price !== null) scaleValues.push(round.entry_price);
  const sMin = Math.min(...scaleValues);
  const sMax = Math.max(...scaleValues);
  const spread = sMax - sMin;
  const padPrice = spread > 0 ? spread * 0.18 : Math.max(0.05, lastPrice * 0.0006);
  const minP = sMin - padPrice;
  const maxP = sMax + padPrice;
  const rangeP = Math.max(1e-9, maxP - minP);

  const yForPrice = (p: number) => padTop + (1 - (p - minP) / rangeP) * plotH;
  const clampPct = (y: number) => `${Math.max(8, Math.min(89, (y / height) * 100)).toFixed(2)}%`;

  const deltaBps = firstOpen > 0 ? ((lastPrice - firstOpen) / firstOpen) * 10000 : 0;
  const isUp = deltaBps >= 0;

  const slotCount = Math.max(candles.length, 24);
  const slotW = plotW / slotCount;
  const candleW = Math.max(3, Math.min(11, slotW * 0.66));
  const startOffset = (slotCount - candles.length) * slotW;
  const maxVol = Math.max(1e-6, ...candles.map((c) => c.volume));
  const volBaseY = height - 6;
  const volMaxH = 26;

  const latestX = padLeft + startOffset + (candles.length - 0.5) * slotW;
  const latestY = yForPrice(lastPrice);
  const latestXPct = `${Math.max(4, Math.min(89, (latestX / width) * 100)).toFixed(2)}%`;
  const latestYPct = `${Math.max(10, Math.min(86, (latestY / height) * 100)).toFixed(2)}%`;
  const reticleState =
    laserShot !== null
      ? `reticle-fire reticle-${laserShot.side.toLowerCase()}`
      : round.position_side === 'LONG'
        ? 'reticle-locked-long'
        : round.position_side === 'SHORT'
          ? 'reticle-locked-short'
          : 'reticle-aiming';
  const beamColor =
    laserShot?.side === 'LONG'
      ? '#b7ff3c'
      : laserShot?.side === 'SHORT'
        ? '#fb7185'
        : '#38bdf8';
  const entryY = round.entry_price !== null ? yForPrice(round.entry_price) : null;
  const isAvgCost = (round.position_stacks ?? 0) > 1;
  const costLineColor = isAvgCost ? '#facc15' : '#38bdf8';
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

  return (
    <div className="market-chart-wrap arena-chart-wrap" data-testid="arena-price-chart">
      <div className="market-chart-overlay">
        <div className="arena-chart-title-group">
          <span className="market-chart-tag">
            {`${round.symbol} PERP K-LINE · ${round.position_side === 'FLAT' ? 'FLAT' : `${round.position_side} ${round.effective_leverage}x`}`}
          </span>
          <span className="arena-ohlc-readout">
            {`O ${fmtPrice(lastCandle.open)} · H ${fmtPrice(lastCandle.high)} · L ${fmtPrice(lastCandle.low)} · C ${fmtPrice(lastCandle.close)}`}
          </span>
        </div>
        <span className={`market-chart-delta ${isUp ? 'delta-up' : 'delta-down'}`}>
          {`${isUp ? '+' : ''}${deltaBps.toFixed(1)} bps · ${candles.length} BARS`}
        </span>
      </div>

      <div className="market-chart-axis" aria-hidden="true">
        <span>{fmtPrice(rawMax)}</span>
        <span>{fmtPrice((rawMax + rawMin) / 2)}</span>
        <span>{fmtPrice(rawMin)}</span>
      </div>

      {entryY !== null && round.entry_price !== null && (
        <span
          key={`cost-${round.position_stacks ?? 1}`}
          className={`arena-level-tag tag-entry${isAvgCost ? ' tag-cost' : ''}`}
          style={{ top: clampPct(entryY) }}
        >
          {isAvgCost
            ? `AVG COST x${round.position_stacks} · $${fmtPrice(round.entry_price)}`
            : `ENTRY $${fmtPrice(round.entry_price)}`}
        </span>
      )}
      {tpY !== null && round.target_price !== null && (
        <span className="arena-level-tag tag-tp" style={{ top: clampPct(tpY) }}>
          TP {fmtPrice(round.target_price)}
        </span>
      )}
      {liqY !== null && round.liquidation_price !== null && (
        <span className="arena-level-tag tag-liq" style={{ top: clampPct(liqY) }}>
          LIQ {fmtPrice(round.liquidation_price)}
        </span>
      )}

      <span
        className={`market-chart-live-price ${lastCandle.isBull ? 'delta-up' : 'delta-down'}`}
        style={{ top: clampPct(latestY) }}
      >
        {fmtPrice(lastPrice)}
      </span>

      {/* Tactical Sniper Reticle locked onto live price candle */}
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
            ? 'FIRE!'
            : round.position_side === 'FLAT'
              ? 'AIM // READY'
              : `LOCK // ${round.position_side}`}
        </span>
        {laserShot && <span key={laserShot.id} className="sniper-shockwave" />}
      </div>

      {/* Floating Sniper Hit Callouts (SNIPED @ $..., COMBO x2, LOCKED +$...) */}
      {hitCallouts.map((callout, idx) => (
        <div
          key={callout.id}
          className={`sniper-callout callout-${callout.tone}`}
          style={{
            left: latestXPct,
            top: clampPct(yForPrice(callout.price) - idx * 14),
          }}
          aria-hidden="true"
        >
          <strong>{callout.text}</strong>
          <span>{callout.sub}</span>
        </div>
      ))}

      <svg
        className="market-chart-svg arena-price-chart"
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${round.symbol} perpetual live candlestick chart`}
      >
        {/* Horizontal price grid */}
        <line x1={padLeft} y1={padTop} x2={padLeft + plotW} y2={padTop} stroke="rgba(148,163,184,0.12)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        <line x1={padLeft} y1={padTop + plotH * 0.5} x2={padLeft + plotW} y2={padTop + plotH * 0.5} stroke="rgba(148,163,184,0.08)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        <line x1={padLeft} y1={padTop + plotH} x2={padLeft + plotW} y2={padTop + plotH} stroke="rgba(148,163,184,0.12)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />

        {/* Position reference levels (Entry -> real-time weighted AVG COST line on combo add) */}
        {entryY !== null && (
          <g className="arena-cost-line-group">
            <line
              className="arena-cost-line-glow"
              x1={padLeft}
              y1={entryY}
              x2={padLeft + plotW}
              y2={entryY}
              stroke={costLineColor}
              strokeWidth={isAvgCost ? '6.5' : '5'}
              strokeOpacity={isAvgCost ? '0.26' : '0.18'}
              vectorEffect="non-scaling-stroke"
            />
            <line
              className="arena-cost-line-core"
              x1={padLeft}
              y1={entryY}
              x2={padLeft + plotW}
              y2={entryY}
              stroke={costLineColor}
              strokeWidth={isAvgCost ? '2.4' : '2'}
              strokeDasharray={isAvgCost ? '8 3' : '6 4'}
              vectorEffect="non-scaling-stroke"
            />
          </g>
        )}
        {tpY !== null && (
          <line x1={padLeft} y1={tpY} x2={padLeft + plotW} y2={tpY} stroke="#b7ff3c" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}
        {liqY !== null && (
          <line x1={padLeft} y1={liqY} x2={padLeft + plotW} y2={liqY} stroke="#fb7185" strokeWidth="1.4" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}

        {/* Live mark price dashed guideline */}
        <line
          x1={padLeft}
          y1={latestY}
          x2={padLeft + plotW}
          y2={latestY}
          stroke={lastCandle.isBull ? 'rgba(74,222,128,0.55)' : 'rgba(251,113,133,0.55)'}
          strokeWidth="1"
          strokeDasharray="2 3"
          vectorEffect="non-scaling-stroke"
        />

        {/* Bottom Volume / Orderflow Histogram */}
        {candles.map((c, idx) => {
          const cx = padLeft + startOffset + (idx + 0.5) * slotW;
          const vh = Math.max(2, (c.volume / maxVol) * volMaxH);
          const color = c.flow >= 0 ? 'rgba(34,197,94,0.34)' : 'rgba(239,68,68,0.34)';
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

        {/* OHLC Candlesticks (Wicks + Bodies) */}
        {candles.map((c, idx) => {
          const cx = padLeft + startOffset + (idx + 0.5) * slotW;
          const yHigh = yForPrice(c.high);
          const yLow = yForPrice(c.low);
          const yOpen = yForPrice(c.open);
          const yClose = yForPrice(c.close);
          const bodyTop = Math.min(yOpen, yClose);
          const bodyH = Math.max(1.8, Math.abs(yClose - yOpen));
          const wickColor = c.isBull ? '#4ade80' : '#fb7185';
          const fillColor = c.isBull ? '#22c55e' : '#ef4444';
          return (
            <g key={`k-${idx}`} data-candle={c.isBull ? 'bull' : 'bear'}>
              <line
                x1={cx.toFixed(1)}
                y1={yHigh.toFixed(1)}
                x2={cx.toFixed(1)}
                y2={yLow.toFixed(1)}
                stroke={wickColor}
                strokeWidth="1.25"
                vectorEffect="non-scaling-stroke"
              />
              <rect
                x={(cx - candleW / 2).toFixed(1)}
                y={bodyTop.toFixed(1)}
                width={candleW.toFixed(1)}
                height={bodyH.toFixed(1)}
                fill={fillColor}
                stroke={wickColor}
                strokeWidth="0.6"
                rx="0.5"
              />
            </g>
          );
        })}

        {/* Laser Cannon Beam firing from Trade Deck into Sniper Reticle */}
        {laserShot && (
          <g key={laserShot.id} className="arena-laser-group">
            <line
              className="arena-laser-aura"
              x1={width}
              y1={height * 0.46}
              x2={latestX.toFixed(1)}
              y2={latestY.toFixed(1)}
              stroke={beamColor}
              strokeWidth="10"
              strokeLinecap="round"
            />
            <line
              className="arena-laser-core"
              x1={width}
              y1={height * 0.46}
              x2={latestX.toFixed(1)}
              y2={latestY.toFixed(1)}
              stroke="#ffffff"
              strokeWidth="2.8"
              strokeLinecap="round"
            />
            <circle
              className="arena-laser-impact"
              cx={latestX.toFixed(1)}
              cy={latestY.toFixed(1)}
              r="14"
              fill={beamColor}
              fillOpacity="0.45"
              stroke="#ffffff"
              strokeWidth="2"
            />
          </g>
        )}
      </svg>
    </div>
  );
}
