export const EFFECT_KINDS = [
  'PLAYER_HP_LOSS',
  'PLAYER_HP_RECOVERY',
  'BOSS_HP_LOSS',
  'BOSS_HP_RECOVERY',
  'BOSS_DAMAGE_HIT',
  'BATTLE_STATE_TRANSITION',
  'BOSS_STATE_WARNING',
  'BOSS_STATE_ATTACKING',
  'BOSS_STATE_RECOVERY',
  'LIQUIDITY_SPIKE',
  'PRESSURE_WAVE',
  'SIGNAL_CONTAMINATION',
  'ACTION_ASCEND',
  'ACTION_DESCEND',
  'ACTION_EXFIL',
] as const;

export type AnimationEffectKind = (typeof EFFECT_KINDS)[number];
export type AnimationEffectSource = 'STATE' | 'EVENT' | 'INTENT';
export type AnimationEffectTarget = 'PLAYER' | 'BOSS' | 'BATTLEFIELD' | 'COMMAND_RAIL';
export type AnimationEffectTone = 'LIME' | 'CORAL' | 'YELLOW' | 'CYAN' | 'VIOLET' | 'NEUTRAL';

export interface AnimationEffect {
  readonly id: string;
  readonly kind: AnimationEffectKind;
  readonly source: AnimationEffectSource;
  readonly target: AnimationEffectTarget;
  readonly tone: AnimationEffectTone;
  readonly label: string;
  readonly valueText?: string;
  readonly subLabel?: string;
  readonly revision: number | null;
  readonly startedAt: number;
  readonly durationMs: number;
}

export interface EffectDefinition {
  readonly target: AnimationEffectTarget;
  readonly tone: AnimationEffectTone;
  readonly label: string;
  readonly durationMs: number;
  readonly canvasMode: 'BOLT' | 'RING' | 'SIGNAL' | 'VECTOR' | 'IMPACT' | 'NONE';
}
