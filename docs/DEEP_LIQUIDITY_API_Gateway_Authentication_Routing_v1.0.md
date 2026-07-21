# DEEP//LIQUIDITY API Gateway Authentication And Routing v1.0

## Status And Scope

**Status:** local production-shaped HTTP authentication and routing composition
for `DLQ-085`.

The API Gateway is the external HTTP boundary for the existing Auth, Game, and
Ranking route owners. It adds no exchange integration, API-key workflow, live
trading behavior, deployment topology, or new public product API.

## Request Flow

```text
Client
  -> API Gateway validates Auth-issued access JWT
  -> Gateway creates request_id and signed trusted context
  -> Existing Game or Ranking route verifies target-bound context
  -> Existing domain response
```

Auth registration and login are public Gateway routes. Existing Game and
Ranking paths require `Authorization: Bearer <access-token>` at the Gateway.
Missing, malformed, expired, refresh-token, or invalid credentials return
`401` with `WWW-Authenticate: Bearer`.

## Trusted Context Contract

The Gateway removes client-supplied identity and context headers before it
routes a protected request. It creates a short-lived HMAC-SHA256 envelope in
`X-Deep-Liquidity-Trusted-Context` with these signed values:

| Field | Meaning |
| --- | --- |
| `user_id` | UUID extracted from the validated Auth access-token subject. |
| `request_id` | Gateway-generated UUID for correlation. It is returned in `X-Request-Id`. |
| `service_context` | Target-bound audience: `game-service` or `ranking-service`. |

The envelope also binds a fixed Gateway issuer, issued time, and expiry. Game
and Ranking reject absent, malformed, expired, tampered, or wrong-target
envelopes. They do not parse client JWTs and no longer treat
`X-Deep-Liquidity-User-Id` as trusted production identity.

`TRUSTED_CONTEXT_SIGNING_KEY` is separate from `JWT_SECRET_KEY`, has a minimum
length of 32 characters, and is shared only by the Gateway and its private
Game/Ranking service boundary.

## Route Composition

| Gateway path | Existing route owner | Gateway behavior |
| --- | --- | --- |
| `/auth/register`, `/auth/login`, `/auth/refresh` | Auth Service | Composed public Auth routes. |
| `/auth/me`, `/auth/logout`, `/api/v1/user/*` | Auth Service | Composed existing Auth routes. |
| `/api/v1/game/*` | Game Service | Validates access JWT and injects a `game-service` context envelope. |
| `/api/v1/ranking/*` | Ranking Service | Validates access JWT and injects a `ranking-service` context envelope. |

The current implementation composes existing FastAPI routers in the Gateway
process for local and CI verification. The trusted envelope is intentionally a
transport-safe contract for the later private-service proxy deployment; it is
not proof of mTLS, network policy, service discovery, or an external proxy.
The private Game lifecycle router at `/internal/game/*` is not composed by the
Gateway and remains outside its client-facing HTTP surface.

## HTTP Smoke And Security Verification

`tests/e2e/test_gateway_http_smoke.py` proves one real Gateway-only HTTP path:

```text
Register -> Login -> authenticated Game session creation -> Ranking read
```

The test also proves missing token, invalid token, and a forged user header are
rejected. A valid token accompanied by a forged user header creates a session
for the JWT subject, not the forged UUID. Direct production-shaped Game and
Ranking route tests separately reject the obsolete unsigned header.

Run the complete local suite with:

```bash
set -a
source .env.test
set +a
export TEST_DATABASE_URL="$DATABASE_URL"
make verify-e2e
```

## Remaining Risks And Boundaries

- The Gateway performs cryptographic access-token and expiry validation. Live
  access-session revocation requires an Auth introspection or shared-session
  contract and is not implemented here.
- HMAC protects envelope integrity and service target, but a production system
  still needs private ingress, secret rotation, replay controls, and preferably
  mTLS between services.
- Gateway WebSocket proxying is not implemented. Game Service can verify a
  signed context when a future Gateway WebSocket transport is introduced.
- No exchange, API-key, paper-trading public API, live-trading, or deployment
  capability is introduced by this scope.
