"""Deterministic aggregation of verified Score Engine session outputs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from hashlib import sha256
import json

from .contracts import (
    RankingComputation,
    RankingEntry,
    RankingPeriod,
    RankingRules,
    VerifiedSessionScore,
)


class RankingAggregationError(ValueError):
    """Raised when an input cannot contribute to a deterministic ranking."""


def aggregate_ranking(
    contributions: Iterable[VerifiedSessionScore],
    *,
    period: RankingPeriod,
    score_engine_version: str,
    rules: RankingRules | None = None,
) -> RankingComputation:
    """Aggregate one verified score-engine version into one UTC ranking period."""

    active_rules = rules or RankingRules()
    contribution_list = tuple(contributions)
    _validate_contributions(
        contribution_list,
        period=period,
        score_engine_version=score_engine_version,
    )

    entries = _eligible_entries(contribution_list, minimum_sessions=active_rules.minimum_completed_sessions)
    return RankingComputation(
        period=period,
        rule_version=active_rules.version,
        score_engine_version=score_engine_version,
        source_digest=_source_digest(contribution_list),
        input_session_count=len(contribution_list),
        entries=entries,
    )


def _validate_contributions(
    contributions: tuple[VerifiedSessionScore, ...],
    *,
    period: RankingPeriod,
    score_engine_version: str,
) -> None:
    if not score_engine_version.strip():
        raise RankingAggregationError("score_engine_version must be non-empty")

    seen_session_ids = set()
    seen_result_event_ids = set()
    for contribution in contributions:
        if contribution.score_engine_version != score_engine_version:
            raise RankingAggregationError("all contributions must use the requested score engine version")
        if not period.contains(contribution.membership_timestamp):
            raise RankingAggregationError("contribution is outside the requested ranking period")
        if contribution.session_id in seen_session_ids:
            raise RankingAggregationError("duplicate game session contribution")
        if contribution.result_event_id in seen_result_event_ids:
            raise RankingAggregationError("duplicate terminal result event contribution")
        seen_session_ids.add(contribution.session_id)
        seen_result_event_ids.add(contribution.result_event_id)


def _eligible_entries(
    contributions: tuple[VerifiedSessionScore, ...],
    *,
    minimum_sessions: int,
) -> tuple[RankingEntry, ...]:
    grouped: dict[object, list[VerifiedSessionScore]] = defaultdict(list)
    for contribution in contributions:
        grouped[contribution.user_id].append(contribution)

    aggregate_rows: list[tuple[object, Decimal, Decimal, int]] = []
    for user_id, user_contributions in grouped.items():
        games_played = len(user_contributions)
        if games_played < minimum_sessions:
            continue
        total_score = sum((item.total_score for item in user_contributions), Decimal())
        best_score = max(item.total_score for item in user_contributions)
        aggregate_rows.append((user_id, total_score, best_score, games_played))

    aggregate_rows.sort(key=lambda row: (-row[1], -row[2], row[3], str(row[0])))
    return tuple(
        RankingEntry(
            rank=rank,
            user_id=user_id,
            total_score=total_score,
            best_score=best_score,
            games_played=games_played,
        )
        for rank, (user_id, total_score, best_score, games_played) in enumerate(aggregate_rows, start=1)
    )


def _source_digest(contributions: tuple[VerifiedSessionScore, ...]) -> str:
    records = sorted(
        (
            {
                "membership_timestamp": contribution.membership_timestamp.isoformat(),
                "provenance_digest": contribution.provenance_digest,
                "result_event_id": str(contribution.result_event_id),
                "result_type": contribution.result_type.value,
                "score_engine_version": contribution.score_engine_version,
                "session_id": str(contribution.session_id),
                "total_score": format(contribution.total_score, "f"),
                "user_id": str(contribution.user_id),
            }
            for contribution in contributions
        ),
        key=lambda record: (
            record["membership_timestamp"],
            record["result_event_id"],
            record["session_id"],
        ),
    )
    canonical_records = json.dumps(records, sort_keys=True, separators=(",", ":"))
    return sha256(canonical_records.encode("utf-8")).hexdigest()
