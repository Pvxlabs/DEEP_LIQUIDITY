from __future__ import annotations

from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from deep_liquidity_market import MarketDataStatus, MarketEvent, MarketEventKind, Ticker
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select

from ..context import TrustedUserContext, require_trusted_user_context
from ..models import Order, OrderSide, OrderType, Position, VirtualAccount
from ..schemas.api import (
    PaperOrderResponse,
    PortfolioResponse,
    PositionResponse,
    TradeHistoryPageResponse,
    TradeLedgerEntryResponse,
    VirtualAccountResponse,
)
from ..schemas.orders import OrderIntent
from ..services.accounts import (
    VirtualAccountAlreadyExistsError,
    VirtualAccountNotFoundError,
    create_virtual_account,
)
from ..services.orders import (
    InvalidOrderLifecycleError,
    MarketSnapshotRejectedError,
    OrderNotFoundError,
    PaperTradingOrderError,
    cancel_order,
    create_order,
    place_market_order,
)
from ..services.trades import (
    InternalTradeHistoryContext,
    InvalidTradeHistoryCursorError,
    InvalidTradeHistoryQueryError,
    TradeHistoryCursor,
    list_trade_history,
)

# ADR-0004: Paper trading routes live under /api/v1/paper-trading and never use
# the reserved live-execution /api/v1/trading namespace.
router = APIRouter(prefix="/api/v1/paper-trading", tags=["paper-trading"])
_ZERO = Decimal("0")


def _account_to_response(account: VirtualAccount) -> VirtualAccountResponse:
    return VirtualAccountResponse(
        id=account.id,
        user_id=account.user_id,
        currency=account.currency,
        balance=account.balance,
        available_balance=account.available_balance,
        status=account.status,
        created_at=account.created_at,
        updated_at=account.updated_at,
    )


def _order_to_response(order: Order) -> PaperOrderResponse:
    return PaperOrderResponse(
        id=order.id,
        account_id=order.account_id,
        symbol=order.symbol,
        side=order.side,
        order_type=order.order_type,
        quantity=order.quantity,
        price=order.price,
        status=order.status,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _position_to_response(position: Position) -> PositionResponse:
    return PositionResponse(
        id=position.id,
        account_id=position.account_id,
        symbol=position.symbol,
        quantity=position.quantity,
        average_entry_price=position.average_entry_price,
        realized_pnl=position.realized_pnl,
        unrealized_pnl=position.unrealized_pnl,
        updated_at=position.updated_at,
    )


def _require_user_account(session, user_id: UUID) -> VirtualAccount:
    account = session.scalar(select(VirtualAccount).where(VirtualAccount.user_id == user_id))
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Virtual account does not exist. Initialize one via POST /api/v1/paper-trading/account.",
        )
    return account


def _capture_market_ticker_event(
    request: Request,
    *,
    symbol: str,
    request_id: UUID,
) -> MarketEvent[Ticker]:
    market_provider = getattr(request.app.state, "market_provider", None)
    get_ticker = getattr(market_provider, "get_ticker", None)
    if not callable(get_ticker):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live market provider is not configured for market order simulation.",
        )
    read = get_ticker(symbol)
    ticker = getattr(read, "data", None)
    read_status = getattr(read, "status", None)
    if not isinstance(ticker, Ticker) or read_status is not MarketDataStatus.FRESH:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No fresh market ticker snapshot available for {symbol}.",
        )
    sequence = max(1, int(ticker.timestamp.timestamp()))
    return MarketEvent[Ticker](
        event_id=uuid5(
            NAMESPACE_URL,
            f"paper-trading:ticker:{ticker.symbol}:{request_id}:{ticker.timestamp.isoformat()}",
        ),
        kind=MarketEventKind.TICKER,
        sequence=sequence,
        timestamp=ticker.timestamp,
        payload=ticker,
    )


@router.post("/account", response_model=VirtualAccountResponse, status_code=status.HTTP_201_CREATED)
def initialize_account(
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> VirtualAccountResponse:
    with request.app.state.database.session() as session:
        try:
            account = create_virtual_account(
                session,
                user_id=user.user_id,
                provenance={"request_id": str(user.request_id), "source": "public_api"},
            )
        except VirtualAccountAlreadyExistsError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
        return _account_to_response(account)


@router.get("/account", response_model=VirtualAccountResponse)
def get_account(
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> VirtualAccountResponse:
    with request.app.state.database.session() as session:
        account = _require_user_account(session, user.user_id)
        return _account_to_response(account)


@router.post("/orders", response_model=PaperOrderResponse, status_code=status.HTTP_201_CREATED)
def submit_paper_order(
    intent: OrderIntent,
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> PaperOrderResponse:
    with request.app.state.database.session() as lookup_session:
        account = _require_user_account(lookup_session, user.user_id)
        account_id = account.id

    provenance = {"request_id": str(user.request_id), "source": "public_api"}
    with request.app.state.database.session() as session:
        try:
            if intent.order_type is OrderType.MARKET:
                market_event = _capture_market_ticker_event(
                    request,
                    symbol=intent.symbol,
                    request_id=user.request_id,
                )
                order = place_market_order(
                    session,
                    account_id=account_id,
                    intent=intent,
                    market_event=market_event,
                    provenance=provenance,
                )
            else:
                order = create_order(
                    session,
                    account_id=account_id,
                    intent=intent,
                    provenance=provenance,
                )
        except VirtualAccountNotFoundError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from None
        except (MarketSnapshotRejectedError, PaperTradingOrderError) as error:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
        return _order_to_response(order)


@router.get("/orders", response_model=list[PaperOrderResponse])
def list_paper_orders(
    request: Request,
    symbol: str | None = Query(default=None),
    order_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> list[PaperOrderResponse]:
    with request.app.state.database.session() as session:
        account = _require_user_account(session, user.user_id)
        stmt = select(Order).where(Order.account_id == account.id)
        if symbol is not None:
            stmt = stmt.where(Order.symbol == symbol.strip().upper())
        if order_status is not None:
            stmt = stmt.where(Order.status == order_status.strip().upper())
        rows = session.scalars(stmt.order_by(desc(Order.created_at)).limit(limit)).all()
        return [_order_to_response(row) for row in rows]


@router.post("/orders/{order_id}/cancel", response_model=PaperOrderResponse)
def cancel_paper_order(
    order_id: UUID,
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> PaperOrderResponse:
    with request.app.state.database.session() as lookup_session:
        account = _require_user_account(lookup_session, user.user_id)
        owned_order = lookup_session.scalar(
            select(Order.id).where(Order.id == order_id, Order.account_id == account.id)
        )
        if owned_order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Simulated order does not exist.",
            )

    with request.app.state.database.session() as session:
        try:
            order = cancel_order(session, order_id=order_id)
        except OrderNotFoundError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from None
        except InvalidOrderLifecycleError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
        return _order_to_response(order)


@router.get("/positions", response_model=list[PositionResponse])
def list_positions(
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> list[PositionResponse]:
    with request.app.state.database.session() as session:
        account = _require_user_account(session, user.user_id)
        rows = session.scalars(
            select(Position)
            .where(Position.account_id == account.id)
            .order_by(Position.symbol)
        ).all()
        return [_position_to_response(row) for row in rows]


@router.get("/portfolio", response_model=PortfolioResponse)
def get_portfolio(
    request: Request,
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> PortfolioResponse:
    with request.app.state.database.session() as session:
        account = _require_user_account(session, user.user_id)
        positions = session.scalars(
            select(Position)
            .where(Position.account_id == account.id)
            .order_by(Position.symbol)
        ).all()
        total_realized = sum((p.realized_pnl for p in positions), _ZERO)
        total_unrealized = sum((p.unrealized_pnl for p in positions), _ZERO)
        position_value = sum(
            (p.quantity * p.average_entry_price + p.unrealized_pnl for p in positions),
            _ZERO,
        )
        equity = account.balance + position_value
        return PortfolioResponse(
            account=_account_to_response(account),
            positions=[_position_to_response(p) for p in positions],
            total_realized_pnl=total_realized,
            total_unrealized_pnl=total_unrealized,
            equity=equity,
        )


@router.get("/trades", response_model=TradeHistoryPageResponse)
def list_trades(
    request: Request,
    symbol: str | None = Query(default=None),
    side: OrderSide | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    user: TrustedUserContext = Depends(require_trusted_user_context),
) -> TradeHistoryPageResponse:
    with request.app.state.database.session() as session:
        account = _require_user_account(session, user.user_id)
        decoded_cursor: TradeHistoryCursor | None = None
        if cursor is not None:
            try:
                decoded_cursor = TradeHistoryCursor.decode(cursor)
            except InvalidTradeHistoryCursorError as error:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
                ) from None
        try:
            page = list_trade_history(
                session,
                context=InternalTradeHistoryContext(
                    account_id=account.id,
                    consumer=f"public-api:{user.request_id}",
                ),
                symbol=symbol.strip().upper() if symbol is not None else None,
                side=side,
                cursor=decoded_cursor,
                limit=limit,
            )
        except InvalidTradeHistoryQueryError as error:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
        return TradeHistoryPageResponse(
            entries=[
                TradeLedgerEntryResponse(
                    id=entry.id,
                    account_id=entry.account_id,
                    order_id=entry.order_id,
                    execution_id=entry.execution_id,
                    symbol=entry.symbol,
                    side=entry.side,
                    quantity=entry.quantity,
                    price=entry.price,
                    fee=entry.fee,
                    realized_pnl=entry.realized_pnl,
                    timestamp=entry.timestamp,
                )
                for entry in page.entries
            ],
            next_cursor=page.next_cursor,
        )
