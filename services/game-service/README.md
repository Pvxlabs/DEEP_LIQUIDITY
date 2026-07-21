# Game Service

Game Service owns the server-authoritative lifecycle, battle state, time-only
tick foundation, Boss AI event framework, and Score Engine v1 of a game
session. DLQ-020 implements session lifecycle; DLQ-021 adds battle state and
immutable player action intent events; DLQ-022 adds immutable server clock
ticks; DLQ-023 adds deterministic Boss AI events; DLQ-024 adds verified,
versioned score snapshots; DLQ-025 adds deterministic replay reconstruction;
and DLQ-027 adds replay-verified achievement awards.
It does not implement market data, price simulation, damage, ranking, XP,
level progression, rewards, video recording, or social sharing. DLQ-032 adds a
read-only WebSocket projection stream; it does not add a market-data stream or
allow WebSocket game-state mutation.

## Lifecycle

```text
CREATED -> RUNNING -> COMPLETED
                   -> FAILED
```

`POST /api/v1/game/session` creates and starts a session as one server-side
operation. It returns `session_id`, `symbol`, `mode`, and `start_time`.
`GET /api/v1/game/session/{id}` returns the requesting user's session state.
The running session receives an active battle state with `player_hp = 100`,
`boss_hp = 100`, and revision `1` in the same database transaction.

## Battle State And Action Events

```text
User Action -> POST /api/v1/game/action -> immutable action event
            -> locked state revision increment -> battle state update
```

`POST /api/v1/game/action` accepts only `session_id` and an API-specified
`action_type` (`ASCEND`, `DESCEND`, `EXFIL`, or `PROTOCOL`). It never accepts a
client price, HP, damage, score, result, or revision. The response contains a
server-issued `event_id` and `state_revision`.

`GET /api/v1/game/session/{id}/state` returns server-owned player HP, boss HP,
state, and revision. State revisions are serialized by row locks and persisted
with their immutable action events for future reconnect and replay work.

`price` remains server-owned and is `NULL` until a future tick/market-data
owner captures it. `PositionSnapshot` is a server-produced interface only;
this issue does not persist or calculate positions.

## Tick Engine

`game_ticks` is the immutable tick-event record. Every tick has a unique
`event_id`, a per-session monotonic `tick_number`, a server timestamp, and the
battle-state revision produced by the tick. The Tick Engine locks the session
and battle state, then inserts the tick and increments only the battle revision
in one transaction.

`TickEngine.process_active_sessions()` is a server-only clock entry point. It
processes only `RUNNING` sessions; all non-running states, including a future
`PAUSED` state, produce no tick. There is no client route for ticks, no
client-owned timestamp or revision, and no market input, price, HP, boss,
damage, score, or result update in this scope.

## Boss AI Framework

Every session starts with an `IDLE` boss state. The Tick Engine invokes the
server-only Boss Decision Engine within the same transaction as each tick. The
state machine is seedless and deterministic:

```text
IDLE -- tick 4, 8, ... --> WARNING -- next tick --> ATTACKING
     <-- cooldown -------- RECOVERY <-- next tick ---
```

The warning emits `LIQUIDITY_SPIKE`, attacking emits `PRESSURE_WAVE`, and
recovery emits `SIGNAL_CONTAMINATION`. Boss events are immutable, ordered by
their source tick, and include the tick state revision in metadata. They are
intent events only: no HP, damage, price, score, result, or ranking state is
changed.

Only private service callers can issue terminal commands:

```text
POST /internal/game/session/{id}/complete
POST /internal/game/session/{id}/fail
```

Each creation, completion, failure, accepted or rejected action, accepted tick,
and accepted Boss event persists an audit record. Completion and failure
atomically mark the battle state as `FINISHED`.

## Score Engine V1

`POST /internal/game/session/{id}/complete` creates the immutable terminal
`game_result_events` record and finalizes the one `score_engine_v1` score
snapshot in the same database transaction. Score calculation never reads the
mutable `game_sessions.result` field or client-provided PNL, timing, or score
claims.

Game Service produces these server-owned immutable score inputs while the
session is running:

- `battle_position_snapshots`: simulated position direction, value, leverage,
  and realized PNL;
- `risk_events`: normalized `0..100` risk observations with a server-assigned
  severity; and
- `player_actions`: accepted and rejected intent records, including a server
  rejection reason when applicable.

Score Engine consumes those records together with immutable ticks, Boss events,
and the terminal result event. It writes four immutable `score_events` and one
immutable `session_scores` snapshot. Both include `score_engine_v1`, the exact
input event IDs, and a SHA-256 input digest for replay, ranking, and audit
consumers.

The deterministic v1 components total 100 points:

| Component | Weight | Rule |
| --- | ---: | --- |
| Performance | 40 | 20 points for `BATTLE_WIN`, plus up to 20 points from positive simulated realized PNL normalized against entry exposure; the profit component caps at a 10% gain. |
| Decision quality | 25 | Rewards accepted actions during a `LIQUIDITY_SPIKE` tick window and penalizes accepted actions during a `SIGNAL_CONTAMINATION` window. |
| Risk control | 20 | Starts at 20 and subtracts normalized risk-event penalties: low 3, medium 6, high 10 at value 100. |
| Discipline | 15 | Ratio of server-accepted actions to all recorded actions; an action-free session is fully disciplined. |

The private Game Service lifecycle remains the only creator of terminal result
events. The `record_battle_position_snapshot` and `record_risk_event` service
interfaces are server-internal input producers for later battle mechanics; no
client endpoint accepts these values.

## Replay System

`GET /api/v1/game/replay/{session_id}` is owner-scoped through the trusted API
Gateway user context. It accepts no client state, score, outcome, or event data.
It returns the full authoritative event timeline, the reconstructed battle,
player, Boss, risk, score, and result state, and replay snapshot information.

Replay v1 loads immutable player actions, game ticks, Boss events, risk events,
score events, and terminal result events. It orders the normalized timeline by
`state_revision`, event timestamp, causal event priority, and event identity.
Boss events inherit their source tick timestamp and revision; score events
inherit their terminal result timestamp and revision; risk events attach to the
latest prior state event. This preserves causal ordering even where a source
table lacks a native state revision or event timestamp.

`replay_snapshots` are immutable derived checkpoints, not gameplay truth. A
snapshot stores a replay-version marker, the event-prefix digest, a precise
timeline boundary, and its reconstructed state. Replay verifies the snapshot
against the authoritative prefix before restoring it, then folds only later
events. Missing Boss source ticks, duplicate/out-of-order primary revisions,
missing score components, mixed score versions, or broken score provenance
reject replay with an integrity error.

## Achievement Engine V1

Completion evaluates achievements in the same Game Service transaction only
after `load_replay()` accepts the complete immutable timeline. It never accepts
client-provided unlocks and it never mutates XP, level, rewards, ranking, or
leaderboards. `achievements` defines the versioned badges; each actual award
has one immutable `achievement_unlock_events` record and one idempotent
`user_achievements` record.

The v1 rules are deterministic: `FIRST_BREACH` is the first replay-verified
session, `FIRST_WIN` requires `BATTLE_WIN`, `BOSS_HUNTER` adds a verified
`PRESSURE_WAVE`, and `DISCIPLINED_TRADER` requires at least one accepted action,
no rejected actions, and the full v1 discipline score. The existing player
profile response exposes only awards joined to their matching immutable unlock
event. Its initialized `level` and `xp` fields remain unchanged by this scope.

## Auth Boundary

The API Gateway validates JWTs and resolves user identity. It forwards a
short-lived signed context envelope containing `user_id`, `request_id`, and
the `game-service` target. Game Service verifies the envelope's HMAC, expiry,
issuer, and target; it rejects arbitrary `X-Deep-Liquidity-User-Id` values. It
does not parse client JWTs, share the JWT signing secret, import Auth Service
code, or query Auth Service tables.

For direct local development only, set `GAME_SERVICE_DEVELOPMENT_USER_ID` to
the UUID of an existing local user. Internal lifecycle commands additionally
require `GAME_SERVICE_DEVELOPMENT_INTERNAL_COMMANDS_ENABLED=true`. Production
deployments must keep Game Service private to the API Gateway and internal
service network.

## Realtime Game Stream

`WS /api/v1/game/{session_id}/stream` is a read-only, owner-scoped projection
stream. The client sends `AUTHENTICATE`, waits for `AUTHENTICATED`, then sends
`SUBSCRIBE_SESSION` with the route session UUID. The service sends the current
`STATE_UPDATE` projection and subsequent higher-revision state projections plus
immutable `BOSS_EVENT` records. It never accepts action, HP, score, damage, or
result mutation through this socket; player actions remain `POST
/api/v1/game/action`.

In production a Gateway WebSocket transport must forward the same signed,
target-bound context envelope across the private boundary. Game Service does
not parse client JWTs or receive a JWT signing secret. Direct local development
uses `GAME_SERVICE_DEVELOPMENT_USER_ID`; set
`GAME_SERVICE_REALTIME_POLL_INTERVAL_MS` only to tune local projection polling
(default `250`, allowed range `50..10000`).

No market source is connected in this milestone. Market stream production and
the documented `/api/v1/market/{symbol}` endpoint remain owned by the later
Market Provider work.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_game_service.main:app --reload --port 8003
```

```bash
curl http://127.0.0.1:8003/health
uv run pytest
uv run ruff check src tests
```
