//! Pure-Rust Perpetual Arena engine mirroring the Python game-service rules.

pub mod engine;
pub mod features;
pub mod formula;
pub mod provider;
pub mod types;

pub use engine::{
    ActionOptions, ArenaClock, ArenaEngine, ArenaError, ManualArenaClock, SystemArenaClock,
};
pub use features::{
    compute_arena_features, ArenaFeatureVector, SmcLevelZone, SmcTelemetryFeatures,
};
pub use provider::{ArenaMarket, MarketEngineAdapter, MarketSample};
pub use types::*;
