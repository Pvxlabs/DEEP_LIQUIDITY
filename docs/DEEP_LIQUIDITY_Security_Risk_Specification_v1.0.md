# DEEP//LIQUIDITY Security & Risk Specification v1.0

## Status And Scope

This is the target production security specification. Development Edition v1.0
implements password hashing, JWT session validation and rotation, environment
secret handling, server-authoritative state, immutable audit evidence, and a
hard separation from live execution. It does not implement an API-key vault,
KMS integration, request signing, production service authentication, a runtime
Risk Engine, monitoring, disaster recovery, or live trading.

## 1. Security Philosophy

User funds protection has higher priority than gameplay convenience.

Trading infrastructure must be isolated from game infrastructure.

------------------------------------------------------------------------

# 2. API Key Security

Never store plaintext API credentials.

Architecture:

User

↓

Vault Service

↓

Encryption Layer

↓

KMS

Recommended:

-   AES-256 encryption
-   AWS KMS / equivalent
-   Key rotation
-   Access auditing

------------------------------------------------------------------------

# 3. Exchange Permission Model

Allowed:

READ

TRADE

Forbidden:

WITHDRAW

System must reject unsafe API keys.

------------------------------------------------------------------------

# 4. Trading Risk Engine

Every order passes validation.

Checks:

## Position Limit

Example:

BTC max position: 0.1 BTC

## Leverage Limit

Example:

New user: 10x maximum

Experienced: 50x maximum

## Balance Check

Reject insufficient margin.

## Frequency Control

Prevent:

-   API abuse
-   accidental order loops
-   malicious clients

------------------------------------------------------------------------

# 5. Anti Cheat System

Client cannot decide:

-   price
-   PNL
-   score
-   ranking

Server calculates:

-   game state
-   rewards
-   score

All events stored in audit logs.

------------------------------------------------------------------------

# 6. Ranking Security

Prevent:

-   fake trades
-   replay attacks
-   score injection

Ranking calculation uses:

-   verified server events
-   trade history
-   risk score

------------------------------------------------------------------------

# 7. Audit System

Record:

-   login
-   API binding
-   order request
-   order response
-   position change
-   ranking change

Audit records are immutable.

------------------------------------------------------------------------

# 8. Disaster Recovery

Required:

Backup:

-   PostgreSQL daily backup
-   ClickHouse snapshots
-   configuration backup

Failure handling:

-   exchange disconnect
-   websocket failure
-   database failure
-   order timeout

------------------------------------------------------------------------

# 9. Operational Safety

Production requirements:

-   monitoring
-   alerting
-   error tracking
-   incident response

Critical alerts:

-   abnormal order volume
-   exchange API failure
-   risk engine failure
-   database unavailable
