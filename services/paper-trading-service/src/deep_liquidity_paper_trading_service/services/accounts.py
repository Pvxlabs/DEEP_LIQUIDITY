from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    INITIAL_VIRTUAL_BALANCE,
    VIRTUAL_ACCOUNT_CURRENCY,
    VirtualAccount,
    VirtualAccountAuditEvent,
    VirtualAccountAuditEventType,
    VirtualAccountStatus,
)

ACCOUNT_CREATION_OPERATOR = "paper-trading-service:account-initialization"


class VirtualAccountLifecycleError(ValueError):
    """Raised when a server-side virtual account state change is invalid."""


class VirtualAccountAlreadyExistsError(VirtualAccountLifecycleError):
    """Raised when a user already owns the single v1 virtual account."""


class VirtualAccountNotFoundError(VirtualAccountLifecycleError):
    """Raised when a server-side operation references no virtual account."""


def create_virtual_account(
    session: Session,
    *,
    user_id: UUID,
    operator: str = ACCOUNT_CREATION_OPERATOR,
    provenance: dict[str, Any] | None = None,
) -> VirtualAccount:
    """Initialize one simulated account and immutable creation audit atomically."""

    _validate_operator(operator)
    try:
        with session.begin():
            existing = session.scalar(
                select(VirtualAccount.id).where(VirtualAccount.user_id == user_id).with_for_update()
            )
            if existing is not None:
                raise VirtualAccountAlreadyExistsError("User already has a virtual account.")

            account = VirtualAccount(
                user_id=user_id,
                currency=VIRTUAL_ACCOUNT_CURRENCY,
                balance=INITIAL_VIRTUAL_BALANCE,
                available_balance=INITIAL_VIRTUAL_BALANCE,
                status=VirtualAccountStatus.ACTIVE.value,
            )
            session.add(account)
            session.flush()
            session.add(
                VirtualAccountAuditEvent(
                    account_id=account.id,
                    user_id=user_id,
                    event_type=VirtualAccountAuditEventType.VIRTUAL_ACCOUNT_CREATED.value,
                    operator=operator.strip(),
                    event_provenance={**(provenance or {}), "operation": "create"},
                )
            )
            session.flush()
        return account
    except IntegrityError as error:
        raise VirtualAccountAlreadyExistsError("User already has a virtual account.") from error


def transition_virtual_account(
    session: Session,
    *,
    account_id: UUID,
    target_status: VirtualAccountStatus | str,
) -> VirtualAccount:
    """Apply a validated, server-side lifecycle transition without balance mutation."""

    try:
        target = VirtualAccountStatus(target_status)
    except ValueError:
        raise VirtualAccountLifecycleError("Virtual account target status is invalid.") from None

    with session.begin():
        account = session.scalar(
            select(VirtualAccount).where(VirtualAccount.id == account_id).with_for_update()
        )
        if account is None:
            raise VirtualAccountNotFoundError("Virtual account does not exist.")
        current = VirtualAccountStatus(account.status)
        if target not in _ALLOWED_TRANSITIONS[current]:
            raise VirtualAccountLifecycleError(
                f"Cannot transition virtual account from {current.value} to {target.value}."
            )
        account.status = target.value
    return account


def _validate_operator(operator: str) -> None:
    if not operator.strip():
        raise VirtualAccountLifecycleError("Virtual account operator is required.")


_ALLOWED_TRANSITIONS: dict[VirtualAccountStatus, set[VirtualAccountStatus]] = {
    VirtualAccountStatus.ACTIVE: {VirtualAccountStatus.LOCKED, VirtualAccountStatus.CLOSED},
    VirtualAccountStatus.LOCKED: {VirtualAccountStatus.ACTIVE, VirtualAccountStatus.CLOSED},
    VirtualAccountStatus.CLOSED: set(),
}
