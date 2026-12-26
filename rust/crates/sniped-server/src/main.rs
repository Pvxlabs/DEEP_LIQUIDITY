//! SNIPED V2 M2 HTTP + WebSocket gateway binary.

use std::sync::Arc;
use std::time::Duration;

use sniped_auth::{
    env_or_dotenv, normalize_database_url, AuthService, AuthSettings, PostgresAuthBackend,
};
use sniped_core::{MarketConfig, ServerConfig};
use sniped_market::MarketEngine;
use sniped_server::router_with_auth;
use tracing_subscriber::EnvFilter;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::fmt().with_env_filter(filter).init();

    let market_config = MarketConfig::default();
    let server_config = ServerConfig::default();
    let engine = Arc::new(MarketEngine::new(market_config));
    let handles = engine.spawn_background();

    let auth_settings = AuthSettings::from_env()
        .map_err(|message| std::io::Error::new(std::io::ErrorKind::InvalidInput, message))?;
    let auth = build_auth_service(auth_settings).await;

    let app = router_with_auth((*engine).clone(), auth);
    let listener = tokio::net::TcpListener::bind(&server_config.bind_addr).await?;
    tracing::info!(
        "sniped-server (rust) listening on {}",
        listener.local_addr()?
    );
    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await?;
    handles.abort();
    Ok(())
}

async fn build_auth_service(settings: AuthSettings) -> AuthService {
    let settings_for_memory = settings.clone();
    if let Some(raw_url) = env_or_dotenv("DATABASE_URL") {
        let database_url = normalize_database_url(&raw_url);
        match tokio::time::timeout(
            Duration::from_secs(3),
            PostgresAuthBackend::connect(&database_url),
        )
        .await
        {
            Ok(Ok(backend)) => {
                tracing::info!("auth backend: postgresql (sqlx, zero-migration schema)");
                return AuthService::postgres(settings, backend);
            }
            Ok(Err(error)) => {
                tracing::warn!("postgres auth unavailable ({error}); falling back to memory backend");
            }
            Err(_) => {
                tracing::warn!("postgres auth connect timed out; falling back to memory backend");
            }
        }
    } else {
        tracing::info!("DATABASE_URL not set; using in-memory auth backend");
    }
    AuthService::memory(settings_for_memory)
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    tracing::info!("shutdown signal received");
}
