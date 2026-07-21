export const GAME_SESSION_STATUSES = ['CREATED', 'RUNNING', 'COMPLETED', 'FAILED'] as const;

export type GameSessionStatus = (typeof GAME_SESSION_STATUSES)[number];

export interface GameState {
  readonly session_id: string;
  readonly player_hp: number;
  readonly boss_hp: number;
  readonly revision: number;
  readonly status: GameSessionStatus;
}

export class GameStateValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'GameStateValidationError';
  }
}

export function parseGameState(value: unknown): GameState {
  if (!isRecord(value)) {
    throw new GameStateValidationError('Game state must be an object.');
  }

  const { session_id, player_hp, boss_hp, revision, status } = value;
  if (!isSessionId(session_id)) {
    throw new GameStateValidationError('Game state session_id must be a UUID string.');
  }
  if (!isNonNegativeNumber(player_hp) || !isNonNegativeNumber(boss_hp)) {
    throw new GameStateValidationError('Game state HP values must be non-negative numbers.');
  }
  if (typeof revision !== 'number' || !Number.isInteger(revision) || revision < 1) {
    throw new GameStateValidationError('Game state revision must be a positive integer.');
  }
  if (!isGameSessionStatus(status)) {
    throw new GameStateValidationError('Game state status is not supported.');
  }

  return { session_id, player_hp, boss_hp, revision, status };
}

export function projectServerGameState(
  session: ServerSessionState,
  battle: ServerBattleState,
): GameState {
  return parseGameState({
    session_id: session.session_id,
    player_hp: battle.player_hp,
    boss_hp: battle.boss_hp,
    revision: battle.revision,
    status: session.status,
  });
}

export interface ServerSessionState {
  readonly session_id: string;
  readonly status: GameSessionStatus;
}

export interface ServerBattleState {
  readonly player_hp: number;
  readonly boss_hp: number;
  readonly revision: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isSessionId(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
}

function isNonNegativeNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0;
}

function isGameSessionStatus(value: unknown): value is GameSessionStatus {
  return typeof value === 'string' && GAME_SESSION_STATUSES.includes(value as GameSessionStatus);
}
