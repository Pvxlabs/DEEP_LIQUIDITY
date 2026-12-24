from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class VirtualAccountResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UUID
    currency: str
    balance: Decimal
    available_balance: Decimal
    status: str
    created_at: datetime
    updated_at: datetime


class PaperOrderResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    account_id: UUID
    symbol: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal | None
    status: str
    created_at: datetime
    updated_at: datetime


class PositionResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    account_id: UUID
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    updated_at: datetime


class PortfolioResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    account: VirtualAccountResponse
    positions: list[PositionResponse]
    total_realized_pnl: Decimal
    total_unrealized_pnl: Decimal
    equity: Decimal


class TradeLedgerEntryResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    account_id: UUID
    order_id: UUID
    execution_id: UUID
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal
    realized_pnl: Decimal
    timestamp: datetime


class TradeHistoryPageResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    entries: list[TradeLedgerEntryResponse]
    next_cursor: str | None
