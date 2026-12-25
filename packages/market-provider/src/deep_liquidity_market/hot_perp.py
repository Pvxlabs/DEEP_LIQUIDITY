from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pyarrow.parquet as pq

from .contracts import (
    MarketDataFailure,
    MarketDataStatus,
    MarketEvent,
    MarketEventKind,
    MarketFlow,
    MarketPrice,
    MarketRead,
    OrderBook,
    OrderBookLevel,
    ProviderFailureCode,
    Ticker,
    Trade,
    TradeSide,
)
from .market_state import MarketState, MarketStateEngine

logger = logging.getLogger(__name__)

DEFAULT_HOT_PARQUET_ROOT = "/hot/orion-data/canonical/parquet"
DEFAULT_HOT_VENUE = "bitget"
_ZERO = Decimal("0")
_ONE = Decimal("1")
_NEG_ONE = Decimal("-1")
_BPS_SPREAD = Decimal("0.00015")
_MAX_AGE_MS = 5000


@dataclass(frozen=True, slots=True)
class _PerpBar:
    ts_ns: int
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    price: Decimal
    buy_vol: Decimal
    sell_vol: Decimal
    total_vol: Decimal
    side: TradeSide


def _normalize_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper().replace("_", "-").replace("/", "-")
    if "-" not in cleaned and cleaned.endswith("USDT"):
        return f"{cleaned[:-4]}-USDT"
    return cleaned


def _base_asset(symbol: str) -> str:
    normalized = _normalize_symbol(symbol)
    if "-" in normalized:
        return normalized.split("-", 1)[0]
    if normalized.endswith("USDT"):
        return normalized[:-4]
    return normalized


class HotParquetPerpMarketProvider:
    """Perpetual futures replay MarketProvider reading P620 /hot canonical Parquet trades.

    Strictly public market data only (venue=bitget, market=perp, stream=trade).
    Buckets raw tick trades into 1-second perpetual futures bars and streams them
    continuously in a deterministic loop for local testing and live HUD rendering.
    """

    def __init__(
        self,
        *,
        parquet_root: str | Path | None = None,
        venue: str | None = None,
        replay_date: str | None = None,
        ticks_per_second: float | None = None,
        bucket_seconds: int = 1,
        max_bars: int = 86400,
        clock: Callable[[], datetime] | None = None,
        monotonic_clock: Callable[[], float] | None = None,
    ) -> None:
        self._root = Path(
            parquet_root
            or os.getenv("DEEP_HOT_PARQUET_ROOT")
            or DEFAULT_HOT_PARQUET_ROOT
        )
        self._venue = (
            venue
            or os.getenv("DEEP_HOT_PARQUET_VENUE")
            or DEFAULT_HOT_VENUE
        ).strip().lower()
        raw_date = replay_date if replay_date is not None else os.getenv("DEEP_HOT_PARQUET_DATE", "")
        self._replay_date = raw_date.strip() or None
        tps = ticks_per_second if ticks_per_second is not None else float(os.getenv("DEEP_HOT_PARQUET_TPS", "1.0"))
        self._ticks_per_second = max(0.1, float(tps))
        self._bucket_ns = max(1, int(bucket_seconds)) * 1_000_000_000
        self._max_bars = max(32, int(max_bars))
        self._clock = clock or (lambda: datetime.now(UTC))
        self._monotonic_clock = monotonic_clock or time.monotonic
        self._start_monotonic = self._monotonic_clock()
        self._lock = threading.Lock()
        self._bars_by_symbol: dict[str, tuple[_PerpBar, ...]] = {}
        self._source_path_by_symbol: dict[str, Path] = {}
        self._source_files_by_symbol: dict[str, tuple[Path, ...]] = {}
        self._engine = MarketStateEngine()

    @property
    def venue(self) -> str:
        return self._venue

    @property
    def parquet_root(self) -> Path:
        return self._root

    def source_file_for(self, symbol: str) -> Path | None:
        normalized = _normalize_symbol(symbol)
        self._load_bars(normalized)
        return self._source_path_by_symbol.get(normalized)

    def source_files_for(self, symbol: str) -> tuple[Path, ...]:
        normalized = _normalize_symbol(symbol)
        self._load_bars(normalized)
        return self._source_files_by_symbol.get(normalized, ())

    def _find_day_parquets(self, base_asset: str) -> list[Path]:
        symbol_dir = (
            self._root
            / f"venue={self._venue}"
            / "market=perp"
            / "stream=trade"
            / f"symbol={base_asset}"
        )
        if not symbol_dir.is_dir():
            return []
        if self._replay_date:
            target_dir = symbol_dir / f"date={self._replay_date}"
            if target_dir.is_dir():
                files = [p for p in sorted(target_dir.glob("*.parquet")) if p.stat().st_size > 0]
                if files:
                    return files
        date_dirs = sorted(
            (p for p in symbol_dir.iterdir() if p.is_dir() and p.name.startswith("date=")),
            reverse=True,
        )
        for date_dir in date_dirs:
            files = [p for p in sorted(date_dir.glob("*.parquet")) if p.stat().st_size > 0]
            if files:
                return files
        return []

    def _load_bars(self, symbol: str) -> tuple[_PerpBar, ...]:
        normalized = _normalize_symbol(symbol)
        with self._lock:
            cached = self._bars_by_symbol.get(normalized)
            if cached is not None:
                return cached

        base = _base_asset(normalized)
        parquet_paths = self._find_day_parquets(base)
        if not parquet_paths:
            logger.warning("No /hot perp parquet found for %s under %s", normalized, self._root)
            return ()

        bars: list[_PerpBar] = []
        current_bucket: int | None = None
        open_price = _ZERO
        high_price = _ZERO
        low_price = _ZERO
        last_price = _ZERO
        buy_vol = _ZERO
        sell_vol = _ZERO

        # Use ParquetFile directly to avoid pyarrow Hive-partition schema merging
        # conflicts between directory partition names (venue=bitget) and file columns.
        for parquet_path in parquet_paths:
            if len(bars) >= self._max_bars:
                break
            table = pq.ParquetFile(parquet_path).read(
                columns=["exch_ts_ns", "price", "size", "side"],
            )
            ts_col = table["exch_ts_ns"].to_pylist()
            price_col = table["price"].to_pylist()
            size_col = table["size"].to_pylist()
            side_col = table["side"].to_pylist()

            for ts_ns, raw_price, raw_size, raw_side in zip(
                ts_col, price_col, size_col, side_col, strict=False
            ):
                if ts_ns is None or raw_price is None or raw_size is None:
                    continue
                price_dec = Decimal(f"{float(raw_price):.8f}").normalize()
                size_dec = Decimal(f"{abs(float(raw_size)):.8f}").normalize()
                if price_dec <= _ZERO:
                    continue
                bucket = int(ts_ns) // self._bucket_ns
                if current_bucket is not None and bucket != current_bucket:
                    total = buy_vol + sell_vol
                    bar_side = TradeSide.BUY if buy_vol >= sell_vol else TradeSide.SELL
                    bars.append(
                        _PerpBar(
                            ts_ns=current_bucket * self._bucket_ns,
                            open_price=open_price,
                            high_price=high_price,
                            low_price=low_price,
                            price=last_price,
                            buy_vol=buy_vol,
                            sell_vol=sell_vol,
                            total_vol=total,
                            side=bar_side,
                        )
                    )
                    if len(bars) >= self._max_bars:
                        break
                    open_price = price_dec
                    high_price = price_dec
                    low_price = price_dec
                    buy_vol = _ZERO
                    sell_vol = _ZERO
                elif current_bucket is None:
                    open_price = price_dec
                    high_price = price_dec
                    low_price = price_dec
                else:
                    if price_dec > high_price:
                        high_price = price_dec
                    if price_dec < low_price:
                        low_price = price_dec

                current_bucket = bucket
                last_price = price_dec
                if raw_side is not None and int(raw_side) >= 0:
                    buy_vol += size_dec
                else:
                    sell_vol += size_dec

        if current_bucket is not None and len(bars) < self._max_bars and last_price > _ZERO:
            total = buy_vol + sell_vol
            bar_side = TradeSide.BUY if buy_vol >= sell_vol else TradeSide.SELL
            bars.append(
                _PerpBar(
                    ts_ns=current_bucket * self._bucket_ns,
                    open_price=open_price,
                    high_price=high_price,
                    low_price=low_price,
                    price=last_price,
                    buy_vol=buy_vol,
                    sell_vol=sell_vol,
                    total_vol=total,
                    side=bar_side,
                )
            )

        result = tuple(bars)
        with self._lock:
            self._bars_by_symbol[normalized] = result
            self._source_path_by_symbol[normalized] = parquet_paths[0]
            self._source_files_by_symbol[normalized] = tuple(parquet_paths)
        logger.info(
            "Loaded %d perpetual futures 1s bars for %s from %d files in %s",
            len(result),
            normalized,
            len(parquet_paths),
            parquet_paths[0].parent,
        )
        return result

    def _current_index(self, bars: tuple[_PerpBar, ...]) -> int:
        elapsed = max(0.0, self._monotonic_clock() - self._start_monotonic)
        base_offset = 60 if len(bars) > 60 else 0
        return (base_offset + int(elapsed * self._ticks_per_second)) % len(bars)

    def _window_bars(self, symbol: str, window: int = 24) -> tuple[_PerpBar, ...]:
        bars = self._load_bars(symbol)
        if not bars:
            return ()
        idx = self._current_index(bars)
        count = min(window, len(bars))
        start = idx - count + 1
        if start >= 0:
            return bars[start : idx + 1]
        return bars[start:] + bars[: idx + 1]


    def _bar_to_candle(self, bar: _PerpBar) -> dict[str, float | int | str]:
        total = bar.buy_vol + bar.sell_vol
        flow = float((bar.buy_vol - bar.sell_vol) / total) if total > _ZERO else 0.0
        ts_iso = datetime.fromtimestamp(bar.ts_ns / 1_000_000_000, tz=UTC).isoformat()
        return {
            "open": float(bar.open_price),
            "high": float(bar.high_price),
            "low": float(bar.low_price),
            "close": float(bar.price),
            "flow": max(-1.0, min(1.0, flow)),
            "volume": float(total),
            "ts_ns": bar.ts_ns,
            "timestamp": ts_iso,
        }

    def get_recent_bars(self, symbol: str, count: int = 30) -> list[tuple[float, float]]:
        window = self._window_bars(symbol, window=max(1, count))
        out: list[tuple[float, float]] = []
        for bar in window:
            total = bar.buy_vol + bar.sell_vol
            flow = float((bar.buy_vol - bar.sell_vol) / total) if total > _ZERO else 0.0
            out.append((float(bar.price), max(-1.0, min(1.0, flow))))
        return out

    def get_recent_candles(self, symbol: str, count: int = 48) -> list[dict[str, float]]:
        window = self._window_bars(symbol, window=max(1, count))
        return [self._bar_to_candle(bar) for bar in window]

    def get_latest_candle(self, symbol: str) -> dict[str, float] | None:
        window = self._window_bars(symbol, window=1)
        if not window:
            return None
        return self._bar_to_candle(window[-1])

    def _unavailable(self, symbol: str, now: datetime) -> MarketRead:
        return MarketRead(
            status=MarketDataStatus.UNAVAILABLE,
            data=None,
            observed_at=now,
            max_age_ms=_MAX_AGE_MS,
            failure=MarketDataFailure(
                code=ProviderFailureCode.SOURCE_UNAVAILABLE,
                message=f"No /hot perpetual futures Parquet data available for {symbol}",
                retryable=True,
            ),
        )

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        normalized = _normalize_symbol(symbol)
        bars = self._load_bars(normalized)
        now = self._clock()
        if not bars:
            return self._unavailable(normalized, now)
        bar = bars[self._current_index(bars)]
        ticker = Ticker(
            symbol=normalized,
            price=bar.price,
            volume=bar.total_vol,
            timestamp=now,
        )
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=ticker,
            observed_at=now,
            max_age_ms=_MAX_AGE_MS,
        )

    def get_price(self, symbol: str) -> MarketRead[MarketPrice]:
        normalized = _normalize_symbol(symbol)
        bars = self._load_bars(normalized)
        now = self._clock()
        if not bars:
            return self._unavailable(normalized, now)
        bar = bars[self._current_index(bars)]
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=MarketPrice(symbol=normalized, price=bar.price, timestamp=now),
            observed_at=now,
            max_age_ms=_MAX_AGE_MS,
        )

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        normalized = _normalize_symbol(symbol)
        window = self._window_bars(normalized, window=8)
        now = self._clock()
        if not window:
            return self._unavailable(normalized, now)
        buy_sum = sum((b.buy_vol for b in window), _ZERO)
        sell_sum = sum((b.sell_vol for b in window), _ZERO)
        total = buy_sum + sell_sum
        flow_val = ((buy_sum - sell_sum) / total) if total > _ZERO else _ZERO
        flow_val = max(_NEG_ONE, min(_ONE, flow_val))
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=MarketFlow(symbol=normalized, flow=flow_val, timestamp=now),
            observed_at=now,
            max_age_ms=_MAX_AGE_MS,
        )

    def get_orderbook(self, symbol: str) -> MarketRead[OrderBook]:
        normalized = _normalize_symbol(symbol)
        bars = self._load_bars(normalized)
        now = self._clock()
        if not bars:
            return self._unavailable(normalized, now)
        bar = bars[self._current_index(bars)]
        spread = max(Decimal("0.01"), (bar.price * _BPS_SPREAD).quantize(Decimal("0.01")))
        bid = max(Decimal("0.01"), bar.price - spread)
        ask = bar.price + spread
        book = OrderBook(
            symbol=normalized,
            bids=(OrderBookLevel(price=bid, quantity=Decimal("10")),),
            asks=(OrderBookLevel(price=ask, quantity=Decimal("10")),),
            timestamp=now,
        )
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=book,
            observed_at=now,
            max_age_ms=_MAX_AGE_MS,
        )

    def get_market_state(self, symbol: str) -> MarketState | None:
        normalized = _normalize_symbol(symbol)
        window = self._window_bars(normalized, window=24)
        if not window:
            return None
        events: list[MarketEvent[Trade]] = []
        base_ts = self._clock()
        n = len(window)
        for offset, bar in enumerate(window):
            ev_ts = base_ts - timedelta(seconds=(n - 1 - offset))
            trade = Trade(
                symbol=normalized,
                price=bar.price,
                quantity=max(Decimal("0.001"), bar.total_vol),
                side=bar.side,
                timestamp=ev_ts,
            )
            events.append(
                MarketEvent(
                    event_id=uuid5(NAMESPACE_URL, f"hot-perp:{normalized}:{bar.ts_ns}:{offset}"),
                    kind=MarketEventKind.TRADE,
                    sequence=offset + 1,
                    timestamp=ev_ts,
                    payload=trade,
                )
            )
        classified = self._engine.classify(events)
        return classified[-1].state if classified else None

    async def subscribe_trades(self, symbol: str) -> AsyncIterator[MarketEvent[Trade]]:
        normalized = _normalize_symbol(symbol)
        bars = self._load_bars(normalized)
        for offset, bar in enumerate(bars):
            ts = self._clock()
            yield MarketEvent(
                event_id=uuid5(NAMESPACE_URL, f"hot-perp-sub:{normalized}:{bar.ts_ns}:{offset}"),
                kind=MarketEventKind.TRADE,
                sequence=offset + 1,
                timestamp=ts,
                payload=Trade(
                    symbol=normalized,
                    price=bar.price,
                    quantity=max(Decimal("0.001"), bar.total_vol),
                    side=bar.side,
                    timestamp=ts,
                ),
            )

    async def subscribe_orderbook(self, symbol: str) -> AsyncIterator[MarketEvent[OrderBook]]:
        read = self.get_orderbook(symbol)
        if read.data is not None:
            yield MarketEvent(
                event_id=uuid5(NAMESPACE_URL, f"hot-perp-ob:{read.data.symbol}"),
                kind=MarketEventKind.ORDERBOOK,
                sequence=1,
                timestamp=read.data.timestamp,
                payload=read.data,
            )
