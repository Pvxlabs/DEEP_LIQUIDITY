from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

TRUSTED_CONTEXT_HEADER = "X-Deep-Liquidity-Trusted-Context"
TRUSTED_INTERNAL_CONTEXT_HEADER = "X-Deep-Liquidity-Internal-Context"
TRUSTED_CONTEXT_ISSUER = "deep-liquidity-api-gateway"
TRUSTED_INTERNAL_CONTEXT_ISSUER = "deep-liquidity-internal"
_CONTEXT_VERSION = "v1"
_USER_CONTEXT_TYPE = "user"
_INTERNAL_CONTEXT_TYPE = "internal"


class TrustedContextError(ValueError):
    """Raised when a gateway-issued or internal context envelope cannot be trusted."""


@dataclass(frozen=True)
class TrustedRequestContext:
    user_id: UUID
    request_id: UUID
    service_context: str


@dataclass(frozen=True)
class TrustedInternalRequestContext:
    caller: str
    request_id: UUID
    service_context: str


def issue_trusted_request_context(
    *,
    signing_key: str,
    user_id: UUID,
    request_id: UUID,
    service_context: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> str:
    """Create a short-lived, target-bound HMAC envelope for one service request."""

    if not service_context.strip():
        raise ValueError("service_context must be non-empty.")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    issued_at = _utc_now(now)
    payload = {
        "aud": service_context,
        "exp": int((issued_at + timedelta(seconds=ttl_seconds)).timestamp()),
        "iat": int(issued_at.timestamp()),
        "iss": TRUSTED_CONTEXT_ISSUER,
        "rid": str(request_id),
        "sub": str(user_id),
        "typ": _USER_CONTEXT_TYPE,
    }
    encoded_payload = _encode_payload(payload)
    signature = _sign(signing_key, encoded_payload)
    return f"{_CONTEXT_VERSION}.{encoded_payload}.{signature}"


def verify_trusted_request_context(
    envelope: str | None,
    *,
    signing_key: str | None,
    expected_service_context: str,
    now: datetime | None = None,
) -> TrustedRequestContext:
    """Validate gateway provenance, expiry, and target service before use."""

    payload = _verify_signed_payload(
        envelope,
        signing_key=signing_key,
        expected_issuer=TRUSTED_CONTEXT_ISSUER,
        expected_service_context=expected_service_context,
        now=now,
    )
    try:
        context_type = payload.get("typ")
        if context_type not in {None, _USER_CONTEXT_TYPE}:
            raise ValueError
        return TrustedRequestContext(
            user_id=UUID(str(payload["sub"])),
            request_id=UUID(str(payload["rid"])),
            service_context=str(payload["aud"]),
        )
    except (KeyError, TypeError, ValueError):
        raise TrustedContextError("Trusted request context is invalid.") from None


def issue_trusted_internal_context(
    *,
    signing_key: str,
    caller: str,
    request_id: UUID,
    service_context: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> str:
    """Create a short-lived, target-bound HMAC envelope for an internal service call."""

    normalized_caller = caller.strip()
    if not normalized_caller:
        raise ValueError("caller must be non-empty.")
    if not service_context.strip():
        raise ValueError("service_context must be non-empty.")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    issued_at = _utc_now(now)
    payload = {
        "aud": service_context,
        "caller": normalized_caller,
        "exp": int((issued_at + timedelta(seconds=ttl_seconds)).timestamp()),
        "iat": int(issued_at.timestamp()),
        "iss": TRUSTED_INTERNAL_CONTEXT_ISSUER,
        "rid": str(request_id),
        "typ": _INTERNAL_CONTEXT_TYPE,
    }
    encoded_payload = _encode_payload(payload)
    signature = _sign(signing_key, encoded_payload)
    return f"{_CONTEXT_VERSION}.{encoded_payload}.{signature}"


def verify_trusted_internal_context(
    envelope: str | None,
    *,
    signing_key: str | None,
    expected_service_context: str,
    now: datetime | None = None,
) -> TrustedInternalRequestContext:
    """Validate internal caller provenance, expiry, and target service before use."""

    payload = _verify_signed_payload(
        envelope,
        signing_key=signing_key,
        expected_issuer=TRUSTED_INTERNAL_CONTEXT_ISSUER,
        expected_service_context=expected_service_context,
        now=now,
    )
    try:
        if payload.get("typ") != _INTERNAL_CONTEXT_TYPE:
            raise ValueError
        caller = str(payload["caller"]).strip()
        if not caller:
            raise ValueError
        return TrustedInternalRequestContext(
            caller=caller,
            request_id=UUID(str(payload["rid"])),
            service_context=str(payload["aud"]),
        )
    except (KeyError, TypeError, ValueError):
        raise TrustedContextError("Trusted internal context is invalid.") from None


def _verify_signed_payload(
    envelope: str | None,
    *,
    signing_key: str | None,
    expected_issuer: str,
    expected_service_context: str,
    now: datetime | None = None,
) -> dict[str, object]:
    if envelope is None or signing_key is None:
        raise TrustedContextError("Trusted request context is required.")
    try:
        version, encoded_payload, signature = envelope.split(".")
    except ValueError:
        raise TrustedContextError("Trusted request context is invalid.") from None
    if version != _CONTEXT_VERSION or not hmac.compare_digest(
        signature, _sign(signing_key, encoded_payload)
    ):
        raise TrustedContextError("Trusted request context is invalid.")
    try:
        payload = json.loads(_decode_payload(encoded_payload))
        if not isinstance(payload, dict):
            raise ValueError
        expires_at = int(payload["exp"])
        issued_at = int(payload["iat"])
        now_timestamp = int(_utc_now(now).timestamp())
        if (
            payload["iss"] != expected_issuer
            or payload["aud"] != expected_service_context
            or issued_at > now_timestamp
            or expires_at <= now_timestamp
        ):
            raise ValueError
        return payload
    except (binascii.Error, KeyError, TypeError, UnicodeDecodeError, ValueError):
        raise TrustedContextError("Trusted request context is invalid.") from None


def _encode_payload(payload: dict[str, object]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("ascii")
    return _b64encode(serialized)


def _decode_payload(value: str) -> str:
    return _b64decode(value).decode("ascii")


def _sign(signing_key: str, encoded_payload: str) -> str:
    digest = hmac.new(
        signing_key.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256
    ).digest()
    return _b64encode(digest)


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.b64decode(value + padding, altchars=b"-_", validate=True)


def _utc_now(value: datetime | None) -> datetime:
    return (value or datetime.now(UTC)).astimezone(UTC)
