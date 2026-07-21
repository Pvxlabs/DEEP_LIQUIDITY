import type { GameState } from '../state/game-state.ts';

export interface GameViewModel {
  readonly sessionId: string;
  readonly playerHp: number;
  readonly bossHp: number;
  readonly revision: number;
  readonly status: GameState['status'];
}

export function toGameViewModel(gameState: GameState): GameViewModel {
  return {
    sessionId: gameState.session_id,
    playerHp: gameState.player_hp,
    bossHp: gameState.boss_hp,
    revision: gameState.revision,
    status: gameState.status,
  };
}
