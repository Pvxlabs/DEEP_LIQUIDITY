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
DEFAULT_MAX_FILL_GAP_SECONDS = 30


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
    bid: float | None = None
    ask: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None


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
        max_bars: int = 90000,
        max_fill_gap_seconds: int | None = None,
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
        raw_max_gap = (
            max_fill_gap_seconds
            if max_fill_gap_seconds is not None
            else int(
                os.getenv("DEEP_HOT_PARQUET_MAX_FILL_GAP", str(DEFAULT_MAX_FILL_GAP_SECONDS))
            )
        )
        self._max_fill_gap_seconds = max(0, int(raw_max_gap))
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

        # Step 1: Aggregate raw trades by integer 1s bucket across all day shards
        # so out-of-order millisecond arrivals merge cleanly into their exact second.
        # Entry layout: [first_ts, first_p, max_p, min_p, last_ts, last_p, buy_v, sell_v]
        buckets: dict[int, list[float | int]] = {}
        bucket_ns = self._bucket_ns

        for parquet_path in parquet_paths:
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
                p_f = float(raw_price)
                if p_f <= 0.0:
                    continue
                s_f = abs(float(raw_size))
                t_i = int(ts_ns)
                b_idx = t_i // bucket_ns
                is_buy = raw_side is not None and int(raw_side) >= 0

                entry = buckets.get(b_idx)
                if entry is None:
                    buckets[b_idx] = [
                        t_i,
                        p_f,
                        p_f,
                        p_f,
                        t_i,
                        p_f,
                        s_f if is_buy else 0.0,
                        0.0 if is_buy else s_f,
                    ]
                else:
                    if t_i < int(entry[0]):
                        entry[0] = t_i
                        entry[1] = p_f
                    if p_f > float(entry[2]):
                        entry[2] = p_f
                    if p_f < float(entry[3]):
                        entry[3] = p_f
                    if t_i >= int(entry[4]):
                        entry[4] = t_i
                        entry[5] = p_f
                    if is_buy:
                        entry[6] = float(entry[6]) + s_f
                    else:
                        entry[7] = float(entry[7]) + s_f

        # Step 2: Partition into strictly continuous 1s segments (never stitch across
        # recorder/WS dropouts > max_fill_gap, which would create artificial price cliffs!)
        # and select the longest uninterrupted continuous segment.
        max_fill_gap = self._max_fill_gap_seconds
        segments: list[list[_PerpBar]] = []
        current_seg: list[_PerpBar] = []
        prev_bucket: int | None = None
        prev_close: Decimal | None = None
        prev_side: TradeSide = TradeSide.BUY

        for b_idx in sorted(buckets.keys()):
            entry = buckets[b_idx]

            if prev_bucket is not None and prev_close is not None:
                gap = b_idx - prev_bucket - 1
                if gap > max_fill_gap:
                    # Recorder dropout detected: seal current segment and start fresh
                    if current_seg:
                        segments.append(current_seg)
                    current_seg = []
                    prev_close = None
                elif gap > 0:
                    for fill_b in range(prev_bucket + 1, b_idx):
                        if len(current_seg) >= self._max_bars:
                            break
                        current_seg.append(
                            _PerpBar(
                                ts_ns=fill_b * bucket_ns,
                                open_price=prev_close,
                                high_price=prev_close,
                                low_price=prev_close,
                                price=prev_close,
                                buy_vol=_ZERO,
                                sell_vol=_ZERO,
                                total_vol=_ZERO,
                                side=prev_side,
                            )
                        )

            if len(current_seg) >= self._max_bars:
                prev_bucket = b_idx
                continue

            first_p = Decimal(f"{float(entry[1]):.8f}").normalize()
            trade_high = Decimal(f"{float(entry[2]):.8f}").normalize()
            trade_low = Decimal(f"{float(entry[3]):.8f}").normalize()
            close_p = Decimal(f"{float(entry[5]):.8f}").normalize()
            buy_v = Decimal(f"{float(entry[6]):.8f}").normalize()
            sell_v = Decimal(f"{float(entry[7]):.8f}").normalize()
            total_v = buy_v + sell_v

            open_p = prev_close if prev_close is not None else first_p
            high_p = max(open_p, trade_high)
            low_p = min(open_p, trade_low)
            bar_side = TradeSide.BUY if buy_v >= sell_v else TradeSide.SELL

            current_seg.append(
                _PerpBar(
                    ts_ns=b_idx * bucket_ns,
                    open_price=open_p,
                    high_price=high_p,
                    low_price=low_p,
                    price=close_p,
                    buy_vol=buy_v,
                    sell_vol=sell_v,
                    total_vol=total_v,
                    side=bar_side,
                )
            )
            prev_bucket = b_idx
            prev_close = close_p
            prev_side = bar_side

        if current_seg:
            segments.append(current_seg)

        best_seg = max(segments, key=len) if segments else []
        trimmed = best_seg[: self._max_bars]
        bbo_map: dict[int, tuple[float, float, float, float]] = {}
        if trimmed and parquet_paths:
            bbo_dir = self._root / f"venue={self._venue}" / "market=perp" / "stream=bbo" / f"symbol={_base_asset(normalized)}" / parquet_paths[0].parent.name
            if bbo_dir.is_dir():
                try:
                    import pyarrow.parquet as _pq
                    t_min = trimmed[0].ts_ns
                    t_max = trimmed[-1].ts_ns + bucket_ns
                    for bf in sorted(bbo_dir.glob("*.parquet")):
                        bt = _pq.read_table(bf, columns=["exch_ts_ns", "bid", "ask", "bid_sz", "ask_sz"])
                        if bt.num_rows == 0:
                            continue
                        ts_col = bt["exch_ts_ns"].to_pylist()
                        if ts_col[-1] < t_min or ts_col[0] > t_max:
                            continue
                        bid_col = bt["bid"].to_pylist()
                        ask_col = bt["ask"].to_pylist()
                        bsz_col = bt["bid_sz"].to_pylist()
                        asz_col = bt["ask_sz"].to_pylist()
                        for ts_v, b_v, a_v, bs_v, as_v in zip(ts_col, bid_col, ask_col, bsz_col, asz_col):
                            if t_min <= ts_v <= t_max:
                                bbo_map[ts_v // bucket_ns] = (float(b_v), float(a_v), float(bs_v), float(as_v))
                except Exception:
                    bbo_map = {}
        if bbo_map:
            enriched: list[_PerpBar] = []
            last_bbo: tuple[float, float, float, float] | None = None
            for b in trimmed:
                cur_bbo = bbo_map.get(b.ts_ns // bucket_ns) or last_bbo
                if cur_bbo is not None:
                    last_bbo = cur_bbo
                    enriched.append(_PerpBar(
                        ts_ns=b.ts_ns, open_price=b.open_price, high_price=b.high_price,
                        low_price=b.low_price, price=b.price, buy_vol=b.buy_vol,
                        sell_vol=b.sell_vol, total_vol=b.total_vol, side=b.side,
                        bid=cur_bbo[0], ask=cur_bbo[1], bid_qty=cur_bbo[2], ask_qty=cur_bbo[3],
                    ))
                else:
                    enriched.append(b)
            result = tuple(enriched)
        else:
            result = tuple(trimmed)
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
        if len(bars) >= 7200:
            base_offset = 3600
        else:
            base_offset = min(len(bars) // 2, 3600)
        return (base_offset + int(elapsed * self._ticks_per_second)) % len(bars)

    def _window_bars(self, symbol: str, window: int = 24) -> tuple[_PerpBar, ...]:
        bars = self._load_bars(symbol)
        if not bars:
            return ()
        idx = self._current_index(bars)
        count = max(1, min(window, len(bars)))
        start = max(0, idx - count + 1)
        return bars[start : idx + 1]


    def _bar_to_candle(self, bar: _PerpBar) -> dict[str, float | int | str]:
        total = bar.buy_vol + bar.sell_vol
        flow = float((bar.buy_vol - bar.sell_vol) / total) if total > _ZERO else 0.0
        ts_iso = datetime.fromtimestamp(bar.ts_ns / 1_000_000_000, tz=UTC).isoformat()
        px = float(bar.price)
        half_sp = max(1e-6, px * 0.00015)
        return {
            "open": float(bar.open_price),
            "high": float(bar.high_price),
            "low": float(bar.low_price),
            "close": px,
            "flow": max(-1.0, min(1.0, flow)),
            "volume": float(total),
            "bid": bar.bid if bar.bid is not None else round(px - half_sp, 6),
            "ask": bar.ask if bar.ask is not None else round(px + half_sp, 6),
            "bid_qty": bar.bid_qty if bar.bid_qty is not None else float(bar.buy_vol),
            "ask_qty": bar.ask_qty if bar.ask_qty is not None else float(bar.sell_vol),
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
