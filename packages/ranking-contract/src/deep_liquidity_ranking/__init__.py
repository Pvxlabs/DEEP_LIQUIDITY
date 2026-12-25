"""Deterministic ranking aggregation contracts for SNIPED."""

from .aggregation import RankingAggregationError, aggregate_ranking
from .contracts import (
    GameResultType,
    RankingComputation,
    RankingContract,
    RankingEntry,
    RankingPeriod,
    RankingPeriodKind,
    RankingRules,
    VerifiedSessionScore,
)

__all__ = [
    "GameResultType",
    "RankingAggregationError",
    "RankingComputation",
    "RankingContract",
    "RankingEntry",
    "RankingPeriod",
    "RankingPeriodKind",
    "RankingRules",
    "VerifiedSessionScore",
    "aggregate_ranking",
]
