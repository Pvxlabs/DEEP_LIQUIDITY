# DEEP//LIQUIDITY Engineering Roadmap v1.0

## Phase 0 Prototype

Completed: - game loop - boss system - tactical assistance - visual
identity

## Phase 1 Platform Foundation

Build: - Next.js frontend - FastAPI backend - PostgreSQL - Redis

Features: - accounts - profiles - rankings - game history

## Phase 2 Market Infrastructure

Build exchange gateway.

Adapters: - OKX - Bitget - KuCoin

Features: - websocket ingestion - unified market format - realtime
broadcast

## Phase 3 Paper Trading

Features: - virtual balance - simulated execution - trading history -
tournaments

## Phase 4 Live Trading

Features: - exchange API binding - risk engine - execution engine -
position sync

## Phase 5 Commercial Platform

Features: - tournaments - rewards - exchange partnerships - referral
system - mobile applications

## Engineering Principles

1.  Reliability before complexity.
2.  Never trust client state.
3.  All trading actions require backend verification.
4.  Market data and execution are isolated.
5.  Every action is auditable.

## Production Readiness Planning Overlay

Development Edition completion does not authorize the production capabilities
listed in later phases. Production Readiness execution is governed by the
current Linear Epics and their accepted architecture/evidence contracts.

Nakama is a proposed replaceable infrastructure dependency only. Its ownership
boundary is defined by
[Nakama Integration Boundary v1.0](DEEP_LIQUIDITY_Nakama_Integration_Boundary_v1.0.md),
its proposed sequence and Epic mapping are defined by
[Nakama Integration Roadmap v1.0](DEEP_LIQUIDITY_Nakama_Integration_Roadmap_v1.0.md),
and the durable proposed decision is recorded in
[ADR 0005](adr/0005-nakama-integration-boundary.md).

Nakama does not alter market, paper-trading, risk, or live-execution authority.
It does not authorize deployment, exchange credentials, live balances, real
orders, or new multiplayer product features.
