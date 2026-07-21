from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from deep_liquidity_market import MarketEvent, MarketEventKind, SimulationMarketEvent, Ticker
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Execution,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    PaperTradingAuditEvent,
    PaperTradingAuditEventType,
    Position,
    VirtualAccount,
    VirtualAccountStatus,
)
from ..schemas import OrderIntent
from .portfolio import apply_trade_ledger_entry
from .trades import record_trade_ledger_entry

EXECUTION_POLICY_VERSION = "paper-execution-v1"
FEE_RATE = Decimal("0.001")
ORDER_OPERATOR = "paper-trading-service:order-simulation"
_DECIMAL_SCALE = Decimal("0.00000001")
_ZERO = Decimal("0")


class PaperTradingOrderError(ValueError):
    """Base error for rejected server-owned simulated order operations."""


class OrderNotFoundError(PaperTradingOrderError):
    """Raised when an internal request references no simulated order."""


class InvalidOrderLifecycleError(PaperTradingOrderError):
    """Raised when a request would violate the simulated order state machine."""


class MarketSnapshotRejectedError(PaperTradingOrderError):
    """Raised when a provided market-provider event is not a trusted ticker snapshot."""


@dataclass(frozen=True)
class CapturedMarketSnapshot:
    """Normalized provider data captured with every simulated execution."""

    event_id: UUID
    sequence: int
    symbol: str
    price: Decimal
    timestamp: datetime
    provenance: dict[str, object]

    @classmethod
    def from_event(cls, event: MarketEvent[object]) -> CapturedMarketSnapshot:
        """Accept only a normalized ticker event and preserve its immutable provenance."""

        if event.kind is not MarketEventKind.TICKER or not isinstance(event.payload, Ticker):
            raise MarketSnapshotRejectedError(
                "Paper Trading requires an immutable ticker market event."
            )
        ticker = event.payload
        if event.timestamp != ticker.timestamp:
            raise MarketSnapshotRejectedError(
                "Market event timestamp must match the ticker timestamp."
            )
        provenance: dict[str, object] = {
            "market_event_kind": event.kind.value,
            "market_event_id": str(event.event_id),
            "market_sequence": event.sequence,
            "market_timestamp": event.timestamp.isoformat(),
            "ticker_volume": str(ticker.volume),
        }
        if isinstance(event, SimulationMarketEvent):
            provenance.update(
                {
                    "provider": "simulation",
                    "scenario": event.scenario.value,
                    "provider_timestamp": event.provider_timestamp.isoformat(),
                    "configuration_digest": event.configuration_digest,
                }
            )
        return cls(
            event_id=event.event_id,
            sequence=event.sequence,
            symbol=ticker.symbol,
            price=ticker.price,
            timestamp=event.timestamp,
            provenance=provenance,
        )


@dataclass(frozen=True)
class PositionFillOutcome:
    """Server-calculated immutable per-fill PNL before the ledger is written."""

    realized_pnl: Decimal


def create_order(
    session: Session,
    *,
    account_id: UUID,
    intent: OrderIntent,
    operator: str = ORDER_OPERATOR,
    provenance: dict[str, Any] | None = None,
) -> Order:
    """Persist a server-validated intent and reserve only deterministic limit resources."""

    _validate_operator(operator)
    with session.begin():
        account = _locked_account(session, account_id)
        order = _create_order_for_account(
            session,
            account=account,
            intent=intent,
            operator=operator,
            provenance=provenance,
        )
    return order


def submit_order(
    session: Session,
    *,
    order_id: UUID,
    market_event: MarketEvent[object],
    operator: str = ORDER_OPERATOR,
) -> Order:
    """Advance one order using only a normalized immutable ticker snapshot."""

    _validate_operator(operator)
    snapshot = CapturedMarketSnapshot.from_event(market_event)
    with session.begin():
        order = _locked_order(session, order_id)
        account = _locked_account(session, order.account_id)
        _require_submit_transition(order)
        if order.symbol != snapshot.symbol:
            raise MarketSnapshotRejectedError("Market snapshot symbol does not match the order.")
        if account.status != VirtualAccountStatus.ACTIVE.value:
            _reject_order(
                session, account=account, order=order, operator=operator, reason="account_inactive"
            )
            return order
        if order.order_type == OrderType.LIMIT.value and not _limit_triggered(
            order, snapshot.price
        ):
            return order
        _fill_order(session, account=account, order=order, snapshot=snapshot, operator=operator)
    return order


def place_market_order(
    session: Session,
    *,
    account_id: UUID,
    intent: OrderIntent,
    market_event: MarketEvent[object],
    operator: str = ORDER_OPERATOR,
    provenance: dict[str, Any] | None = None,
) -> Order:
    """Create and immediately execute one market order against a captured ticker."""

    if intent.order_type is not OrderType.MARKET:
        raise PaperTradingOrderError("place_market_order requires a MARKET order intent.")
    _validate_operator(operator)
    snapshot = CapturedMarketSnapshot.from_event(market_event)
    with session.begin():
        account = _locked_account(session, account_id)
        order = _create_order_for_account(
            session,
            account=account,
            intent=intent,
            operator=operator,
            provenance=provenance,
        )
        if order.status == OrderStatus.REJECTED.value:
            return order
        if order.symbol != snapshot.symbol:
            raise MarketSnapshotRejectedError("Market snapshot symbol does not match the order.")
        order.status = OrderStatus.SUBMITTED.value
        _fill_order(session, account=account, order=order, snapshot=snapshot, operator=operator)
    return order


def _create_order_for_account(
    session: Session,
    *,
    account: VirtualAccount,
    intent: OrderIntent,
    operator: str,
    provenance: dict[str, Any] | None,
) -> Order:
    order = Order(
        account_id=account.id,
        symbol=intent.symbol,
        side=intent.side.value,
        order_type=intent.order_type.value,
        quantity=_amount(intent.quantity),
        price=_amount(intent.price) if intent.price is not None else None,
        status=OrderStatus.CREATED.value,
        filled_quantity=_ZERO,
        reserved_balance=_ZERO,
        reserved_quantity=_ZERO,
        execution_policy_version=EXECUTION_POLICY_VERSION,
    )
    session.add(order)
    session.flush()
    _record_audit(
        session,
        account_id=account.id,
        order=order,
        position=None,
        event_type=PaperTradingAuditEventType.ORDER_CREATED,
        operator=operator,
        provenance={
            **(provenance or {}),
            "operation": "create",
            "side": order.side,
            "order_type": order.order_type,
            "quantity": str(order.quantity),
            "limit_price": str(order.price) if order.price is not None else None,
        },
    )
    if account.status != VirtualAccountStatus.ACTIVE.value:
        _reject_order(
            session, account=account, order=order, operator=operator, reason="account_inactive"
        )
    elif order.order_type == OrderType.LIMIT.value:
        _reserve_limit_resources(session, account=account, order=order, operator=operator)
    return order


def cancel_order(
    session: Session,
    *,
    order_id: UUID,
    operator: str = ORDER_OPERATOR,
) -> Order:
    """Cancel an unfilled order and release only its still-reserved resources."""

    _validate_operator(operator)
    with session.begin():
        order = _locked_order(session, order_id)
        account = _locked_account(session, order.account_id)
        if OrderStatus(order.status) not in {
            OrderStatus.CREATED,
            OrderStatus.SUBMITTED,
            OrderStatus.PARTIALLY_FILLED,
        }:
            raise InvalidOrderLifecycleError(f"Cannot cancel an order in {order.status} state.")
        released_position = _release_order_reservations(session, account=account, order=order)
        order.status = OrderStatus.CANCELLED.value
        _record_audit(
            session,
            account_id=account.id,
            order=order,
            position=None,
            event_type=PaperTradingAuditEventType.ORDER_CANCELLED,
            operator=operator,
            provenance={"operation": "cancel"},
        )
        if released_position is not None:
            _record_position_update(
                session,
                account_id=account.id,
                order=order,
                position=released_position,
                operator=operator,
                operation="position_release",
            )
    return order


def _reserve_limit_resources(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    operator: str,
) -> None:
    if order.side == OrderSide.BUY.value:
        assert order.price is not None
        reservation = _total_cost(order.quantity, order.price)
        if account.available_balance < reservation:
            _reject_order(
                session,
                account=account,
                order=order,
                operator=operator,
                reason="insufficient_available_balance",
            )
            return
        account.available_balance = _amount(account.available_balance - reservation)
        order.reserved_balance = reservation
        return

    position = _locked_active_position(session, account_id=account.id, symbol=order.symbol)
    if position is None or position.available_quantity < order.quantity:
        _reject_order(
            session,
            account=account,
            order=order,
            operator=operator,
            reason="insufficient_available_position_quantity",
        )
        return
    position.available_quantity = _amount(position.available_quantity - order.quantity)
    order.reserved_quantity = order.quantity


def _fill_order(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    snapshot: CapturedMarketSnapshot,
    operator: str,
) -> None:
    price = _amount(snapshot.price)
    quantity = order.quantity
    fee = _fee(quantity, price)
    notional = _notional(quantity, price)

    if order.side == OrderSide.BUY.value:
        outcome = _apply_buy(
            session,
            account=account,
            order=order,
            price=price,
            quantity=quantity,
            fee=fee,
            operator=operator,
        )
    else:
        outcome = _apply_sell(
            session,
            account=account,
            order=order,
            price=price,
            quantity=quantity,
            fee=fee,
            notional=notional,
            operator=operator,
        )
    if outcome is None:
        return

    execution = Execution(
        order_id=order.id,
        price=price,
        quantity=quantity,
        fee=fee,
        timestamp=snapshot.timestamp,
        market_event_id=snapshot.event_id,
        market_sequence=snapshot.sequence,
        execution_policy_version=EXECUTION_POLICY_VERSION,
        market_provenance=snapshot.provenance,
    )
    session.add(execution)
    session.flush()
    ledger_entry = record_trade_ledger_entry(
        session,
        account=account,
        order=order,
        execution=execution,
        realized_pnl=outcome.realized_pnl,
    )
    portfolio_update = apply_trade_ledger_entry(
        session,
        account=account,
        order=order,
        ledger_entry=ledger_entry,
        operator=operator,
    )
    order.filled_quantity = quantity
    order.reserved_balance = _ZERO
    order.reserved_quantity = _ZERO
    order.status = OrderStatus.FILLED.value
    _record_audit(
        session,
        account_id=account.id,
        order=order,
        position=portfolio_update.position,
        event_type=PaperTradingAuditEventType.ORDER_FILLED,
        operator=operator,
        provenance={
            "operation": "fill",
            "execution_id": str(execution.id),
            "market_event_id": str(snapshot.event_id),
            "market_sequence": snapshot.sequence,
            "fill_price": str(price),
            "quantity": str(quantity),
            "fee": str(fee),
            "policy_version": EXECUTION_POLICY_VERSION,
        },
    )
    _record_audit(
        session,
        account_id=account.id,
        order=order,
        position=portfolio_update.position,
        event_type=PaperTradingAuditEventType.TRADE_EXECUTED,
        operator=operator,
        provenance={
            "operation": "trade_executed",
            "execution_id": str(execution.id),
            "market_event_id": str(snapshot.event_id),
            "market_sequence": snapshot.sequence,
            "policy_version": EXECUTION_POLICY_VERSION,
        },
    )
    _record_audit(
        session,
        account_id=account.id,
        order=order,
        position=portfolio_update.position,
        event_type=PaperTradingAuditEventType.TRADE_RECORDED,
        operator=operator,
        provenance={
            "operation": "trade_recorded",
            "execution_id": str(execution.id),
            "trade_ledger_entry_id": str(ledger_entry.id),
            "provenance_hash": ledger_entry.provenance_hash,
        },
    )


def _apply_buy(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    price: Decimal,
    quantity: Decimal,
    fee: Decimal,
    operator: str,
) -> PositionFillOutcome | None:
    total_cost = _total_cost(quantity, price)
    if order.reserved_balance:
        if order.reserved_balance < total_cost or account.balance < total_cost:
            _reject_order(
                session,
                account=account,
                order=order,
                operator=operator,
                reason="reserved_balance_insufficient_for_fill",
            )
            return None
        account.available_balance = _amount(
            account.available_balance + order.reserved_balance - total_cost
        )
    elif account.available_balance < total_cost or account.balance < total_cost:
        _reject_order(
            session,
            account=account,
            order=order,
            operator=operator,
            reason="insufficient_available_balance",
        )
        return None
    else:
        account.available_balance = _amount(account.available_balance - total_cost)
    account.balance = _amount(account.balance - total_cost)

    return PositionFillOutcome(realized_pnl=_ZERO)


def _apply_sell(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    price: Decimal,
    quantity: Decimal,
    fee: Decimal,
    notional: Decimal,
    operator: str,
) -> PositionFillOutcome | None:
    position = _locked_active_position(session, account_id=account.id, symbol=order.symbol)
    if position is None or position.quantity < quantity:
        _reject_order(
            session,
            account=account,
            order=order,
            operator=operator,
            reason="insufficient_position_quantity",
        )
        return None
    if not order.reserved_quantity and position.available_quantity < quantity:
        _reject_order(
            session,
            account=account,
            order=order,
            operator=operator,
            reason="insufficient_available_position_quantity",
        )
        return None

    proceeds = _amount(notional - fee)
    account.balance = _amount(account.balance + proceeds)
    account.available_balance = _amount(account.available_balance + proceeds)
    fill_realized_pnl = _amount(((price - position.average_entry_price) * quantity) - fee)
    return PositionFillOutcome(realized_pnl=fill_realized_pnl)


def _release_order_reservations(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
) -> Position | None:
    released_position: Position | None = None
    if order.reserved_balance:
        account.available_balance = _amount(account.available_balance + order.reserved_balance)
        order.reserved_balance = _ZERO
    if order.reserved_quantity:
        position = _locked_position(session, account_id=account.id, symbol=order.symbol)
        if position is None:
            raise PaperTradingOrderError("Reserved sell order has no position to release.")
        position.available_quantity = _amount(position.available_quantity + order.reserved_quantity)
        order.reserved_quantity = _ZERO
        released_position = position
    return released_position


def _reject_order(
    session: Session,
    *,
    account: VirtualAccount,
    order: Order,
    operator: str,
    reason: str,
) -> None:
    released_position = _release_order_reservations(session, account=account, order=order)
    order.status = OrderStatus.REJECTED.value
    _record_audit(
        session,
        account_id=account.id,
        order=order,
        position=None,
        event_type=PaperTradingAuditEventType.ORDER_REJECTED,
        operator=operator,
        provenance={"operation": "reject", "reason": reason},
    )
    if released_position is not None:
        _record_position_update(
            session,
            account_id=account.id,
            order=order,
            position=released_position,
            operator=operator,
            operation="position_release",
        )


def _locked_account(session: Session, account_id: UUID) -> VirtualAccount:
    account = session.scalar(
        select(VirtualAccount).where(VirtualAccount.id == account_id).with_for_update()
    )
    if account is None:
        raise PaperTradingOrderError("Virtual account does not exist.")
    return account


def _locked_order(session: Session, order_id: UUID) -> Order:
    order = session.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise OrderNotFoundError("Simulated order does not exist.")
    return order


def _locked_position(session: Session, *, account_id: UUID, symbol: str) -> Position | None:
    return session.scalar(
        select(Position)
        .where(Position.account_id == account_id, Position.symbol == symbol)
        .with_for_update()
    )


def _locked_active_position(session: Session, *, account_id: UUID, symbol: str) -> Position | None:
    position = _locked_position(session, account_id=account_id, symbol=symbol)
    if position is None or position.quantity <= _ZERO:
        return None
    return position


def _require_submit_transition(order: Order) -> None:
    current = OrderStatus(order.status)
    if current is OrderStatus.CREATED:
        order.status = OrderStatus.SUBMITTED.value
        return
    if current is OrderStatus.SUBMITTED:
        return
    raise InvalidOrderLifecycleError(f"Cannot submit an order in {current.value} state.")


def _limit_triggered(order: Order, market_price: Decimal) -> bool:
    assert order.price is not None
    if order.side == OrderSide.BUY.value:
        return market_price <= order.price
    return market_price >= order.price


def _record_audit(
    session: Session,
    *,
    account_id: UUID,
    order: Order | None,
    position: Position | None,
    event_type: PaperTradingAuditEventType,
    operator: str,
    provenance: dict[str, object],
) -> None:
    session.add(
        PaperTradingAuditEvent(
            account_id=account_id,
            order_id=order.id if order is not None else None,
            position_id=position.id if position is not None else None,
            event_type=event_type.value,
            operator=operator.strip(),
            event_provenance=provenance,
        )
    )


def _record_position_update(
    session: Session,
    *,
    account_id: UUID,
    order: Order,
    position: Position,
    operator: str,
    operation: str,
) -> None:
    _record_audit(
        session,
        account_id=account_id,
        order=order,
        position=position,
        event_type=PaperTradingAuditEventType.POSITION_UPDATED,
        operator=operator,
        provenance={
            "operation": operation,
            "symbol": position.symbol,
            "quantity": str(position.quantity),
            "available_quantity": str(position.available_quantity),
            "average_entry_price": str(position.average_entry_price),
            "mark_price": str(position.mark_price),
            "realized_pnl": str(position.realized_pnl),
            "unrealized_pnl": str(position.unrealized_pnl),
        },
    )


def _validate_operator(operator: str) -> None:
    if not operator.strip():
        raise PaperTradingOrderError("Paper trading operator is required.")


def _amount(value: Decimal) -> Decimal:
    return value.quantize(_DECIMAL_SCALE, rounding=ROUND_HALF_UP)


def _notional(quantity: Decimal, price: Decimal) -> Decimal:
    return _amount(quantity * price)


def _fee(quantity: Decimal, price: Decimal) -> Decimal:
    return _amount(_notional(quantity, price) * FEE_RATE)


def _total_cost(quantity: Decimal, price: Decimal) -> Decimal:
    return _amount(_notional(quantity, price) + _fee(quantity, price))
