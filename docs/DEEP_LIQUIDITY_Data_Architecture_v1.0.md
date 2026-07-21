# DEEP//LIQUIDITY Data Architecture v1.0

## Status And Scope

This document describes the target storage and event topology. Development
Edition v1.0 uses PostgreSQL for local business truth and Redis only for the
rebuildable ranking cache. Kafka, ClickHouse, market-history ingestion, and the
listed production event bus are not implemented.

## Storage Design

PostgreSQL: - users - profiles - game_sessions - trades - positions -
achievements

Redis: - online users - realtime ranking - game state - websocket
sessions

ClickHouse: - tick data - trades - orderbook - funding - liquidation

## Event Bus

Kafka topics:

market.trade market.orderbook market.ticker market.liquidation
game.event trade.event ranking.event

## Market Data Pipeline

Exchange WebSocket

-\> Exchange Adapter

-\> Data Normalizer

-\> Kafka

-\> Market Engine

-\> Redis

-\> Client

## Data Principles

Hot state uses Redis.

Business truth uses PostgreSQL.

Historical market analysis uses ClickHouse.
