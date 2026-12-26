//! Bitget public REST history client with TTL cache and failure cooldown.

use std::collections::{BTreeMap, HashMap};
use std::time::{Duration, Instant};

use parking_lot::Mutex;
use serde_json::Value;
use sniped_core::{MarketConfig, Symbol};

use crate::parse::{parse_fills_rows, value_as_f64, value_as_i64, TradeRow};

const MAX_HIST_1M_LIMIT: usize = 300;

/// One deduplicated REST 1m candle row.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Hist1mRow {
    /// Original Bitget millisecond timestamp (`ts_ms`).
    pub ts_ms: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

#[derive(Debug, Clone)]
struct CacheEntry {
    fetched_at: Instant,
    rows: Vec<Hist1mRow>,
    fetched_limit: usize,
}

/// REST client for Bitget 1m candles; safe to share across tasks.
pub struct RestClient {
    base_url: Option<String>,
    client: reqwest::Client,
    cache_ttl: Duration,
    cooldown_duration: Duration,
    cache: Mutex<HashMap<Symbol, CacheEntry>>,
    cooldown: Mutex<HashMap<Symbol, Instant>>,
}

impl RestClient {
    pub fn new(config: &MarketConfig) -> Self {
        let base_url = config
            .rest_base_url
            .as_deref()
            .map(|url| url.trim().trim_end_matches('/').to_string())
            .filter(|url| !url.is_empty());
        let client = reqwest::Client::builder()
            .timeout(config.timeout)
            .user_agent("sniped-v2-rust/0.1")
            .build()
            .unwrap_or_else(|_| reqwest::Client::new());
        RestClient {
            base_url,
            client,
            cache_ttl: config.rest_cache_ttl,
            cooldown_duration: config.rest_cooldown,
            cache: Mutex::new(HashMap::new()),
            cooldown: Mutex::new(HashMap::new()),
        }
    }

    pub fn rest_enabled(&self) -> bool {
        self.base_url.is_some()
    }

    fn start_cooldown(&self, symbol: Symbol) {
        self.cooldown
            .lock()
            .insert(symbol, Instant::now() + self.cooldown_duration);
    }

    /// Fetch recent public trades/fills (newest-first payload sorted ascending).
    pub async fn get_fills(&self, symbol: Symbol) -> Vec<TradeRow> {
        let Some(base_url) = self.base_url.as_deref() else {
            return Vec::new();
        };
        let url = format!("{base_url}/api/v2/mix/market/fills");
        let query = vec![
            ("symbol", symbol.bitget_id().to_string()),
            ("productType", "USDT-FUTURES".to_string()),
            ("limit", "500".to_string()),
        ];
        let response = match self.client.get(&url).query(&query).send().await {
            Ok(response) => response,
            Err(error) => {
                tracing::debug!("Bitget fills seed request failed for {symbol}: {error}");
                return Vec::new();
            }
        };
        let payload: Value = match response.json().await {
            Ok(payload) => payload,
            Err(error) => {
                tracing::debug!("Bitget fills seed JSON failed for {symbol}: {error}");
                return Vec::new();
            }
        };
        if payload.get("code").and_then(Value::as_str) != Some("00000") {
            return Vec::new();
        }
        match payload.get("data") {
            Some(data) => parse_fills_rows(data, symbol.bitget_id()),
            None => Vec::new(),
        }
    }

    /// Fetch recent 1m candles from Bitget public REST with 15s TTL cache and
    /// 15s failure cooldown. Never panics; returns an empty list on failure.
    pub async fn get_historical_1m(&self, symbol: Symbol, limit: usize) -> Vec<Hist1mRow> {
        let Some(base_url) = self.base_url.as_deref() else {
            return Vec::new();
        };
        let safe_limit = limit.clamp(1, MAX_HIST_1M_LIMIT);
        let fetched_limit = safe_limit.max(120);
        let now = Instant::now();

        {
            let cache = self.cache.lock();
            if let Some(entry) = cache.get(&symbol) {
                if now.duration_since(entry.fetched_at) < self.cache_ttl
                    && entry.fetched_limit >= safe_limit
                {
                    return tail_rows(&entry.rows, safe_limit);
                }
            }
        }
        {
            let cooldown = self.cooldown.lock();
            if let Some(until) = cooldown.get(&symbol) {
                if now < *until {
                    return Vec::new();
                }
            }
        }

        let url = format!("{base_url}/api/v2/mix/market/candles");
        let query = vec![
            ("symbol", symbol.bitget_id().to_string()),
            ("productType", "USDT-FUTURES".to_string()),
            ("granularity", "1m".to_string()),
            ("limit", fetched_limit.to_string()),
        ];
        let response = match self.client.get(&url).query(&query).send().await {
            Ok(response) => response,
            Err(error) => {
                tracing::debug!("Bitget 1m history request failed for {symbol}: {error}");
                self.start_cooldown(symbol);
                return Vec::new();
            }
        };
        let payload: Value = match response.json().await {
            Ok(payload) => payload,
            Err(error) => {
                tracing::debug!("Bitget 1m history JSON failed for {symbol}: {error}");
                self.start_cooldown(symbol);
                return Vec::new();
            }
        };
        let Some(rows) = parse_candles_payload(&payload, fetched_limit) else {
            self.start_cooldown(symbol);
            return Vec::new();
        };

        {
            let mut cache = self.cache.lock();
            cache.insert(
                symbol,
                CacheEntry {
                    fetched_at: Instant::now(),
                    rows: rows.clone(),
                    fetched_limit,
                },
            );
            self.cooldown.lock().remove(&symbol);
        }
        tail_rows(&rows, safe_limit)
    }
}

fn tail_rows(rows: &[Hist1mRow], limit: usize) -> Vec<Hist1mRow> {
    let skip = rows.len().saturating_sub(limit);
    rows[skip..].to_vec()
}

fn parse_candles_payload(payload: &Value, fetched_limit: usize) -> Option<Vec<Hist1mRow>> {
    let code = payload.get("code")?.as_str()?;
    if code != "00000" {
        return None;
    }
    let rows = payload.get("data")?.as_array()?;
    let mut dedup: BTreeMap<i64, Hist1mRow> = BTreeMap::new();
    for row in rows {
        let Some(values) = row.as_array() else {
            continue;
        };
        if values.len() < 6 {
            continue;
        }
        let Some(ts_ms) = value_as_i64(&values[0]) else {
            continue;
        };
        let (Some(open), Some(mut high), Some(mut low), Some(close), Some(volume)) = (
            value_as_f64(&values[1]),
            value_as_f64(&values[2]),
            value_as_f64(&values[3]),
            value_as_f64(&values[4]),
            value_as_f64(&values[5]),
        ) else {
            continue;
        };
        let volume = volume.abs();
        if ts_ms <= 0 || open <= 0.0 || high <= 0.0 || low <= 0.0 || close <= 0.0 {
            continue;
        }
        high = high.max(open).max(close);
        low = low.min(open).min(close);
        let bucket_sec = ts_ms / 1000;
        dedup.insert(
            bucket_sec,
            Hist1mRow {
                ts_ms,
                open,
                high,
                low,
                close,
                volume,
            },
        );
    }
    let parsed: Vec<Hist1mRow> = dedup.into_values().collect();
    let skip = parsed.len().saturating_sub(fetched_limit);
    Some(parsed[skip..].to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_and_dedups_bitget_candles_payload() {
        let payload = json!({
            "code": "00000",
            "msg": "success",
            "data": [
                ["1798283040000", "49329", "49342.8", "49325.4", "49337.8", "4.8208", "237835.71"],
                ["1798282980000", "49357.4", "49364.5", "49324.5", "49329", "-15.6333", "771382.19"],
                ["1798283040000", "49329", "49342.8", "49325.4", "49337.8", "4.8208", "237835.71"]
            ]
        });
        let rows = parse_candles_payload(&payload, 120).unwrap();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].ts_ms, 1798282980000);
        assert!(rows[0].high >= rows[0].open && rows[0].low <= rows[0].close);
        // abs(volume) applied
        assert_eq!(rows[0].volume, 15.6333);
        assert_eq!(rows[1].close, 49337.8);
    }

    #[test]
    fn rejects_bad_code_or_bad_rows() {
        assert!(parse_candles_payload(&json!({"code": "40001", "data": []}), 120).is_none());
        let payload = json!({
            "code": "00000",
            "data": [["1000", "0", "1", "1", "1", "1"], ["bad", "1", "1", "1", "1", "1"]]
        });
        let rows = parse_candles_payload(&payload, 120).unwrap();
        assert!(rows.is_empty());
    }

    #[test]
    fn disabled_rest_returns_empty_without_network() {
        let config = MarketConfig::offline_for_tests();
        let client = RestClient::new(&config);
        assert!(!client.rest_enabled());
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap();
        let rows = runtime.block_on(client.get_historical_1m(Symbol::EthUsdt, 120));
        assert!(rows.is_empty());
    }
}
