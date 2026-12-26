use std::sync::Arc;

use axum::body::{to_bytes, Body};
use axum::http::{HeaderMap, Method, Request, StatusCode};
use axum::Router;
use serde_json::{json, Value};
use sniped_arena::{ArenaEngine, ManualArenaClock, MarketEngineAdapter};
use sniped_auth::{AuthService, AuthSettings};
use sniped_core::MarketConfig;
use sniped_market::{ManualClock, MarketEngine};
use sniped_server::{build_router, AppState};
use tower::ServiceExt;

fn test_settings() -> AuthSettings {
    AuthSettings::new("test-signing-secret-for-authentication-integration").unwrap()
}

fn test_state(now_ms: i64) -> (AppState, Arc<ManualClock>, Arc<ManualArenaClock>) {
    let clock = Arc::new(ManualClock::new(now_ms));
    let market = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
    let adapter = Arc::new(MarketEngineAdapter::new(market.clone()));
    let arena_clock = Arc::new(ManualArenaClock::new(now_ms as f64 / 1000.0));
    let arena = ArenaEngine::with_clock(arena_clock.clone(), adapter);
    let auth = AuthService::memory(test_settings());
    let state = AppState::new(market, arena, auth);
    (state, clock, arena_clock)
}

async fn request_full(
    app: &Router,
    method: Method,
    uri: &str,
    token: Option<&str>,
    body: Option<Value>,
) -> (StatusCode, HeaderMap, Value) {
    let mut builder = Request::builder().method(method).uri(uri);
    if let Some(token) = token {
        builder = builder.header("authorization", format!("Bearer {token}"));
    }
    let request = match body {
        Some(value) => builder
            .header("content-type", "application/json")
            .body(Body::from(value.to_string()))
            .unwrap(),
        None => builder.body(Body::empty()).unwrap(),
    };
    let response = app.clone().oneshot(request).await.unwrap();
    let status = response.status();
    let headers = response.headers().clone();
    let bytes = to_bytes(response.into_body(), usize::MAX).await.unwrap();
    let json = if bytes.is_empty() {
        Value::Null
    } else {
        serde_json::from_slice(&bytes).unwrap_or(Value::Null)
    };
    (status, headers, json)
}

async fn register_and_login(app: &Router) -> (String, String) {
    let (status, _, body) = request_full(
        app,
        Method::POST,
        "/auth/register",
        None,
        Some(json!({
            "email": "pilot@example.com",
            "username": "Pilot_User",
            "password": "SecurePilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED, "registration failed: {body}");
    let user_id = body["user_id"].as_str().unwrap().to_string();
    let (status, _, login) = request_full(
        app,
        Method::POST,
        "/auth/login",
        None,
        Some(json!({
            "email": "pilot@example.com",
            "password": "SecurePilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "login failed: {login}");
    let token = login["access_token"].as_str().unwrap().to_string();
    (user_id, token)
}

fn feed_eth_ticks(engine: &MarketEngine) {
    engine.ingest_text(
        &json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{"price": "100.0", "size": "2", "side": "buy", "ts": "1000000"}]
        })
        .to_string(),
    );
    engine.ingest_text(
        &json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{"price": "102.0", "size": "2", "side": "sell", "ts": "1002000"}]
        })
        .to_string(),
    );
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

#[tokio::test]
async fn auth_routes_match_python_contract() {
    let (state, _clock, _arena_clock) = test_state(1_000_000);
    let app = build_router(state);

    let (status, _, body) = request_full(&app, Method::GET, "/health", None, None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body, json!({"status": "ok", "engine": "rust"}));

    let preflight = app
        .clone()
        .oneshot(
            Request::builder()
                .method(Method::OPTIONS)
                .uri("/auth/login")
                .header("origin", "http://localhost:5173")
                .header("access-control-request-method", "POST")
                .header("access-control-request-headers", "authorization,content-type")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert!(preflight.status().is_success());
    assert_eq!(
        preflight.headers().get("access-control-allow-origin").unwrap(),
        "http://localhost:5173"
    );
    assert_eq!(
        preflight.headers().get("access-control-allow-credentials").unwrap(),
        "true"
    );

    let (status, headers, body) =
        request_full(&app, Method::GET, "/auth/me", None, None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert_eq!(headers.get("www-authenticate").unwrap(), "Bearer");
    assert_eq!(body, json!({"detail": "Authentication is required."}));

    let (status, _, body) = request_full(
        &app,
        Method::POST,
        "/auth/register",
        None,
        Some(json!({
            "email": "pilot@example.com",
            "username": "pilot_user",
            "password": "short1",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
    assert!(body["detail"].is_array());

    let (status, _, created) = request_full(
        &app,
        Method::POST,
        "/auth/register",
        None,
        Some(json!({
            "email": "Pilot@Example.com",
            "username": "Pilot_User",
            "password": "SecurePilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED);
    assert_eq!(created["username"], "pilot_user");
    assert!(created["user_id"].is_string());
    assert!(created["created_at"].is_string());

    let (status, _, duplicate) = request_full(
        &app,
        Method::POST,
        "/auth/register",
        None,
        Some(json!({
            "email": "pilot@example.com",
            "username": "pilot_user",
            "password": "SecurePilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);
    assert_eq!(
        duplicate,
        json!({"detail": "Email or username is already registered."})
    );

    let (status, _, wrong) = request_full(
        &app,
        Method::POST,
        "/auth/login",
        None,
        Some(json!({
            "email": "pilot@example.com",
            "password": "IncorrectPilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert_eq!(wrong, json!({"detail": "Invalid email or password."}));

    let (status, _, tokens) = request_full(
        &app,
        Method::POST,
        "/auth/login",
        None,
        Some(json!({
            "email": "PILOT@example.com",
            "password": "SecurePilot123",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(tokens["expires_in"], 900);
    let access = tokens["access_token"].as_str().unwrap().to_string();
    let refresh = tokens["refresh_token"].as_str().unwrap().to_string();

    let (status, _, me) = request_full(&app, Method::GET, "/auth/me", Some(&access), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(me["user_id"], created["user_id"]);

    for path in ["/api/v1/user/profile", "/auth/profile"] {
        let (status, _, profile) =
            request_full(&app, Method::GET, path, Some(&access), None).await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(
            profile,
            json!({
                "username": "pilot_user",
                "display_name": "pilot_user",
                "avatar": null,
                "level": 1,
                "xp": 0,
                "ranking": null,
                "achievements": [],
                "statistics": {},
            })
        );
    }

    let (status, _, updated) = request_full(
        &app,
        Method::PATCH,
        "/api/v1/user/profile",
        Some(&access),
        Some(json!({
            "display_name": "Chart Pilot",
            "avatar_url": "https://cdn.example.com/avatars/pilot.png",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(updated["display_name"], "Chart Pilot");
    assert_eq!(updated["avatar"], "https://cdn.example.com/avatars/pilot.png");

    let (status, _, _rejected) = request_full(
        &app,
        Method::PATCH,
        "/api/v1/user/profile",
        Some(&access),
        Some(json!({"level": 99, "xp": 12345})),
    )
    .await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);

    let (status, _, rotated) = request_full(
        &app,
        Method::POST,
        "/auth/refresh",
        None,
        Some(json!({"refresh_token": refresh})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_ne!(rotated["access_token"], tokens["access_token"]);
    assert_ne!(rotated["refresh_token"], tokens["refresh_token"]);
    let rotated_access = rotated["access_token"].as_str().unwrap().to_string();

    let (status, _, _) = request_full(&app, Method::GET, "/auth/me", Some(&access), None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    let (status, _, _) = request_full(
        &app,
        Method::POST,
        "/auth/logout",
        Some(&rotated_access),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (status, _, _) =
        request_full(&app, Method::GET, "/auth/me", Some(&rotated_access), None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn arena_http_routes_match_python_contract() {
    let (state, clock, arena_clock) = test_state(1_003_500);
    feed_eth_ticks(&state.market);
    let app = build_router(state);
    let (_user_id, token) = register_and_login(&app).await;

    // Public candles feed remains unauthenticated and matches the M1 contract.
    let (status, _, _) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/candles?symbol=ETH-USDT&timeframe=1s&limit=4",
        None,
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    let (status, _, candles) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/candles?symbol=ETH-USDT&timeframe=1s&limit=4",
        None,
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(candles["symbol"], "ETH-USDT");
    assert_eq!(candles["tf"], "1s");
    let candle_list = candles["candles"].as_array().unwrap();
    assert_eq!(candle_list.len(), 4);
    let expected_candle_keys: Vec<&str> = vec![
        "open", "high", "low", "close", "volume", "flow", "timestamp", "ts_ns", "bid", "ask",
        "bid_qty", "ask_qty",
    ];
    for candle in candle_list {
        let object = candle.as_object().unwrap();
        for key in &expected_candle_keys {
            assert!(object.contains_key(*key), "missing candle key {key}");
        }
        assert_eq!(object.len(), expected_candle_keys.len());
    }
    for pair in candle_list.windows(2) {
        assert_eq!(pair[0]["close"], pair[1]["open"]);
    }

    let (status, _, _) =
        request_full(&app, Method::GET, "/api/v1/arena/markets", None, None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    let (status, _, markets) =
        request_full(&app, Method::GET, "/api/v1/arena/markets", Some(&token), None).await;
    assert_eq!(status, StatusCode::OK);
    let market_list = markets["markets"].as_array().unwrap();
    assert_eq!(market_list.len(), 8);
    let expected_market_keys: Vec<&str> = vec![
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
    for market in market_list {
        let object = market.as_object().unwrap();
        for key in &expected_market_keys {
            assert!(object.contains_key(*key), "missing market key {key}");
        }
        assert_eq!(object.len(), expected_market_keys.len());
    }
    let eth = &market_list[0];
    assert_eq!(eth["symbol"], "ETH-USDT");
    assert_eq!(eth["fee_group"], "A");
    assert_eq!(eth["taker_fee_bps"], 1.5);
    assert_eq!(eth["round_trip_fee_bps"], 3.0);
    assert_eq!(eth["available"], true);
    assert_eq!(eth["mark_price"], 102.5);
    let nvda = market_list
        .iter()
        .find(|m| m["symbol"] == "NVDA-USDT")
        .unwrap();
    assert_eq!(nvda["category"], "RWA");
    assert_eq!(nvda["fee_group"], "C");
    assert_eq!(nvda["taker_fee_rate"], 0.000065);

    let (status, _, stats) =
        request_full(&app, Method::GET, "/api/v1/arena/stats", Some(&token), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(
        stats,
        json!({
            "rounds_played": 0,
            "wins": 0,
            "losses": 0,
            "win_streak": 0,
            "cumulative_pnl": 0.0,
            "cumulative_fees": 0.0,
        })
    );

    let (status, _, active) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/rounds/active",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert!(active["round"].is_null());
    assert_eq!(active["policy"]["policy_version"], 1);
    assert_eq!(active["triggers"]["version"], 0);
    assert_eq!(active["triggers"]["enabled"], false);

    let (status, _, invalid_round) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/rounds",
        Some(&token),
        Some(json!({"symbol": "ETH-USDT", "initial_margin": 2, "base_leverage": 100})),
    )
    .await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
    assert!(invalid_round["detail"].is_array());

    let (status, _, round) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/rounds",
        Some(&token),
        Some(json!({"symbol": "ETH-USDT", "initial_margin": 10, "base_leverage": 100})),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED);
    let snapshot_keys: Vec<&str> = vec![
        "round_id",
        "round_number",
        "symbol",
        "status",
        "end_reason",
        "initial_margin",
        "target_profit",
        "base_leverage",
        "effective_leverage",
        "duration_seconds",
        "remaining_seconds",
        "timer_active",
        "balance",
        "unrealized_pnl",
        "equity",
        "net_pnl",
        "peak_pnl",
        "fee_group",
        "taker_fee_rate",
        "fees_paid",
        "trade_count",
        "position_side",
        "position_stacks",
        "entry_price",
        "liquidation_price",
        "target_price",
        "mark_price",
        "flow",
        "market_dimensions",
        "trailing_lock_armed",
        "trailing_peak_pnl",
        "skills",
        "history",
        "events",
        "stats",
        "agent_indicators",
    ];
    for key in &snapshot_keys {
        assert!(round.get(*key).is_some(), "missing snapshot key {key}");
    }
    assert_eq!(round.as_object().unwrap().len(), snapshot_keys.len());
    assert_eq!(round["round_number"], 1);
    assert_eq!(round["symbol"], "ETH-USDT");
    assert_eq!(round["status"], "RUNNING");
    assert_eq!(round["fee_group"], "A");
    assert_eq!(round["taker_fee_rate"], 0.00015);
    assert_eq!(round["position_side"], "FLAT");
    assert_eq!(round["timer_active"], false);
    assert_eq!(round["remaining_seconds"], 60.0);
    let skills = round["skills"].as_array().unwrap();
    assert_eq!(
        skills
            .iter()
            .map(|skill| skill["code"].as_str().unwrap())
            .collect::<Vec<_>>(),
        vec!["OVERDRIVE", "AEGIS", "FLIP", "LOCK"]
    );
    let history = round["history"].as_array().unwrap();
    assert!(!history.is_empty());
    for pair in history.windows(2) {
        assert_eq!(pair[0]["close"], pair[1]["open"]);
    }
    let round_id = round["round_id"].as_str().unwrap().to_string();

    let (status, _, fetched) = request_full(
        &app,
        Method::GET,
        &format!("/api/v1/arena/rounds/{round_id}"),
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(fetched["round_id"], round_id);

    let (status, _, active) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/rounds/active?auto_start=false",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(active["round"]["round_id"], round_id);

    let (status, _, _) = request_full(
        &app,
        Method::POST,
        &format!("/api/v1/arena/rounds/{round_id}/action"),
        Some(&token),
        Some(json!({"action_type": "INVALID"})),
    )
    .await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);

    let (status, _, acted) = request_full(
        &app,
        Method::POST,
        &format!("/api/v1/arena/rounds/{round_id}/action"),
        Some(&token),
        Some(json!({"action_type": "LONG"})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(acted["position_side"], "LONG");
    assert_eq!(acted["timer_active"], true);
    assert_eq!(acted["fees_paid"], 0.15);
    assert_eq!(acted["balance"], 9.85);
    assert!(acted["liquidation_price"].is_number());
    assert!(acted["target_price"].is_number());
    assert_eq!(acted["trade_count"], 1);

    let (status, _, missing) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/rounds/00000000-0000-4000-8000-000000000000",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert_eq!(missing, json!({"detail": "Arena round not found."}));

    // Force TIME_UP settlement, then verify finished-round action returns 409.
    clock.set_ms(1_064_500);
    arena_clock.set(1_064.5);
    let (status, _, settled) = request_full(
        &app,
        Method::GET,
        &format!("/api/v1/arena/rounds/{round_id}"),
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_ne!(settled["status"], "RUNNING");
    assert_eq!(settled["end_reason"], "TIME_UP");

    let (status, _, finished) = request_full(
        &app,
        Method::POST,
        &format!("/api/v1/arena/rounds/{round_id}/action"),
        Some(&token),
        Some(json!({"action_type": "CLOSE"})),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);
    assert_eq!(finished, json!({"detail": "Round has already settled."}));
}

#[tokio::test]
async fn agent_and_mcp_compatibility_routes_match_contract() {
    let (state, _clock, _arena_clock) = test_state(1_003_500);
    feed_eth_ticks(&state.market);
    let app = build_router(state);
    let (_user_id, token) = register_and_login(&app).await;

    let (status, _, policy) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/agent/policy",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(policy["policy_version"], 1);
    assert_eq!(policy["mode"], "DUAL");
    let expected_policy_keys: Vec<&str> = vec![
        "policy_version",
        "updated_at",
        "updated_by",
        "note",
        "mode",
        "paused",
        "symbol",
        "initial_margin",
        "base_leverage",
        "directional_bias",
        "microfm_threshold",
        "min_fire_score",
        "smc_zone_gate",
        "max_vol_bps",
        "combo_max_stacks",
        "tp_roe_pct",
        "sl_roe_pct",
        "aegis_roe_pct",
        "lock_arm_roe_pct",
        "overdrive_on_bos",
        "flip_on_choch",
        "auto_next_round",
    ];
    for key in &expected_policy_keys {
        assert!(policy.get(*key).is_some(), "missing policy key {key}");
    }
    assert_eq!(policy.as_object().unwrap().len(), expected_policy_keys.len());

    let (status, _, tuned) = request_full(
        &app,
        Method::PUT,
        "/api/v1/arena/agent/policy",
        Some(&token),
        Some(json!({
            "actor": "S2 · GEMINI",
            "directional_bias": "LONG_ONLY",
            "microfm_threshold": 0.68,
            "tp_roe_pct": 40.0,
            "reason": "Bullish internal BOS + positive CVD slope",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(tuned["policy_version"], 2);
    assert_eq!(tuned["directional_bias"], "LONG_ONLY");
    assert_eq!(tuned["microfm_threshold"], 0.68);

    let (status, _, obs) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/agent/observation",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(obs["round"]["round_number"], 1);
    assert!(obs["round"]["history"].is_array());
    assert!(obs["features"]["vwap_60s"].as_f64().unwrap() > 0.0);
    assert!(obs["features"]["smc"].is_object());
    assert!(obs["features"]["valid_actions"].is_array());
    assert_eq!(obs["policy"]["policy_version"], 2);

    let (status, _, slipped) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/act",
        Some(&token),
        Some(json!({
            "action": "LONG",
            "actor": "S1 · MICROFM",
            "confidence": 0.81,
            "ref_price": 100.0,
            "max_slippage_bps": 5.0,
            "reason": "MicroFM breakout",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);
    assert!(slipped["detail"].as_str().unwrap().to_lowercase().contains("slippage"));

    let (status, _, acted) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/act",
        Some(&token),
        Some(json!({
            "action": "LONG",
            "actor": "S1 · MICROFM",
            "confidence": 0.84,
            "reason": "CVD impulse + discount OB",
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(acted["accepted"], true);
    assert_eq!(acted["applied_action"], "LONG");
    assert_eq!(acted["observation"]["round"]["position_side"], "LONG");
    assert!(acted["observation"]["round"]["events"]
        .as_array()
        .unwrap()
        .iter()
        .any(|event| event["message"].as_str().unwrap().contains("S1 · MICROFM 84%")));

    let (status, _, closed) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/act",
        Some(&token),
        Some(json!({"action": "CLOSE", "actor": "S1 · MICROFM", "reason": "TP target hit"})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(closed["observation"]["round"]["position_side"], "FLAT");

    let (status, _, digest) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/agent/digest",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(digest["attribution_summary"]["sample_rounds"], 1);
    assert_eq!(digest["recent_rounds"][0]["policy_version"], 2);

    let (status, _, paused) = request_full(
        &app,
        Method::PUT,
        "/api/v1/arena/agent/policy",
        Some(&token),
        Some(json!({"actor": "HUMAN", "paused": true, "reason": "Manual override"})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(paused["paused"], true);
    let (status, _, paused_resp) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/act",
        Some(&token),
        Some(json!({"action": "LONG", "actor": "S1 · MICROFM"})),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);
    assert!(paused_resp["detail"].as_str().unwrap().to_lowercase().contains("paused"));

    let (status, _, triggers) = request_full(
        &app,
        Method::GET,
        "/api/v1/arena/agent/triggers",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(triggers["version"], 0);
    assert_eq!(triggers["enabled"], false);

    let (status, _, stored) = request_full(
        &app,
        Method::PUT,
        "/api/v1/arena/agent/triggers",
        Some(&token),
        Some(json!({
            "enabled": true,
            "actor": "EXTERNAL AI",
            "long_when": "close > ema(close, 8) && flow > 0.2",
            "cooldown_sec": 5.0,
            "indicator_formulas": {"ema8": "ema(close, 8)"},
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(stored["version"], 1);
    assert_eq!(stored["enabled"], true);
    assert!(stored["updated_at"].is_string());

    let (status, _, bad_formula) = request_full(
        &app,
        Method::PUT,
        "/api/v1/arena/agent/triggers",
        Some(&token),
        Some(json!({"enabled": true, "long_when": "evil(close)"})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert!(bad_formula["detail"].as_str().unwrap().contains("Unknown function"));

    let (status, _, cleared) = request_full(
        &app,
        Method::DELETE,
        "/api/v1/arena/agent/triggers",
        Some(&token),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(cleared["version"], 2);
    assert_eq!(cleared["enabled"], false);
    assert_eq!(cleared["actor"], "HUMAN");

    let (status, _, indicators) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/indicators",
        Some(&token),
        Some(json!({
            "actor": "CUSTOM AGENT",
            "values": {"ema_fast": 2501.2},
            "meta": {"ema_fast": {"color": "#38bdf8", "overlay": true}},
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(indicators["accepted"], true);
    assert_eq!(indicators["count"], 1);
    assert_eq!(indicators["series"][0]["name"], "ema_fast");
    assert_eq!(indicators["series"][0]["color"], "#38bdf8");
    assert_eq!(indicators["series"][0]["overlay"], true);

    let (status, _, key_response) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/key",
        Some(&token),
        Some(json!({"label": "PIPELINE", "ttl_days": 30})),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED);
    assert_eq!(key_response["scope"], "arena:agent");
    let api_key = key_response["api_key"].as_str().unwrap().to_string();
    assert!(api_key.starts_with("dl_ak_"));

    let (status, _, _stats) =
        request_full(&app, Method::GET, "/api/v1/arena/stats", Some(&api_key), None).await;
    assert_eq!(status, StatusCode::OK);
    let (status, _, _) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/agent/key",
        Some(&api_key),
        Some(json!({"label": "X"})),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    let (status, _, mcp_info) =
        request_full(&app, Method::GET, "/api/v1/arena/mcp", Some(&api_key), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(mcp_info["protocol"], "mcp-streamable-http");
    assert_eq!(mcp_info["tools"].as_array().unwrap().len(), 8);

    let (status, _, init) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/mcp",
        Some(&api_key),
        Some(json!({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(init["result"]["protocolVersion"], "2025-03-26");

    let (status, _, tools) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/mcp",
        Some(&api_key),
        Some(json!({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(tools["result"]["tools"].as_array().unwrap().len(), 8);

    let (status, _, observe) = request_full(
        &app,
        Method::POST,
        "/api/v1/arena/mcp",
        Some(&api_key),
        Some(json!({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "arena_observe", "arguments": {"bars_limit": 10}},
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(observe["result"]["isError"], false);
    let text = observe["result"]["content"][0]["text"].as_str().unwrap();
    let observed: Value = serde_json::from_str(text).unwrap();
    assert!(observed["triggers"].is_object());
    assert!(observed["round"]["history"].as_array().unwrap().len() <= 10);
}
