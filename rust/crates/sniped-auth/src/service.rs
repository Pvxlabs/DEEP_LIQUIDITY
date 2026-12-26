//! Public authentication service facade with validation and token helpers.

use std::sync::Arc;

use chrono::{Duration, Utc};
use thiserror::Error;
use uuid::Uuid;

use crate::jwt::{
    create_access_token, create_refresh_token, issue_agent_key, verify_agent_key, verify_token,
    TokenClaims, ACCESS_TOKEN_TYPE, AGENT_KEY_PREFIX, REFRESH_TOKEN_TYPE,
};
use crate::memory::MemoryAuthBackend;
use crate::models::{
    PlayerProfileResponse, ProfilePatch, RegistrationInput, RegistrationResponse, TokenResponse,
    UpdatePlayerProfileRequest,
};
use crate::password::hash_password;
use crate::postgres::PostgresAuthBackend;

pub const DEFAULT_ACCESS_TOKEN_TTL_SECONDS: i64 = 900;
pub const DEFAULT_REFRESH_TOKEN_TTL_SECONDS: i64 = 604_800;
const DEV_FALLBACK_SECRET: &str = "replace-with-a-local-development-only-secret-32-chars-minimum";

#[derive(Debug, Error)]
pub enum AuthError {
    #[error("Invalid email or password.")]
    InvalidCredentials,
    #[error("Authentication is required.")]
    AuthenticationRequired,
    #[error("Refresh token is invalid.")]
    InvalidSession,
    #[error("Email or username is already registered.")]
    IdentityExists,
    #[error("Player profile does not exist.")]
    ProfileNotFound,
    #[error("{0}")]
    Validation(String),
    #[error("internal authentication error: {0}")]
    Internal(String),
}

#[derive(Debug, Clone)]
pub struct AuthSettings {
    pub jwt_secret_key: String,
    pub access_token_ttl_seconds: i64,
    pub refresh_token_ttl_seconds: i64,
}

impl AuthSettings {
    pub fn new(jwt_secret_key: impl Into<String>) -> Result<Self, String> {
        let jwt_secret_key = jwt_secret_key.into();
        if jwt_secret_key.chars().count() < 32 {
            return Err("JWT_SECRET_KEY must be at least 32 characters".to_string());
        }
        Ok(Self {
            jwt_secret_key,
            access_token_ttl_seconds: DEFAULT_ACCESS_TOKEN_TTL_SECONDS,
            refresh_token_ttl_seconds: DEFAULT_REFRESH_TOKEN_TTL_SECONDS,
        })
    }

    pub fn with_ttls(mut self, access_ttl: i64, refresh_ttl: i64) -> Self {
        self.access_token_ttl_seconds = access_ttl.clamp(60, 3600);
        self.refresh_token_ttl_seconds = refresh_ttl.clamp(3600, 2_592_000);
        self
    }

    /// Read settings from environment variables (with `.env` fallback).
    pub fn from_env() -> Result<Self, String> {
        let secret = env_or_dotenv("JWT_SECRET_KEY").unwrap_or_default();
        let secret = if secret.chars().count() >= 32 {
            secret
        } else if secret.is_empty() {
            // Local-development fallback keeps the binary runnable without a
            // populated environment; production deployments set JWT_SECRET_KEY.
            DEV_FALLBACK_SECRET.to_string()
        } else {
            return Err("JWT_SECRET_KEY must be at least 32 characters".to_string());
        };
        let access_ttl = env_or_dotenv("ACCESS_TOKEN_TTL_SECONDS")
            .and_then(|value| value.parse::<i64>().ok())
            .unwrap_or(DEFAULT_ACCESS_TOKEN_TTL_SECONDS)
            .clamp(60, 3600);
        let refresh_ttl = env_or_dotenv("REFRESH_TOKEN_TTL_SECONDS")
            .and_then(|value| value.parse::<i64>().ok())
            .unwrap_or(DEFAULT_REFRESH_TOKEN_TTL_SECONDS)
            .clamp(3600, 2_592_000);
        Ok(Self {
            jwt_secret_key: secret,
            access_token_ttl_seconds: access_ttl,
            refresh_token_ttl_seconds: refresh_ttl,
        })
    }
}

/// Read an environment variable, falling back to a simple `.env` parser.
pub fn env_or_dotenv(key: &str) -> Option<String> {
    if let Ok(value) = std::env::var(key) {
        if !value.trim().is_empty() {
            return Some(value);
        }
    }
    let content = std::fs::read_to_string(".env").ok()?;
    for line in content.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let Some((name, value)) = trimmed.split_once('=') else {
            continue;
        };
        if name.trim() != key {
            continue;
        }
        let mut value = value.trim().to_string();
        if value.len() >= 2
            && ((value.starts_with('"') && value.ends_with('"'))
                || (value.starts_with('\'') && value.ends_with('\'')))
        {
            value = value[1..value.len() - 1].to_string();
        }
        if !value.is_empty() {
            return Some(value);
        }
    }
    None
}

pub fn normalize_database_url(raw: &str) -> String {
    if let Some(rest) = raw.strip_prefix("postgresql+") {
        if let Some((_, tail)) = rest.split_once("://") {
            return format!("postgresql://{tail}");
        }
    }
    if let Some(rest) = raw.strip_prefix("postgres+") {
        if let Some((_, tail)) = rest.split_once("://") {
            return format!("postgresql://{tail}");
        }
    }
    raw.to_string()
}

#[derive(Debug, Clone)]
pub struct Principal {
    pub user_id: Uuid,
    pub session_id: Option<Uuid>,
    pub is_agent_key: bool,
    pub agent_label: Option<String>,
}

#[derive(Debug, Clone)]
pub struct IssuedSession {
    pub session_id: Uuid,
    pub refresh_token_hash: String,
    pub expires_at: chrono::DateTime<Utc>,
    pub tokens: TokenResponse,
}

/// Create access + refresh tokens and the matching session metadata.
pub fn issue_session(settings: &AuthSettings, user_id: Uuid) -> IssuedSession {
    let session_id = Uuid::new_v4();
    let now = Utc::now();
    let access_expires = now + Duration::seconds(settings.access_token_ttl_seconds);
    let refresh_expires = now + Duration::seconds(settings.refresh_token_ttl_seconds);
    let refresh_token = create_refresh_token(
        settings,
        user_id,
        session_id,
        refresh_expires.timestamp(),
    );
    let access_token = create_access_token(
        settings,
        user_id,
        session_id,
        Some(access_expires.timestamp()),
    );
    let refresh_token_hash = hash_password(&refresh_token);
    IssuedSession {
        session_id,
        refresh_token_hash,
        expires_at: refresh_expires,
        tokens: TokenResponse {
            access_token,
            refresh_token,
            expires_in: settings.access_token_ttl_seconds,
        },
    }
}

#[derive(Debug, Clone)]
pub enum AuthBackend {
    Memory(Arc<MemoryAuthBackend>),
    Postgres(PostgresAuthBackend),
}

#[derive(Debug, Clone)]
pub struct AuthService {
    settings: Arc<AuthSettings>,
    backend: AuthBackend,
}

impl AuthService {
    pub fn new(settings: AuthSettings, backend: AuthBackend) -> Self {
        Self {
            settings: Arc::new(settings),
            backend,
        }
    }

    pub fn memory(settings: AuthSettings) -> Self {
        Self::new(settings, AuthBackend::Memory(Arc::new(MemoryAuthBackend::new())))
    }

    pub fn postgres(settings: AuthSettings, backend: PostgresAuthBackend) -> Self {
        Self::new(settings, AuthBackend::Postgres(backend))
    }

    pub fn settings(&self) -> &AuthSettings {
        &self.settings
    }

    pub fn backend_kind(&self) -> &'static str {
        match &self.backend {
            AuthBackend::Memory(_) => "memory",
            AuthBackend::Postgres(_) => "postgres",
        }
    }

    pub fn validate_registration(input: RegistrationInput) -> Result<RegistrationInput, AuthError> {
        let email = input.email.trim().to_lowercase();
        if !is_valid_email(&email) {
            return Err(AuthError::Validation("value is not a valid email address".to_string()));
        }
        let username = input.username.to_lowercase();
        let username_len = username.chars().count();
        if !(3..=32).contains(&username_len)
            || !username
                .chars()
                .all(|character| character.is_ascii_alphanumeric() || character == '_')
        {
            return Err(AuthError::Validation(
                "username must be 3-32 characters matching ^[A-Za-z0-9_]+$".to_string(),
            ));
        }
        let password = input.password;
        if password.chars().count() < 12
            || !password.chars().any(char::is_alphabetic)
            || !password.chars().any(char::is_numeric)
        {
            return Err(AuthError::Validation(
                "password must be at least 12 characters and include a letter and a digit"
                    .to_string(),
            ));
        }
        Ok(RegistrationInput {
            email,
            username,
            password,
        })
    }

    pub fn validate_login_email(email: &str) -> Result<String, AuthError> {
        let normalized = email.trim().to_lowercase();
        if !is_valid_email(&normalized) {
            return Err(AuthError::Validation("value is not a valid email address".to_string()));
        }
        Ok(normalized)
    }

    pub fn issue_agent_key(
        &self,
        user_id: Uuid,
        label: &str,
        ttl_days: i64,
    ) -> (String, i64) {
        issue_agent_key(&self.settings, user_id, label, ttl_days)
    }

    pub async fn register(
        &self,
        input: RegistrationInput,
    ) -> Result<RegistrationResponse, AuthError> {
        let normalized = Self::validate_registration(input)?;
        match &self.backend {
            AuthBackend::Memory(backend) => backend.register(normalized),
            AuthBackend::Postgres(backend) => backend.register(normalized).await,
        }
    }

    pub async fn login(
        &self,
        email: &str,
        password: &str,
        device_info: Option<&str>,
    ) -> Result<TokenResponse, AuthError> {
        let normalized = Self::validate_login_email(email)?;
        let device = truncate_chars(device_info.unwrap_or("unknown"), 512);
        let device = if device.is_empty() {
            "unknown".to_string()
        } else {
            device
        };
        match &self.backend {
            AuthBackend::Memory(backend) => {
                backend.login(&self.settings, &normalized, password, &device)
            }
            AuthBackend::Postgres(backend) => {
                backend
                    .login(&self.settings, &normalized, password, &device)
                    .await
            }
        }
    }

    pub async fn refresh(&self, refresh_token: &str) -> Result<TokenResponse, AuthError> {
        let claims = verify_token(&self.settings, refresh_token, REFRESH_TOKEN_TYPE)
            .map_err(|_| AuthError::InvalidSession)?;
        match &self.backend {
            AuthBackend::Memory(backend) => {
                backend.rotate_refresh(&self.settings, claims, refresh_token)
            }
            AuthBackend::Postgres(backend) => {
                backend
                    .rotate_refresh(&self.settings, claims, refresh_token)
                    .await
            }
        }
    }

    /// Authenticate a user JWT (regular browser access token only).
    pub async fn authenticate(&self, token: &str) -> Result<Principal, AuthError> {
        let claims = verify_token(&self.settings, token, ACCESS_TOKEN_TYPE)
            .map_err(|_| AuthError::AuthenticationRequired)?;
        self.authenticate_claims(claims).await
    }

    /// Authenticate a user JWT or `dl_ak_` Arena Agent key.
    pub async fn authenticate_or_agent_key(
        &self,
        token: &str,
        allow_agent_key: bool,
    ) -> Result<Principal, AuthError> {
        if token.starts_with(AGENT_KEY_PREFIX) {
            if !allow_agent_key {
                return Err(AuthError::AuthenticationRequired);
            }
            let claims = verify_agent_key(&self.settings, token)
                .map_err(|_| AuthError::AuthenticationRequired)?;
            let active = match &self.backend {
                AuthBackend::Memory(backend) => backend.user_is_active(claims.user_id),
                AuthBackend::Postgres(backend) => {
                    backend.user_is_active(claims.user_id).await.unwrap_or(false)
                }
            };
            if !active {
                return Err(AuthError::AuthenticationRequired);
            }
            return Ok(Principal {
                user_id: claims.user_id,
                session_id: None,
                is_agent_key: true,
                agent_label: Some(claims.label),
            });
        }
        self.authenticate(token).await
    }

    async fn authenticate_claims(&self, claims: TokenClaims) -> Result<Principal, AuthError> {
        match &self.backend {
            AuthBackend::Memory(backend) => backend.authenticate(&claims),
            AuthBackend::Postgres(backend) => backend.authenticate(&claims).await,
        }
    }

    pub async fn logout(&self, token: &str) -> Result<(), AuthError> {
        let principal = self.authenticate(token).await?;
        let session_id = principal.session_id.ok_or(AuthError::AuthenticationRequired)?;
        match &self.backend {
            AuthBackend::Memory(backend) => backend.logout(principal.user_id, session_id),
            AuthBackend::Postgres(backend) => backend.logout(principal.user_id, session_id).await,
        }
    }

    pub async fn get_profile(&self, user_id: Uuid) -> Result<PlayerProfileResponse, AuthError> {
        match &self.backend {
            AuthBackend::Memory(backend) => backend.get_profile(user_id),
            AuthBackend::Postgres(backend) => backend.get_profile(user_id).await,
        }
    }

    pub async fn update_profile(
        &self,
        user_id: Uuid,
        patch: ProfilePatch,
    ) -> Result<PlayerProfileResponse, AuthError> {
        match &self.backend {
            AuthBackend::Memory(backend) => backend.update_profile(user_id, patch),
            AuthBackend::Postgres(backend) => backend.update_profile(user_id, patch).await,
        }
    }

    pub async fn update_profile_from_request(
        &self,
        user_id: Uuid,
        request: UpdatePlayerProfileRequest,
    ) -> Result<PlayerProfileResponse, AuthError> {
        let patch = request
            .into_patch()
            .map_err(AuthError::Validation)?;
        self.update_profile(user_id, patch).await
    }
}

pub fn truncate_chars(value: &str, max_chars: usize) -> String {
    value.chars().take(max_chars).collect()
}

fn is_valid_email(email: &str) -> bool {
    if email.is_empty() || email.chars().any(char::is_whitespace) {
        return false;
    }
    let mut parts = email.split('@');
    let Some(local) = parts.next() else {
        return false;
    };
    let Some(domain) = parts.next() else {
        return false;
    };
    if parts.next().is_some() {
        return false;
    }
    if local.is_empty() || domain.is_empty() || !domain.contains('.') {
        return false;
    }
    if domain.starts_with('.') || domain.ends_with('.') || domain.contains("..") {
        return false;
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_database_url_schemes() {
        assert_eq!(
            normalize_database_url("postgresql+psycopg://u:p@localhost:54329/db"),
            "postgresql://u:p@localhost:54329/db"
        );
        assert_eq!(
            normalize_database_url("postgresql://u:p@localhost/db"),
            "postgresql://u:p@localhost/db"
        );
    }

    #[test]
    fn registration_validation_matches_python_rules() {
        let ok = AuthService::validate_registration(RegistrationInput {
            email: "Pilot@Example.com".to_string(),
            username: "Pilot_User".to_string(),
            password: "SecurePilot123".to_string(),
        })
        .unwrap();
        assert_eq!(ok.email, "pilot@example.com");
        assert_eq!(ok.username, "pilot_user");

        for (email, username, password) in [
            ("not-an-email", "pilot_user", "SecurePilot123"),
            ("pilot@example.com", "ab", "SecurePilot123"),
            ("pilot@example.com", "bad name", "SecurePilot123"),
            ("pilot@example.com", "pilot_user", "short1"),
            ("pilot@example.com", "pilot_user", "allletterspassword"),
        ] {
            assert!(
                AuthService::validate_registration(RegistrationInput {
                    email: email.to_string(),
                    username: username.to_string(),
                    password: password.to_string(),
                })
                .is_err(),
                "expected validation failure for {email}/{username}/{password}"
            );
        }
    }
}
