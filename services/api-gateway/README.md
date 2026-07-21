# API Gateway

This service is the production-shaped HTTP entry point for the existing Auth,
Game, and Ranking route owners. It validates Auth-issued access JWTs before
composed Game and Ranking requests, then provides each internal route with a
short-lived signed trusted context. It does not expose trading, exchange,
deployment, or API-key behavior.

## Authentication And Routing

`POST /auth/register` and `POST /auth/login` are composed through the Gateway
without requiring a bearer token. The Gateway protects existing
`/api/v1/game/*` and `/api/v1/ranking/*` routes. A protected request requires
an Auth-issued access JWT; missing, malformed, expired, refresh, or invalid
tokens return `401`.

The Gateway removes any client `X-Deep-Liquidity-User-Id`,
`X-Deep-Liquidity-Trusted-Context`, and `X-Request-Id` values. It generates a
request UUID and creates a signed context envelope containing `user_id`,
`request_id`, and the target `service_context`. Game and Ranking validate that
envelope's HMAC, expiry, issuer, and service target; they no longer trust a
client-supplied user header.

Set `JWT_SECRET_KEY` to the Auth signing secret and
`TRUSTED_CONTEXT_SIGNING_KEY` to a separate 32-character-or-longer secret
shared only with the private Game and Ranking service boundary.

See [API Gateway Authentication And Routing v1.0](../../docs/DEEP_LIQUIDITY_API_Gateway_Authentication_Routing_v1.0.md)
for the trust contract, route map, smoke test, and operational limits.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_api_gateway.main:app --reload
```

```bash
curl http://127.0.0.1:8000/health
uv run pytest
uv run ruff check src tests
```

Configuration values are loaded from `.env` or process environment. `.env` is
local-only and must never contain production credentials.
