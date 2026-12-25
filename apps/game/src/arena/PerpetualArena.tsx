import { useCallback, useEffect, useRef, useState } from 'react';

import {
  ArenaApiClient,
  ArenaApiError,
  type ArenaActionType,
  type ArenaRoundSnapshot,
} from '../api/arena-client.ts';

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
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);
  const roundRef = useRef<ArenaRoundSnapshot | null>(null);
  roundRef.current = round;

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
    async (targetSymbol: string) => {
      setBusyAction('START');
      setErrorText(null);
      try {
        const created = await client.startRound(targetSymbol, accessToken);
        setRound(created);
      } catch (err) {
        handleApiError(err);
      } finally {
        setBusyAction(null);
      }
    },
    [accessToken, client, handleApiError],
  );

  // Auto-launch a round on mount or when the user switches perpetual contract symbol
  useEffect(() => {
    void startFreshRound(symbol);
  }, [startFreshRound, symbol]);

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
    [accessToken, client, handleApiError],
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
          void startFreshRound(symbol);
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
  const equity = round?.equity ?? 10;
  const equityPct = Math.max(0, Math.min(100, (equity / 20) * 100));
  const netPnl = round?.net_pnl ?? 0;
  const remaining = round?.remaining_seconds ?? 60;
  const timerTone = remaining <= 5 ? 'timer-critical' : remaining <= 15 ? 'timer-warn' : 'timer-ok';
  const side = round?.position_side ?? 'FLAT';
  const lev = round?.effective_leverage ?? 50;
  const dims = round?.market_dimensions;

  return (
    <main className="arena-shell" data-testid="perpetual-arena">
      <header className="arena-topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>DEEP//LIQUIDITY</span>
        </div>
        <div className="arena-rule-strip">
          <span>60s PERP SPRINT</span>
          <span>MARGIN $10.00</span>
          <span>TARGET +$10.00 (WIN)</span>
          <span>LIQ -$10.00 (LOSS)</span>
          <span>{lev}x LEVERAGE</span>
        </div>
        <div className={`arena-status-pill ${isRunning ? 'pill-live' : round?.status === 'WIN' ? 'pill-win' : 'pill-loss'}`}>
          {isRunning
            ? `ROUND #${String(round?.round_number ?? 1).padStart(2, '0')} · LIVE`
            : round?.status === 'WIN'
              ? 'ROUND WIN'
              : round?.status === 'LOSS'
                ? 'LIQUIDATED / LOSS'
                : 'CONNECTING...'}
        </div>
      </header>

      {errorText && <p className="transport-error">{errorText}</p>}

      <div className="arena-workspace">
        <section className="arena-left">
          {/* Core 10 USDT Equity Gauge + 60s Clock + Position Summary */}
          <div className="arena-hud">
            <div className="arena-equity-box">
              <div className="arena-hud-row">
                <span>MARGIN EQUITY ($0 LIQ → $20 WIN)</span>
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
                <span>START $10.00</span>
                <span>WIN $20.00</span>
              </div>
            </div>

            <div className={`arena-clock ${timerTone}`}>
              <span>TIME LEFT</span>
              <strong>{remaining.toFixed(1)}s</strong>
            </div>

            <div className="arena-position-box">
              <div className="arena-hud-row">
                <span>ACTIVE POSITION</span>
                <strong className={side === 'LONG' ? 'txt-up' : side === 'SHORT' ? 'txt-down' : ''}>
                  {side === 'FLAT' ? 'FLAT (CASH)' : `${side} ${lev}x`}
                </strong>
              </div>
              <div className="arena-pos-metrics">
                <div>
                  <span>ENTRY</span>
                  <strong>{round?.entry_price ? `$${fmtPrice(round.entry_price)}` : '--'}</strong>
                </div>
                <div>
                  <span>UNREALIZED</span>
                  <strong className={(round?.unrealized_pnl ?? 0) >= 0 ? 'txt-up' : 'txt-down'}>
                    {side === 'FLAT' ? '$0.00' : fmtSignedUsd(round?.unrealized_pnl ?? 0)}
                  </strong>
                </div>
                <div>
                  <span>LOCKED BAL</span>
                  <strong>${(round?.balance ?? 10).toFixed(2)}</strong>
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

            <div className="arena-chart-stage">
              {round && round.history.length > 0 ? (
                <ArenaPriceChart round={round} />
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
                    onClick={() => void startFreshRound(symbol)}
                  >
                    {busyAction === 'START' ? 'LAUNCHING...' : 'NEXT ROUND ($10 · 50x) [ENTER]'}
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
            <span>{lev}x PERP<br />$10 MARGIN</span>
          </header>

          <div className="primary-command-grid">
            <button
              type="button"
              className={`primary-command command-ascend${side === 'LONG' ? ' is-pos-active' : ''}`}
              disabled={!isRunning || busyAction !== null}
              onClick={() => void sendAction('LONG')}
            >
              <span className="command-key">A</span>
              <span>
                <strong>LONG // {lev}x</strong>
                <small>{side === 'LONG' ? 'HOLDING LONG' : 'BUY PERP MARKET'}</small>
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
                <strong>SHORT // {lev}x</strong>
                <small>{side === 'SHORT' ? 'HOLDING SHORT' : 'SELL PERP MARKET'}</small>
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
              <small>50x PERP MATH</small>
            </div>
            <div className="control-grid">
              <div className="control-readout">
                <span>LIQ PRICE (-$10)</span>
                <strong className="txt-down">
                  {round?.liquidation_price ? `$${fmtPrice(round.liquidation_price)}` : '--'}
                </strong>
              </div>
              <div className="control-readout">
                <span>TARGET (+$10)</span>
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
              onClick={() => void startFreshRound(symbol)}
            >
              NEXT ROUND ($10 · 50x)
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
          <small>10 USDT / 50x PERP</small>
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

function ArenaPriceChart({ round }: { readonly round: ArenaRoundSnapshot }) {
  const width = 640;
  const height = 200;
  const padTop = 30;
  const padBottom = 26;
  const padLeft = 10;
  const padRight = 76;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const history = round.history;
  const prices = history.map((pt) => pt.price);
  const rawMin = Math.min(...prices);
  const rawMax = Math.max(...prices);
  const lastPrice = round.mark_price;
  const firstPrice = history[0].price;

  // Include entry price in scale so the Entry line is always cleanly visible
  const scaleValues = [...prices];
  if (round.entry_price !== null) scaleValues.push(round.entry_price);
  const sMin = Math.min(...scaleValues);
  const sMax = Math.max(...scaleValues);
  const spread = sMax - sMin;
  const padPrice = spread > 0 ? spread * 0.22 : Math.max(0.05, lastPrice * 0.0008);
  const minP = sMin - padPrice;
  const maxP = sMax + padPrice;
  const rangeP = Math.max(1e-9, maxP - minP);

  const yForPrice = (p: number) => padTop + (1 - (p - minP) / rangeP) * plotH;
  const clampPct = (y: number) => `${Math.max(8, Math.min(90, (y / height) * 100)).toFixed(2)}%`;

  const deltaBps = firstPrice > 0 ? ((lastPrice - firstPrice) / firstPrice) * 10000 : 0;
  const isUp = deltaBps >= 0;
  const strokeColor =
    round.position_side === 'LONG'
      ? '#c8ff3d'
      : round.position_side === 'SHORT'
        ? '#ff5d45'
        : isUp
          ? '#57e3d2'
          : '#ff5d45';

  const coords = history.map((pt, idx) => ({
    x: history.length === 1 ? padLeft + plotW : padLeft + (idx / (history.length - 1)) * plotW,
    y: yForPrice(pt.price),
    pt,
  }));

  const polylinePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const areaPath =
    coords.length > 1
      ? `M ${coords[0].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} ` +
        coords.map((c) => `L ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ') +
        ` L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`
      : '';

  const latest = coords[coords.length - 1];
  const barWidth = Math.max(3, Math.min(10, plotW / Math.max(12, history.length) - 2));
  const entryY = round.entry_price !== null ? yForPrice(round.entry_price) : null;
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
        <span className="market-chart-tag">
          {`${round.symbol} PERP · ${round.position_side === 'FLAT' ? 'FLAT' : `${round.position_side} ${round.effective_leverage}x`}`}
        </span>
        <span className={`market-chart-delta ${isUp ? 'delta-up' : 'delta-down'}`}>
          {`${isUp ? '+' : ''}${deltaBps.toFixed(1)} bps · ${history.length} TICKS`}
        </span>
      </div>

      <div className="market-chart-axis" aria-hidden="true">
        <span>{fmtPrice(rawMax)}</span>
        <span>{fmtPrice((rawMax + rawMin) / 2)}</span>
        <span>{fmtPrice(rawMin)}</span>
      </div>

      {entryY !== null && round.entry_price !== null && (
        <span className="arena-level-tag tag-entry" style={{ top: clampPct(entryY) }}>
          ENTRY {fmtPrice(round.entry_price)}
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
        className={`market-chart-live-price ${isUp ? 'delta-up' : 'delta-down'}`}
        style={{ top: clampPct(latest.y) }}
      >
        {fmtPrice(lastPrice)}
      </span>

      <svg
        className="market-chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${round.symbol} perpetual live chart`}
      >
        <defs>
          <linearGradient id="arenaAreaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.28" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.01" />
          </linearGradient>
        </defs>

        <line x1={padLeft} y1={padTop} x2={padLeft + plotW} y2={padTop} stroke="rgba(233,231,222,0.1)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        <line x1={padLeft} y1={padTop + plotH / 2} x2={padLeft + plotW} y2={padTop + plotH / 2} stroke="rgba(233,231,222,0.07)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
        <line x1={padLeft} y1={padTop + plotH} x2={padLeft + plotW} y2={padTop + plotH} stroke="rgba(233,231,222,0.1)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />

        {entryY !== null && (
          <line x1={padLeft} y1={entryY} x2={padLeft + plotW} y2={entryY} stroke="#e9e7de" strokeWidth="1.5" strokeDasharray="5 4" vectorEffect="non-scaling-stroke" />
        )}
        {tpY !== null && (
          <line x1={padLeft} y1={tpY} x2={padLeft + plotW} y2={tpY} stroke="#c8ff3d" strokeWidth="1.5" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}
        {liqY !== null && (
          <line x1={padLeft} y1={liqY} x2={padLeft + plotW} y2={liqY} stroke="#ff5d45" strokeWidth="1.5" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
        )}

        {coords.map((c, idx) => {
          const barH = Math.max(2, Math.abs(c.pt.flow) * 20);
          const barY = height - 4 - barH;
          return (
            <rect
              key={`${c.pt.timestamp}-${idx}`}
              x={c.x - barWidth / 2}
              y={barY}
              width={barWidth}
              height={barH}
              fill={c.pt.flow >= 0 ? 'rgba(200, 255, 61, 0.34)' : 'rgba(255, 93, 69, 0.34)'}
            />
          );
        })}

        {areaPath && <path d={areaPath} fill="url(#arenaAreaGrad)" />}
        {coords.length > 1 && (
          <polyline
            fill="none"
            stroke={strokeColor}
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
            points={polylinePoints}
          />
        )}

        <line
          x1={padLeft}
          y1={latest.y}
          x2={padLeft + plotW}
          y2={latest.y}
          stroke={strokeColor}
          strokeOpacity="0.45"
          strokeDasharray="2 3"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}
