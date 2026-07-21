"""Typed failures exposed by future exchange adapter implementations."""

from __future__ import annotations

from enum import StrEnum


class ExchangeErrorCode(StrEnum):
    ORDER_REJECTED = "ORDER_REJECTED"
    EXCHANGE_UNAVAILABLE = "EXCHANGE_UNAVAILABLE"
    RATE_LIMITED = "RATE_LIMITED"
    INVALID_REQUEST = "INVALID_REQUEST"
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"


class ExchangeAdapterError(RuntimeError):
    """Base typed failure for adapter callers to map without venue-specific parsing."""

    code: ExchangeErrorCode
    retryable: bool

    def __init__(self, message: str) -> None:
        super().__init__(message)


class OrderRejected(ExchangeAdapterError):
    code = ExchangeErrorCode.ORDER_REJECTED
    retryable = False


class ExchangeUnavailable(ExchangeAdapterError):
    code = ExchangeErrorCode.EXCHANGE_UNAVAILABLE
    retryable = True


class RateLimited(ExchangeAdapterError):
    code = ExchangeErrorCode.RATE_LIMITED
    retryable = True


class InvalidRequest(ExchangeAdapterError):
    code = ExchangeErrorCode.INVALID_REQUEST
    retryable = False


class AuthenticationFailed(ExchangeAdapterError):
    code = ExchangeErrorCode.AUTHENTICATION_FAILED
    retryable = False
