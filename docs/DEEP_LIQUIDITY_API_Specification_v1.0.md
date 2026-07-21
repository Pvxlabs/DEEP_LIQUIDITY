# DEEP//LIQUIDITY API Specification v1.0

## Status And Scope

This specification includes target platform APIs. Development Edition v1.0
implements Auth Service registration/session/profile routes, Game Service
session/action/state/replay/realtime routes, and the Ranking Service global
leaderboard route at their owning services. The API Gateway composes the
existing Auth, Game REST, and Ranking routes for local HTTP verification. It
validates Auth-issued access JWTs for Game and Ranking routes and issues a
signed target-bound context; Game WebSocket transport remains owned by Game
Service and is not Gateway-proxied.

The market stream, exchange connection, trading order, and live position APIs
below are reserved and not implemented. Paper Trading is internal-only and
must not be exposed through the reserved live-trading paths.

## 1. API Principles

All APIs follow: - REST for business operations - WebSocket for realtime
streams - JWT authentication - Request signing for sensitive
operations - Full audit logging

------------------------------------------------------------------------

# 2. Authentication API

## Register

POST /api/v1/auth/register

Request:

{ email, username, password }

Response:

{ user_id, token }

------------------------------------------------------------------------

## Login

POST /api/v1/auth/login

Returns JWT access token and refresh token.

------------------------------------------------------------------------

# 3. User API

## User Profile

GET /api/v1/user/profile

Returns:

-   username
-   level
-   XP
-   ranking
-   achievements
-   statistics

## Ranking

GET /api/v1/ranking/global

Returns leaderboard data.

------------------------------------------------------------------------

# 4. Game API

## Create Game Session

POST /api/v1/game/session

Creates a BREACH battle instance.

Response:

{ session_id, symbol, mode, start_time }

## Game State Stream

WebSocket:

WS /api/v1/game/{session_id}/stream

Realtime events:

-   price update
-   flow update
-   boss state
-   player state
-   score

## Player Action

POST /api/v1/game/action

Actions:

-   ASCEND
-   DESCEND
-   EXFIL
-   PROTOCOL

Client input is never trusted. Server validates all actions.

------------------------------------------------------------------------

# 5. Market Data API

## Symbol Stream

WS /api/v1/market/{symbol}

Events:

ticker

trade

orderbook

liquidation

Example:

{ symbol:"BTC-USDT", price:67200, flow:0.72, timestamp:xxx }

------------------------------------------------------------------------

# 6. Exchange Account API

## Connect Exchange

POST /api/v1/exchange/connect

Supported:

-   OKX
-   Bitget
-   KuCoin

Required:

-   API Key
-   Secret
-   Passphrase

Rules:

Withdraw permission must be disabled.

------------------------------------------------------------------------

# 7. Trading API

## Create Order

POST /api/v1/trading/order

Flow:

User

↓

Risk Engine

↓

Execution Engine

↓

Exchange Adapter

------------------------------------------------------------------------

## Position

GET /api/v1/trading/position

Returns:

-   size
-   entry
-   margin
-   unrealized PNL

------------------------------------------------------------------------

# 8. Internal Service APIs

Services communicate through:

-   gRPC
-   Kafka Events

Important events:

market.updated

trade.executed

position.changed

game.completed

ranking.updated
