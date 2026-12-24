import type { AnimationEffectKind, EffectDefinition } from './types.ts';

export const EFFECT_REGISTRY: Readonly<Record<AnimationEffectKind, EffectDefinition>> = {
  PLAYER_HP_LOSS: {
    target: 'PLAYER', tone: 'CORAL', label: 'DIVER-01 // INTEGRITY IMPACT', durationMs: 620, canvasMode: 'IMPACT',
  },
  PLAYER_HP_RECOVERY: {
    target: 'PLAYER', tone: 'LIME', label: 'DIVER-01 // INTEGRITY RESTORED', durationMs: 520, canvasMode: 'RING',
  },
  BOSS_HP_LOSS: {
    target: 'BOSS', tone: 'YELLOW', label: 'MAKER-OMEGA // CONTROL IMPACT', durationMs: 620, canvasMode: 'IMPACT',
  },
  BOSS_HP_RECOVERY: {
    target: 'BOSS', tone: 'VIOLET', label: 'MAKER-OMEGA // CONTROL RESTORED', durationMs: 520, canvasMode: 'RING',
  },
  BOSS_DAMAGE_HIT: {
    target: 'PLAYER', tone: 'CORAL', label: 'DIRECT HIT', durationMs: 1150, canvasMode: 'IMPACT',
  },
  BATTLE_STATE_TRANSITION: {
    target: 'BATTLEFIELD', tone: 'NEUTRAL', label: 'BATTLE STATE SYNCHRONIZED', durationMs: 480, canvasMode: 'RING',
  },
  BOSS_STATE_WARNING: {
    target: 'BOSS', tone: 'YELLOW', label: 'MAKER-OMEGA // WARNING', durationMs: 850, canvasMode: 'BOLT',
  },
  BOSS_STATE_ATTACKING: {
    target: 'BOSS', tone: 'CORAL', label: 'MAKER-OMEGA // ATTACKING', durationMs: 850, canvasMode: 'RING',
  },
  BOSS_STATE_RECOVERY: {
    target: 'BOSS', tone: 'CYAN', label: 'MAKER-OMEGA // RECOVERY', durationMs: 620, canvasMode: 'RING',
  },
  LIQUIDITY_SPIKE: {
    target: 'BATTLEFIELD', tone: 'YELLOW', label: 'LIQUIDITY SPIKE', durationMs: 900, canvasMode: 'BOLT',
  },
  PRESSURE_WAVE: {
    target: 'BATTLEFIELD', tone: 'CORAL', label: 'PRESSURE WAVE', durationMs: 900, canvasMode: 'RING',
  },
  SIGNAL_CONTAMINATION: {
    target: 'BATTLEFIELD', tone: 'CYAN', label: 'SIGNAL CONTAMINATION', durationMs: 900, canvasMode: 'SIGNAL',
  },
  ACTION_ASCEND: {
    target: 'COMMAND_RAIL', tone: 'LIME', label: 'ASCEND // INTENT SENT', durationMs: 520, canvasMode: 'VECTOR',
  },
  ACTION_DESCEND: {
    target: 'COMMAND_RAIL', tone: 'CORAL', label: 'DESCEND // INTENT SENT', durationMs: 520, canvasMode: 'VECTOR',
  },
  ACTION_EXFIL: {
    target: 'COMMAND_RAIL', tone: 'YELLOW', label: 'EXFIL // INTENT SENT', durationMs: 520, canvasMode: 'VECTOR',
  },
};
