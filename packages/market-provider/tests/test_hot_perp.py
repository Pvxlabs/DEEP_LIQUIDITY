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

    t0 = provider.get_ticker("ETH-USDT")
    assert t0.status is MarketDataStatus.FRESH
    assert t0.data is not None
    assert t0.data.price == Decimal("1518.5")

    tick_now[0] = 5.0
    t5 = provider.get_ticker("ETH-USDT")
    assert t5.status is MarketDataStatus.FRESH
    assert t5.data is not None
    assert t5.data.price == Decimal("1524")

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
