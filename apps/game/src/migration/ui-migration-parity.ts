export interface UiMigrationParityDecision {
  readonly surface: string;
  readonly source: string;
  readonly result: 'preserved' | 'intentionally-deferred';
  readonly detail: string;
}

export const UI_MIGRATION_PARITY: readonly UiMigrationParityDecision[] = [
  {
    surface: 'DEEP//LIQUIDITY terminal identity',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'preserved',
    detail: 'Industrial field, datum grid, cream rail, blue marker, lime and red action channels.',
  },
  {
    surface: 'DIVER-01 and MAKER-OMEGA HUD',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'preserved',
    detail: 'Geometric unit marks, integrity/control labels, and server-projected HP readouts.',
  },
  {
    surface: 'Command Stack and Protocols',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'preserved',
    detail: 'Primary command affordances and protocol visual catalog emit only existing action intents.',
  },
  {
    surface: 'Tactical Assist and Fire Control',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'preserved',
    detail: 'HUD surfaces render typed server projections and clearly show unavailable states.',
  },
  {
    surface: 'Market simulation, inferred tactical signals, and local leverage controls',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'intentionally-deferred',
    detail: 'The prototype derives these values locally; the production client must await server truth.',
  },
  {
    surface: 'WebSocket-driven combat effects',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'preserved',
    detail: 'Canvas and WAAPI effects now consume server state diffs, immutable Boss event identities, and local action-intent feedback only.',
  },
  {
    surface: 'Prototype hit-stop and local-loop freeze',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'intentionally-deferred',
    detail: 'Pausing local market or render loops would violate the server-authoritative realtime projection boundary.',
  },
  {
    surface: 'Keyboard, gamepad, and chart/flow canvas controls',
    source: 'DEEP_LIQUIDITY_demo_v1.2_tactical_assist.html',
    result: 'intentionally-deferred',
    detail: 'Input extensions and verified market rendering remain outside this presentation-only milestone.',
  },
];
