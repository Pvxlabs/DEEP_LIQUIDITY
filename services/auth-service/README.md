# Auth Service

Auth Service owns server-side registration and session authentication. It
exposes `GET /health`, `GET /ready`, `POST /auth/register`,
`POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, protected
`GET /auth/me`, and protected `GET`/`PATCH /api/v1/user/profile` routes.

Registration validates a normalized email, a 3-32 character alphanumeric or
underscore username, and a password with at least 12 characters, one letter,
and one digit. Passwords are hashed with Argon2id. The identity,
`user_profiles` player identity row, `USER_REGISTERED`, and
`PLAYER_PROFILE_CREATED` audit events are committed as one PostgreSQL
transaction. Player identity has a user-editable display name and avatar URL;
level and XP are initialized to `1` and `0` and remain server-owned.

Login issues a short-lived HS256 JWT access token and a longer-lived refresh
token. Refresh tokens are stored only as Argon2id hashes in `user_sessions`;
each refresh revokes its predecessor and creates a replacement session. Logout
revokes the active server-side session immediately. Required `JWT_SECRET_KEY`
configuration must be at least 32 characters and is never logged or committed.

`GET /api/v1/user/profile` returns username, display name, avatar, level, XP,
verified awarded achievements, and compatibility placeholders for ranking and
statistics. Its achievement projection only reads awards joined to matching
immutable Game Service unlock events; it does not create or modify awards.
`PATCH /api/v1/user/profile` accepts only `display_name` and `avatar_url` and
records `PLAYER_PROFILE_UPDATED`; extra fields, including level and XP, are
rejected. This scope does not include OAuth, 2FA, achievement progression,
statistics calculation, ranking, social features, trading, or Redis usage.

## Local Development

```bash
cp .env.example .env
uv sync
uv run uvicorn deep_liquidity_auth_service.main:app --reload --port 8001
```

```bash
curl http://127.0.0.1:8001/health
curl --request POST http://127.0.0.1:8001/auth/register \
  --header 'content-type: application/json' \
  --data '{"email":"pilot@example.com","username":"pilot_user","password":"SecurePilot123"}'
curl --request POST http://127.0.0.1:8001/auth/login \
  --header 'content-type: application/json' \
  --data '{"email":"pilot@example.com","password":"SecurePilot123"}'
uv run pytest
uv run ruff check src tests
```

Configuration values are loaded from `.env` or process environment. `.env` is
local-only and must never contain production credentials.
