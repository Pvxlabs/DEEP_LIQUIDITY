import type { ActionType } from '../engine/action-intent.ts';
import {
  GAME_SESSION_STATUSES,
  parseGameState,
  type GameSessionStatus,
  type GameState,
} from '../state/game-state.ts';

const BATTLE_STATES = ['INITIALIZING', 'ACTIVE', 'FINISHED'] as const;
const BOSS_EVENT_TYPES = ['LIQUIDITY_SPIKE', 'SIGNAL_CONTAMINATION', 'PRESSURE_WAVE'] as const;
const BOSS_EVENT_SEVERITIES = ['LOW', 'MEDIUM', 'HIGH'] as const;

export type BattleStateStatus = (typeof BATTLE_STATES)[number];
export type BossEventType = (typeof BOSS_EVENT_TYPES)[number];
export type BossEventSeverity = (typeof BOSS_EVENT_SEVERITIES)[number];

export interface AuthenticateMessage {
  readonly type: 'AUTHENTICATE';
}

export interface SubscribeSessionMessage {
  readonly type: 'SUBSCRIBE_SESSION';
  readonly session_id: string;
}

export interface ActionIntentMessage {
  readonly type: 'ACTION_INTENT';
  readonly session_id: string;
  readonly action_type: ActionType;
}

export type RealtimeControlMessage = AuthenticateMessage | SubscribeSessionMessage;

export interface AuthenticatedMessage {
  readonly type: 'AUTHENTICATED';
}

export interface StateProjection {
  readonly player_hp: number;
  readonly boss_hp: number;
  readonly battle_state: BattleStateStatus;
  readonly status: GameSessionStatus;
}

export interface StateUpdateMessage {
  readonly type: 'STATE_UPDATE';
  readonly session_id: string;
  readonly revision: number;
  readonly state: StateProjection;
}

export interface BossEventMessage {
  readonly type: 'BOSS_EVENT';
  readonly event_id: string;
  readonly session_id: string;
  readonly event_type: BossEventType;
  readonly severity: BossEventSeverity;
  readonly tick_number: number;
  readonly state_revision: number;
  readonly timestamp: string;
  readonly metadata: Readonly<Record<string, unknown>>;
}

/**
 * Parser-only contract for the future Market Provider stream. DLQ-032 neither
 * opens a market stream nor produces market values.
 */
export interface MarketStateMessage {
  readonly type: 'MARKET_STATE';
  readonly session_id: string;
  readonly revision: number;
  readonly state: {
    readonly symbol: string;
    readonly price: number;
    readonly flow: number;
    readonly timestamp: string;
    readonly trend?: string | null;
    readonly volatility?: string | null;
    readonly condition?: string | null;
    readonly regime?: string | null;
    readonly pressure?: string | null;
  };
}

export interface RealtimeErrorMessage {
  readonly type: 'ERROR';
  readonly code: string;
  readonly message: string;
}

export type RealtimeServerMessage =
  | AuthenticatedMessage
  | StateUpdateMessage
  | BossEventMessage
  | MarketStateMessage
  | RealtimeErrorMessage;

export class RealtimeMessageValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'RealtimeMessageValidationError';
  }
}

export function createActionIntentMessage(
  sessionId: string,
  actionType: ActionType,
): ActionIntentMessage {
  assertUuid(sessionId, 'ACTION_INTENT session_id');
  return { type: 'ACTION_INTENT', session_id: sessionId, action_type: actionType };
}

export function projectStateUpdate(message: StateUpdateMessage): GameState {
  return parseGameState({
    session_id: message.session_id,
    player_hp: message.state.player_hp,
    boss_hp: message.state.boss_hp,
    revision: message.revision,
    status: message.state.status,
  });
}

export function parseRealtimeServerMessage(value: unknown): RealtimeServerMessage {
  const message = asRecord(value, 'Realtime message');
  const type = requiredString(message, 'type');

  switch (type) {
    case 'AUTHENTICATED':
      assertExactKeys(message, ['type']);
      return { type };
    case 'STATE_UPDATE':
      return parseStateUpdate(message);
    case 'BOSS_EVENT':
      return parseBossEvent(message);
    case 'MARKET_STATE':
      return parseMarketState(message);
    case 'ERROR':
      assertExactKeys(message, ['type', 'code', 'message']);
      return {
        type,
        code: requiredString(message, 'code'),
        message: requiredString(message, 'message'),
      };
    default:
      throw new RealtimeMessageValidationError(`Unsupported realtime message type: ${type}.`);
  }
}

function parseStateUpdate(message: Record<string, unknown>): StateUpdateMessage {
  assertExactKeys(message, ['type', 'session_id', 'revision', 'state']);
  const sessionId = requiredUuid(message, 'session_id');
  const revision = requiredPositiveInteger(message, 'revision');
  const state = asRecord(message.state, 'STATE_UPDATE state');
  assertExactKeys(state, ['player_hp', 'boss_hp', 'battle_state', 'status']);
  const battleState = requiredString(state, 'battle_state');
  const status = requiredString(state, 'status');
  if (!BATTLE_STATES.includes(battleState as BattleStateStatus)) {
    throw new RealtimeMessageValidationError('STATE_UPDATE battle_state is not supported.');
  }
  if (!GAME_SESSION_STATUSES.includes(status as GameSessionStatus)) {
    throw new RealtimeMessageValidationError('STATE_UPDATE status is not supported.');
  }
  const projection: StateProjection = {
    player_hp: requiredNonNegativeNumber(state, 'player_hp'),
    boss_hp: requiredNonNegativeNumber(state, 'boss_hp'),
    battle_state: battleState as BattleStateStatus,
    status: status as GameSessionStatus,
  };
  projectStateUpdate({ type: 'STATE_UPDATE', session_id: sessionId, revision, state: projection });
  return { type: 'STATE_UPDATE', session_id: sessionId, revision, state: projection };
}

function parseBossEvent(message: Record<string, unknown>): BossEventMessage {
  assertExactKeys(message, [
    'type',
    'event_id',
    'session_id',
    'event_type',
    'severity',
    'tick_number',
    'state_revision',
    'timestamp',
    'metadata',
  ]);
  const eventType = requiredString(message, 'event_type');
  const severity = requiredString(message, 'severity');
  if (!BOSS_EVENT_TYPES.includes(eventType as BossEventType)) {
    throw new RealtimeMessageValidationError('BOSS_EVENT event_type is not supported.');
  }
  if (!BOSS_EVENT_SEVERITIES.includes(severity as BossEventSeverity)) {
    throw new RealtimeMessageValidationError('BOSS_EVENT severity is not supported.');
  }
  return {
    type: 'BOSS_EVENT',
    event_id: requiredUuid(message, 'event_id'),
    session_id: requiredUuid(message, 'session_id'),
    event_type: eventType as BossEventType,
    severity: severity as BossEventSeverity,
    tick_number: requiredPositiveInteger(message, 'tick_number'),
    state_revision: requiredPositiveInteger(message, 'state_revision'),
    timestamp: requiredIsoTimestamp(message, 'timestamp'),
    metadata: asRecord(message.metadata, 'BOSS_EVENT metadata'),
  };
}

function parseMarketState(message: Record<string, unknown>): MarketStateMessage {
  assertExactKeys(message, ['type', 'session_id', 'revision', 'state']);
  const state = asRecord(message.state, 'MARKET_STATE state');
  assertExactKeys(state, [
    'symbol',
    'price',
    'flow',
    'timestamp',
    'trend',
    'volatility',
    'condition',
    'regime',
    'pressure',
  ]);
  const trend = optionalNullableString(state, 'trend');
  const volatility = optionalNullableString(state, 'volatility');
  const condition = optionalNullableString(state, 'condition');
  const regime = optionalNullableString(state, 'regime');
  const pressure = optionalNullableString(state, 'pressure');
  return {
    type: 'MARKET_STATE',
    session_id: requiredUuid(message, 'session_id'),
    revision: requiredPositiveInteger(message, 'revision'),
    state: {
      symbol: requiredString(state, 'symbol'),
      price: requiredFiniteNumber(state, 'price'),
      flow: requiredFiniteNumber(state, 'flow'),
      timestamp: requiredIsoTimestamp(state, 'timestamp'),
      ...(trend !== undefined ? { trend } : {}),
      ...(volatility !== undefined ? { volatility } : {}),
      ...(condition !== undefined ? { condition } : {}),
      ...(regime !== undefined ? { regime } : {}),
      ...(pressure !== undefined ? { pressure } : {}),
    },
  };
}

function optionalNullableString(
  record: Record<string, unknown>,
  key: string,
): string | null | undefined {
  if (!(key in record) || record[key] === undefined) {
    return undefined;
  }
  const value = record[key];
  if (value === null) {
    return null;
  }
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new RealtimeMessageValidationError(`${key} must be a non-empty string or null.`);
  }
  return value;
}

function asRecord(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new RealtimeMessageValidationError(`${name} must be an object.`);
  }
  return value as Record<string, unknown>;
}

function requiredString(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== 'string' || value.trim().length === 0) {
    throw new RealtimeMessageValidationError(`${key} must be a non-empty string.`);
  }
  return value;
}

function requiredUuid(record: Record<string, unknown>, key: string): string {
  const value = requiredString(record, key);
  assertUuid(value, key);
  return value;
}

function assertUuid(value: string, name: string): void {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value)) {
    throw new RealtimeMessageValidationError(`${name} must be a UUID string.`);
  }
}

function requiredPositiveInteger(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 1) {
    throw new RealtimeMessageValidationError(`${key} must be a positive integer.`);
  }
  return value;
}

function requiredNonNegativeNumber(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) {
    throw new RealtimeMessageValidationError(`${key} must be a non-negative number.`);
  }
  return value;
}

function requiredFiniteNumber(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new RealtimeMessageValidationError(`${key} must be a finite number.`);
  }
  return value;
}

function requiredIsoTimestamp(record: Record<string, unknown>, key: string): string {
  const value = requiredString(record, key);
  if (Number.isNaN(Date.parse(value))) {
    throw new RealtimeMessageValidationError(`${key} must be an ISO timestamp.`);
  }
  return value;
}

function assertExactKeys(record: Record<string, unknown>, allowed: readonly string[]): void {
  if (Object.keys(record).some((key) => !allowed.includes(key))) {
    throw new RealtimeMessageValidationError('Realtime message contains unsupported fields.');
  }
}
