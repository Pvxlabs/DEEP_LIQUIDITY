//! Market data provider abstraction bridged to the M1 `sniped-market` engine.

use sniped_core::{CandleBar, Symbol};
use sniped_market::MarketEngine;

use crate::types::ArenaMarketDimensions;

#[derive(Debug, Clone)]
pub struct MarketSample {
    pub price: f64,
    pub flow: f64,
    pub dimensions: ArenaMarketDimensions,
}

impl Default for MarketSample {
    fn default() -> Self {
        Self {
            price: 1500.0,
            flow: 0.0,
            dimensions: ArenaMarketDimensions::default(),
        }
    }
}

/// Synchronous market snapshot interface consumed by the arena engine.
pub trait ArenaMarket: Send + Sync {
    fn sample(&self, symbol: &str) -> MarketSample;

    fn recent_candles(&self, symbol: &str, count: usize) -> Vec<CandleBar>;

    fn latest_candle(&self, symbol: &str) -> Option<CandleBar> {
        self.recent_candles(symbol, 1).into_iter().last()
    }
}

/// Adapter implementing [`ArenaMarket`] over the M1 [`MarketEngine`].
#[derive(Clone)]
pub struct MarketEngineAdapter {
    engine: MarketEngine,
}

impl MarketEngineAdapter {
    pub fn new(engine: MarketEngine) -> Self {
        Self { engine }
    }

    pub fn engine(&self) -> &MarketEngine {
        &self.engine
    }
}

fn classify_dimensions(bars: &[CandleBar], flow: f64, last_close: f64) -> ArenaMarketDimensions {
    if bars.len() < 2 || !last_close.is_finite() || last_close <= 0.0 {
        return ArenaMarketDimensions::default();
    }
    let first_open = bars
        .first()
        .map(|bar| bar.open)
        .filter(|value| value.is_finite() && *value > 0.0)
        .unwrap_or(last_close);
    let change_bps = (last_close - first_open) / first_open * 10_000.0;
    let mut high = f64::NEG_INFINITY;
    let mut low = f64::INFINITY;
    for bar in bars {
        if bar.high.is_finite() && bar.high > 0.0 {
            high = high.max(bar.high);
        }
        if bar.low.is_finite() && bar.low > 0.0 {
            low = low.min(bar.low);
        }
    }
    let vol_bps = if high.is_finite() && low.is_finite() && high >= low {
        (high - low) / last_close * 10_000.0
    } else {
        0.0
    };
    let trend = if change_bps > 25.0 {
        "UP"
    } else if change_bps < -25.0 {
        "DOWN"
    } else {
        "FLAT"
    };
    let volatility = if vol_bps >= 100.0 {
        "HIGH"
    } else if vol_bps >= 15.0 {
        "MEDIUM"
    } else {
        "LOW"
    };
    let condition = if vol_bps >= 600.0 {
        "SHOCK"
    } else if vol_bps >= 150.0 {
        "BREAKOUT"
    } else {
        "NORMAL"
    };
    let regime = match (condition, volatility) {
        ("SHOCK", _) => "CONTAMINATION",
        (_, "HIGH") => "EXPANSION",
        (_, "LOW") => "COMPRESSION",
        _ => "RANGE",
    };
    let pressure = match flow.abs() {
        value if value >= 0.6 => "HIGH",
        value if value >= 0.2 => "MEDIUM",
        _ => "LOW",
    };
    ArenaMarketDimensions {
        trend: trend.to_string(),
        volatility: volatility.to_string(),
        condition: condition.to_string(),
        regime: regime.to_string(),
        pressure: pressure.to_string(),
    }
}

impl ArenaMarket for MarketEngineAdapter {
    fn sample(&self, symbol: &str) -> MarketSample {
        let Ok(parsed) = Symbol::parse_symbol(symbol) else {
            return MarketSample::default();
        };
        let recent = self.engine.get_recent_candles(parsed, 60);
        let ticker_price = self
            .engine
            .get_ticker(parsed)
            .map(|ticker| ticker.price)
            .filter(|price| price.is_finite() && *price > 0.0);
        let last_candle = recent.last();
        let last_close = last_candle
            .map(|bar| bar.close)
            .filter(|price| price.is_finite() && *price > 0.0);
        let price = ticker_price.or(last_close).unwrap_or(1500.0);
        let flow = last_candle
            .map(|bar| bar.flow)
            .filter(|value| value.is_finite())
            .unwrap_or(0.0);
        let dimensions = classify_dimensions(&recent, flow, last_close.unwrap_or(price));
        MarketSample {
            price,
            flow,
            dimensions,
        }
    }

    fn recent_candles(&self, symbol: &str, count: usize) -> Vec<CandleBar> {
        let Ok(parsed) = Symbol::parse_symbol(symbol) else {
            return Vec::new();
        };
        self.engine.get_recent_candles(parsed, count.max(1))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use sniped_core::MarketConfig;
    use sniped_market::ManualClock;
    use std::sync::Arc;

    fn engine(now_ms: i64) -> (MarketEngine, Arc<ManualClock>) {
        let clock = Arc::new(ManualClock::new(now_ms));
        let engine = MarketEngine::with_clock(MarketConfig::offline_for_tests(), clock.clone());
        (engine, clock)
    }

    #[test]
    fn adapter_exposes_m1_continuous_candles_and_live_price() {
        let (engine, clock) = engine(1_002_000);
        engine.ingest_text(
            r#"{"arg":{"channel":"trade","instId":"ETHUSDT"},"data":[{"price":"3000.0","size":"2","side":"buy","ts":"1000000"}]}"#,
        );
        clock.set_ms(1_002_000);
        engine.ingest_text(
            r#"{"arg":{"channel":"trade","instId":"ETHUSDT"},"data":[{"price":"3006.0","size":"1","side":"sell","ts":"1002000"}]}"#,
        );
        let adapter = MarketEngineAdapter::new(engine);
        let bars = adapter.recent_candles("ETH-USDT", 3);
        assert_eq!(bars.len(), 3);
        for pair in bars.windows(2) {
            assert_eq!(pair[0].close, pair[1].open);
        }
        let sample = adapter.sample("ETH-USDT");
        assert_eq!(sample.price, 3006.0);
        assert!(sample.dimensions.trend == "UP" || sample.dimensions.trend == "FLAT");
        assert!(adapter.latest_candle("ETH-USDT").is_some());
        assert!(adapter.recent_candles("UNKNOWN", 10).is_empty());
    }
}
