//! Shared domain types, configuration and error definitions for SNIPED V2.

use std::fmt;
use std::str::FromStr;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Shared error type used across all SNIPED V2 crates.
#[derive(Debug, Error)]
pub enum SnipedError {
    #[error("invalid symbol: {0}")]
    InvalidSymbol(String),
    #[error("unsupported timeframe: {0}")]
    UnsupportedTimeframe(String),
    #[error("invalid limit: {0}")]
    InvalidLimit(i64),
    #[error("configuration error: {0}")]
    Config(String),
    #[error("parse error: {0}")]
    Parse(String),
    #[error("websocket error: {0}")]
    WebSocket(String),
    #[error("rest error: {0}")]
    Rest(String),
    #[error("http error: {0}")]
    Http(String),
    #[error("io error: {0}")]
    Io(#[from] std::io::Error),
}

pub type SnipedResult<T> = Result<T, SnipedError>;

/// The nine SNIPED perpetual symbols tracked by the market engine.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Symbol {
    BtcUsdt,
    EthUsdt,
    SolUsdt,
    SuiUsdt,
    HypeUsdt,
    NvdaUsdt,
    TslaUsdt,
    MstrUsdt,
    MuUsdt,
}

impl Symbol {
    /// All nine symbols subscribed on the Bitget public WebSocket.
    pub const ALL: [Symbol; 9] = [
        Symbol::BtcUsdt,
        Symbol::EthUsdt,
        Symbol::SolUsdt,
        Symbol::SuiUsdt,
        Symbol::HypeUsdt,
        Symbol::NvdaUsdt,
        Symbol::TslaUsdt,
        Symbol::MstrUsdt,
        Symbol::MuUsdt,
    ];

    /// Arena markets exposed by `GET /api/v1/arena/markets`.
    ///
    /// Mirrors Python `SUPPORTED_ARENA_MARKETS` exactly (Bitcoin is tracked by
    /// the engine for candles but is not part of the arena market list).
    pub const ARENA_MARKETS: [Symbol; 8] = [
        Symbol::EthUsdt,
        Symbol::SolUsdt,
        Symbol::SuiUsdt,
        Symbol::HypeUsdt,
        Symbol::NvdaUsdt,
        Symbol::TslaUsdt,
        Symbol::MstrUsdt,
        Symbol::MuUsdt,
    ];

    /// Normalized SNIPED symbol, e.g. `BTC-USDT`.
    pub const fn as_str(self) -> &'static str {
        match self {
            Symbol::BtcUsdt => "BTC-USDT",
            Symbol::EthUsdt => "ETH-USDT",
            Symbol::SolUsdt => "SOL-USDT",
            Symbol::SuiUsdt => "SUI-USDT",
            Symbol::HypeUsdt => "HYPE-USDT",
            Symbol::NvdaUsdt => "NVDA-USDT",
            Symbol::TslaUsdt => "TSLA-USDT",
            Symbol::MstrUsdt => "MSTR-USDT",
            Symbol::MuUsdt => "MU-USDT",
        }
    }

    /// Bitget V2 perpetual product symbol, e.g. `BTCUSDT`.
    pub const fn bitget_id(self) -> &'static str {
        match self {
            Symbol::BtcUsdt => "BTCUSDT",
            Symbol::EthUsdt => "ETHUSDT",
            Symbol::SolUsdt => "SOLUSDT",
            Symbol::SuiUsdt => "SUIUSDT",
            Symbol::HypeUsdt => "HYPEUSDT",
            Symbol::NvdaUsdt => "NVDAUSDT",
            Symbol::TslaUsdt => "TSLAUSDT",
            Symbol::MstrUsdt => "MSTRUSDT",
            Symbol::MuUsdt => "MUUSDT",
        }
    }

    /// Parse a Bitget product id such as `BTCUSDT`.
    pub fn from_bitget_id(bitget_id: &str) -> Option<Symbol> {
        let normalized: String = bitget_id
            .trim()
            .chars()
            .filter(|c| !c.is_whitespace())
            .collect::<String>()
            .to_ascii_uppercase();
        Symbol::ALL
            .into_iter()
            .find(|symbol| symbol.bitget_id() == normalized)
    }

    /// Parse a normalized symbol such as `btc-usdt` / `BTCUSDT`.
    pub fn parse_symbol(input: &str) -> SnipedResult<Symbol> {
        let trimmed = input.trim();
        if trimmed.is_empty() {
            return Err(SnipedError::InvalidSymbol(input.to_string()));
        }
        if let Some(symbol) = Symbol::from_bitget_id(trimmed) {
            return Ok(symbol);
        }
        let upper = trimmed.to_ascii_uppercase();
        Symbol::ALL
            .into_iter()
            .find(|symbol| symbol.as_str() == upper)
            .ok_or_else(|| SnipedError::InvalidSymbol(input.to_string()))
    }

    pub const fn fee_group(self) -> FeeGroup {
        FeeGroup::resolve(self)
    }

    pub const fn category(self) -> MarketCategory {
        match self {
            Symbol::NvdaUsdt | Symbol::TslaUsdt | Symbol::MstrUsdt | Symbol::MuUsdt => {
                MarketCategory::Rwa
            }
            _ => MarketCategory::Crypto,
        }
    }
}

impl fmt::Display for Symbol {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for Symbol {
    type Err = SnipedError;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Symbol::parse_symbol(s)
    }
}

/// Market category exposed by the arena API.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum MarketCategory {
    #[serde(rename = "CRYPTO")]
    Crypto,
    #[serde(rename = "RWA")]
    Rwa,
}

impl MarketCategory {
    pub const fn as_str(self) -> &'static str {
        match self {
            MarketCategory::Crypto => "CRYPTO",
            MarketCategory::Rwa => "RWA",
        }
    }
}

impl fmt::Display for MarketCategory {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Bitget taker fee groups matching the Python arena engine.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum FeeGroup {
    #[serde(rename = "A")]
    A,
    #[serde(rename = "B")]
    B,
    #[serde(rename = "C")]
    C,
}

impl FeeGroup {
    pub const fn as_str(self) -> &'static str {
        match self {
            FeeGroup::A => "A",
            FeeGroup::B => "B",
            FeeGroup::C => "C",
        }
    }

    /// Per-side taker fee rate.
    pub const fn taker_fee_rate(self) -> f64 {
        match self {
            FeeGroup::A => 0.00015,
            FeeGroup::B => 0.00020,
            FeeGroup::C => 0.000065,
        }
    }

    /// Per-side fee in basis points (rounded to 2 decimals like Python).
    pub fn taker_fee_bps(self) -> f64 {
        round_to(self.taker_fee_rate() * 10_000.0, 2)
    }

    /// Round-trip fee in basis points (two sides, rounded to 2 decimals).
    pub fn round_trip_fee_bps(self) -> f64 {
        round_to(self.taker_fee_rate() * 20_000.0, 2)
    }

    /// Resolve the fee group for a symbol.
    ///
    /// Group A: BTC/ETH/SOL, Group C: RWA symbols, everything else: Group B.
    pub const fn resolve(symbol: Symbol) -> FeeGroup {
        match symbol {
            Symbol::BtcUsdt | Symbol::EthUsdt | Symbol::SolUsdt => FeeGroup::A,
            Symbol::NvdaUsdt | Symbol::TslaUsdt | Symbol::MstrUsdt | Symbol::MuUsdt => {
                FeeGroup::C
            }
            Symbol::SuiUsdt | Symbol::HypeUsdt => FeeGroup::B,
        }
    }
}

impl fmt::Display for FeeGroup {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Round a floating point value to `decimals` decimal places.
pub fn round_to(value: f64, decimals: i32) -> f64 {
    if !value.is_finite() {
        return 0.0;
    }
    let factor = 10f64.powi(decimals);
    let rounded = (value * factor).round() / factor;
    if rounded == 0.0 {
        0.0
    } else {
        rounded
    }
}

/// A 1s or aggregated candle bar matching the arena JSON schema.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CandleBar {
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
    pub flow: f64,
    pub timestamp: String,
    pub ts_ns: Option<i64>,
    pub bid: Option<f64>,
    pub ask: Option<f64>,
    pub bid_qty: Option<f64>,
    pub ask_qty: Option<f64>,
}

/// Latest best bid/offer snapshot.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct BboSnapshot {
    pub bid: f64,
    pub ask: f64,
    pub bid_qty: f64,
    pub ask_qty: f64,
    pub ts_ms: i64,
}

/// Market metadata and 60s rolling statistics for `GET /api/v1/arena/markets`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MarketMeta {
    pub symbol: String,
    pub category: MarketCategory,
    pub fee_group: FeeGroup,
    pub taker_fee_rate: f64,
    pub taker_fee_bps: f64,
    pub round_trip_fee_bps: f64,
    pub mark_price: Option<f64>,
    pub change_60s_pct: Option<f64>,
    pub vol_60s_bps: Option<f64>,
    pub volume_60s_usdt: Option<f64>,
    pub available: bool,
}

impl MarketMeta {
    /// Build the metadata frame for one symbol before live stats are attached.
    pub fn for_symbol(symbol: Symbol) -> MarketMeta {
        let fee_group = symbol.fee_group();
        let taker_fee_rate = fee_group.taker_fee_rate();
        MarketMeta {
            symbol: symbol.as_str().to_string(),
            category: symbol.category(),
            fee_group,
            taker_fee_rate,
            taker_fee_bps: fee_group.taker_fee_bps(),
            round_trip_fee_bps: fee_group.round_trip_fee_bps(),
            mark_price: None,
            change_60s_pct: None,
            vol_60s_bps: None,
            volume_60s_usdt: None,
            available: false,
        }
    }
}

/// `GET /api/v1/arena/markets` response envelope.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ArenaMarketsResponse {
    pub markets: Vec<MarketMeta>,
}

/// `GET /api/v1/arena/candles` response envelope.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ArenaCandlesResponse {
    pub symbol: String,
    pub tf: String,
    pub candles: Vec<CandleBar>,
}

/// `GET /health` response body.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HealthResponse {
    pub status: String,
    pub engine: String,
}

impl HealthResponse {
    pub fn ok() -> Self {
        HealthResponse {
            status: "ok".to_string(),
            engine: "rust".to_string(),
        }
    }
}

/// Market engine configuration (WS/REST endpoints, timeouts, TTLs).
#[derive(Debug, Clone)]
pub struct MarketConfig {
    pub ws_url: String,
    pub rest_base_url: Option<String>,
    pub timeout: Duration,
    pub stale_after: Duration,
    pub ping_interval: Duration,
    pub ws_backoff_initial: Duration,
    pub ws_backoff_max: Duration,
    pub fills_seed_interval: Duration,
    pub rest_cache_ttl: Duration,
    pub rest_cooldown: Duration,
}

impl Default for MarketConfig {
    fn default() -> Self {
        let ws_url = std::env::var("BITGET_PUBLIC_WS_URL")
            .ok()
            .filter(|value| !value.trim().is_empty())
            .unwrap_or_else(|| "wss://ws.bitget.com/v2/ws/public".to_string());
        let rest_base_url = std::env::var("BITGET_PUBLIC_REST_URL")
            .ok()
            .filter(|value| !value.trim().is_empty())
            .or_else(|| Some("https://api.bitget.com".to_string()));
        MarketConfig {
            ws_url,
            rest_base_url,
            timeout: Duration::from_secs(3),
            stale_after: Duration::from_secs(10),
            ping_interval: Duration::from_secs(20),
            ws_backoff_initial: Duration::from_millis(500),
            ws_backoff_max: Duration::from_secs(10),
            fills_seed_interval: Duration::from_secs(20),
            rest_cache_ttl: Duration::from_secs(15),
            rest_cooldown: Duration::from_secs(15),
        }
    }
}

impl MarketConfig {
    /// Configuration for offline deterministic tests (no external REST calls).
    pub fn offline_for_tests() -> Self {
        MarketConfig {
            ws_url: "ws://127.0.0.1:0/unused".to_string(),
            rest_base_url: None,
            timeout: Duration::from_millis(500),
            stale_after: Duration::from_secs(10),
            ping_interval: Duration::from_secs(20),
            ws_backoff_initial: Duration::from_millis(50),
            ws_backoff_max: Duration::from_millis(200),
            fills_seed_interval: Duration::from_secs(20),
            rest_cache_ttl: Duration::from_secs(15),
            rest_cooldown: Duration::from_secs(15),
        }
    }
}

/// HTTP server configuration.
#[derive(Debug, Clone)]
pub struct ServerConfig {
    pub bind_addr: String,
}

impl Default for ServerConfig {
    fn default() -> Self {
        let bind_addr = std::env::var("SNIPED_BIND_ADDR")
            .ok()
            .filter(|value| !value.trim().is_empty())
            .unwrap_or_else(|| "127.0.0.1:8080".to_string());
        ServerConfig { bind_addr }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fee_group_mapping_matches_python_contract() {
        // Group A (1.5 bps / 3.0 bps round-trip)
        for symbol in [Symbol::BtcUsdt, Symbol::EthUsdt, Symbol::SolUsdt] {
            assert_eq!(symbol.fee_group(), FeeGroup::A);
            assert_eq!(symbol.fee_group().taker_fee_rate(), 0.00015);
            assert_eq!(symbol.fee_group().taker_fee_bps(), 1.5);
            assert_eq!(symbol.fee_group().round_trip_fee_bps(), 3.0);
        }
        // Group B (2.0 bps / 4.0 bps round-trip)
        for symbol in [Symbol::SuiUsdt, Symbol::HypeUsdt] {
            assert_eq!(symbol.fee_group(), FeeGroup::B);
            assert_eq!(symbol.fee_group().taker_fee_rate(), 0.00020);
            assert_eq!(symbol.fee_group().taker_fee_bps(), 2.0);
            assert_eq!(symbol.fee_group().round_trip_fee_bps(), 4.0);
        }
        // Group C RWA (0.65 bps / 1.3 bps round-trip)
        for symbol in [
            Symbol::NvdaUsdt,
            Symbol::TslaUsdt,
            Symbol::MstrUsdt,
            Symbol::MuUsdt,
        ] {
            assert_eq!(symbol.fee_group(), FeeGroup::C);
            assert_eq!(symbol.category(), MarketCategory::Rwa);
            assert_eq!(symbol.fee_group().taker_fee_rate(), 0.000065);
            assert_eq!(symbol.fee_group().taker_fee_bps(), 0.65);
            assert_eq!(symbol.fee_group().round_trip_fee_bps(), 1.3);
        }
    }

    #[test]
    fn crypto_categories_and_arena_market_list() {
        assert_eq!(Symbol::BtcUsdt.category(), MarketCategory::Crypto);
        assert_eq!(Symbol::EthUsdt.category(), MarketCategory::Crypto);
        assert_eq!(Symbol::SuiUsdt.category(), MarketCategory::Crypto);
        assert_eq!(Symbol::HypeUsdt.category(), MarketCategory::Crypto);
        assert_eq!(Symbol::ARENA_MARKETS.len(), 8);
        assert!(!Symbol::ARENA_MARKETS.contains(&Symbol::BtcUsdt));
    }

    #[test]
    fn symbol_parsing_accepts_normalized_and_bitget_ids() {
        assert_eq!(Symbol::parse_symbol("eth-usdt").unwrap(), Symbol::EthUsdt);
        assert_eq!(Symbol::parse_symbol(" BTCUSDT ").unwrap(), Symbol::BtcUsdt);
        assert_eq!(Symbol::from_bitget_id("MSTRUSDT"), Some(Symbol::MstrUsdt));
        assert!(Symbol::parse_symbol("DOGE-USDT").is_err());
    }

    #[test]
    fn candle_bar_serializes_all_nullable_fields() {
        let bar = CandleBar {
            open: 1.0,
            high: 1.1,
            low: 0.9,
            close: 1.05,
            volume: 12.0,
            flow: 0.25,
            timestamp: "2026-12-26T00:00:00Z".to_string(),
            ts_ns: Some(1_798_243_200_000_000_000),
            bid: None,
            ask: None,
            bid_qty: None,
            ask_qty: None,
        };
        let value = serde_json::to_value(&bar).unwrap();
        assert!(value.as_object().unwrap().contains_key("bid"));
        assert!(value.get("bid").unwrap().is_null());
        assert_eq!(value.get("ts_ns").unwrap().as_i64(), Some(1_798_243_200_000_000_000));
    }
}
