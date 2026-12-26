//! Bitget V2 public WebSocket client loop with ping keepalive and backoff reconnect.

use std::sync::Arc;
use std::time::Duration;

use base64::Engine as _;
use futures_util::{SinkExt, StreamExt};
use serde_json::json;
use sniped_core::Symbol;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::time::{interval, timeout, MissedTickBehavior};
use tokio_tungstenite::tungstenite::handshake::client::Response;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{client_async_tls_with_config, connect_async, MaybeTlsStream, WebSocketStream};

use crate::engine::MarketEngine;

type WsStream = WebSocketStream<MaybeTlsStream<TcpStream>>;

/// Check NO_PROXY/no_proxy entries for an exact or suffix host match.
fn host_bypasses_proxy(host: &str) -> bool {
    let Ok(no_proxy) = std::env::var("NO_PROXY").or_else(|_| std::env::var("no_proxy")) else {
        return false;
    };
    let host = host.to_ascii_lowercase();
    no_proxy.split(',').any(|entry| {
        let entry = entry.trim().trim_start_matches('*').trim_start_matches('.');
        if entry.is_empty() {
            return false;
        }
        let entry = entry.to_ascii_lowercase();
        host == entry || host.ends_with(&format!(".{entry}"))
    })
}

/// Resolve an HTTP proxy URL for the given target host from environment vars.
fn proxy_for_host(host: &str) -> Option<String> {
    if host_bypasses_proxy(host) {
        return None;
    }
    for key in [
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ] {
        if let Ok(value) = std::env::var(key) {
            let trimmed = value.trim();
            if !trimmed.is_empty() {
                if trimmed.to_ascii_lowercase().starts_with("http://") {
                    return Some(trimmed.to_string());
                }
                // Non-HTTP proxies (e.g. SOCKS) are ignored; fall back to direct TCP.
                return None;
            }
        }
    }
    None
}

fn parse_host_port(authority: &str, default_port: u16) -> Option<(String, u16)> {
    let authority = authority.split('/').next().unwrap_or(authority);
    if let Some(rest) = authority.strip_prefix('[') {
        let (host, after) = rest.split_once(']')?;
        let port = after
            .strip_prefix(':')
            .and_then(|value| value.parse::<u16>().ok())
            .unwrap_or(default_port);
        return Some((host.to_string(), port));
    }
    match authority.rsplit_once(':') {
        Some((host, port)) => Some((host.to_string(), port.parse::<u16>().ok()?)),
        None => Some((authority.to_string(), default_port)),
    }
}

fn split_ws_url(ws_url: &str) -> Option<(bool, String, u16, String)> {
    let (is_tls, rest) = match ws_url.strip_prefix("wss://") {
        Some(rest) => (true, rest),
        None => (false, ws_url.strip_prefix("ws://")?),
    };
    let authority = rest.split('/').next().unwrap_or(rest);
    let (host, port) = parse_host_port(authority, if is_tls { 443 } else { 80 })?;
    Some((is_tls, host, port, rest.to_string()))
}

fn parse_http_proxy(proxy: &str) -> Option<(String, u16, Option<String>)> {
    let rest = proxy.strip_prefix("http://").or_else(|| proxy.strip_prefix("HTTP://"))?;
    let authority = rest.split('/').next().unwrap_or(rest);
    let (auth, host_port) = match authority.rsplit_once('@') {
        Some((auth, host_port)) => (Some(auth.to_string()), host_port),
        None => (None, authority),
    };
    let (host, port) = parse_host_port(host_port, 8080)?;
    Some((host, port, auth))
}

async fn connect_via_http_proxy(ws_url: &str, proxy: &str) -> Result<(WsStream, Response), String> {
    let Some((is_tls, target_host, target_port, _rest)) = split_ws_url(ws_url) else {
        return Err(format!("unsupported ws url: {ws_url}"));
    };
    if !is_tls {
        return Err("http proxy is only used for wss://".to_string());
    }
    let Some((proxy_host, proxy_port, auth)) = parse_http_proxy(proxy) else {
        return Err(format!("unsupported proxy url: {proxy}"));
    };
    let mut stream = TcpStream::connect((proxy_host.as_str(), proxy_port))
        .await
        .map_err(|error| format!("proxy connect {proxy_host}:{proxy_port} failed: {error}"))?;
    let _ = stream.set_nodelay(true);
    let mut connect_req = format!(
        "CONNECT {target_host}:{target_port} HTTP/1.1\r\nHost: {target_host}:{target_port}\r\nProxy-Connection: Keep-Alive\r\n"
    );
    if let Some(auth) = auth {
        let encoded = base64::engine::general_purpose::STANDARD.encode(auth);
        connect_req.push_str(&format!("Proxy-Authorization: Basic {encoded}\r\n"));
    }
    connect_req.push_str("\r\n");
    stream
        .write_all(connect_req.as_bytes())
        .await
        .map_err(|error| format!("proxy CONNECT write failed: {error}"))?;
    let mut response = Vec::new();
    let mut chunk = [0u8; 512];
    loop {
        let read = stream
            .read(&mut chunk)
            .await
            .map_err(|error| format!("proxy CONNECT read failed: {error}"))?;
        if read == 0 {
            break;
        }
        response.extend_from_slice(&chunk[..read]);
        if response.windows(4).any(|window| window == b"\r\n\r\n") {
            break;
        }
        if response.len() > 16 * 1024 {
            return Err("proxy CONNECT response too large".to_string());
        }
    }
    let head = String::from_utf8_lossy(&response);
    let status_line = head.lines().next().unwrap_or_default();
    if !status_line.contains(" 200") {
        return Err(format!("proxy CONNECT rejected: {status_line}"));
    }
    let (stream, response) = client_async_tls_with_config(ws_url, stream, None, None)
        .await
        .map_err(|error| format!("ws tls handshake failed: {error}"))?;
    Ok((stream, response))
}

async fn connect_ws(ws_url: &str, connect_timeout: Duration) -> Result<(WsStream, Response), String> {
    let proxy = split_ws_url(ws_url)
        .filter(|(is_tls, ..)| *is_tls)
        .and_then(|(_, host, ..)| proxy_for_host(&host));
    let connect_future = async move {
        match proxy {
            Some(proxy) => connect_via_http_proxy(ws_url, &proxy).await,
            None => connect_async(ws_url)
                .await
                .map_err(|error| error.to_string()),
        }
    };
    match timeout(connect_timeout, connect_future).await {
        Ok(result) => result,
        Err(_) => Err("connect timed out".to_string()),
    }
}

fn subscribe_payload() -> String {
    let mut args = Vec::with_capacity(Symbol::ALL.len() * 3);
    for symbol in Symbol::ALL {
        for channel in ["ticker", "books1", "trade"] {
            args.push(json!({
                "instType": "USDT-FUTURES",
                "channel": channel,
                "instId": symbol.bitget_id(),
            }));
        }
    }
    json!({"op": "subscribe", "args": args}).to_string()
}

fn backoff_next(current: Duration, max: Duration) -> Duration {
    let doubled = current.saturating_mul(2);
    if doubled > max {
        max
    } else {
        doubled
    }
}

/// Run the WS loop forever: subscribe to all 9 symbols x 3 channels, send a
/// text `ping` every 20s, and reconnect with exponential backoff on failure.
pub async fn run_ws_loop(engine: Arc<MarketEngine>) {
    let config = engine.config().clone();
    let subscribe = subscribe_payload();
    let mut backoff = config.ws_backoff_initial;

    loop {
        match connect_ws(&config.ws_url, config.timeout).await {
            Ok((ws_stream, _response)) => {
                backoff = config.ws_backoff_initial;
                tracing::info!("Bitget WS connected: {}", config.ws_url);
                let (mut write, mut read) = ws_stream.split();
                if let Err(error) = write.send(Message::Text(subscribe.clone().into())).await {
                    tracing::warn!("Bitget WS subscribe failed: {error}");
                } else {
                    let mut ping = interval(config.ping_interval);
                    ping.set_missed_tick_behavior(MissedTickBehavior::Delay);
                    // Consume the immediate first tick; first ping fires after 20s.
                    ping.tick().await;
                    loop {
                        tokio::select! {
                            _ = ping.tick() => {
                                if let Err(error) = write.send(Message::Text("ping".into())).await {
                                    tracing::warn!("Bitget WS ping failed: {error}");
                                    break;
                                }
                            }
                            message = read.next() => {
                                match message {
                                    Some(Ok(Message::Text(text))) => {
                                        let trimmed = text.trim();
                                        if trimmed.eq_ignore_ascii_case("ping") {
                                            if let Err(error) = write.send(Message::Text("pong".into())).await {
                                                tracing::warn!("Bitget WS pong reply failed: {error}");
                                                break;
                                            }
                                        } else {
                                            engine.ingest_text(text.as_str());
                                        }
                                    }
                                    Some(Ok(Message::Binary(bytes))) => {
                                        if let Ok(text) = std::str::from_utf8(&bytes) {
                                            engine.ingest_text(text);
                                        }
                                    }
                                    Some(Ok(Message::Ping(payload))) => {
                                        if let Err(error) = write.send(Message::Pong(payload)).await {
                                            tracing::warn!("Bitget WS pong failed: {error}");
                                            break;
                                        }
                                    }
                                    Some(Ok(Message::Close(_))) | None => {
                                        tracing::warn!("Bitget WS stream closed");
                                        break;
                                    }
                                    Some(Ok(_)) => {}
                                    Some(Err(error)) => {
                                        tracing::warn!("Bitget WS receive error: {error}");
                                        break;
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Err(error) => {
                tracing::warn!(
                    "Bitget WS connect failed ({error}); retrying in {:?}",
                    backoff
                );
            }
        }
        tokio::time::sleep(backoff).await;
        backoff = backoff_next(backoff, config.ws_backoff_max);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn subscribe_covers_nine_symbols_and_three_channels() {
        let payload: serde_json::Value = serde_json::from_str(&subscribe_payload()).unwrap();
        assert_eq!(payload["op"], "subscribe");
        let args = payload["args"].as_array().unwrap();
        assert_eq!(args.len(), 27);
        for symbol in Symbol::ALL {
            for channel in ["ticker", "books1", "trade"] {
                assert!(args.iter().any(|arg| {
                    arg["instType"] == "USDT-FUTURES"
                        && arg["channel"] == channel
                        && arg["instId"] == symbol.bitget_id()
                }));
            }
        }
    }

    #[test]
    fn backoff_doubles_and_caps() {
        let initial = Duration::from_millis(500);
        let max = Duration::from_secs(10);
        assert_eq!(backoff_next(initial, max), Duration::from_secs(1));
        assert_eq!(backoff_next(Duration::from_secs(8), max), max);
        assert_eq!(backoff_next(max, max), max);
    }
}
