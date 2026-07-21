# DEEP//LIQUIDITY Game Client

`apps/game` is the production React and TypeScript client foundation. It
renders server-authoritative game state and submits action intent. It does not
calculate HP, score, market values, battle results, or trading outcomes.

## Local Development

```bash
cd apps/game
cp .env.example .env.local
npm install
npm run dev
```

The client reads only `VITE_GAME_API_BASE_URL` and
`VITE_GAME_REALTIME_BASE_URL` from its environment. Browser
configuration is public by definition: do not put access tokens, passwords,
API keys, or server-only values in a `VITE_` variable.

## Commands

```bash
npm run typecheck
npm run test
npm run build
```

## Boundaries

- `state/` validates and holds backend state projections with explicit loading
  and error states.
- `api/` provides typed, token-injectable REST interfaces without an
  authentication UI or token persistence.
- `realtime/` owns a strict WebSocket protocol parser, revision-aware transport,
  reconnect/resubscribe logic, and the authenticated runtime boundary. It
  accepts `STATE_UPDATE` and immutable `BOSS_EVENT` projections only; no game
  calculations live there.
- `engine/` creates action intents only. It contains no gameplay calculation.
- `migration/` documents the future ownership boundary for the retained
  `trade-fighter/` prototype. It must not be imported by this application.

## UI Migration

DLQ-031 migrates the DEEP//LIQUIDITY terminal presentation into components for
the battle field, command rail, tactical assist, fire control, protocols, and
score display. The migration parity decisions are recorded in
`src/migration/ui-migration-parity.ts`.

Market telemetry, tactical-assist values, fire-control values, protocol
availability, score values, and after-action events are typed server
projections. When unavailable, the UI renders an explicit pending state. It
does not reuse the prototype's local simulation, inference, leverage controls,
or account calculations.

## Realtime Integration

The documented stream is `WS /api/v1/game/{session_id}/stream`. The browser
opens it through the API Gateway, sends `AUTHENTICATE`, receives
`AUTHENTICATED`, then sends `SUBSCRIBE_SESSION`. The Gateway is responsible for
validating the browser credential and forwarding trusted user context to Game
Service; the client does not place a token in public configuration and Game
Service does not parse JWTs.

`App` accepts an in-memory `AuthenticatedGameRuntime` from the future
authentication/Gateway composition layer. It contains the existing typed REST
client, the authenticated request context, and `RealtimeGameClient`. This
keeps tokens out of browser storage and leaves the client without an
authentication UI. Action intent is still sent to `POST /api/v1/game/action`;
the WebSocket is projection-only.

`MARKET_STATE` is a parser-only future contract in this milestone. No market
stream, market data source, simulation, or market projection producer has been
implemented before the Market Provider milestone.

## Animation Layer

`animation/` is a presentation-only effect system. Its engine compares accepted
server state projections, consumes immutable Boss event identities, and reacts
to local `ASCEND`, `DESCEND`, and `EXFIL` intent feedback. It cannot write a
game projection, infer a Boss transition absent server metadata, calculate
damage or score, or decide an outcome.

The dynamic layer preserves the prototype's Canvas/WAAPI treatment for bolts,
pressure rings, signal contamination, and command vectors. Browser Canvas and
WAAPI are optional; a static cue is retained when either is unavailable, and
the layer is disabled under reduced-motion preferences. Prototype hit-stop and
chart/flow canvases are explicitly deferred because they would pause or invent
non-authoritative state.
