"""Reusable checks for versioned shared-contract boundaries."""

from __future__ import annotations

from typing import Any


class ContractVerificationError(AssertionError):
    """Raised when a value cannot satisfy a declared shared contract."""


def assert_protocol_implementation(
    implementation: object,
    protocol: type[Any],
    *,
    contract_name: str,
) -> None:
    """Assert a runtime-checkable protocol without binding to an implementation type."""

    try:
        compliant = isinstance(implementation, protocol)
    except TypeError as error:
        raise ContractVerificationError(
            f"{contract_name} must be runtime-checkable before protocol verification."
        ) from error
    if not compliant:
        raise ContractVerificationError(
            f"{type(implementation).__name__} does not satisfy {contract_name}."
        )


def assert_model_contract(value: object, model_type: type[Any], *, contract_name: str) -> None:
    """Assert that an output is a validated instance of its expected contract model."""

    if not isinstance(value, model_type):
        raise ContractVerificationError(
            f"{type(value).__name__} does not satisfy {contract_name}."
        )
