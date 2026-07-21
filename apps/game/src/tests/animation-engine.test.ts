import { describe, expect, it } from 'vitest';

import { AnimationEngine } from '../animation/AnimationEngine.ts';
import type { BossEventMessage, StateUpdateMessage } from '../realtime/contracts.ts';

const SESSION_ID = 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1';

function state(revision: number, playerHp: number, bossHp: number, battleState = 'ACTIVE'): StateUpdateMessage {
  return {
    type: 'STATE_UPDATE',
    session_id: SESSION_ID,
    revision,
    state: {
      player_hp: playerHp,
      boss_hp: bossHp,
      battle_state: battleState as StateUpdateMessage['state']['battle_state'],
      status: 'RUNNING',
    },
  };
}

describe('AnimationEngine', () => {
  it('creates presentation effects from authoritative state diffs', () => {
    let now = 1_000;
    const engine = new AnimationEngine(() => now);

    expect(engine.observeState(state(1, 100, 100))).toEqual([]);
    const effects = engine.observeState(state(2, 84, 72));

    expect(effects.map((effect) => effect.kind)).toEqual(['PLAYER_HP_LOSS', 'BOSS_HP_LOSS']);
    expect(effects.every((effect) => effect.source === 'STATE')).toBe(true);
    now = 2_000;
    expect(engine.effects()).toEqual([]);
  });

  it('maps immutable Boss event identity to a single visual effect and state cue', () => {
    const engine = new AnimationEngine(() => 1_000);
    const event: BossEventMessage = {
      type: 'BOSS_EVENT',
      event_id: 'a209acfb-9c48-41c3-a5c0-c9af67d8fd88',
      session_id: SESSION_ID,
      event_type: 'PRESSURE_WAVE',
      severity: 'HIGH',
      tick_number: 5,
      state_revision: 6,
      timestamp: '2026-07-21T09:00:00Z',
      metadata: { boss_state: 'ATTACKING' },
    };

    expect(engine.observeBossEvent(event).map((effect) => effect.kind)).toEqual([
      'PRESSURE_WAVE',
      'BOSS_STATE_ATTACKING',
    ]);
    expect(engine.observeBossEvent(event).map((effect) => effect.kind)).toEqual([
      'PRESSURE_WAVE',
      'BOSS_STATE_ATTACKING',
    ]);
  });

  it.each([
    ['LIQUIDITY_SPIKE', 'LIQUIDITY_SPIKE'],
    ['PRESSURE_WAVE', 'PRESSURE_WAVE'],
    ['SIGNAL_CONTAMINATION', 'SIGNAL_CONTAMINATION'],
  ] as const)('maps %s to the %s visual effect', (eventType, expectedEffect) => {
    const engine = new AnimationEngine(() => 1_000);
    const event: BossEventMessage = {
      type: 'BOSS_EVENT',
      event_id: eventType === 'LIQUIDITY_SPIKE'
        ? '11111111-1111-4111-8111-111111111111'
        : eventType === 'PRESSURE_WAVE'
          ? '22222222-2222-4222-8222-222222222222'
          : '33333333-3333-4333-8333-333333333333',
      session_id: SESSION_ID,
      event_type: eventType,
      severity: 'MEDIUM',
      tick_number: 5,
      state_revision: 6,
      timestamp: '2026-07-21T09:00:00Z',
      metadata: {},
    };

    expect(engine.observeBossEvent(event).map((effect) => effect.kind)).toEqual([expectedEffect]);
  });

  it('creates a battle-state visual without deciding a battle outcome', () => {
    const engine = new AnimationEngine(() => 1_000);
    engine.observeState(state(1, 100, 100, 'ACTIVE'));

    expect(engine.observeState(state(2, 100, 100, 'FINISHED')).map((effect) => effect.kind)).toEqual([
      'BATTLE_STATE_TRANSITION',
    ]);
  });

  it('renders action intent feedback without asserting an action outcome', () => {
    const engine = new AnimationEngine(() => 1_000);

    expect(engine.observeActionIntent({ type: 'ASCEND' }).map((effect) => effect.kind)).toEqual([
      'ACTION_ASCEND',
    ]);
    expect(engine.observeActionIntent({ type: 'PROTOCOL' }).map((effect) => effect.kind)).toEqual([
      'ACTION_ASCEND',
    ]);
  });

  it('cannot mutate the server projection it observes', () => {
    const engine = new AnimationEngine(() => 1_000);
    const projection = deepFreeze(state(1, 100, 100));
    const before = JSON.stringify(projection);

    engine.observeState(projection);

    expect(JSON.stringify(projection)).toBe(before);
    expect(projection.state.player_hp).toBe(100);
  });
});

function deepFreeze<T>(value: T): T {
  if (typeof value === 'object' && value !== null) {
    Object.freeze(value);
    for (const child of Object.values(value)) {
      deepFreeze(child);
    }
  }
  return value;
}
