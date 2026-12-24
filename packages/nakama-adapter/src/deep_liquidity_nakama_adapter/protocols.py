from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from .contracts import (
    DeliveryReceipt,
    MatchSessionBinding,
    NakamaIdentityBinding,
    NakamaSessionGrant,
    PresenceSnapshot,
    PresenceState,
    RealtimeEnvelope,
    TickScheduleSignal,
)


@runtime_checkable
class NakamaSessionBroker(Protocol):
    """ADR-0005 Identity boundary: broker separately scoped Nakama sessions from DEEP Auth."""

    def exchange_session(
        self,
        deep_user_id: UUID,
        *,
        deep_session_id: UUID,
        request_id: UUID,
    ) -> NakamaSessionGrant: ...

    def resolve_binding(self, deep_user_id: UUID) -> NakamaIdentityBinding | None: ...

    def revoke_deep_session(self, deep_user_id: UUID, *, deep_session_id: UUID) -> int: ...


@runtime_checkable
class NakamaRealtimeAdapter(Protocol):
    """ADR-0005 Realtime boundary: transport-only projection fanout with revision ordering."""

    def publish_projection(
        self,
        binding: MatchSessionBinding,
        envelope: RealtimeEnvelope,
    ) -> DeliveryReceipt: ...


@runtime_checkable
class NakamaMatchAdapter(Protocol):
    """ADR-0005 Match boundary: room binding and non-authoritative tick scheduling signals."""

    def bind_match(self, deep_session_id: UUID, *, room_label: str) -> MatchSessionBinding: ...

    def get_binding(self, deep_session_id: UUID) -> MatchSessionBinding | None: ...

    def emit_tick_signal(
        self,
        match_id: str,
        *,
        signal_sequence: int,
        emitted_at: datetime | None = None,
    ) -> TickScheduleSignal: ...

    def unbind_match(self, deep_session_id: UUID) -> None: ...


@runtime_checkable
class NakamaPresenceAdapter(Protocol):
    """ADR-0005 Presence boundary: connection presence tracking isolated from DEEP tables."""

    def record_presence(
        self,
        binding: MatchSessionBinding,
        *,
        deep_user_id: UUID,
        state: PresenceState,
    ) -> PresenceSnapshot: ...

    def list_room_presence(self, match_id: str) -> tuple[PresenceSnapshot, ...]: ...
