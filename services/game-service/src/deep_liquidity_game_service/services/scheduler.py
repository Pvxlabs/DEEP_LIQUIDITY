from __future__ import annotations

import asyncio
import logging

from deep_liquidity_backend.database import Database

from .tick import TickEngine

logger = logging.getLogger(__name__)


class GameTickScheduler:
    """Periodic server-side driver for TickEngine.process_active_sessions()."""

    def __init__(
        self,
        database: Database,
        *,
        interval_ms: int = 1_000,
        market_provider: object | None = None,
    ) -> None:
        self._engine = TickEngine(database, market_provider=market_provider)
        self._interval_seconds = max(0.1, interval_ms / 1_000)
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="deep-liquidity-tick-scheduler")

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self._engine.process_active_sessions)
            except Exception:
                logger.exception("GameTickScheduler failed while processing active sessions")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._interval_seconds)
            except TimeoutError:
                continue
