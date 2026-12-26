//! Core `/api/v1/arena/*` handlers (markets, candles, stats, rounds, actions).

use axum::body::Bytes;
use axum::extract::{Path, Query, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::Json;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sniped_arena::{
    ActionOptions, ArenaActionType, ArenaAgentPolicy, ArenaConditionalTriggers, ArenaError,
    ArenaPlayerStats, ArenaRoundSnapshot,
};
use sniped_core::{
    round_to, ArenaCandlesResponse, ArenaMarketsResponse, BboSnapshot, CandleBar, HealthResponse,
    MarketMeta, Symbol,
};
use sniped_market::{aggregate_bars, merge_historical_1m};

use crate::state::{
    json_error, parse_bool_query, parse_json_body, parse_required_uuid, require_principal,
    validation_error, AppState,
};

pub async fn health() -> Json<HealthResponse> {
    Json(HealthResponse::ok())
}

fn build_market_meta(engine: &sniped_market::MarketEngine, symbol: Symbol) -> MarketMeta {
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
            meta.change_60s_pct = Some(round_to((last_close - first_open) / first_open * 100.0, 3));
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

pub async fn list_markets(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(response) = require_principal(&state, &headers, true).await {
        return response;
    }
    let markets = Symbol::ARENA_MARKETS
        .iter()
        .copied()
        .map(|symbol| build_market_meta(&state.market, symbol))
        .collect();
    Json(ArenaMarketsResponse { markets }).into_response()
}

#[derive(Debug, Default, Deserialize)]
pub struct CandlesQuery {
    symbol: Option<String>,
    tf: Option<String>,
    timeframe: Option<String>,
    limit: Option<i64>,
}

fn error_response(status: StatusCode, detail: impl Into<String>) -> (StatusCode, Json<Value>) {
    (status, Json(json!({"detail": detail.into()})))
}

pub async fn get_candles(
    State(state): State<AppState>,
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

    let live_ticker = state.market.get_ticker(symbol);
    let live_tick_epoch = live_ticker
        .filter(|ticker| ticker.price.is_finite() && ticker.price > 0.0)
        .map(|ticker| ticker.ts_ms as f64 / 1000.0);
    let live_tick_price = live_ticker
        .filter(|ticker| ticker.price.is_finite() && ticker.price > 0.0)
        .map(|ticker| ticker.price);
    let live_bbo = state.market.get_bbo(symbol);

    let historical_1m = if bucket_seconds == 60 {
        state.market.get_historical_1m(symbol, limit_usize).await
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
        .market
        .get_recent_candles(symbol, recent_count.max(1) as usize);

    let mut candles = if bucket_seconds == 60 && !historical_1m.is_empty() {
        merge_historical_1m(&historical_1m, &raw_candles, limit_usize, live_tick_epoch)
    } else {
        aggregate_bars(&raw_candles, bucket_seconds, limit_usize, live_tick_epoch)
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

pub async fn get_stats(State(state): State<AppState>, headers: HeaderMap) -> Response {
    let principal = match require_principal(&state, &headers, true).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let stats: ArenaPlayerStats = state.arena.get_stats(principal.user_id);
    Json(stats).into_response()
}

#[derive(Debug, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct StartArenaRoundRequest {
    symbol: String,
    initial_margin: i64,
    base_leverage: i64,
}

impl Default for StartArenaRoundRequest {
    fn default() -> Self {
        Self {
            symbol: "ETH-USDT".to_string(),
            initial_margin: 10,
            base_leverage: 100,
        }
    }
}

pub async fn start_round(
    State(state): State<AppState>,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let principal = match require_principal(&state, &headers, true).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let payload: StartArenaRoundRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    let symbol_len = payload.symbol.chars().count();
    if !(3..=24).contains(&symbol_len) {
        return validation_error("symbol must be between 3 and 24 characters");
    }
    if !matches!(payload.initial_margin, 1 | 5 | 10) {
        return validation_error("initial_margin must be one of 1, 5, 10");
    }
    if !matches!(payload.base_leverage, 50 | 100 | 200) {
        return validation_error("base_leverage must be one of 50, 100, 200");
    }
    let snapshot = state.arena.start_round(
        principal.user_id,
        &payload.symbol,
        payload.initial_margin as f64,
        payload.base_leverage as u32,
        None,
    );
    (StatusCode::CREATED, Json(snapshot)).into_response()
}

#[derive(Debug, Serialize)]
struct ActiveRoundResponse {
    round: Option<ArenaRoundSnapshot>,
    policy: ArenaAgentPolicy,
    triggers: ArenaConditionalTriggers,
}

#[derive(Debug, Default, Deserialize)]
pub struct ActiveRoundQuery {
    auto_start: Option<String>,
}

pub async fn get_active_round(
    State(state): State<AppState>,
    headers: HeaderMap,
    Query(query): Query<ActiveRoundQuery>,
) -> Response {
    let principal = match require_principal(&state, &headers, true).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let auto_start = match parse_bool_query(query.auto_start.as_deref(), false) {
        Ok(value) => value,
        Err(message) => return validation_error(message),
    };
    let round = state.arena.get_active_round(principal.user_id, auto_start);
    let policy = state.arena.get_policy(principal.user_id);
    let triggers = state.arena.get_triggers(principal.user_id);
    Json(ActiveRoundResponse {
        round,
        policy,
        triggers,
    })
    .into_response()
}

pub async fn get_round(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(round_id): Path<String>,
) -> Response {
    let principal = match require_principal(&state, &headers, true).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let round_id = match parse_required_uuid(&round_id, "round_id") {
        Ok(round_id) => round_id,
        Err(response) => return response,
    };
    match state.arena.get_round(principal.user_id, round_id) {
        Ok(snapshot) => Json(snapshot).into_response(),
        Err(error) => map_arena_error(error),
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct ArenaActionRequest {
    action_type: ArenaActionType,
}

pub async fn submit_action(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(round_id): Path<String>,
    body: Bytes,
) -> Response {
    let principal = match require_principal(&state, &headers, true).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let round_id = match parse_required_uuid(&round_id, "round_id") {
        Ok(round_id) => round_id,
        Err(response) => return response,
    };
    let payload: ArenaActionRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    match state.arena.execute_action(
        principal.user_id,
        round_id,
        payload.action_type,
        ActionOptions::default(),
    ) {
        Ok(snapshot) => Json(snapshot).into_response(),
        Err(error) => map_arena_error(error),
    }
}

pub fn map_arena_error(error: ArenaError) -> Response {
    match error {
        ArenaError::RoundNotFound => json_error(StatusCode::NOT_FOUND, "Arena round not found."),
        ArenaError::RoundFinished => json_error(StatusCode::CONFLICT, "Round has already settled."),
        ArenaError::AgentPaused => json_error(
            StatusCode::CONFLICT,
            "Agent execution is paused by operator.",
        ),
        ArenaError::SlippageExceeded(message) => json_error(StatusCode::CONFLICT, message),
        ArenaError::InvalidValue(message) => validation_error(message),
    }
}
