"""Server-owned portfolio projections from immutable paper-trading ledger records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable
from uuid import UUID

from deep_liquidity_market import MarketEvent, MarketEventKind, Ticker
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Order,
    OrderSide,
    PaperTradingAuditEvent,
    PaperTradingAuditEventType,
    PortfolioSnapshot,
    Position,
    PositionSide,
    TradeLedgerEntry,
    VirtualAccount,
)

PORTFOLIO_OPERATOR = "paper-trading-service:portfolio-pnl"
_DECIMAL_SCALE = Decimal("0.00000001")
_ZERO = Decimal("0")
_TRADE_LEDGER_SOURCE = "TRADE_LEDGER"
_MARKET_TICKER_SOURCE = "MARKET_TICKER"


class PortfolioError(ValueError):
    """Base error for invalid portfolio projection operations."""


class PortfolioIntegrityError(PortfolioError):
    """Raised when immutable ledger evidence cannot produce a valid position projection."""


class PortfolioMarketEventError(PortfolioError):
    """Raised when a market event is not a normalized ticker usable for marking."""


class StalePortfolioMarketEventError(PortfolioMarketEventError):
    """Raised when an older ticker would overwrite a newer server-owned mark."""


@dataclass(frozen=True)
class PortfolioUpdate:
    position: Position
    snapshot: PortfolioSnapshot


@dataclass(frozen=True)
class PortfolioReplayPosition:
    account_id: UUID
    symbol: str
    side: str
    quantity: Decimal
    average_entry_price: Decimal
    mark_price: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    mark_sequence: int


def apply_trade_ledger_entry(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    ledger_entry: TradeLedgerEntry,
    operator: str = PORTFOLIO_OPERATOR,
) -> PortfolioUpdate:
    """Apply one execution-backed ledger row to mutable portfolio projections exactly once."""

    _validate_operator(operator)
    if order.id != ledger_entry.order_id or account.id != ledger_entry.account_id:
        raise PortfolioIntegrityError(
            "Ledger entry does not belong to the supplied order and account."
        )

    existing_snapshot = _snapshot_for_source(
        session,
        account_id=account.id,
        source_event_id=ledger_entry.id,
    )
    if existing_snapshot is not None:
        position = _position_for_ledger(session, ledger_entry=ledger_entry)
        if position is None:
            raise PortfolioIntegrityError("Ledger snapshot exists without its position projection.")
        return PortfolioUpdate(position=position, snapshot=existing_snapshot)

    position = _locked_position(
        session,
        account_id=account.id,
        symbol=ledger_entry.symbol,
    )
    market_sequence = _ledger_market_sequence(ledger_entry)
    if ledger_entry.side == OrderSide.BUY.value:
        position = _apply_buy(
            position=position, ledger_entry=ledger_entry, market_sequence=market_sequence
        )
        if position.id is None:
            session.add(position)
            session.flush()
    elif ledger_entry.side == OrderSide.SELL.value:
        if position is None:
            raise PortfolioIntegrityError(
                "Cannot apply a sell ledger entry without an open position."
            )
        _apply_sell(
            position=position,
            ledger_entry=ledger_entry,
            reserved_quantity=order.reserved_quantity,
            market_sequence=market_sequence,
        )
    else:
        raise PortfolioIntegrityError("Ledger entry side is invalid.")

    session.flush()
    snapshot = _create_snapshot(
        session,
        account=account,
        timestamp=ledger_entry.timestamp,
        source_event_id=ledger_entry.id,
        source_type=_TRADE_LEDGER_SOURCE,
        source_sequence=market_sequence,
    )
    _record_portfolio_audits(
        session,
        account=account,
        order=order,
        position=position,
        snapshot=snapshot,
        operator=operator,
        source_event_id=ledger_entry.id,
        source_type=_TRADE_LEDGER_SOURCE,
    )
    return PortfolioUpdate(position=position, snapshot=snapshot)


def apply_market_ticker(
    session: Session,
    *,
    market_event: MarketEvent[object],
    operator: str = PORTFOLIO_OPERATOR,
) -> tuple[PortfolioUpdate, ...]:
    """Mark open positions from one trusted normalized ticker without creating market truth."""

    _validate_operator(operator)
    ticker = _validated_ticker(market_event)
    updates: list[PortfolioUpdate] = []
    with session.begin():
        positions = tuple(
            session.scalars(
                select(Position)
                .where(Position.symbol == ticker.symbol, Position.quantity > _ZERO)
                .with_for_update()
            )
        )
        for position in positions:
            account = _locked_account(session, account_id=position.account_id)
            existing_snapshot = _snapshot_for_source(
                session,
                account_id=account.id,
                source_event_id=market_event.event_id,
            )
            if existing_snapshot is not None:
                updates.append(PortfolioUpdate(position=position, snapshot=existing_snapshot))
                continue
            if market_event.sequence <= position.mark_sequence:
                raise StalePortfolioMarketEventError(
                    "Market ticker sequence is not newer than the current position mark."
                )

            position.mark_price = _amount(ticker.price)
            position.mark_sequence = market_event.sequence
            position.unrealized_pnl = _unrealized_pnl(position)
            session.flush()
            snapshot = _create_snapshot(
                session,
                account=account,
                timestamp=market_event.timestamp,
                source_event_id=market_event.event_id,
                source_type=_MARKET_TICKER_SOURCE,
                source_sequence=market_event.sequence,
            )
            _record_portfolio_audits(
                session,
                account=account,
                order=None,
                position=position,
                snapshot=snapshot,
                operator=operator,
                source_event_id=market_event.event_id,
                source_type=_MARKET_TICKER_SOURCE,
            )
            updates.append(PortfolioUpdate(position=position, snapshot=snapshot))
    return tuple(updates)


def replay_portfolio(
    ledger_entries: Iterable[TradeLedgerEntry],
) -> tuple[PortfolioReplayPosition, ...]:
    """Deterministically reconstruct position state from immutable ledger entries only."""

    positions: dict[tuple[UUID, str], PortfolioReplayPosition] = {}
    seen_entries: set[UUID] = set()
    for ledger_entry in sorted(ledger_entries, key=lambda entry: (entry.timestamp, str(entry.id))):
        if ledger_entry.id in seen_entries:
            raise PortfolioIntegrityError("Portfolio replay contains a duplicate ledger entry.")
        seen_entries.add(ledger_entry.id)
        key = (ledger_entry.account_id, ledger_entry.symbol)
        position = positions.get(key)
        market_sequence = _ledger_market_sequence(ledger_entry)
        if ledger_entry.side == OrderSide.BUY.value:
            if position is None:
                positions[key] = PortfolioReplayPosition(
                    account_id=ledger_entry.account_id,
                    symbol=ledger_entry.symbol,
                    side=PositionSide.LONG.value,
                    quantity=ledger_entry.quantity,
                    average_entry_price=ledger_entry.price,
                    mark_price=ledger_entry.price,
                    realized_pnl=_ZERO,
                    unrealized_pnl=_ZERO,
                    mark_sequence=market_sequence,
                )
                continue
            next_quantity = _amount(position.quantity + ledger_entry.quantity)
            average_entry_price = _amount(
                (
                    (position.average_entry_price * position.quantity)
                    + (ledger_entry.price * ledger_entry.quantity)
                )
                / next_quantity
            )
            mark_price = (
                ledger_entry.price
                if market_sequence > position.mark_sequence
                else position.mark_price
            )
            next_mark_sequence = max(position.mark_sequence, market_sequence)
            positions[key] = _replay_position(
                position,
                quantity=next_quantity,
                average_entry_price=average_entry_price,
                mark_price=mark_price,
                realized_pnl=position.realized_pnl,
                mark_sequence=next_mark_sequence,
            )
            continue

        if ledger_entry.side != OrderSide.SELL.value or position is None:
            raise PortfolioIntegrityError("Portfolio replay contains an invalid sell ledger entry.")
        if position.quantity < ledger_entry.quantity:
            raise PortfolioIntegrityError(
                "Portfolio replay sell quantity exceeds the open position."
            )
        expected_realized_pnl = _amount(
            ((ledger_entry.price - position.average_entry_price) * ledger_entry.quantity)
            - ledger_entry.fee
        )
        if ledger_entry.realized_pnl != expected_realized_pnl:
            raise PortfolioIntegrityError(
                "Ledger realized PNL does not match deterministic portfolio PNL."
            )
        mark_price = (
            ledger_entry.price if market_sequence > position.mark_sequence else position.mark_price
        )
        next_mark_sequence = max(position.mark_sequence, market_sequence)
        positions[key] = _replay_position(
            position,
            quantity=_amount(position.quantity - ledger_entry.quantity),
            average_entry_price=position.average_entry_price,
            mark_price=mark_price,
            realized_pnl=_amount(position.realized_pnl + ledger_entry.realized_pnl),
            mark_sequence=next_mark_sequence,
        )
    return tuple(
        sorted(positions.values(), key=lambda position: (str(position.account_id), position.symbol))
    )


def _apply_buy(
    *,
    position: Position | None,
    ledger_entry: TradeLedgerEntry,
    market_sequence: int,
) -> Position:
    if position is None:
        return Position(
            account_id=ledger_entry.account_id,
            symbol=ledger_entry.symbol,
            side=PositionSide.LONG.value,
            quantity=ledger_entry.quantity,
            available_quantity=ledger_entry.quantity,
            average_entry_price=ledger_entry.price,
            mark_price=ledger_entry.price,
            mark_sequence=market_sequence,
            realized_pnl=_ZERO,
            unrealized_pnl=_ZERO,
        )

    next_quantity = _amount(position.quantity + ledger_entry.quantity)
    position.average_entry_price = _amount(
        (
            (position.average_entry_price * position.quantity)
            + (ledger_entry.price * ledger_entry.quantity)
        )
        / next_quantity
    )
    position.quantity = next_quantity
    position.available_quantity = _amount(position.available_quantity + ledger_entry.quantity)
    if market_sequence > position.mark_sequence:
        position.mark_price = ledger_entry.price
        position.mark_sequence = market_sequence
    position.unrealized_pnl = _unrealized_pnl(position)
    return position


def _apply_sell(
    *,
    position: Position,
    ledger_entry: TradeLedgerEntry,
    reserved_quantity: Decimal,
    market_sequence: int,
) -> None:
    if position.quantity < ledger_entry.quantity:
        raise PortfolioIntegrityError("Sell ledger quantity exceeds the open position.")
    if reserved_quantity not in {_ZERO, ledger_entry.quantity}:
        raise PortfolioIntegrityError("Only complete reservation-backed fills are supported.")
    if reserved_quantity == _ZERO and position.available_quantity < ledger_entry.quantity:
        raise PortfolioIntegrityError("Sell ledger quantity exceeds available position quantity.")

    expected_realized_pnl = _amount(
        ((ledger_entry.price - position.average_entry_price) * ledger_entry.quantity)
        - ledger_entry.fee
    )
    if ledger_entry.realized_pnl != expected_realized_pnl:
        raise PortfolioIntegrityError(
            "Ledger realized PNL does not match deterministic portfolio PNL."
        )

    position.quantity = _amount(position.quantity - ledger_entry.quantity)
    if reserved_quantity == _ZERO:
        position.available_quantity = _amount(position.available_quantity - ledger_entry.quantity)
    position.realized_pnl = _amount(position.realized_pnl + ledger_entry.realized_pnl)
    if market_sequence > position.mark_sequence:
        position.mark_price = ledger_entry.price
        position.mark_sequence = market_sequence
    position.unrealized_pnl = _unrealized_pnl(position)


def _create_snapshot(
    session: Session,
    *,
    account: VirtualAccount,
    timestamp: datetime,
    source_event_id: UUID,
    source_type: str,
    source_sequence: int | None,
) -> PortfolioSnapshot:
    existing = _snapshot_for_source(
        session,
        account_id=account.id,
        source_event_id=source_event_id,
    )
    if existing is not None:
        return existing
    positions = tuple(session.scalars(select(Position).where(Position.account_id == account.id)))
    unrealized_pnl = _amount(sum((position.unrealized_pnl for position in positions), _ZERO))
    realized_pnl = _amount(sum((position.realized_pnl for position in positions), _ZERO))
    snapshot = PortfolioSnapshot(
        account_id=account.id,
        balance=account.balance,
        equity=_amount(account.balance + unrealized_pnl),
        unrealized_pnl=unrealized_pnl,
        realized_pnl=realized_pnl,
        timestamp=timestamp,
        source_event_id=source_event_id,
        source_type=source_type,
        source_sequence=source_sequence,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def _record_portfolio_audits(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order | None,
    position: Position,
    snapshot: PortfolioSnapshot,
    operator: str,
    source_event_id: UUID,
    source_type: str,
) -> None:
    source = {"source_event_id": str(source_event_id), "source_type": source_type}
    _record_audit(
        session,
        account=account,
        order=order,
        position=position,
        event_type=PaperTradingAuditEventType.POSITION_UPDATED,
        operator=operator,
        provenance={
            **source,
            "average_entry_price": str(position.average_entry_price),
            "mark_price": str(position.mark_price),
            "mark_sequence": position.mark_sequence,
            "quantity": str(position.quantity),
        },
    )
    _record_audit(
        session,
        account=account,
        order=order,
        position=position,
        event_type=PaperTradingAuditEventType.PNL_UPDATED,
        operator=operator,
        provenance={
            **source,
            "realized_pnl": str(position.realized_pnl),
            "unrealized_pnl": str(position.unrealized_pnl),
        },
    )
    _record_audit(
        session,
        account=account,
        order=order,
        position=position,
        event_type=PaperTradingAuditEventType.PORTFOLIO_SNAPSHOT_CREATED,
        operator=operator,
        provenance={
            **source,
            "equity": str(snapshot.equity),
            "portfolio_snapshot_id": str(snapshot.id),
        },
    )


def _record_audit(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order | None,
    position: Position,
    event_type: PaperTradingAuditEventType,
    operator: str,
    provenance: dict[str, object],
) -> None:
    session.add(
        PaperTradingAuditEvent(
            account_id=account.id,
            order_id=order.id if order is not None else None,
            position_id=position.id,
            event_type=event_type.value,
            operator=operator.strip(),
            event_provenance=provenance,
        )
    )


def _validated_ticker(market_event: MarketEvent[object]) -> Ticker:
    if market_event.kind is not MarketEventKind.TICKER or not isinstance(
        market_event.payload, Ticker
    ):
        raise PortfolioMarketEventError(
            "Portfolio marking requires an immutable normalized ticker."
        )
    if market_event.timestamp != market_event.payload.timestamp:
        raise PortfolioMarketEventError("Market event timestamp must match the ticker timestamp.")
    return market_event.payload


def _locked_account(session: Session, *, account_id: UUID) -> VirtualAccount:
    account = session.scalar(
        select(VirtualAccount).where(VirtualAccount.id == account_id).with_for_update()
    )
    if account is None:
        raise PortfolioIntegrityError("Portfolio position references no virtual account.")
    return account


def _locked_position(session: Session, *, account_id: UUID, symbol: str) -> Position | None:
    return session.scalar(
        select(Position)
        .where(Position.account_id == account_id, Position.symbol == symbol)
        .with_for_update()
    )


def _position_for_ledger(session: Session, *, ledger_entry: TradeLedgerEntry) -> Position | None:
    return session.scalar(
        select(Position).where(
            Position.account_id == ledger_entry.account_id,
            Position.symbol == ledger_entry.symbol,
        )
    )


def _snapshot_for_source(
    session: Session,
    *,
    account_id: UUID,
    source_event_id: UUID,
) -> PortfolioSnapshot | None:
    return session.scalar(
        select(PortfolioSnapshot).where(
            PortfolioSnapshot.account_id == account_id,
            PortfolioSnapshot.source_event_id == source_event_id,
        )
    )


def _ledger_market_sequence(ledger_entry: TradeLedgerEntry) -> int:
    try:
        value = ledger_entry.provenance["execution"]["market_sequence"]
    except (KeyError, TypeError) as error:
        raise PortfolioIntegrityError(
            "Ledger entry has no valid market sequence provenance."
        ) from error
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PortfolioIntegrityError("Ledger entry has no valid market sequence provenance.")
    return value


def _replay_position(
    position: PortfolioReplayPosition,
    *,
    quantity: Decimal,
    average_entry_price: Decimal,
    mark_price: Decimal,
    realized_pnl: Decimal,
    mark_sequence: int,
) -> PortfolioReplayPosition:
    unrealized_pnl = _amount(quantity * (mark_price - average_entry_price))
    return PortfolioReplayPosition(
        account_id=position.account_id,
        symbol=position.symbol,
        side=position.side,
        quantity=quantity,
        average_entry_price=average_entry_price,
        mark_price=mark_price,
        realized_pnl=realized_pnl,
        unrealized_pnl=unrealized_pnl,
        mark_sequence=mark_sequence,
    )


def _unrealized_pnl(position: Position) -> Decimal:
    return _amount(position.quantity * (position.mark_price - position.average_entry_price))


def _validate_operator(operator: str) -> None:
    if not operator.strip():
        raise PortfolioError("Portfolio operator is required.")


def _amount(value: Decimal) -> Decimal:
    return value.quantize(_DECIMAL_SCALE, rounding=ROUND_HALF_UP)
