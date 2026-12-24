import { BossUnit } from '../battle/BossUnit.tsx';
import { PlayerUnit } from '../battle/PlayerUnit.tsx';
import type { AnimationEffect } from '../animation/types.ts';
import type { GameState } from '../state/game-state.ts';
import type { MarketProjection, MarketTickPoint, PresentationEvent } from '../state/presentation-state.ts';

export interface BattleFieldProps {
  readonly animationEffects: readonly AnimationEffect[];
  readonly gameState: GameState | null;
  readonly market: MarketProjection | null;
  readonly events: readonly PresentationEvent[];
}

export function BattleField({ animationEffects, gameState, market, events }: BattleFieldProps) {
  const playerEffectActive = animationEffects.some((effect) => effect.target === 'PLAYER');
  const bossEffectActive = animationEffects.some((effect) => effect.target === 'BOSS');
  const battlefieldEffectActive = animationEffects.some(
    (effect) => effect.target === 'BATTLEFIELD',
  );
  return (
    <section
      className="battle-field"
      aria-label="Battle field"
      data-animation-active={battlefieldEffectActive || undefined}
    >
      <div className="combat-hud">
        <PlayerUnit effectActive={playerEffectActive} hp={gameState?.player_hp ?? null} />
        <div className="breach-marker">
          <strong>BREACH//01</strong>
          <span>{gameState?.status ?? 'AWAITING SESSION'}</span>
        </div>
        <BossUnit effectActive={bossEffectActive} hp={gameState?.boss_hp ?? null} />
      </div>
      {(gameState?.status === 'COMPLETED' || gameState?.status === 'FAILED') && (
        <div
          className={`battle-terminal-banner${gameState.boss_hp <= 0 ? ' banner-victory' : ''}`}
          role="status"
        >
          <span>
            {gameState.boss_hp <= 0
              ? 'VICTORY // MAKER-OMEGA CONTROL BROKEN'
              : 'BREACH TERMINATED // DIVER-01 INTEGRITY DEPLETED'}
          </span>
          <a className="battle-terminal-cta" href="/">
            START NEW BREACH
          </a>
        </div>
      )}
      <div className="battle-content">
        <MarketSurface projection={market} />
        <EventSurface events={events} />
      </div>
      <div className="battle-revision">
        <span>SESSION {gameState?.session_id ?? '--'}</span>
        <span>REVISION {gameState?.revision ?? '--'}</span>
      </div>
    </section>
  );
}

function MarketSurface({ projection }: { readonly projection: MarketProjection | null }) {
  const dimensions = [
    { key: 'TREND', value: projection?.trend ?? null, tone: trendTone(projection?.trend) },
    { key: 'VOLATILITY', value: projection?.volatility ?? null, tone: levelTone(projection?.volatility) },
    { key: 'CONDITION', value: projection?.condition ?? null, tone: conditionTone(projection?.condition) },
    { key: 'REGIME', value: projection?.regime ?? null, tone: regimeTone(projection?.regime) },
    { key: 'PRESSURE', value: projection?.pressure ?? null, tone: levelTone(projection?.pressure) },
  ] as const;

  return (
    <section className="market-surface" aria-label="Market projection">
      <header className="market-header">
        <div>
          <span>MARKET FIELD</span>
          <strong>{projection?.symbol ?? 'SERVER MARKET STREAM PENDING'}</strong>
        </div>
        <div>
          <span>MARK PRICE</span>
          <strong>{projection?.markPrice ?? '--'}</strong>
        </div>
        <div>
          <span>SIGNAL / FLOW</span>
          <strong>{projection?.signal ?? '--'}</strong>
          <small>{projection?.flow ?? 'NO CLIENT SIMULATION'}</small>
        </div>
      </header>
      <div className="market-dimensions" aria-label="Market state dimensions">
        {dimensions.map((item) => (
          <div
            className={`market-pill market-pill-${item.tone}${item.value === 'SHOCK' ? ' market-pill-alert' : ''}`}
            data-market-dimension={item.key.toLowerCase()}
            key={item.key}
          >
            <span>{item.key}</span>
            <strong>{item.value ?? '--'}</strong>
          </div>
        ))}
      </div>
      <div
        className={`market-grid${projection?.history && projection.history.length > 0 ? ' market-grid-chart' : ''}`}
        aria-label={projection?.fieldLabel ?? 'Market projection unavailable'}
      >
        {projection?.history && projection.history.length > 0 ? (
          <MarketPriceChart
            history={projection.history}
            fieldLabel={projection.fieldLabel}
          />
        ) : (
          <span>{projection?.fieldLabel ?? 'WAITING FOR VERIFIED MARKET PROJECTION'}</span>
        )}
      </div>
    </section>
  );
}

function trendTone(value: string | null | undefined): string {
  if (value === 'UP') return 'long';
  if (value === 'DOWN') return 'short';
  return 'neutral';
}

function levelTone(value: string | null | undefined): string {
  if (value === 'HIGH') return 'short';
  if (value === 'MEDIUM') return 'warning';
  if (value === 'LOW') return 'cyan';
  return 'neutral';
}

function conditionTone(value: string | null | undefined): string {
  if (value === 'SHOCK') return 'short';
  if (value === 'BREAKOUT') return 'warning';
  return 'neutral';
}

function regimeTone(value: string | null | undefined): string {
  if (value === 'CONTAMINATION') return 'protocol';
  if (value === 'EXPANSION') return 'long';
  if (value === 'COMPRESSION') return 'cyan';
  return 'neutral';
}

function EventSurface({ events }: { readonly events: readonly PresentationEvent[] }) {
  return (
    <section className="event-surface" aria-label="After-action stream">
      <header>
        <strong>AFTER-ACTION STREAM</strong>
        <span>SERVER EVENTS</span>
      </header>
      {events.length === 0 ? (
        <p>NO VERIFIED EVENTS RECEIVED</p>
      ) : (
        <ol>
          {events.map((event) => (
            <li className={`tone-${event.tone}`} key={event.eventId}>
              <time dateTime={event.timestamp}>R{event.stateRevision}</time>
              <span>{event.message}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function MarketPriceChart({
  history,
  fieldLabel,
}: {
  readonly history: readonly MarketTickPoint[];
  readonly fieldLabel: string;
}) {
  const width = 640;
  const height = 180;
  const padTop = 32;
  const padBottom = 26;
  const padLeft = 10;
  const padRight = 72;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const prices = history.map((pt) => pt.price);
  const rawMin = Math.min(...prices);
  const rawMax = Math.max(...prices);
  const lastPoint = history[history.length - 1];
  const firstPoint = history[0];
  const spread = rawMax - rawMin;
  const padPrice = spread > 0 ? spread * 0.18 : Math.max(0.01, lastPoint.price * 0.0005);
  const minP = rawMin - padPrice;
  const maxP = rawMax + padPrice;
  const rangeP = Math.max(1e-9, maxP - minP);

  const deltaBps =
    firstPoint.price > 0 ? ((lastPoint.price - firstPoint.price) / firstPoint.price) * 10000 : 0;
  const isUp = deltaBps >= 0;
  const strokeColor =
    lastPoint.condition === 'SHOCK'
      ? '#ff5d45'
      : isUp
        ? '#57e3d2'
        : '#ff5d45';

  const coords = history.map((pt, idx) => {
    const x =
      history.length === 1
        ? padLeft + plotW
        : padLeft + (idx / (history.length - 1)) * plotW;
    const y = padTop + (1 - (pt.price - minP) / rangeP) * plotH;
    return { x, y, pt };
  });

  const polylinePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const areaPath =
    coords.length > 1
      ? `M ${coords[0].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} ` +
        coords.map((c) => `L ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ') +
        ` L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`
      : '';

  const midP = (rawMax + rawMin) / 2;
  const latest = coords[coords.length - 1];
  const barWidth = Math.max(3, Math.min(10, plotW / Math.max(12, history.length) - 2));
  const fmt = (val: number) =>
    val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const latestTopPct = `${((latest.y / height) * 100).toFixed(2)}%`;

  return (
    <div className="market-chart-wrap" data-testid="market-price-chart">
      <div className="market-chart-overlay">
        <span className="market-chart-tag">{fieldLabel}</span>
        <span className={`market-chart-delta ${isUp ? 'delta-up' : 'delta-down'}`}>
          {`${isUp ? '+' : ''}${deltaBps.toFixed(1)} bps · ${history.length} TICKS`}
        </span>
      </div>
      <div className="market-chart-axis" aria-hidden="true">
        <span>{fmt(rawMax)}</span>
        <span>{fmt(midP)}</span>
        <span>{fmt(rawMin)}</span>
      </div>
      <span
        className={`market-chart-live-price ${isUp ? 'delta-up' : 'delta-down'}`}
        style={{ top: latestTopPct }}
        aria-hidden="true"
      >
        {fmt(lastPoint.price)}
      </span>
      <svg
        className="market-chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Perpetual futures price chart ${fieldLabel}`}
      >
        <defs>
          <linearGradient id="dlPriceArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.28" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {/* Horizontal reference levels */}
        <line
          x1={padLeft}
          y1={padTop}
          x2={padLeft + plotW}
          y2={padTop}
          stroke="rgba(233,231,222,0.12)"
          strokeDasharray="3 4"
          vectorEffect="non-scaling-stroke"
        />
        <line
          x1={padLeft}
          y1={padTop + plotH / 2}
          x2={padLeft + plotW}
          y2={padTop + plotH / 2}
          stroke="rgba(233,231,222,0.08)"
          strokeDasharray="3 4"
          vectorEffect="non-scaling-stroke"
        />
        <line
          x1={padLeft}
          y1={padTop + plotH}
          x2={padLeft + plotW}
          y2={padTop + plotH}
          stroke="rgba(233,231,222,0.12)"
          strokeDasharray="3 4"
          vectorEffect="non-scaling-stroke"
        />

        {/* Order-flow imbalance bars along bottom */}
        {coords.map((c, idx) => {
          const barH = Math.max(2, Math.abs(c.pt.flow) * 20);
          const barY = height - 4 - barH;
          const barFill = c.pt.flow >= 0 ? 'rgba(200, 255, 61, 0.35)' : 'rgba(255, 93, 69, 0.35)';
          return (
            <rect
              key={`${c.pt.timestamp}-${idx}`}
              x={c.x - barWidth / 2}
              y={barY}
              width={barWidth}
              height={barH}
              fill={barFill}
            />
          );
        })}

        {/* Area fill + price line */}
        {areaPath && <path d={areaPath} fill="url(#dlPriceArea)" />}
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

        {/* Current price crosshair */}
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
