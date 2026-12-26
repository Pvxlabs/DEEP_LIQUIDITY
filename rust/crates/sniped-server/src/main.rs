//! SNIPED V2 M1 HTTP gateway binary.

use std::sync::Arc;

use sniped_core::{MarketConfig, ServerConfig};
use sniped_market::MarketEngine;
use sniped_server::router;
use tracing_subscriber::EnvFilter;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::fmt().with_env_filter(filter).init();

    let market_config = MarketConfig::default();
    let server_config = ServerConfig::default();
    let engine = Arc::new(MarketEngine::new(market_config));
    let handles = engine.spawn_background();

    let app = router((*engine).clone());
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

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    tracing::info!("shutdown signal received");
}
