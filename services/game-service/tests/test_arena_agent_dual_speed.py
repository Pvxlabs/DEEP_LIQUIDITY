from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deep_liquidity_backend.trusted_context import (
    TRUSTED_CONTEXT_HEADER,
    issue_trusted_request_context,
)
from deep_liquidity_game_service.api import arena_router, realtime_router
from deep_liquidity_game_service.config.settings import GameSettings
from deep_liquidity_market import MarketDataStatus, MarketFlow, MarketRead, Ticker

SIGNING_KEY = "arena-agent-test-signing-key-32chars"


class _StubPerpProvider:
    def __init__(self, price: float = 1540.0, flow: float = 0.45) -> None:
        self.price = price
        self.flow = flow

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        now = datetime.now(UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=Ticker(symbol=symbol, price=Decimal(str(self.price)), volume=Decimal("12"), timestamp=now),
            observed_at=now,
            max_age_ms=5000,
        )

    def get_flow(self, symbol: str) -> MarketRead[MarketFlow]:
        now = datetime.now(UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=MarketFlow(symbol=symbol, flow=Decimal(str(self.flow)), timestamp=now),
            observed_at=now,
            max_age_ms=5000,
        )

    def get_recent_candles(self, symbol: str, count: int = 300) -> list[dict[str, float | int]]:
        base_ts = 1_766_448_000_000_000_000
        out = []
        for idx in range(60):
            p = self.price - 3.0 + idx * 0.05
            out.append(
                {
                    "open": p - 0.02,
                    "high": p + 0.08,
                    "low": p - 0.07,
                    "close": p,
                    "flow": 0.35 if idx % 2 == 0 else -0.1,
                    "volume": 8.5 + (idx % 5),
                    "ts_ns": base_ts + idx * 1_000_000_000,
                }
            )
        return out


def _headers_for(user_id) -> dict[str, str]:
    env = issue_trusted_request_context(
        signing_key=SIGNING_KEY,
        user_id=user_id,
        request_id=uuid4(),
        service_context="game-service",
        ttl_seconds=60,
    )
    return {TRUSTED_CONTEXT_HEADER: env}


def _make_test_app(provider: _StubPerpProvider) -> FastAPI:
    app = FastAPI()
    app.state.settings = GameSettings(
        environment="production",
        trusted_context_signing_key=SIGNING_KEY,
    )
    app.state.market_provider = provider
    app.include_router(arena_router)
    app.include_router(realtime_router)
    return app


def test_dual_speed_rest_policy_tune_slippage_and_digest() -> None:
    provider = _StubPerpProvider(price=1540.0, flow=0.55)
    client = TestClient(_make_test_app(provider))
    user_id = uuid4()

    # 1. Active round initially None
    active0 = client.get("/api/v1/arena/rounds/active", headers=_headers_for(user_id))
    assert active0.status_code == 200
    assert active0.json()["round"] is None
    assert active0.json()["policy"]["policy_version"] == 1

    # 2. Observation auto-creates round #1 and computes SMC + microstructure features
    obs = client.get("/api/v1/arena/agent/observation", headers=_headers_for(user_id))
    assert obs.status_code == 200
    body = obs.json()
    assert body["round"]["round_number"] == 1
    assert len(body["round"]["history"]) == 60
    assert body["features"]["vwap_60s"] > 0
    assert "smc" in body["features"]
    assert "LONG" in body["features"]["valid_actions"]

    # 3. System 2 tunes policy -> bumps policy_version to 2 and writes to execution tape
    tuned = client.put(
        "/api/v1/arena/agent/policy",
        headers=_headers_for(user_id),
        json={
            "actor": "S2 · GEMINI",
            "directional_bias": "LONG_ONLY",
            "microfm_threshold": 0.68,
            "tp_roe_pct": 40.0,
            "reason": "Bullish internal BOS + positive CVD slope",
        },
    )
    assert tuned.status_code == 200
    assert tuned.json()["policy_version"] == 2
    assert tuned.json()["directional_bias"] == "LONG_ONLY"

    # 4. Adverse slippage guard rejects stale ref_price
    provider.price = 1545.0
    slip_reject = client.post(
        "/api/v1/arena/agent/act",
        headers=_headers_for(user_id),
        json={
            "action": "LONG",
            "actor": "S1 · MICROFM",
            "confidence": 0.81,
            "ref_price": 1540.0,
            "max_slippage_bps": 5.0,
            "reason": "MicroFM breakout",
        },
    )
    assert slip_reject.status_code == 409
    assert "slippage" in slip_reject.json()["detail"].lower()

    # 5. Fresh ref_price enters LONG, price moves up, CLOSE records MFE/MAE attribution
    act_long = client.post(
        "/api/v1/arena/agent/act",
        headers=_headers_for(user_id),
        json={
            "action": "LONG",
            "actor": "S1 · MICROFM",
            "confidence": 0.84,
            "ref_price": 1545.0,
            "max_slippage_bps": 5.0,
            "reason": "CVD impulse + discount OB",
        },
    )
    assert act_long.status_code == 200
    snap_long = act_long.json()["observation"]["round"]
    assert snap_long["position_side"] == "LONG"
    assert any("S1 · MICROFM 84%" in ev["message"] for ev in snap_long["events"])

    provider.price = 1551.0
    act_close = client.post(
        "/api/v1/arena/agent/act",
        headers=_headers_for(user_id),
        json={"action": "CLOSE", "actor": "S1 · MICROFM", "reason": "TP ROE target hit"},
    )
    assert act_close.status_code == 200
    assert act_close.json()["observation"]["round"]["position_side"] == "FLAT"

    # 6. Digest summarizes MFE/MAE attribution for System 2
    digest = client.get("/api/v1/arena/agent/digest", headers=_headers_for(user_id))
    assert digest.status_code == 200
    d_body = digest.json()
    assert d_body["attribution_summary"]["sample_rounds"] == 1
    assert d_body["recent_rounds"][0]["policy_version"] == 2
    assert d_body["recent_rounds"][0]["net_pnl"] > 0

    # 7. Operator pause blocks S1 actions until resumed
    client.put(
        "/api/v1/arena/agent/policy",
        headers=_headers_for(user_id),
        json={"actor": "HUMAN", "paused": True, "reason": "Manual override"},
    )
    paused_resp = client.post(
        "/api/v1/arena/agent/act",
        headers=_headers_for(user_id),
        json={"action": "LONG", "actor": "S1 · MICROFM"},
    )
    assert paused_resp.status_code == 409
    assert "paused" in paused_resp.json()["detail"].lower()


def test_system1_websocket_stream_and_bidirectional_execution() -> None:
    provider = _StubPerpProvider(price=1540.0, flow=0.40)
    client = TestClient(_make_test_app(provider))
    user_id = uuid4()

    with client.websocket_connect("/api/v1/arena/agent/stream", headers=_headers_for(user_id)) as ws:
        init_msg = ws.receive_json()
        assert init_msg["type"] == "init"
        assert init_msg["round"]["round_number"] == 1
        assert init_msg["features"]["mark_price"] > 0

        ws.send_json({"type": "ping", "req_id": "p1"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert pong["req_id"] == "p1"

        ws.send_json(
            {
                "type": "act",
                "req_id": "a1",
                "action": "LONG",
                "actor": "S1 · MICROFM",
                "confidence": 0.77,
                "reason": "WS hot-path snipe",
            }
        )
        res = ws.receive_json()
        assert res["type"] == "act_result"
        assert res["ok"] is True
        assert res["round_summary"]["position_side"] == "LONG"

        # Cheat-proof guard: NEXT_ROUND rejected while position is open
        ws.send_json({"type": "act", "req_id": "a2", "action": "NEXT_ROUND", "actor": "S1 · MICROFM"})
        res_guard = ws.receive_json()
        assert res_guard["ok"] is False
        assert "open" in res_guard["error"].lower()

        # Move price +1.2% @ 100x -> TARGET_HIT WIN, then NEXT_ROUND starts Round #2
        provider.price = 1560.0
        ws.send_json({"type": "act", "req_id": "a3", "action": "HOLD", "actor": "S1 · MICROFM"})
        res_win = ws.receive_json()
        assert res_win["ok"] is True
        assert res_win["round_summary"]["status"] == "WIN"

        ws.send_json({"type": "act", "req_id": "a4", "action": "NEXT_ROUND", "actor": "S1 · MICROFM"})
        res2 = ws.receive_json()
        assert res2["ok"] is True
        assert res2["round"]["round_number"] == 2


def test_arena_candles_aggregates_1s_feed_into_1m_ohlcv_and_flow() -> None:
    provider = _StubPerpProvider(price=1540.0, flow=0.55)
    client = TestClient(_make_test_app(provider))

    resp = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=1m&limit=60")
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "ETH-USDT"
    assert body["tf"] == "1m"
    candles = body["candles"]
    # Stub only exposes 60 raw 1s candles (< 3600), aggregation should still work.
    assert len(candles) == 1
    candle = candles[0]
    assert candle["open"] <= candle["high"]
    assert candle["low"] <= candle["close"]
    assert candle["high"] > candle["low"]
    assert candle["volume"] > 0
    assert -1.0 <= candle["flow"] <= 1.0
    assert candle["timestamp"].endswith("Z")

    bad = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=15x&limit=60")
    assert bad.status_code == 400


class _CandleAlignmentStub(_StubPerpProvider):
    def __init__(self) -> None:
        super().__init__(price=1600.0, flow=0.1)
        self.base_ns = 1_797_984_000_000_000_000
        self.tick_epoch = self.base_ns / 1e9 + 125.0
        self.raw: list[dict[str, object]] = []
        for sec in range(126):
            p = 1500.0 + sec * 0.1
            ts_ns = self.base_ns + sec * 1_000_000_000
            self.raw.append(
                {
                    "open": p - 0.05,
                    "high": p + 0.1,
                    "low": p - 0.1,
                    "close": p,
                    "flow": 0.2,
                    "volume": 1.0,
                    "ts_ns": ts_ns,
                }
            )
        # Future leakage candidates beyond the live tick must be discarded.
        for sec in range(127, 131):
            ts_ns = self.base_ns + sec * 1_000_000_000
            self.raw.append(
                {
                    "open": 9999.0,
                    "high": 9999.0,
                    "low": 9999.0,
                    "close": 9999.0,
                    "flow": 1.0,
                    "volume": 50.0,
                    "ts_ns": ts_ns,
                }
            )
        # Deliberately unsorted to verify deterministic chronological aggregation.
        self.raw.reverse()

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        ts = datetime.fromtimestamp(self.tick_epoch, tz=UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=Ticker(
                symbol=symbol,
                price=Decimal(str(self.price)),
                volume=Decimal("12"),
                timestamp=ts,
            ),
            observed_at=ts,
            max_age_ms=5000,
        )

    def get_recent_candles(self, symbol: str, count: int = 300):
        return list(self.raw)


def test_arena_candles_1m_strict_monotonic_limit_300_and_live_tick_aligned() -> None:
    provider = _CandleAlignmentStub()
    client = TestClient(_make_test_app(provider))

    resp = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=1m&limit=300")
    assert resp.status_code == 200
    body = resp.json()
    assert body["tf"] == "1m"
    candles = body["candles"]
    assert len(candles) == 3
    ts_list = [c["ts_ns"] for c in candles]
    assert ts_list == sorted(ts_list)
    assert len(set(ts_list)) == len(ts_list)
    # Earliest open preserved despite reversed raw input.
    assert candles[0]["open"] == round(1500.0 - 0.05, 6)
    # Future bars beyond live tick are not included and last close matches ticker.
    ticker_ts_ns = int(provider.tick_epoch * 1_000_000_000)
    assert ts_list[-1] <= ticker_ts_ns
    assert candles[-1]["close"] == 1600.0
    assert candles[-1]["high"] >= 1600.0
    assert candles[-1]["low"] <= 1600.0

    resp_1s = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=1s&limit=300")
    assert resp_1s.status_code == 200
    candles_1s = resp_1s.json()["candles"]
    ts_1s = [c["ts_ns"] for c in candles_1s]
    assert len(candles_1s) == 126
    assert ts_1s == sorted(ts_1s)
    assert len(set(ts_1s)) == len(ts_1s)
    assert ts_1s[-1] <= ticker_ts_ns
    assert candles_1s[-1]["close"] == 1600.0

    too_many = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=1m&limit=301")
    assert too_many.status_code == 422


class _HistoricalCandleStub(_StubPerpProvider):
    def __init__(self) -> None:
        super().__init__(price=1600.0, flow=0.1)
        self.base_sec = 1_766_448_000
        self.tick_sec = self.base_sec + 135
        self.hist_calls: list[tuple[str, int]] = []
        self.historical = [
            {
                "open": 1500.0 + idx * 10,
                "high": 1502.0 + idx * 10,
                "low": 1498.0 + idx * 10,
                "close": 1501.0 + idx * 10,
                "volume": 5.0 + idx,
                "flow": 0.2,
                "ts_ns": (self.base_sec + idx * 60) * 1_000_000_000,
            }
            for idx in (2, 0, 1)  # deliberately unsorted
        ]

    def get_historical_1m_candles(self, symbol: str, limit: int = 120):
        self.hist_calls.append((symbol, limit))
        return list(self.historical)

    def get_ticker(self, symbol: str) -> MarketRead[Ticker]:
        ts = datetime.fromtimestamp(self.tick_sec, tz=UTC)
        return MarketRead(
            status=MarketDataStatus.FRESH,
            data=Ticker(
                symbol=symbol,
                price=Decimal(str(self.price)),
                volume=Decimal("12"),
                timestamp=ts,
            ),
            observed_at=ts,
            max_age_ms=5000,
        )

    def get_recent_candles(self, symbol: str, count: int = 300):
        out: list[dict[str, object]] = []
        for offset in range(3):
            sec = self.tick_sec - offset
            price = 1595.0 + offset
            out.append(
                {
                    "open": price - 0.5,
                    "high": price + 1.0,
                    "low": price - 1.0,
                    "close": price,
                    "flow": 0.5,
                    "volume": 1.0,
                    "ts_ns": sec * 1_000_000_000,
                    "bid": price - 0.25,
                    "ask": price + 0.25,
                    "bid_qty": 3.0,
                    "ask_qty": 2.0,
                }
            )
        return out

    def get_bbo(self, symbol: str) -> dict[str, float]:
        return {"bid": 1599.5, "ask": 1600.5, "bid_qty": 4.0, "ask_qty": 3.0}


def test_arena_candles_prefers_bitget_rest_history_and_merges_live_tail() -> None:
    provider = _HistoricalCandleStub()
    client = TestClient(_make_test_app(provider))

    resp = client.get("/api/v1/arena/candles?symbol=ETH-USDT&tf=1m&limit=60")
    assert resp.status_code == 200
    body = resp.json()
    assert provider.hist_calls == [("ETH-USDT", 60)]
    candles = body["candles"]
    assert len(candles) == 3
    ts_list = [c["ts_ns"] for c in candles]
    assert ts_list == [c * 1_000_000_000 for c in (provider.base_sec, provider.base_sec + 60, provider.base_sec + 120)]
    assert ts_list == sorted(ts_list)
    assert len(set(ts_list)) == len(ts_list)
    # Earliest historical open preserved, final tail pinned/merged to live tick.
    assert candles[0]["open"] == 1500.0
    assert candles[-1]["close"] == 1600.0
    assert candles[-1]["high"] >= 1600.0
    assert candles[-1]["low"] <= 1600.0
    # Live BBO is attached to the latest candle.
    assert candles[-1]["bid"] == 1599.5
    assert candles[-1]["ask"] == 1600.5
    assert candles[-1]["bid_qty"] == 4.0
    assert candles[-1]["ask_qty"] == 3.0
