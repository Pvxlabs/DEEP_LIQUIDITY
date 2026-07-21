import {
  GameStateValidationError,
  parseGameState,
  projectServerGameState,
} from '../state/game-state.ts';

const serverState = {
  session_id: 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1',
  player_hp: 100,
  boss_hp: 100,
  revision: 4,
  status: 'RUNNING',
} as const;

describe('GameState', () => {
  it('accepts the server-authoritative state contract', () => {
    expect(parseGameState(serverState)).toEqual(serverState);
  });

  it('rejects malformed or client-invented state', () => {
    expect(() => parseGameState({ ...serverState, revision: 0 })).toThrow(GameStateValidationError);
    expect(() => parseGameState({ ...serverState, status: 'ACTIVE' })).toThrow(GameStateValidationError);
    expect(() => parseGameState({ ...serverState, player_hp: -1 })).toThrow(GameStateValidationError);
  });

  it('projects only server session and battle fields without calculations', () => {
    expect(
      projectServerGameState(
        { session_id: serverState.session_id, status: serverState.status },
        {
          player_hp: serverState.player_hp,
          boss_hp: serverState.boss_hp,
          revision: serverState.revision,
        },
      ),
    ).toEqual(serverState);
  });
});
