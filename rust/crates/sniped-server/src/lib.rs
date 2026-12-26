//! Axum HTTP gateway exposing the M1 arena endpoints with Python-compatible JSON.

use std::sync::Arc;

use axum::extract::{Query, State};
use axum::http::StatusCode;
use axum::response::IntoResponse;
use axum::routing::get;
use axum::{Json, Router};
use serde::Deserialize;
use serde_json::{json, Value};
use sniped_core::{
    round_to, ArenaCandlesResponse, ArenaMarketsResponse, BboSnapshot, CandleBar, HealthResponse,
    MarketMeta, Symbol,
};
use sniped_market::{
    aggregate_bars, merge_historical_1m, MarketEngine,
};
use tower_http::cors::CorsLayer;

#[derive(Clone)]
struct AppState {
    engine: MarketEngine,
}

/// Build the Axum router for the SNIPED V2 M1 gateway.
pub fn router(engine: MarketEngine) -> Router {
    let state = Arc::new(AppState { engine });
    Router::new()
        .route("/health", get(health))
        .route("/api/v1/arena/markets", get(list_markets))
        .route("/api/v1/arena/candles", get(get_candles))
        .layer(CorsLayer::permissive())
        .with_state(state)
}

async fn health() -> Json<HealthResponse> {
    Json(HealthResponse::ok())
}

async fn list_markets(State(state): State<Arc<AppState>>) -> Json<ArenaMarketsResponse> {
    let markets = Symbol::ARENA_MARKETS
        .iter()
        .copied()
        .map(|symbol| build_market_meta(&state.engine, symbol))
        .collect();
    Json(ArenaMarketsResponse { markets })
}

fn build_market_meta(engine: &MarketEngine, symbol: Symbol) -> MarketMeta {
    let mut meta = MarketMeta::for_symbol(symbol);
    let candles = engine.get_recent_candles(symbol, 60);
    let Some(last) = candles.last() else {
        return meta;
    };
    meta.available = true;
    let first = candles.first().unwrap_or(last);
    let first_open = if first.open.is_finite() && first.open > 0.0 {
        first.open
    } else if first.close.is_finite() && first.close > 0.0 {
        first.close
    } else {
        0.0
    };
    let last_close = last.close;
    if last_close.is_finite() && last_close > 0.0 {
        meta.mark_price = Some(round_to(last_close, 4));
        if first_open > 0.0 {
            meta.change_60s_pct = Some(round_to(
                (last_close - first_open) / first_open * 100.0,
                3,
            ));
        }
        let hi = candles
            .iter()
            .map(|bar| {
                if bar.high.is_finite() && bar.high > 0.0 {
                    bar.high
                } else {
                    last_close
                }
            })
            .fold(f64::NEG_INFINITY, f64::max);
        let lo = candles
            .iter()
            .map(|bar| {
                if bar.low.is_finite() && bar.low > 0.0 {
                    bar.low
                } else {
                    last_close
                }
            })
            .fold(f64::INFINITY, f64::min);
        meta.vol_60s_bps = Some(round_to((hi - lo) / last_close * 10_000.0, 1));
        let volume_usdt: f64 = candles
            .iter()
            .map(|bar| {
                let volume = if bar.volume.is_finite() && bar.volume > 0.0 {
                    bar.volume
                } else {
                    0.0
                };
                let close = if bar.close.is_finite() && bar.close > 0.0 {
                    bar.close
                } else {
                    last_close
                };
                volume * close
            })
            .sum();
        meta.volume_60s_usdt = Some(round_to(volume_usdt, 2));
    }
    meta
}

#[derive(Debug, Default, Deserialize)]
struct CandlesQuery {
    symbol: Option<String>,
    tf: Option<String>,
    timeframe: Option<String>,
    limit: Option<i64>,
}

fn error_response(status: StatusCode, detail: impl Into<String>) -> (StatusCode, Json<Value>) {
    (status, Json(json!({"detail": detail.into()})))
}

async fn get_candles(
    State(state): State<Arc<AppState>>,
    Query(query): Query<CandlesQuery>,
) -> Result<Json<ArenaCandlesResponse>, (StatusCode, Json<Value>)> {
    let raw_symbol = query.symbol.unwrap_or_else(|| "ETH-USDT".to_string());
    let normalized_symbol = raw_symbol.trim().to_ascii_uppercase();
    if normalized_symbol.is_empty() || normalized_symbol.chars().any(char::is_whitespace) {
        return Err(error_response(
            StatusCode::BAD_REQUEST,
            format!("Invalid symbol: {raw_symbol}"),
        ));
    }
    let raw_tf = query
        .tf
        .or(query.timeframe)
        .unwrap_or_else(|| "1m".to_string());
    let timeframe = raw_tf.trim().to_ascii_lowercase();
    let bucket_seconds: i64 = if matches!(timeframe.as_str(), "1m" | "60s" | "m1" | "1min") {
        60
    } else if matches!(timeframe.as_str(), "1s" | "s1" | "1sec") {
        1
    } else {
        return Err(error_response(
            StatusCode::BAD_REQUEST,
            format!("Unsupported timeframe: {raw_tf}"),
        ));
    };
    let tf_out = if bucket_seconds == 60 { "1m" } else { "1s" };
    let limit = query.limit.unwrap_or(60);
    if !(1..=300).contains(&limit) {
        return Err(error_response(
            StatusCode::BAD_REQUEST,
            format!("limit must be between 1 and 300, got {limit}"),
        ));
    }
    let limit_usize = limit as usize;
    let Some(symbol) = Symbol::parse_symbol(&normalized_symbol).ok() else {
        return Ok(Json(ArenaCandlesResponse {
            symbol: normalized_symbol,
            tf: tf_out.to_string(),
            candles: Vec::new(),
        }));
    };

    // Pin aggregated candles to the current live tick / BBO.
    let live_ticker = state.engine.get_ticker(symbol);
    let live_tick_epoch = live_ticker
        .filter(|ticker| ticker.price.is_finite() && ticker.price > 0.0)
        .map(|ticker| ticker.ts_ms as f64 / 1000.0);
    let live_tick_price = live_ticker
        .filter(|ticker| ticker.price.is_finite() && ticker.price > 0.0)
        .map(|ticker| ticker.price);
    let live_bbo = state.engine.get_bbo(symbol);

    let historical_1m = if bucket_seconds == 60 {
        state
            .engine
            .get_historical_1m(symbol, limit_usize)
            .await
    } else {
        Vec::new()
    };

    let recent_count: i64 = if bucket_seconds == 60 {
        if historical_1m.is_empty() {
            limit * bucket_seconds
        } else {
            (limit * bucket_seconds).min(600)
        }
    } else {
        limit * bucket_seconds
    };
    let raw_candles = state
        .engine
        .get_recent_candles(symbol, recent_count.max(1) as usize);

    let mut candles = if bucket_seconds == 60 && !historical_1m.is_empty() {
        merge_historical_1m(&historical_1m, &raw_candles, limit_usize, live_tick_epoch)
    } else {
        aggregate_bars(
            &raw_candles,
            bucket_seconds,
            limit_usize,
            live_tick_epoch,
        )
    };

    if let Some(live_price) = live_tick_price {
        pin_last_candle(&mut candles, live_price, live_bbo);
    }

    Ok(Json(ArenaCandlesResponse {
        symbol: symbol.as_str().to_string(),
        tf: tf_out.to_string(),
        candles,
    }))
}

fn optional_non_negative(value: f64) -> Option<f64> {
    if value.is_finite() && value >= 0.0 {
        Some(value)
    } else {
        None
    }
}

fn pin_last_candle(candles: &mut [CandleBar], live_price: f64, live_bbo: Option<BboSnapshot>) {
    let Some(last) = candles.last_mut() else {
        return;
    };
    if !live_price.is_finite() || live_price <= 0.0 {
        return;
    }
    let rounded_live = round_to(live_price, 6);
    let live_bid = live_bbo
        .map(|bbo| bbo.bid)
        .filter(|bid| bid.is_finite() && *bid > 0.0);
    let live_ask = live_bbo
        .map(|bbo| bbo.ask)
        .filter(|ask| ask.is_finite() && *ask > 0.0);
    let has_valid_live_bbo = match (live_bid, live_ask) {
        (Some(bid), Some(ask)) => ask >= bid,
        _ => false,
    };
    let used_bid = if has_valid_live_bbo { live_bid } else { last.bid };
    let used_ask = if has_valid_live_bbo { live_ask } else { last.ask };
    let used_bid_qty = if used_bid.is_some() && used_bid == live_bid {
        live_bbo.and_then(|bbo| optional_non_negative(bbo.bid_qty))
    } else {
        last.bid_qty
    };
    let used_ask_qty = if used_ask.is_some() && used_ask == live_ask {
        live_bbo.and_then(|bbo| optional_non_negative(bbo.ask_qty))
    } else {
        last.ask_qty
    };
    last.high = round_to(last.high.max(rounded_live), 6);
    last.low = round_to(last.low.min(rounded_live), 6);
    last.close = rounded_live;
    last.bid = used_bid;
    last.ask = used_ask;
    last.bid_qty = used_bid_qty;
    last.ask_qty = used_ask_qty;
}

/// Return an error response from the HTTP layer (kept public for integration tests).
pub fn bad_request(message: &str) -> impl IntoResponse {
    (StatusCode::BAD_REQUEST, Json(json!({"detail": message})))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::{to_bytes, Body};
    use axum::http::Request;
    use sniped_core::MarketConfig;
    use sniped_market::ManualClock;
    use tower::ServiceExt;

    fn test_engine(now_ms: i64) -> (MarketEngine, Arc<ManualClock>) {
        let clock = Arc::new(ManualClock::new(now_ms));
        let engine = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
        (engine, clock)
    }

    fn feed_eth_ticks(engine: &MarketEngine) {
        // sec 1000: buy 100 @ 100.0
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "ETHUSDT"},
                "data": [{"price": "100.0", "size": "2", "side": "buy", "ts": "1000000"}]
            })
            .to_string(),
        );
        // sec 1002: sell 2 @ 102.0 (sec 1001 is a gap to be flat-filled)
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "ETHUSDT"},
                "data": [{"price": "102.0", "size": "2", "side": "sell", "ts": "1002000"}]
            })
            .to_string(),
        );
        // live ticker at 1003.5s pins the last candle and BBO
        engine.ingest_text(
            &json!({
                "arg": {"channel": "ticker", "instId": "ETHUSDT"},
                "data": [{
                    "instId": "ETHUSDT",
                    "lastPr": "102.5",
                    "bidPr": "102.4",
                    "askPr": "102.6",
                    "bidSz": "5",
                    "askSz": "7",
                    "baseVolume": "1000",
                    "ts": "1003500"
                }]
            })
            .to_string(),
        );
    }

    async fn get_json(router: Router, uri: &str) -> (StatusCode, Value) {
        let response = router
            .oneshot(
                Request::builder()
                    .uri(uri)
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        let status = response.status();
        let bytes = to_bytes(response.into_body(), usize::MAX).await.unwrap();
        let value: Value = serde_json::from_slice(&bytes).unwrap();
        (status, value)
    }

    #[tokio::test]
    async fn health_returns_ok_rust() {
        let (engine, _clock) = test_engine(1_003_500);
        let (status, body) = get_json(router(engine), "/health").await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(body, json!({"status": "ok", "engine": "rust"}));
    }

    #[tokio::test]
    async fn markets_route_matches_python_schema_and_fees() {
        let (engine, _clock) = test_engine(1_003_500);
        feed_eth_ticks(&engine);
        let (status, body) = get_json(router(engine), "/api/v1/arena/markets").await;
        assert_eq!(status, StatusCode::OK);
        let markets = body["markets"].as_array().unwrap();
        assert_eq!(markets.len(), 8);
        let expected_keys: Vec<&str> = vec![
            "symbol",
            "category",
            "fee_group",
            "taker_fee_rate",
            "taker_fee_bps",
            "round_trip_fee_bps",
            "mark_price",
            "change_60s_pct",
            "vol_60s_bps",
            "volume_60s_usdt",
            "available",
        ];
        for market in markets {
            let object = market.as_object().unwrap();
            for key in &expected_keys {
                assert!(object.contains_key(*key), "missing key {key}");
            }
            assert_eq!(object.len(), expected_keys.len());
        }
        let eth = &markets[0];
        assert_eq!(eth["symbol"], "ETH-USDT");
        assert_eq!(eth["category"], "CRYPTO");
        assert_eq!(eth["fee_group"], "A");
        assert_eq!(eth["taker_fee_rate"], 0.00015);
        assert_eq!(eth["taker_fee_bps"], 1.5);
        assert_eq!(eth["round_trip_fee_bps"], 3.0);
        assert_eq!(eth["available"], true);
        assert_eq!(eth["mark_price"], 102.5);
        assert_eq!(eth["change_60s_pct"], 2.5);
        assert_eq!(eth["vol_60s_bps"], 243.9);
        let vol = eth["volume_60s_usdt"].as_f64().unwrap();
        assert!(vol > 0.0);

        let sui = markets
            .iter()
            .find(|m| m["symbol"] == "SUI-USDT")
            .unwrap();
        assert_eq!(sui["fee_group"], "B");
        assert_eq!(sui["taker_fee_bps"], 2.0);
        assert_eq!(sui["available"], false);
        let nvda = markets
            .iter()
            .find(|m| m["symbol"] == "NVDA-USDT")
            .unwrap();
        assert_eq!(nvda["category"], "RWA");
        assert_eq!(nvda["fee_group"], "C");
        assert_eq!(nvda["taker_fee_rate"], 0.000065);
        assert_eq!(nvda["taker_fee_bps"], 0.65);
        assert_eq!(nvda["round_trip_fee_bps"], 1.3);
    }

    #[tokio::test]
    async fn candles_1s_route_matches_contract_and_is_continuous() {
        let (engine, _clock) = test_engine(1_003_500);
        feed_eth_ticks(&engine);
        let (status, body) = get_json(
            router(engine),
            "/api/v1/arena/candles?symbol=ETH-USDT&timeframe=1s&limit=4",
        )
        .await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(body["symbol"], "ETH-USDT");
        assert_eq!(body["tf"], "1s");
        let candles = body["candles"].as_array().unwrap();
        assert_eq!(candles.len(), 4);
        let expected_keys: Vec<&str> = vec![
            "open", "high", "low", "close", "volume", "flow", "timestamp", "ts_ns", "bid", "ask",
            "bid_qty", "ask_qty",
        ];
        for candle in candles {
            let object = candle.as_object().unwrap();
            for key in &expected_keys {
                assert!(object.contains_key(*key), "missing key {key}");
            }
            assert_eq!(object.len(), expected_keys.len());
        }
        // ts strictly monotonic 1s apart
        let ts: Vec<i64> = candles
            .iter()
            .map(|c| c["ts_ns"].as_i64().unwrap())
            .collect();
        assert_eq!(ts, vec![1_000_000_000_000, 1_001_000_000_000, 1_002_000_000_000, 1_003_000_000_000]);
        // open == prev close for every adjacent bar
        for pair in candles.windows(2) {
            assert_eq!(pair[0]["close"], pair[1]["open"]);
        }
        // gap second 1001 is flat, zero volume
        assert_eq!(candles[1]["open"], 100.0);
        assert_eq!(candles[1]["close"], 100.0);
        assert_eq!(candles[1]["volume"], 0.0);
        // bar 1002 pinned open to 100, close 102, flow -1.0
        assert_eq!(candles[2]["open"], 100.0);
        assert_eq!(candles[2]["close"], 102.0);
        assert_eq!(candles[2]["flow"], -1.0);
        // latest bar pinned to live ticker price/BBO
        let last = &candles[3];
        assert_eq!(last["open"], 102.0);
        assert_eq!(last["close"], 102.5);
        assert_eq!(last["high"], 102.5);
        assert_eq!(last["low"], 102.0);
        assert_eq!(last["bid"], 102.4);
        assert_eq!(last["ask"], 102.6);
        assert_eq!(last["bid_qty"], 5.0);
        assert_eq!(last["ask_qty"], 7.0);
        assert_eq!(last["timestamp"], "1970-01-01T00:16:43Z");
    }

    #[tokio::test]
    async fn candles_1m_route_aggregates_and_accepts_tf_alias() {
        let (engine, clock) = test_engine(180_000);
        // minute 60: trades at 60s and 90s; minute 120: trade at 120s
        for (ts, price, size, side) in [
            ("60000", "100.0", "1", "buy"),
            ("90000", "101.0", "2", "sell"),
            ("120000", "102.0", "3", "buy"),
        ] {
            engine.ingest_text(
                &json!({
                    "arg": {"channel": "trade", "instId": "SOLUSDT"},
                    "data": [{"price": price, "size": size, "side": side, "ts": ts}]
                })
                .to_string(),
            );
        }
        clock.set_ms(120_000);
        let (status, body) = get_json(
            router(engine),
            "/api/v1/arena/candles?symbol=SOL-USDT&tf=1m&limit=2",
        )
        .await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(body["tf"], "1m");
        let candles = body["candles"].as_array().unwrap();
        assert_eq!(candles.len(), 2);
        assert_eq!(candles[0]["ts_ns"], 60_000_000_000i64);
        assert_eq!(candles[0]["open"], 100.0);
        assert_eq!(candles[0]["close"], 101.0);
        assert_eq!(candles[0]["volume"], 3.0);
        assert_eq!(candles[0]["flow"], -0.3333);
        assert_eq!(candles[1]["ts_ns"], 120_000_000_000i64);
        assert_eq!(candles[1]["open"], 101.0);
        assert_eq!(candles[1]["close"], 102.0);
        assert_eq!(candles[1]["volume"], 3.0);
    }

    #[tokio::test]
    async fn candles_rejects_invalid_timeframe_and_limit() {
        let (engine, _clock) = test_engine(1_000_000);
        let (status, body) = get_json(
            router(engine.clone()),
            "/api/v1/arena/candles?symbol=ETH-USDT&timeframe=5m&limit=10",
        )
        .await;
        assert_eq!(status, StatusCode::BAD_REQUEST);
        assert!(body["detail"].as_str().unwrap().contains("Unsupported timeframe"));

        let (status, _body) = get_json(
            router(engine),
            "/api/v1/arena/candles?symbol=ETH-USDT&timeframe=1s&limit=301",
        )
        .await;
        assert_eq!(status, StatusCode::BAD_REQUEST);
    }
}
