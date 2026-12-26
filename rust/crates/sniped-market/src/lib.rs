//! Pure-Rust Bitget V2 public market data engine for SNIPED V2.

pub mod aggregate;
pub mod engine;
pub mod parse;
pub mod rest;
pub mod state;
pub mod ws;

pub use aggregate::{aggregate_bars, merge_historical_1m};
pub use engine::{ManualClock, MarketEngine, MarketHandles, SystemClock, TimeSource};
pub use parse::{parse_frame, TradeRow, WsEvent};
pub use rest::{Hist1mRow, RestClient};
pub use state::{BboBucket, CandleBucket, SymbolState, TickerQuote, TickerSnapshot};
