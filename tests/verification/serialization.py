"""Canonical serialization for deterministic verification digests."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from hashlib import sha256
import json
from math import isfinite
from typing import Any, Mapping
from uuid import UUID


class CanonicalSerializationError(ValueError):
    """Raised when a verification input cannot be represented deterministically."""


def canonical_json(value: Any) -> str:
    """Return a stable JSON representation for immutable event and state values."""

    return json.dumps(_canonical_value(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value: Any) -> str:
    """Return the SHA-256 digest of a canonical verification value."""

    return sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _canonical_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise CanonicalSerializationError("floating point values must be finite")
        return {"__type__": "float", "value": repr(value)}
    if isinstance(value, Decimal):
        return {"__type__": "decimal", "value": format(value, "f")}
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise CanonicalSerializationError("datetimes must include a UTC offset")
        return {"__type__": "datetime", "value": value.astimezone(UTC).isoformat()}
    if isinstance(value, UUID):
        return {"__type__": "uuid", "value": str(value)}
    if isinstance(value, Enum):
        return {"__type__": "enum", "value": _canonical_value(value.value)}
    if isinstance(value, Mapping):
        canonical_mapping: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalSerializationError("mapping keys must be strings")
            canonical_mapping[key] = _canonical_value(item)
        return canonical_mapping
    if isinstance(value, (tuple, list)):
        return [_canonical_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        canonical_items = [_canonical_value(item) for item in value]
        return sorted(
            canonical_items,
            key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":")),
        )
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _canonical_value(getattr(value, field.name))
            for field in fields(value)
        }
    raise CanonicalSerializationError(f"unsupported canonical value type: {type(value).__name__}")
