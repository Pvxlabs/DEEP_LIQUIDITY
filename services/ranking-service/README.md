# Ranking Service

Ranking Service persists the authoritative leaderboard projection produced by
`deep-liquidity-ranking-contract`. PostgreSQL snapshots, entries, and ranking
audit events are business truth. Redis only contains a cache projection derived
from one persisted snapshot and can be discarded and rebuilt at any time.

It consumes completed immutable `game_result_events` and versioned
`session_scores` through a read-only database adapter. It does not recalculate
Score Engine components or consume client values.

## Tournament Framework

DLQ-052 adds server-owned tournament lifecycle persistence only. A tournament
definition advances `DRAFT -> OPEN -> RUNNING -> COMPLETED -> CLOSED` through
internal service commands with attributable operator/provenance records.
Participants are enrolled only while the definition is `OPEN` and remain keyed
to `tournament_id`, as required by the v1 contract.

Starting creates one active `tournament_instance`. Completion accepts only an
existing `RANKING_PUBLISHED` snapshot and stores its ID as the immutable future
standings source. The framework never recalculates score or rank, creates
standings rows, executes trades, awards rewards, or accepts a client result.
There is intentionally no public tournament API in this issue.

## Leaderboard Read API

`GET /api/v1/ranking/global` returns only an authorized, immutable published
projection. It accepts a canonical `period`, optional opaque `cursor`, and
optional `limit` (default `25`, maximum `100`):

- `DAILY:YYYY-MM-DD` for a UTC day
- `WEEKLY:YYYY-Www` for a UTC ISO week
- `SEASON:<key>` for an explicitly configured season key

The first page selects the latest PostgreSQL `RANKING_PUBLISHED` projection.
Later cursor pages remain pinned to that snapshot, even if a new snapshot is
published. Redis is probed only after PostgreSQL resolves the snapshot and is
used only when all projection identity and version fields match. Cache loss,
malformed cache data, or a stale generation falls back to PostgreSQL. If no
published snapshot exists, the API returns `503`; invalid periods and cursors
return `422`.

Ranking Service accepts only the signed, short-lived `ranking-service` context
issued by API Gateway in production. The envelope contains `user_id`,
`request_id`, and target service context; arbitrary
`X-Deep-Liquidity-User-Id` values are rejected. Ranking Service does not
validate client JWTs, share JWT secrets, or import Auth Service internals. Set
`RANKING_SERVICE_DEVELOPMENT_USER_ID` only for explicit local test/development
context.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_ranking_service.main:app --reload --port 8004
```

```bash
curl http://127.0.0.1:8004/health
uv run pytest
uv run ruff check src tests
```

Run database migrations from the shared backend foundation:

```bash
uv --directory ../../packages/backend-foundation run alembic upgrade head
```

## Rebuild Boundary

`rebuild_cache()` receives a persisted snapshot ID, reloads the snapshot and
its ordered entries from PostgreSQL, replaces the Redis projection, and emits
an immutable `RANKING_REBUILT` audit event. Redis is never read as a source for
rebuilding a ranking snapshot.
