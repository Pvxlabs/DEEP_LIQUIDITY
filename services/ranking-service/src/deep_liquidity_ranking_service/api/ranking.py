from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from deep_liquidity_backend.database import get_session

from ..context import TrustedUserContext, require_trusted_user_context
from ..schemas import LeaderboardEntryResponse, LeaderboardResponse
from ..services.cache import LeaderboardProjectionReader
from ..services.reads import (
    InvalidLeaderboardCursorError,
    InvalidLeaderboardPeriodError,
    LeaderboardCursor,
    LeaderboardReader,
    PublishedLeaderboardUnavailableError,
    RankingPeriodSelector,
)

router = APIRouter(prefix="/api/v1/ranking", tags=["ranking"])


def get_leaderboard_cache(request: Request) -> LeaderboardProjectionReader:
    return request.app.state.leaderboard_cache


@router.get("/global", response_model=LeaderboardResponse)
def get_global_ranking(
    _user_context: Annotated[TrustedUserContext, Depends(require_trusted_user_context)],
    session: Annotated[Session, Depends(get_session)],
    cache: Annotated[LeaderboardProjectionReader, Depends(get_leaderboard_cache)],
    period: Annotated[str, Query(min_length=1, max_length=136)],
    cursor: Annotated[str | None, Query(min_length=1, max_length=256)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> LeaderboardResponse:
    """Read an authorized page from one immutable published leaderboard snapshot."""

    try:
        selector = RankingPeriodSelector.parse(period)
        decoded_cursor = LeaderboardCursor.decode(cursor) if cursor is not None else None
        page = LeaderboardReader(session, cache).read(
            selector=selector,
            cursor=decoded_cursor,
            limit=limit,
        )
    except (InvalidLeaderboardPeriodError, InvalidLeaderboardCursorError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from None
    except PublishedLeaderboardUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from None
    return LeaderboardResponse(
        period=page.period_type,
        period_key=page.period_key,
        ranking_version=page.ranking_version,
        entries=[
            LeaderboardEntryResponse(
                rank=entry.rank,
                username=entry.username,
                score=entry.score,
                games_played=entry.games_played,
                best_score=entry.best_score,
            )
            for entry in page.entries
        ],
        next_cursor=page.next_cursor,
    )
