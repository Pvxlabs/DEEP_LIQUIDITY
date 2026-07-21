# DEEP//LIQUIDITY Database Schema & ERD v1.0

## 1. Database Strategy

The platform uses multiple storage systems.

PostgreSQL: - business truth - users - accounts - games - trades -
permissions

Redis: - realtime state - ranking - sessions

ClickHouse: - market data - analytics - replay data

------------------------------------------------------------------------

# 2. Core PostgreSQL Schema

## users

Primary user identity.

Fields:

id username email password_hash avatar status created_at updated_at

## user_profiles

Player attributes.

Fields:

user_id level xp rating total_score win_rate risk_score

## exchange_accounts

Connected exchange accounts.

Fields:

id user_id exchange encrypted_api_key encrypted_secret permission_status
created_at

## game_sessions

Every battle instance.

Fields:

id user_id symbol mode start_time end_time result score

## player_actions

Immutable player events.

Fields:

id session_id action_type price timestamp

Examples:

ASCEND DESCEND EXFIL PROTOCOL

## trades

Real or simulated trades.

Fields:

id user_id session_id symbol side quantity entry_price exit_price pnl
created_at

## rankings

Historical ranking snapshots.

Fields:

id user_id score rank period

## audit_logs

Security audit trail.

Fields:

id user_id event_type metadata created_at

------------------------------------------------------------------------

# 3. Market Data Schema

ClickHouse tables:

## market_ticks

timestamp symbol price volume exchange

## orderbook_snapshots

timestamp symbol bid ask depth

## liquidation_events

timestamp symbol side amount

------------------------------------------------------------------------

# 4. Relationships

users

1 -\> N

game_sessions

users

1 -\> N

trades

users

1 -\> N

exchange_accounts

game_sessions

1 -\> N

player_actions

------------------------------------------------------------------------

# 5. Index Strategy

High frequency:

-   timestamp indexes
-   symbol indexes
-   user_id indexes

Leaderboard:

Redis Sorted Set.
