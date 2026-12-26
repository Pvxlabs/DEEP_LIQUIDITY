from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from deep_liquidity_market import (
    HotParquetPerpMarketProvider,
    MarketDataStatus,
    MarketProvider,
)

BASE_TIME = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


def _write_sample_perp_parquet(root: Path, symbol: str = "ETH") -> Path:
    target_dir = (
        root
        / "venue=bitget"
        / "market=perp"
        / "stream=trade"
        / f"symbol={symbol}"
        / "date=2026-12-23"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = target_dir / "22.parquet"

    base_ns = 1_798_063_200_000_000_000
    rows = []
    prices = [1518.50, 1519.20, 1520.80, 1522.10, 1521.40, 1524.00]
    for idx, price in enumerate(prices):
        ts_ns = base_ns + idx * 1_000_000_000
        rows.append((ts_ns, ts_ns, "bitget", "perp", symbol, price, 2.5, 1 if idx % 3 != 0 else -1))

    table = pa.table(
        {
            "recv_ts_ns": pa.array([r[0] for r in rows], type=pa.int64()),
            "exch_ts_ns": pa.array([r[1] for r in rows], type=pa.int64()),
            "venue": pa.array([r[2] for r in rows], type=pa.string()),
            "market": pa.array([r[3] for r in rows], type=pa.string()),
            "symbol": pa.array([r[4] for r in rows], type=pa.string()),
            "price": pa.array([r[5] for r in rows], type=pa.float64()),
            "size": pa.array([r[6] for r in rows], type=pa.float64()),
            "side": pa.array([r[7] for r in rows], type=pa.int8()),
        }
    )
    pq.write_table(table, parquet_path)
    return parquet_path


def test_hot_perp_provider_reads_hive_parquet_and_classifies_market_state(tmp_path: Path) -> None:
    parquet_path = _write_sample_perp_parquet(tmp_path, symbol="ETH")
    tick_now = [0.0]

    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        venue="bitget",
        ticks_per_second=1.0,
        clock=lambda: BASE_TIME,
        monotonic_clock=lambda: tick_now[0],
    )
    assert isinstance(provider, MarketProvider)
    assert provider.source_file_for("ETH-USDT") == parquet_path

    # 6 bars -> base_offset = 3 (mid-history start)
    t0 = provider.get_ticker("ETH-USDT")
    assert t0.status is MarketDataStatus.FRESH
    assert t0.data is not None
    assert t0.data.price == Decimal("1522.1")

    tick_now[0] = 5.0
    t5 = provider.get_ticker("ETH-USDT")
    assert t5.status is MarketDataStatus.FRESH
    assert t5.data is not None
    # (3 + 5) % 6 == 2 -> 1520.8
    assert t5.data.price == Decimal("1520.8")

    flow = provider.get_flow("ETH-USDT")
    assert flow.status is MarketDataStatus.FRESH
    assert flow.data is not None
    assert Decimal("-1") <= flow.data.flow <= Decimal("1")

    state = provider.get_market_state("ETH-USDT")
    assert state is not None
    assert state.symbol == "ETH-USDT"
    assert state.freshness_ms == 0


def test_hot_perp_provider_returns_unavailable_for_missing_symbol(tmp_path: Path) -> None:
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        clock=lambda: BASE_TIME,
    )
    read = provider.get_ticker("UNKNOWN-USDT")
    assert read.status is MarketDataStatus.UNAVAILABLE
    assert read.data is None
    assert read.failure is not None
    assert provider.get_market_state("UNKNOWN-USDT") is None


def test_hot_perp_provider_loads_full_day_in_chronological_order_at_1tps(tmp_path: Path) -> None:
    target_dir = (
        tmp_path
        / "venue=bitget"
        / "market=perp"
        / "stream=trade"
        / "symbol=ETH"
        / "date=2026-12-23"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    base_ns = 1_797_984_000_000_000_000  # 2026-12-23T00:00:00Z
    for hour_idx, fname in enumerate(["00.parquet", "01.parquet"]):
        rows = []
        for sec in range(3):
            ts_ns = base_ns + hour_idx * 3600 * 1_000_000_000 + sec * 1_000_000_000
            rows.append((ts_ns, ts_ns, "bitget", "perp", "ETH", 1500.0 + hour_idx * 10 + sec, 1.5, 1))
        table = pa.table(
            {
                "recv_ts_ns": pa.array([r[0] for r in rows], type=pa.int64()),
                "exch_ts_ns": pa.array([r[1] for r in rows], type=pa.int64()),
                "venue": pa.array([r[2] for r in rows], type=pa.string()),
                "market": pa.array([r[3] for r in rows], type=pa.string()),
                "symbol": pa.array([r[4] for r in rows], type=pa.string()),
                "price": pa.array([r[5] for r in rows], type=pa.float64()),
                "size": pa.array([r[6] for r in rows], type=pa.float64()),
                "side": pa.array([r[7] for r in rows], type=pa.int8()),
            }
        )
        pq.write_table(table, target_dir / fname)

    mono = [10.0]
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        replay_date="2026-12-23",
        clock=lambda: BASE_TIME,
        monotonic_clock=lambda: mono[0],
    )
    files = provider.source_files_for("ETH-USDT")
    assert [p.name for p in files] == ["00.parquet", "01.parquet"]

    # 3 bars -> base_offset = 1
    c0 = provider.get_latest_candle("ETH-USDT")
    assert c0 is not None
    assert c0["close"] == 1501.0
    assert isinstance(c0["ts_ns"], int)
    assert "2026-12-23" in str(c0["timestamp"])

    # Within the same second (+0.25s, +0.50s, +0.75s), candle stays on bar 1
    mono[0] = 10.75
    c0_same = provider.get_latest_candle("ETH-USDT")
    assert c0_same is not None and c0_same["ts_ns"] == c0["ts_ns"]

    # At +1.0s advances to bar 2; at +2.0s wraps modulo length back to bar 0
    mono[0] = 11.0
    c1 = provider.get_latest_candle("ETH-USDT")
    assert c1 is not None and c1["close"] == 1502.0
    # Gap between 00:00:02 and 01:00:00 is > max_fill_gap, so the provider selects
    # only the longest contiguous segment (00.parquet: 3 bars) and never stitches a fake cliff!
    mono[0] = 12.0
    c2 = provider.get_latest_candle("ETH-USDT")
    assert c2 is not None
    assert c2["close"] == 1500.0


def test_hot_perp_fills_short_quiet_seconds_with_flat_carry_forward_bars(tmp_path: Path) -> None:
    target_dir = (
        tmp_path
        / "venue=bitget"
        / "market=perp"
        / "stream=trade"
        / "symbol=ETH"
        / "date=2026-12-23"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    base_ns = 1_797_984_000_000_000_000
    # Trades at t=0s (1500.0) and t=3s (1501.5), with t=1s and t=2s completely quiet
    rows = [
        (base_ns, base_ns, "bitget", "perp", "ETH", 1500.0, 2.0, 1),
        (base_ns + 3_000_000_000, base_ns + 3_000_000_000, "bitget", "perp", "ETH", 1501.5, 4.0, 1),
    ]
    table = pa.table(
        {
            "recv_ts_ns": pa.array([r[0] for r in rows], type=pa.int64()),
            "exch_ts_ns": pa.array([r[1] for r in rows], type=pa.int64()),
            "venue": pa.array([r[2] for r in rows], type=pa.string()),
            "market": pa.array([r[3] for r in rows], type=pa.string()),
            "symbol": pa.array([r[4] for r in rows], type=pa.string()),
            "price": pa.array([r[5] for r in rows], type=pa.float64()),
            "size": pa.array([r[6] for r in rows], type=pa.float64()),
            "side": pa.array([r[7] for r in rows], type=pa.int8()),
        }
    )
    pq.write_table(table, target_dir / "00.parquet")

    mono = [0.0]
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        replay_date="2026-12-23",
        clock=lambda: BASE_TIME,
        monotonic_clock=lambda: mono[0],
    )
    # 4 bars -> base_offset 2; elapsed 1s -> idx 3, enough history for 4 bars.
    mono[0] = 1.0
    candles = provider.get_recent_candles("ETH-USDT", count=4)
    assert len(candles) == 4
    # t=1s & t=2s are zero-volume carry-forward bars at 1500.0
    assert candles[1]["open"] == 1500.0 and candles[1]["close"] == 1500.0 and candles[1]["volume"] == 0.0
    assert candles[2]["open"] == 1500.0 and candles[2]["close"] == 1500.0 and candles[2]["volume"] == 0.0
    # t=3s opens seamlessly at 1500.0 and closes at 1501.5
    assert candles[3]["open"] == 1500.0 and candles[3]["close"] == 1501.5 and candles[3]["volume"] == 4.0


def test_hot_perp_skips_long_recorder_outage_gaps_without_flatline(tmp_path: Path) -> None:
    target_dir = (
        tmp_path
        / "venue=bitget"
        / "market=perp"
        / "stream=trade"
        / "symbol=ETH"
        / "date=2026-12-23"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    base_ns = 1_797_984_000_000_000_000
    # Segment A (1 bar at t=0s), then 44s dropout, then Segment B (3 contiguous bars at t=45..47s)
    rows = [
        (base_ns, base_ns, "bitget", "perp", "ETH", 1510.87, 12.0, -1),
        (base_ns + 45_000_000_000, base_ns + 45_000_000_000, "bitget", "perp", "ETH", 1508.01, 2.1, -1),
        (base_ns + 46_000_000_000, base_ns + 46_000_000_000, "bitget", "perp", "ETH", 1508.50, 3.0, 1),
        (base_ns + 47_000_000_000, base_ns + 47_000_000_000, "bitget", "perp", "ETH", 1509.10, 4.0, 1),
    ]
    table = pa.table(
        {
            "recv_ts_ns": pa.array([r[0] for r in rows], type=pa.int64()),
            "exch_ts_ns": pa.array([r[1] for r in rows], type=pa.int64()),
            "venue": pa.array([r[2] for r in rows], type=pa.string()),
            "market": pa.array([r[3] for r in rows], type=pa.string()),
            "symbol": pa.array([r[4] for r in rows], type=pa.string()),
            "price": pa.array([r[5] for r in rows], type=pa.float64()),
            "size": pa.array([r[6] for r in rows], type=pa.float64()),
            "side": pa.array([r[7] for r in rows], type=pa.int8()),
        }
    )
    pq.write_table(table, target_dir / "02.parquet")

    mono = [0.0]
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        replay_date="2026-12-23",
        clock=lambda: BASE_TIME,
        monotonic_clock=lambda: mono[0],
    )
    # 3 bars -> base_offset 1; elapsed 1s -> idx 2, returns the whole contiguous segment.
    mono[0] = 1.0
    candles = provider.get_recent_candles("ETH-USDT", count=10)
    # Selects only the longest contiguous segment (t=45..47s) with zero dropout cliff
    assert len(candles) == 3
    assert candles[0]["open"] == 1508.01 and candles[0]["close"] == 1508.01
    assert candles[1]["open"] == 1508.01 and candles[1]["close"] == 1508.50
    assert candles[2]["open"] == 1508.50 and candles[2]["close"] == 1509.10


def test_hot_perp_window_bars_never_wraps_or_leaks_future_bars(tmp_path: Path) -> None:
    target_dir = (
        tmp_path
        / "venue=bitget"
        / "market=perp"
        / "stream=trade"
        / "symbol=ETH"
        / "date=2026-12-23"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    base_ns = 1_797_984_000_000_000_000
    rows = []
    for sec in range(12):
        ts_ns = base_ns + sec * 1_000_000_000
        rows.append((ts_ns, ts_ns, "bitget", "perp", "ETH", 100.0 + sec, 1.0, 1))
    table = pa.table(
        {
            "recv_ts_ns": pa.array([r[0] for r in rows], type=pa.int64()),
            "exch_ts_ns": pa.array([r[1] for r in rows], type=pa.int64()),
            "venue": pa.array([r[2] for r in rows], type=pa.string()),
            "market": pa.array([r[3] for r in rows], type=pa.string()),
            "symbol": pa.array([r[4] for r in rows], type=pa.string()),
            "price": pa.array([r[5] for r in rows], type=pa.float64()),
            "size": pa.array([r[6] for r in rows], type=pa.float64()),
            "side": pa.array([r[7] for r in rows], type=pa.int8()),
        }
    )
    pq.write_table(table, target_dir / "00.parquet")

    mono = [0.0]
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        replay_date="2026-12-23",
        clock=lambda: BASE_TIME,
        monotonic_clock=lambda: mono[0],
    )
    # 12 bars -> base_offset 6. Asking for 50 bars must return bars[0:7] only,
    # never wrap around to append bars from the tail of the array.
    candles = provider.get_recent_candles("ETH-USDT", count=50)
    assert len(candles) == 7
    ts_list = [int(c["ts_ns"]) for c in candles]
    assert ts_list == sorted(ts_list)
    assert len(set(ts_list)) == len(ts_list)
    assert [c["close"] for c in candles] == [100.0 + i for i in range(7)]
    latest = provider.get_latest_candle("ETH-USDT")
    assert latest is not None and latest["ts_ns"] == ts_list[-1]
    ticker = provider.get_ticker("ETH-USDT")
    assert ticker.data is not None and ticker.data.price == Decimal("106")


def test_hot_perp_current_index_base_offset_formula(tmp_path: Path) -> None:
    provider = HotParquetPerpMarketProvider(
        parquet_root=tmp_path,
        monotonic_clock=lambda: 0.0,
    )
    assert provider._current_index(tuple(range(7200))) == 3600
    assert provider._current_index(tuple(range(7199))) == 3599
    assert provider._current_index(tuple(range(100))) == 50
    assert provider._current_index(tuple(range(3))) == 1
    assert provider._current_index(tuple(range(1))) == 0


def test_hot_perp_max_fill_gap_defaults_to_30_and_honors_env(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("DEEP_HOT_PARQUET_MAX_FILL_GAP", raising=False)
    provider = HotParquetPerpMarketProvider(parquet_root=tmp_path)
    assert provider._max_fill_gap_seconds == 30

    monkeypatch.setenv("DEEP_HOT_PARQUET_MAX_FILL_GAP", "12")
    provider_env = HotParquetPerpMarketProvider(parquet_root=tmp_path)
    assert provider_env._max_fill_gap_seconds == 12
