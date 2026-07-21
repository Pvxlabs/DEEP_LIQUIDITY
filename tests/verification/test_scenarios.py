from .scenarios import CROSS_DOMAIN_REGRESSION_SCENARIOS, PAPER_TRADING_TO_PNL, USER_IDENTITY_TO_RANKING


def test_cross_domain_scenarios_cover_canonical_user_and_trading_flows() -> None:
    assert len(CROSS_DOMAIN_REGRESSION_SCENARIOS) == 2
    assert USER_IDENTITY_TO_RANKING.flow == (
        "Registration",
        "Authentication",
        "Game Session",
        "Score",
        "Achievement",
        "Ranking",
    )
    assert PAPER_TRADING_TO_PNL.flow == (
        "Account",
        "Order",
        "Execution",
        "Trade Ledger",
        "Portfolio",
        "PNL",
    )
