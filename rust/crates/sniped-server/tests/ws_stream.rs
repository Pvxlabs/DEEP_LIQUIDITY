use std::sync::Arc;
use std::time::Duration;

use axum::body::{to_bytes, Body};
use axum::http::{Method, Request, StatusCode};
use axum::Router;
use futures_util::{SinkExt, StreamExt};
use serde_json::{json, Value};
use sniped_arena::{ArenaEngine, ManualArenaClock, MarketEngineAdapter};
use sniped_auth::{AuthService, AuthSettings};
use sniped_core::MarketConfig;
use sniped_market::{ManualClock, MarketEngine};
use sniped_server::{build_router, AppState};
use tokio::net::TcpListener;
use tokio_tungstenite::tungstenite::Message;
use tower::ServiceExt;

fn settings() -> AuthSettings {
    AuthSettings::new("test-signing-secret-for-authentication-integration").unwrap()
}

async fn post_json(app: &Router, uri: &str, body: Value) -> (StatusCode, Value) {
    let request = Request::builder()
        .method(Method::POST)
        .uri(uri)
        .header("content-type", "application/json")
        .body(Body::from(body.to_string()))
        .unwrap();
    let response = app.clone().oneshot(request).await.unwrap();
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX).await.unwrap();
    let value = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, value)
}

fn feed_history(engine: &MarketEngine, base_ms: i64) {
    let base_sec = base_ms / 1000;
    for offset in 0..300i64 {
        let sec = base_sec - 299 + offset;
        let price = 100.0 + offset as f64 * 0.01;
        let payload = json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{
                "price": format!("{price:.2}"),
                "size": "1",
                "side": if offset % 2 == 0 { "buy" } else { "sell" },
                "ts": (sec * 1000).to_string(),
            }]
        });
        engine.ingest_text(&payload.to_string());
    }
    engine.ingest_text(
        &json!({
            "arg": {"channel": "ticker", "instId": "ETHUSDT"},
            "data": [{
                "instId": "ETHUSDT",
                "lastPr": "101.00",
                "bidPr": "100.99",
                "askPr": "101.01",
                "bidSz": "5",
                "askSz": "7",
                "baseVolume": "1000",
                "ts": base_ms.to_string(),
            }]
        })
        .to_string(),
    );
}

async fn recv_json<S>(ws: &mut S, timeout_ms: u64) -> Value
where
    S: StreamExt<Item = Result<Message, tokio_tungstenite::tungstenite::Error>> + Unpin,
{
    loop {
        let message = tokio::time::timeout(Duration::from_millis(timeout_ms), ws.next())
            .await
            .expect("timed out waiting for websocket frame")
            .expect("websocket stream ended")
            .expect("websocket frame error");
        if let Message::Text(text) = message {
            return serde_json::from_str(&text).expect("valid JSON frame");
        }
    }
}

async fn recv_json_raw<S>(ws: &mut S, timeout_ms: u64) -> (String, Value)
where
    S: StreamExt<Item = Result<Message, tokio_tungstenite::tungstenite::Error>> + Unpin,
{
    loop {
        let message = tokio::time::timeout(Duration::from_millis(timeout_ms), ws.next())
            .await
            .expect("timed out waiting for websocket frame")
            .expect("websocket stream ended")
            .expect("websocket frame error");
        if let Message::Text(text) = message {
            let raw = text.to_string();
            let value = serde_json::from_str(&raw).expect("valid JSON frame");
            return (raw, value);
        }
    }
}

#[tokio::test]
async fn arena_stream_snapshot_delta_ping_and_agent_stream_interop() {
    let base_ms = 1_700_000_000_000i64;
    let clock = Arc::new(ManualClock::new(base_ms));
    let market = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
    feed_history(&market, base_ms);

    let arena_clock = Arc::new(ManualArenaClock::new((base_ms / 1000) as f64));
    let adapter = Arc::new(MarketEngineAdapter::new(market.clone()));
    let arena = ArenaEngine::with_clock(arena_clock.clone(), adapter);
    let auth = AuthService::memory(settings());
    let state = AppState::new(market.clone(), arena, auth);
    let app = build_router(state);

    let (status, created) = post_json(
        &app,
        "/auth/register",
        json!({"email": "pilot@example.com", "username": "pilot_user", "password": "SecurePilot123"}),
    )
    .await;
    assert_eq!(status, StatusCode::CREATED, "{created}");
    let (status, login) = post_json(
        &app,
        "/auth/login",
        json!({"email": "pilot@example.com", "password": "SecurePilot123"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    let token = login["access_token"].as_str().unwrap().to_string();

    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let server = tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });

    let url = format!("ws://{addr}/api/v1/arena/stream?token={token}&symbol=ETH-USDT");
    let (mut ws, _response) = tokio_tungstenite::connect_async(url).await.unwrap();

    let (snapshot_raw, snapshot) = recv_json_raw(&mut ws, 3000).await;
    assert_eq!(snapshot["type"], "snapshot");
    let round = &snapshot["round"];
    assert!(round["round_id"].is_string());
    assert_eq!(round["symbol"], "ETH-USDT");
    assert_eq!(round["round_number"], 1);
    assert_eq!(round["status"], "RUNNING");
    assert_eq!(round["position_side"], "FLAT");
    assert_eq!(round["fee_group"], "A");
    let history = round["history"].as_array().unwrap();
    assert_eq!(history.len(), 300);
    assert!(history.len() <= 300);
    for pair in history.windows(2) {
        assert_eq!(pair[0]["close"], pair[1]["open"]);
    }
    let round_id = round["round_id"].as_str().unwrap().to_string();
    let snapshot_frame_bytes = snapshot_raw.len();

    ws.send(Message::Text("{\"type\":\"ping\"}".into()))
        .await
        .unwrap();
    let pong = loop {
        let value = recv_json(&mut ws, 2000).await;
        if value["type"] == "pong" {
            break value;
        }
        assert_eq!(value["type"], "delta");
    };
    assert_eq!(pong, json!({"type": "pong"}));

    let (first_delta_raw, first_delta) = loop {
        let (raw, value) = recv_json_raw(&mut ws, 2000).await;
        if value["type"] == "delta" {
            break (raw, value);
        }
    };
    assert_eq!(first_delta["round_id"], round_id);
    assert!(first_delta["bar"].is_object());
    assert!(first_delta
        .as_object()
        .unwrap()
        .contains_key("prev_bar"));
    let delta_state = first_delta["state"].as_object().unwrap();
    for key in [
        "position_side",
        "equity",
        "unrealized_pnl",
        "remaining_seconds",
        "skills",
        "market_dimensions",
        "new_events",
    ] {
        assert!(delta_state.contains_key(key), "delta state missing {key}");
    }
    assert!(!delta_state.contains_key("history"));
    assert!(!delta_state.contains_key("events"));
    let delta_frame_bytes = first_delta_raw.len();
    eprintln!(
        "WS_STREAM_SIZES snapshot_frame_bytes={snapshot_frame_bytes} delta_frame_bytes={delta_frame_bytes}"
    );
    assert!(
        delta_frame_bytes * 2 < snapshot_frame_bytes,
        "delta frame ({delta_frame_bytes}) should be much smaller than snapshot ({snapshot_frame_bytes})"
    );

    // Cross second boundary: delta must carry the finalized previous 1s bar.
    clock.set_ms(base_ms + 1000);
    arena_clock.set((base_ms / 1000) as f64 + 1.0);
    market.ingest_text(
        &json!({
            "arg": {"channel": "trade", "instId": "ETHUSDT"},
            "data": [{
                "price": "101.50",
                "size": "2",
                "side": "buy",
                "ts": (base_ms + 1000).to_string(),
            }]
        })
        .to_string(),
    );
    let mut saw_prev_bar = false;
    for _ in 0..12 {
        let value = recv_json(&mut ws, 1500).await;
        if value["type"] == "delta" && value["prev_bar"].is_object() {
            assert_ne!(value["bar"]["timestamp"], value["prev_bar"]["timestamp"]);
            assert!(value["prev_bar"]["close"].is_number());
            saw_prev_bar = true;
            break;
        }
    }
    assert!(saw_prev_bar, "expected prev_bar on 1s rollover delta");
    let _ = ws.close(None).await;

    // Compatibility agent stream: init + ping/req_id + act round-trip.
    let agent_url = format!("ws://{addr}/api/v1/arena/agent/stream?access_token={token}");
    let (mut agent_ws, _) = tokio_tungstenite::connect_async(agent_url).await.unwrap();
    let init = recv_json(&mut agent_ws, 3000).await;
    assert_eq!(init["type"], "init");
    assert!(init["policy"]["policy_version"].as_i64().is_some());
    assert!(init["round"]["round_id"].is_string());
    assert!(init["features"]["mark_price"].is_number());

    agent_ws
        .send(Message::Text(
            json!({"type": "ping", "req_id": "p1"}).to_string().into(),
        ))
        .await
        .unwrap();
    let pong = loop {
        let value = recv_json(&mut agent_ws, 2000).await;
        if value["type"] == "pong" {
            break value;
        }
    };
    assert_eq!(pong["req_id"], "p1");

    agent_ws
        .send(Message::Text(
            json!({
                "type": "act",
                "req_id": "a1",
                "action": "LONG",
                "actor": "S1 · MICROFM",
                "confidence": 0.77,
                "reason": "WS hot-path snipe",
            })
            .to_string()
            .into(),
        ))
        .await
        .unwrap();
    let act_result = loop {
        let value = recv_json(&mut agent_ws, 2000).await;
        if value["type"] == "act_result" {
            break value;
        }
    };
    assert_eq!(act_result["ok"], true);
    assert_eq!(act_result["req_id"], "a1");
    assert_eq!(act_result["round_summary"]["position_side"], "LONG");
    let _ = agent_ws.close(None).await;

    server.abort();
}

#[tokio::test]
async fn arena_stream_rejects_missing_or_invalid_token() {
    let base_ms = 1_700_000_000_000i64;
    let clock = Arc::new(ManualClock::new(base_ms));
    let market = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock);
    let adapter = Arc::new(MarketEngineAdapter::new(market.clone()));
    let arena = ArenaEngine::new(adapter);
    let state = AppState::new(market, arena, AuthService::memory(settings()));
    let app = build_router(state);
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let server = tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });

    let missing = tokio_tungstenite::connect_async(format!("ws://{addr}/api/v1/arena/stream")).await;
    match missing {
        Err(tokio_tungstenite::tungstenite::Error::Http(response)) => {
            assert_eq!(response.status(), StatusCode::UNAUTHORIZED);
        }
        other => panic!("expected HTTP 401, got {other:?}"),
    }
    let invalid = tokio_tungstenite::connect_async(format!(
        "ws://{addr}/api/v1/arena/stream?token=not-a-jwt"
    ))
    .await;
    match invalid {
        Err(tokio_tungstenite::tungstenite::Error::Http(response)) => {
            assert_eq!(response.status(), StatusCode::UNAUTHORIZED);
        }
        other => panic!("expected HTTP 401, got {other:?}"),
    }
    server.abort();
}
