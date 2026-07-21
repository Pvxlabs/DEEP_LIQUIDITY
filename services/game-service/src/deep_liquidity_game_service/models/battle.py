from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from deep_liquidity_backend.database import Base


class BattleStateStatus(str, Enum):
    INITIALIZING = "INITIALIZING"
    ACTIVE = "ACTIVE"
    FINISHED = "FINISHED"


class PlayerActionType(str, Enum):
    ASCEND = "ASCEND"
    DESCEND = "DESCEND"
    EXFIL = "EXFIL"
    PROTOCOL = "PROTOCOL"


class BattleState(Base):
    __tablename__ = "battle_states"
    __table_args__ = (
        UniqueConstraint("session_id", name="uq_battle_states_session_id"),
        CheckConstraint(
            "state IN ('INITIALIZING', 'ACTIVE', 'FINISHED')",
            name="ck_battle_states_state",
        ),
        CheckConstraint("player_hp >= 0", name="ck_battle_states_player_hp_nonnegative"),
        CheckConstraint("boss_hp >= 0", name="ck_battle_states_boss_hp_nonnegative"),
        CheckConstraint("revision >= 1", name="ck_battle_states_revision_positive"),
    )

    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    player_hp: Mapped[int] = mapped_column(Integer, nullable=False)
    boss_hp: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )


@Base.registry.mapped
class PlayerAction:
    """Immutable, server-recorded player intent ordered by battle-state revision."""

    __tablename__ = "player_actions"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_player_actions_event_id"),
        UniqueConstraint(
            "session_id",
            "state_revision",
            name="uq_player_actions_session_state_revision",
        ),
        CheckConstraint(
            "action_type IN ('ASCEND', 'DESCEND', 'EXFIL', 'PROTOCOL')",
            name="ck_player_actions_action_type",
        ),
        CheckConstraint("state_revision >= 1", name="ck_player_actions_revision_positive"),
        CheckConstraint(
            "(accepted AND rejected_reason IS NULL) OR "
            "(NOT accepted AND rejected_reason IS NOT NULL)",
            name="ck_player_actions_acceptance_reason",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid4
    )
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(16), nullable=False)
    accepted: Mapped[bool] = mapped_column(nullable=False, default=True)
    rejected_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    state_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
