//! Pure-Rust authentication primitives compatible with the Python auth-service.
//!
//! - Argon2id PHC strings use the exact Python parameters:
//!   `time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16`.
//! - JWTs are HS256 compact tokens with issuer `deep-liquidity-auth` and the
//!   same required claims (`exp`, `iat`, `iss`, `jti`, `sid`, `sub`, `token_type`).
//! - PostgreSQL persistence uses `sqlx` against the existing schema with zero
//!   migrations, while an in-memory backend is provided for pure unit tests.

mod jwt;
mod memory;
mod models;
mod password;
mod postgres;
mod service;

pub use jwt::{
    create_access_token, create_refresh_token, issue_agent_key, verify_agent_key, verify_token,
    AgentKeyClaims, TokenClaims, TokenError, ACCESS_TOKEN_TYPE, AGENT_KEY_PREFIX,
    AGENT_KEY_TOKEN_TYPE, REFRESH_TOKEN_TYPE, TOKEN_ISSUER,
};
pub use memory::MemoryAuthBackend;
pub use models::{
    format_timestamp, now_iso, AuthenticatedIdentityResponse, PlayerAchievementResponse,
    PlayerProfileResponse, ProfilePatch, RegistrationInput, RegistrationResponse, TokenResponse,
    UpdatePlayerProfileRequest,
};
pub use password::{hash_password, verify_password};
pub use postgres::PostgresAuthBackend;
pub use service::{
    env_or_dotenv, normalize_database_url, AuthError, AuthBackend, AuthService, AuthSettings,
    Principal,
};

/// Construct a memory auth backend variant for custom diagnostics/tests.
pub fn service_backend_memory(backend: std::sync::Arc<MemoryAuthBackend>) -> AuthBackend {
    AuthBackend::Memory(backend)
}
