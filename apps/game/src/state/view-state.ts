import type { GameState } from './game-state.ts';

export type GameViewState =
  | { readonly kind: 'loading' }
  | { readonly kind: 'ready'; readonly gameState: GameState }
  | { readonly kind: 'error'; readonly message: string };

export function createLoadingGameViewState(): GameViewState {
  return { kind: 'loading' };
}

export function createReadyGameViewState(gameState: GameState): GameViewState {
  return { kind: 'ready', gameState };
}

export function createErrorGameViewState(message: string): GameViewState {
  return { kind: 'error', message };
}
