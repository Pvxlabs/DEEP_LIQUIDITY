from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from deep_liquidity_backend.trusted_context import (
    TrustedContextError,
    issue_trusted_internal_context,
    issue_trusted_request_context,
    verify_trusted_internal_context,
    verify_trusted_request_context,
)

SIGNING_KEY = "trusted-context-test-key-with-at-least-thirty-two-characters"
NOW = datetime(2026, 7, 21, 12, 0, tzinfo=UTC)


def test_signed_context_binds_identity_request_and_target_service() -> None:
    user_id = uuid4()
    request_id = uuid4()
    envelope = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=user_id,
        request_id=request_id,
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )

    context = verify_trusted_request_context(
        envelope,
        signing_key=SIGNING_KEY,
        expected_service_context="game-service",
        now=NOW + timedelta(seconds=1),
    )

    assert context.user_id == user_id
    assert context.request_id == request_id
    assert context.service_context == "game-service"


@pytest.mark.parametrize(
    ("expected_service_context", "verification_time"),
    [
        ("ranking-service", NOW),
        ("game-service", NOW + timedelta(seconds=60)),
    ],
)
def test_signed_context_rejects_wrong_target_or_expiry(
    expected_service_context: str,
    verification_time: datetime,
) -> None:
    envelope = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=uuid4(),
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )

    with pytest.raises(TrustedContextError):
        verify_trusted_request_context(
            envelope,
            signing_key=SIGNING_KEY,
            expected_service_context=expected_service_context,
            now=verification_time,
        )


def test_signed_context_rejects_tampering() -> None:
    envelope = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=uuid4(),
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )

    with pytest.raises(TrustedContextError):
        verify_trusted_request_context(
            f"{envelope}x",
            signing_key=SIGNING_KEY,
            expected_service_context="game-service",
            now=NOW,
        )


def test_signed_internal_context_binds_caller_request_and_target_service() -> None:
    request_id = uuid4()
    envelope = issue_trusted_internal_context(
        signing_key=SIGNING_KEY,
        caller="tick-scheduler",
        request_id=request_id,
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )

    context = verify_trusted_internal_context(
        envelope,
        signing_key=SIGNING_KEY,
        expected_service_context="game-service",
        now=NOW + timedelta(seconds=1),
    )

    assert context.caller == "tick-scheduler"
    assert context.request_id == request_id
    assert context.service_context == "game-service"


def test_signed_user_and_internal_contexts_cannot_be_cross_replayed() -> None:
    user_envelope = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=uuid4(),
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )
    internal_envelope = issue_trusted_internal_context(
        signing_key=SIGNING_KEY,
        caller="tick-scheduler",
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
        now=NOW,
    )

    with pytest.raises(TrustedContextError):
        verify_trusted_internal_context(
            user_envelope,
            signing_key=SIGNING_KEY,
            expected_service_context="game-service",
            now=NOW,
        )

    with pytest.raises(TrustedContextError):
        verify_trusted_request_context(
            internal_envelope,
            signing_key=SIGNING_KEY,
            expected_service_context="game-service",
            now=NOW,
        )
