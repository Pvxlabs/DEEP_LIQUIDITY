//! SNIPED V2 Pure-Rust backend gateway (M2: Auth + Arena engine + WS stream).

pub mod agent_handlers;
pub mod arena_handlers;
pub mod auth_handlers;
pub mod state;
pub mod stream;

use axum::routing::{get, post};
use axum::Router;

use sniped_arena::{ArenaEngine, MarketEngineAdapter};
use sniped_auth::{AuthService, AuthSettings};
use sniped_market::MarketEngine;
use std::sync::Arc;

pub use state::{build_router, AppState};

/// Build the full Axum router with an in-memory auth backend.
///
/// This keeps the M1 `router(engine)` entry point while mounting all M2 routes.
pub fn router(engine: MarketEngine) -> Router {
    build_router(AppState::from_market(engine))
}

/// Build the full router with an injected auth service (PostgreSQL or memory).
pub fn router_with_auth(engine: MarketEngine, auth: AuthService) -> Router {
    build_router(AppState::with_auth(engine, auth))
}

/// Convenience builder for tests using explicit auth settings and memory backend.
pub fn router_with_settings(engine: MarketEngine, settings: AuthSettings) -> Router {
    let adapter = Arc::new(MarketEngineAdapter::new(engine.clone()));
    let arena = ArenaEngine::new(adapter);
    build_router(AppState::new(
        engine,
        arena,
        AuthService::memory(settings),
    ))
}

/// Full route table, kept in one place for documentation and router assembly.
pub fn build_routes(router: Router<AppState>) -> Router<AppState> {
    router
        .route("/health", get(arena_handlers::health))
        .route("/auth/register", post(auth_handlers::register))
        .route("/auth/login", post(auth_handlers::login))
        .route("/auth/refresh", post(auth_handlers::refresh))
        .route("/auth/logout", post(auth_handlers::logout))
        .route("/auth/me", get(auth_handlers::me))
        .route(
            "/auth/profile",
            get(auth_handlers::get_profile).patch(auth_handlers::patch_profile),
        )
        .route(
            "/api/v1/user/profile",
            get(auth_handlers::get_profile).patch(auth_handlers::patch_profile),
        )
        .route("/api/v1/arena/markets", get(arena_handlers::list_markets))
        .route("/api/v1/arena/candles", get(arena_handlers::get_candles))
        .route("/api/v1/arena/stats", get(arena_handlers::get_stats))
        .route("/api/v1/arena/rounds", post(arena_handlers::start_round))
        .route(
            "/api/v1/arena/rounds/active",
            get(arena_handlers::get_active_round),
        )
        .route("/api/v1/arena/rounds/{round_id}", get(arena_handlers::get_round))
        .route(
            "/api/v1/arena/rounds/{round_id}/action",
            post(arena_handlers::submit_action),
        )
        .route(
            "/api/v1/arena/agent/observation",
            get(agent_handlers::get_observation),
        )
        .route("/api/v1/arena/agent/digest", get(agent_handlers::get_digest))
        .route(
            "/api/v1/arena/agent/policy",
            get(agent_handlers::get_policy).put(agent_handlers::put_policy),
        )
        .route("/api/v1/arena/agent/act", post(agent_handlers::post_act))
        .route(
            "/api/v1/arena/agent/indicators",
            post(agent_handlers::post_indicators),
        )
        .route(
            "/api/v1/arena/agent/triggers",
            get(agent_handlers::get_triggers)
                .put(agent_handlers::put_triggers)
                .delete(agent_handlers::delete_triggers),
        )
        .route("/api/v1/arena/agent/key", post(agent_handlers::mint_agent_key))
        .route(
            "/api/v1/arena/mcp",
            get(agent_handlers::get_mcp).post(agent_handlers::post_mcp),
        )
        .route("/api/v1/arena/stream", get(stream::arena_stream))
        .route("/api/v1/arena/agent/stream", get(stream::agent_stream))
}

/// Backwards-compatible re-export used by older tests.
pub fn bad_request(message: &str) -> axum::response::Response {
    state::json_error(axum::http::StatusCode::BAD_REQUEST, message)
}
