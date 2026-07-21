"""Named cross-domain regression paths and their authoritative owners."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RegressionScenario:
    name: str
    flow: tuple[str, ...]
    verification_focus: tuple[str, ...]
    owner_commands: tuple[str, ...]


USER_IDENTITY_TO_RANKING = RegressionScenario(
    name="user_identity_to_ranking",
    flow=(
        "Registration",
        "Authentication",
        "Game Session",
        "Score",
        "Achievement",
        "Ranking",
    ),
    verification_focus=(
        "server-owned identity and session context",
        "immutable result and score provenance",
        "idempotent achievement unlock",
        "ranking input digest and deterministic aggregation",
    ),
    owner_commands=(
        "services/auth-service: uv run pytest",
        "services/game-service: uv run pytest",
        "packages/ranking-contract: uv run pytest",
        "services/ranking-service: uv run pytest",
    ),
)

PAPER_TRADING_TO_PNL = RegressionScenario(
    name="paper_trading_to_pnl",
    flow=(
        "Account",
        "Order",
        "Execution",
        "Trade Ledger",
        "Portfolio",
        "PNL",
    ),
    verification_focus=(
        "server-created account balances",
        "order lifecycle and immutable execution provenance",
        "one ledger entry per execution",
        "deterministic position replay and PNL snapshots",
    ),
    owner_commands=(
        "packages/market-provider: uv run pytest",
        "services/paper-trading-service: uv run pytest",
    ),
)

CROSS_DOMAIN_REGRESSION_SCENARIOS = (
    USER_IDENTITY_TO_RANKING,
    PAPER_TRADING_TO_PNL,
)
