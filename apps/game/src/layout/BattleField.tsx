import { BossUnit } from '../battle/BossUnit.tsx';
import { PlayerUnit } from '../battle/PlayerUnit.tsx';
import type { AnimationEffect } from '../animation/types.ts';
import type { GameState } from '../state/game-state.ts';
import type { MarketProjection, PresentationEvent } from '../state/presentation-state.ts';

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
      <div className="market-grid" aria-label={projection?.fieldLabel ?? 'Market projection unavailable'}>
        <span>{projection?.fieldLabel ?? 'WAITING FOR VERIFIED MARKET PROJECTION'}</span>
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
