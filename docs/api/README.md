# API Documentation Index

## Authority

[API Specification v1.0](../DEEP_LIQUIDITY_API_Specification_v1.0.md) is the
external API authority. An active Linear acceptance criterion takes precedence
when it explicitly reconciles a route, schema, or boundary. Service README
files document implemented local behavior but do not silently replace the
versioned API specification.

## Implemented API Owners

| API surface | Owner | Contract and update trigger |
| --- | --- | --- |
| External HTTP authentication and route composition | API Gateway | [Gateway Authentication And Routing v1.0](../DEEP_LIQUIDITY_API_Gateway_Authentication_Routing_v1.0.md). Update when Gateway JWT validation, trusted context, or composed route ownership changes. |
| Registration, session authentication, and player identity | Auth Service | [Auth Service README](../../services/auth-service/README.md). Update when an auth request, response, lifecycle, trusted context, or audit event changes. |
| Game session, action, state, replay, and realtime projections | Game Service | [Game Service README](../../services/game-service/README.md). Update when an HTTP/WebSocket message, ownership rule, revision rule, or event projection changes. |
| Global leaderboard reads | Ranking Service | [Ranking Service README](../../services/ranking-service/README.md). Update when period, cursor, visible field, cache fallback, or authorization behavior changes. |
| Paper-trading internals | Paper Trading Service | [Paper Trading Service README](../../services/paper-trading-service/README.md). There is no public paper-order API in v1. |

## API Versioning Rules

- Public REST paths use explicit major versions such as `/api/v1`.
- Additive optional response fields may be released within a major version only
  after schema validation and consumer compatibility tests.
- Removing, renaming, changing a field type, making an optional field required,
  or changing error/lifecycle semantics requires a new API major version or an
  explicit approved compatibility plan.
- WebSocket message `type`, `revision`, and immutable event identity are part
  of the public projection contract. New messages are additive; existing
  semantics do not change in place.
- Every API change updates the applicable specification or service reference,
  schema tests, error/rejection coverage, and the active Linear evidence.

## Non-Goals

This directory does not document deployment endpoints, exchange credentials,
marketing surfaces, or user help. Live exchange API routes remain future work.
