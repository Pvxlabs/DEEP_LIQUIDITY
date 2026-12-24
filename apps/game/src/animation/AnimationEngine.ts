import type { ActionIntent } from '../engine/action-intent.ts';
import type { BossEventMessage, StateUpdateMessage } from '../realtime/contracts.ts';

import { AnimationTimeline } from './AnimationTimeline.ts';
import { EFFECT_REGISTRY } from './effectRegistry.ts';
import type { AnimationEffect, AnimationEffectKind } from './types.ts';

interface LastStateProjection {
  readonly sessionId: string;
  readonly revision: number;
  readonly playerHp: number;
  readonly bossHp: number;
  readonly battleState: StateUpdateMessage['state']['battle_state'];
}

type BossPresentationState = 'WARNING' | 'ATTACKING' | 'RECOVERY';

/**
 * Creates effects from immutable projections and intents. It stores only small
 * presentation snapshots and never mutates or returns a domain game state.
 */
export class AnimationEngine {
  private readonly timeline = new AnimationTimeline();
  private readonly handledEventIds = new Set<string>();
  private lastState: LastStateProjection | null = null;
  private lastBossState: BossPresentationState | null = null;
  private intentSequence = 0;

  constructor(private readonly now: () => number = () => Date.now()) {}

  observeState(projection: StateUpdateMessage): readonly AnimationEffect[] {
    const timestamp = this.now();
    const nextState = toLastState(projection);
    const previousState = this.lastState;

    if (previousState !== null && previousState.sessionId !== nextState.sessionId) {
      this.timeline.clear();
      this.lastBossState = null;
    }
    if (
      previousState !== null
      && previousState.sessionId === nextState.sessionId
      && nextState.revision > previousState.revision
    ) {
      if (nextState.playerHp !== previousState.playerHp) {
        this.enqueue(
          nextState.playerHp < previousState.playerHp ? 'PLAYER_HP_LOSS' : 'PLAYER_HP_RECOVERY',
          `state:${nextState.sessionId}:${nextState.revision}:player-hp`,
          'STATE',
          nextState.revision,
          timestamp,
        );
      }
      if (nextState.bossHp !== previousState.bossHp) {
        this.enqueue(
          nextState.bossHp < previousState.bossHp ? 'BOSS_HP_LOSS' : 'BOSS_HP_RECOVERY',
          `state:${nextState.sessionId}:${nextState.revision}:boss-hp`,
          'STATE',
          nextState.revision,
          timestamp,
        );
      }
      if (nextState.battleState !== previousState.battleState) {
        this.enqueue(
          'BATTLE_STATE_TRANSITION',
          `state:${nextState.sessionId}:${nextState.revision}:battle-state`,
          'STATE',
          nextState.revision,
          timestamp,
        );
      }
    }

    this.lastState = nextState;
    return this.effects(timestamp);
  }

  observeBossEvent(event: BossEventMessage): readonly AnimationEffect[] {
    const timestamp = this.now();
    if (this.handledEventIds.has(event.event_id)) {
      return this.effects(timestamp);
    }
    this.handledEventIds.add(event.event_id);
    const eventKind = event.event_type;
    this.enqueue(eventKind, `event:${event.event_id}`, 'EVENT', event.state_revision, timestamp);

    const nextBossState = readBossState(event.metadata);
    if (nextBossState !== null && nextBossState !== this.lastBossState) {
      this.enqueue(
        `BOSS_STATE_${nextBossState}`,
        `event:${event.event_id}:boss-state:${nextBossState}`,
        'EVENT',
        event.state_revision,
        timestamp,
      );
      this.lastBossState = nextBossState;
    }

    const playerDamage = readPlayerDamage(event.metadata);
    if (playerDamage > 0) {
      const marketCondition = readMarketCondition(event.metadata);
      const skillName = event.event_type.replace(/_/g, ' ');
      const subLabel = marketCondition ? `${skillName} // ${marketCondition}` : skillName;
      this.enqueue(
        'BOSS_DAMAGE_HIT',
        `event:${event.event_id}:damage`,
        'EVENT',
        event.state_revision,
        timestamp,
        {
          label: `-${playerDamage} HP`,
          valueText: `-${playerDamage} HP`,
          subLabel,
        },
      );
    }
    return this.effects(timestamp);
  }

  observeActionIntent(intent: ActionIntent): readonly AnimationEffect[] {
    const kind = actionEffectKind(intent.type);
    const timestamp = this.now();
    if (kind !== null) {
      this.intentSequence += 1;
      this.enqueue(kind, `intent:${intent.type}:${timestamp}:${this.intentSequence}`, 'INTENT', null, timestamp);
    }
    return this.effects(timestamp);
  }

  effects(now: number = this.now()): readonly AnimationEffect[] {
    return this.timeline.effects(now);
  }

  nextExpiry(): number | null {
    return this.timeline.nextExpiry();
  }

  private enqueue(
    kind: AnimationEffectKind,
    id: string,
    source: AnimationEffect['source'],
    revision: number | null,
    startedAt: number,
    overrides?: {
      readonly label?: string;
      readonly valueText?: string;
      readonly subLabel?: string;
    },
  ): void {
    const definition = EFFECT_REGISTRY[kind];
    this.timeline.add({
      id,
      kind,
      source,
      target: definition.target,
      tone: definition.tone,
      label: overrides?.label ?? definition.label,
      ...(overrides?.valueText !== undefined ? { valueText: overrides.valueText } : {}),
      ...(overrides?.subLabel !== undefined ? { subLabel: overrides.subLabel } : {}),
      revision,
      startedAt,
      durationMs: definition.durationMs,
    });
  }
}

function toLastState(projection: StateUpdateMessage): LastStateProjection {
  return {
    sessionId: projection.session_id,
    revision: projection.revision,
    playerHp: projection.state.player_hp,
    bossHp: projection.state.boss_hp,
    battleState: projection.state.battle_state,
  };
}

function readBossState(metadata: Readonly<Record<string, unknown>>): BossPresentationState | null {
  const value = metadata.boss_state;
  return value === 'WARNING' || value === 'ATTACKING' || value === 'RECOVERY' ? value : null;
}

function readPlayerDamage(metadata: Readonly<Record<string, unknown>>): number {
  const value = metadata.player_damage;
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : 0;
}

function readMarketCondition(metadata: Readonly<Record<string, unknown>>): string | null {
  const marketState = metadata.market_state;
  if (typeof marketState !== 'object' || marketState === null || Array.isArray(marketState)) {
    return null;
  }
  const condition = (marketState as Record<string, unknown>).condition;
  return typeof condition === 'string' && condition.trim().length > 0 ? condition : null;
}

function actionEffectKind(actionType: ActionIntent['type']): AnimationEffectKind | null {
  switch (actionType) {
    case 'ASCEND':
      return 'ACTION_ASCEND';
    case 'DESCEND':
      return 'ACTION_DESCEND';
    case 'EXFIL':
      return 'ACTION_EXFIL';
    case 'PROTOCOL':
      return null;
  }
}
