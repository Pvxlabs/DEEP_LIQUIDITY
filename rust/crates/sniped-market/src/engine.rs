//! Non-blocking market engine coordinating WS ingestion, REST backfill and snapshot reads.

use std::collections::HashMap;
use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::Arc;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use futures_util::future::join_all;
use parking_lot::{Mutex, RwLock};
use serde_json::Value;
use sniped_core::{BboSnapshot, CandleBar, MarketConfig, Symbol};
use tokio::task::JoinHandle;

use crate::parse::{parse_frame, TradeRow, WsEvent};
use crate::rest::{Hist1mRow, RestClient};
use crate::state::{SymbolState, TickerQuote, TickerSnapshot};
use crate::ws;

/// Injectable wall-clock source for deterministic tests.
pub trait TimeSource: Send + Sync {
    fn now_ms(&self) -> i64;

    fn now_sec(&self) -> i64 {
        self.now_ms().div_euclid(1000)
    }
}

/// Real system clock.
#[derive(Debug, Default)]
pub struct SystemClock;

impl TimeSource for SystemClock {
    fn now_ms(&self) -> i64 {
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_millis() as i64)
            .unwrap_or(0)
    }
}

/// Adjustable clock used by unit/integration tests.
#[derive(Debug)]
pub struct ManualClock {
    ms: AtomicI64,
}

impl ManualClock {
    pub fn new(ms: i64) -> Self {
        ManualClock {
            ms: AtomicI64::new(ms),
        }
    }

    pub fn set_ms(&self, ms: i64) {
        self.ms.store(ms, Ordering::Relaxed);
    }
}

impl TimeSource for ManualClock {
    fn now_ms(&self) -> i64 {
        self.ms.load(Ordering::Relaxed)
    }
}

struct EngineInner {
    config: MarketConfig,
    clock: Arc<dyn TimeSource>,
    states: RwLock<HashMap<Symbol, Arc<Mutex<SymbolState>>>>,
    rest: RestClient,
    seed_attempts: Mutex<HashMap<Symbol, Instant>>,
}

/// Handle returned by [`MarketEngine::spawn_background`].
pub struct MarketHandles {
    tasks: Vec<JoinHandle<()>>,
}

impl MarketHandles {
    /// Abort all background tasks cleanly.
    pub fn abort(self) {
        for task in self.tasks {
            task.abort();
        }
    }
}

/// Shared asynchronous Bitget market engine.
///
/// All market state lives behind short `parking_lot` guards; network IO happens
/// only in background tasks or async REST helpers so HTTP handlers never block.
#[derive(Clone)]
pub struct MarketEngine {
    inner: Arc<EngineInner>,
}

impl MarketEngine {
    pub fn new(config: MarketConfig) -> MarketEngine {
        Self::with_clock(config, Arc::new(SystemClock))
    }

    pub fn with_clock(config: MarketConfig, clock: Arc<dyn TimeSource>) -> MarketEngine {
        let mut states = HashMap::with_capacity(Symbol::ALL.len());
        for symbol in Symbol::ALL {
            states.insert(symbol, Arc::new(Mutex::new(SymbolState::new())));
        }
        let rest = RestClient::new(&config);
        MarketEngine {
            inner: Arc::new(EngineInner {
                config,
                clock,
                states: RwLock::new(states),
                rest,
                seed_attempts: Mutex::new(HashMap::new()),
            }),
        }
    }

    pub fn config(&self) -> &MarketConfig {
        &self.inner.config
    }

    pub fn rest_enabled(&self) -> bool {
        self.inner.rest.rest_enabled()
    }

    fn state_for(&self, symbol: Symbol) -> Arc<Mutex<SymbolState>> {
        self.inner
            .states
            .read()
            .get(&symbol)
            .cloned()
            .expect("all symbols are registered at construction")
    }

    /// Parse and ingest one raw WS text frame. Malformed frames are ignored.
    pub fn ingest_text(&self, raw: &str) {
        let trimmed = raw.trim();
        if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("pong") {
            return;
        }
        let Ok(value) = serde_json::from_str::<Value>(trimmed) else {
            return;
        };
        self.ingest_value(&value);
    }

    /// Ingest one decoded Bitget frame (ticker/books1/trade pushes).
    pub fn ingest_value(&self, value: &Value) {
        for event in parse_frame(value) {
            self.apply_event(event);
        }
    }

    fn apply_event(&self, event: WsEvent) {
        match event {
            WsEvent::Ticker {
                inst_id,
                last_price,
                bid,
                ask,
                bid_qty,
                ask_qty,
                ts_ms,
                volume,
            } => {
                let Some(symbol) = Symbol::from_bitget_id(&inst_id) else {
                    return;
                };
                let state = self.state_for(symbol);
                state.lock().record_ticker(
                    TickerQuote {
                        price: last_price,
                        volume,
                        ts_ms,
                        bid,
                        ask,
                        bid_qty,
                        ask_qty,
                    },
                    Instant::now(),
                );
            }
            WsEvent::Books1 {
                inst_id,
                action: _,
                bid,
                ask,
                bid_qty,
                ask_qty,
                ts_ms,
            } => {
                let Some(symbol) = Symbol::from_bitget_id(&inst_id) else {
                    return;
                };
                let now_ms = if ts_ms > 0 {
                    ts_ms
                } else {
                    self.inner.clock.now_ms()
                };
                let state = self.state_for(symbol);
                state.lock().record_books(
                    now_ms.div_euclid(1000),
                    bid,
                    ask,
                    bid_qty,
                    ask_qty,
                    Instant::now(),
                );
            }
            WsEvent::Trade(row) => {
                let Some(symbol) = Symbol::from_bitget_id(&row.inst_id) else {
                    return;
                };
                self.apply_trade(symbol, &row);
            }
        }
    }

    fn apply_trade(&self, symbol: Symbol, row: &TradeRow) {
        let state = self.state_for(symbol);
        state
            .lock()
            .record_trade(row.price, row.size, row.is_buy(), row.ts_ms);
    }

    /// Apply already-parsed fills rows to a symbol (used by REST seeding).
    pub fn apply_fills(&self, symbol: Symbol, rows: &[TradeRow]) {
        for row in rows {
            self.apply_trade(symbol, row);
        }
    }

    /// Build continuous 1s candles for a symbol (newest `count` seconds).
    pub fn get_recent_candles(&self, symbol: Symbol, count: usize) -> Vec<CandleBar> {
        let now_sec = self.inner.clock.now_sec();
        let state = self.state_for(symbol);
        let guard = state.lock();
        guard.build_continuous(count.max(1), now_sec)
    }

    /// Fresh live ticker quote within `stale_after`.
    pub fn get_ticker(&self, symbol: Symbol) -> Option<TickerSnapshot> {
        let state = self.state_for(symbol);
        let guard = state.lock();
        guard.fresh_ticker(self.inner.config.stale_after)
    }

    /// Fresh live BBO within `stale_after`.
    pub fn get_bbo(&self, symbol: Symbol) -> Option<BboSnapshot> {
        let state = self.state_for(symbol);
        let guard = state.lock();
        guard.fresh_bbo(self.inner.config.stale_after)
    }

    /// Fetch recent 1m candles via REST with TTL cache/failure cooldown.
    pub async fn get_historical_1m(&self, symbol: Symbol, limit: usize) -> Vec<Hist1mRow> {
        self.inner.rest.get_historical_1m(symbol, limit).await
    }

    /// Seed recent 1s trade buckets from REST fills when the symbol is cold.
    pub async fn seed_fills_if_needed(&self, symbol: Symbol) {
        let existing = self.state_for(symbol).lock().bucket_count();
        if existing >= 30 {
            return;
        }
        let now = Instant::now();
        {
            let mut attempts = self.inner.seed_attempts.lock();
            if let Some(last) = attempts.get(&symbol) {
                if now.duration_since(*last) < self.inner.config.fills_seed_interval {
                    return;
                }
            }
            attempts.insert(symbol, now);
        }
        let rows = self.inner.rest.get_fills(symbol).await;
        if rows.is_empty() {
            return;
        }
        self.apply_fills(symbol, &rows);
    }

    /// Spawn the WS receiver loop and REST fills seeding loop.
    pub fn spawn_background(self: &Arc<Self>) -> MarketHandles {
        let ws_engine = self.clone();
        let ws_task = tokio::spawn(async move {
            ws::run_ws_loop(ws_engine).await;
        });
        let fills_engine = self.clone();
        let fills_task = tokio::spawn(async move {
            fills_seed_loop(fills_engine).await;
        });
        MarketHandles {
            tasks: vec![ws_task, fills_task],
        }
    }
}

async fn fills_seed_loop(engine: Arc<MarketEngine>) {
    let mut interval = tokio::time::interval(engine.config().fills_seed_interval);
    interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    loop {
        interval.tick().await;
        let futures = Symbol::ALL
            .iter()
            .copied()
            .map(|symbol| engine.seed_fills_if_needed(symbol));
        let _ = join_all(futures).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn test_engine(now_ms: i64) -> (MarketEngine, Arc<ManualClock>) {
        let clock = Arc::new(ManualClock::new(now_ms));
        let engine = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
        (engine, clock)
    }

    #[test]
    fn ingests_ticker_books1_and_trade_frames() {
        let (engine, _clock) = test_engine(1_003_000);
        engine.ingest_text(
            &json!({
                "arg": {"channel": "ticker", "instId": "ETHUSDT"},
                "data": [{
                    "instId": "ETHUSDT",
                    "lastPr": "3000.5",
                    "bidPr": "3000.4",
                    "askPr": "3000.6",
                    "bidSz": "10",
                    "askSz": "12",
                    "baseVolume": "1000",
                    "ts": "1000000"
                }]
            })
            .to_string(),
        );
        engine.ingest_text(
            &json!({
                "arg": {"channel": "books1", "instId": "ETHUSDT"},
                "action": "snapshot",
                "data": [{
                    "bids": [["3000.4", "11"]],
                    "asks": [["3000.6", "13"]],
                    "ts": "1001000"
                }]
            })
            .to_string(),
        );
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "ETHUSDT"},
                "data": [
                    {"price": "3000.7", "size": "2", "side": "buy", "ts": "1002000"},
                    {"price": "3000.3", "size": "1", "side": "sell", "ts": "1003000"}
                ]
            })
            .to_string(),
        );

        let ticker = engine.get_ticker(Symbol::EthUsdt).unwrap();
        assert_eq!(ticker.price, 3000.5);
        assert_eq!(ticker.ts_ms, 1_000_000);
        let bbo = engine.get_bbo(Symbol::EthUsdt).unwrap();
        assert_eq!(bbo.bid, 3000.4);
        assert_eq!(bbo.ask, 3000.6);
        assert_eq!(bbo.bid_qty, 11.0);
        assert_eq!(bbo.ask_qty, 13.0);

        let bars = engine.get_recent_candles(Symbol::EthUsdt, 5);
        assert_eq!(bars.len(), 4);
        // seconds 1000,1001,1002,1003 (clock is 1003)
        assert_eq!(bars[0].open, 3000.5);
        assert_eq!(bars[0].close, 3000.5);
        assert_eq!(bars[2].close, 3000.7);
        assert_eq!(bars[3].close, 3000.3);
        assert_eq!(bars[3].volume, 1.0);
        for pair in bars.windows(2) {
            assert_eq!(pair[0].close, pair[1].open);
        }
    }

    #[test]
    fn ignores_unknown_symbols_pongs_and_garbage() {
        let (engine, _clock) = test_engine(1_000_000);
        engine.ingest_text("pong");
        engine.ingest_text("not json");
        engine.ingest_text(&json!({"event": "subscribe"}).to_string());
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "DOGEUSDT"},
                "data": [{"price": "1", "size": "1", "side": "buy", "ts": "1000000"}]
            })
            .to_string(),
        );
        assert!(engine.get_recent_candles(Symbol::BtcUsdt, 10).is_empty());
        assert!(engine.get_ticker(Symbol::BtcUsdt).is_none());
    }

    #[test]
    fn flat_fills_gap_and_open_continuity() {
        let (engine, clock) = test_engine(1_003_000);
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "SOLUSDT"},
                "data": [{"price": "150.0", "size": "5", "side": "buy", "ts": "1000000"}]
            })
            .to_string(),
        );
        clock.set_ms(1_003_000);
        engine.ingest_text(
            &json!({
                "arg": {"channel": "trade", "instId": "SOLUSDT"},
                "data": [{"price": "151.0", "size": "3", "side": "sell", "ts": "1002000"}]
            })
            .to_string(),
        );
        let bars = engine.get_recent_candles(Symbol::SolUsdt, 4);
        assert_eq!(bars.len(), 4);
        for pair in bars.windows(2) {
            assert_eq!(pair[0].close, pair[1].open);
        }
        // second 1001 is a flat zero-volume gap
        assert_eq!(bars[1].volume, 0.0);
        assert_eq!(bars[1].open, 150.0);
        // second 1002 open pinned to prev close 150.0
        assert_eq!(bars[2].open, 150.0);
        assert_eq!(bars[2].close, 151.0);
    }
}
