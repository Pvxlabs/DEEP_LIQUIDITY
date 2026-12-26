//! JWT HS256 issuance / verification compatible with PyJWT in auth-service.

use std::time::{SystemTime, UNIX_EPOCH};

use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use base64::Engine;
use hmac::{Hmac, Mac};
use serde_json::{json, Value};
use sha2::Sha256;
use thiserror::Error;
use uuid::Uuid;

use crate::service::AuthSettings;

pub const TOKEN_ISSUER: &str = "deep-liquidity-auth";
pub const ACCESS_TOKEN_TYPE: &str = "access";
pub const REFRESH_TOKEN_TYPE: &str = "refresh";
pub const AGENT_KEY_PREFIX: &str = "dl_ak_";
pub const AGENT_KEY_TOKEN_TYPE: &str = "arena_agent";

type HmacSha256 = Hmac<Sha256>;

#[derive(Debug, Clone, PartialEq, Eq, Error)]
pub enum TokenError {
    #[error("token has expired")]
    Expired,
    #[error("token is invalid")]
    Invalid,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TokenClaims {
    pub user_id: Uuid,
    pub session_id: Uuid,
    pub token_id: Uuid,
    pub token_type: String,
    pub expires_at: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AgentKeyClaims {
    pub user_id: Uuid,
    pub token_id: Uuid,
    pub label: String,
    pub expires_at: i64,
}

pub fn now_unix() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs() as i64)
        .unwrap_or(0)
}

fn sign(secret: &str, signing_input: &str) -> String {
    let mut mac = HmacSha256::new_from_slice(secret.as_bytes()).expect("hmac accepts any key length");
    mac.update(signing_input.as_bytes());
    URL_SAFE_NO_PAD.encode(mac.finalize().into_bytes())
}

fn encode_segment(value: &Value) -> String {
    let bytes = serde_json::to_vec(value).expect("json value serializes");
    URL_SAFE_NO_PAD.encode(bytes)
}

fn encode_token(secret: &str, payload: &Value) -> String {
    let header = json!({"alg": "HS256", "typ": "JWT"});
    let signing_input = format!("{}.{}", encode_segment(&header), encode_segment(payload));
    let signature = sign(secret, &signing_input);
    format!("{signing_input}.{signature}")
}

fn encode_user_token(
    settings: &AuthSettings,
    user_id: Uuid,
    session_id: Uuid,
    token_type: &str,
    expires_at: i64,
) -> String {
    let issued_at = now_unix();
    let payload = json!({
        "exp": expires_at,
        "iat": issued_at,
        "iss": TOKEN_ISSUER,
        "jti": Uuid::new_v4().to_string(),
        "sid": session_id.to_string(),
        "sub": user_id.to_string(),
        "token_type": token_type,
    });
    encode_token(&settings.jwt_secret_key, &payload)
}

pub fn create_access_token(
    settings: &AuthSettings,
    user_id: Uuid,
    session_id: Uuid,
    expires_at: Option<i64>,
) -> String {
    let expiration = expires_at.unwrap_or_else(|| now_unix() + settings.access_token_ttl_seconds);
    encode_user_token(settings, user_id, session_id, ACCESS_TOKEN_TYPE, expiration)
}

pub fn create_refresh_token(
    settings: &AuthSettings,
    user_id: Uuid,
    session_id: Uuid,
    expires_at: i64,
) -> String {
    encode_user_token(settings, user_id, session_id, REFRESH_TOKEN_TYPE, expires_at)
}

/// Mint a stateless `dl_ak_` agent key scoped to Arena endpoints.
pub fn issue_agent_key(
    settings: &AuthSettings,
    user_id: Uuid,
    label: &str,
    ttl_days: i64,
) -> (String, i64) {
    let clamped_days = ttl_days.clamp(1, 90);
    let now = now_unix();
    let expires_at = now + clamped_days * 86_400;
    let clean_label: String = label.trim().chars().take(48).collect();
    let clean_label = if clean_label.is_empty() {
        "ARENA_DUAL_AGENT".to_string()
    } else {
        clean_label
    };
    let payload = json!({
        "iss": TOKEN_ISSUER,
        "sub": user_id.to_string(),
        "jti": Uuid::new_v4().to_string(),
        "iat": now,
        "exp": expires_at,
        "token_type": AGENT_KEY_TOKEN_TYPE,
        "scope": "arena:agent",
        "lbl": clean_label,
    });
    let encoded = encode_token(&settings.jwt_secret_key, &payload);
    (format!("{AGENT_KEY_PREFIX}{encoded}"), expires_at)
}

fn decode_and_verify(secret: &str, token: &str) -> Result<Value, TokenError> {
    let mut parts = token.split('.');
    let Some(header_b64) = parts.next() else {
        return Err(TokenError::Invalid);
    };
    let Some(payload_b64) = parts.next() else {
        return Err(TokenError::Invalid);
    };
    let Some(signature_b64) = parts.next() else {
        return Err(TokenError::Invalid);
    };
    if parts.next().is_some() {
        return Err(TokenError::Invalid);
    }
    let header_bytes = URL_SAFE_NO_PAD
        .decode(header_b64)
        .map_err(|_| TokenError::Invalid)?;
    let header: Value = serde_json::from_slice(&header_bytes).map_err(|_| TokenError::Invalid)?;
    if header.get("alg").and_then(Value::as_str) != Some("HS256") {
        return Err(TokenError::Invalid);
    }
    let signature = URL_SAFE_NO_PAD
        .decode(signature_b64)
        .map_err(|_| TokenError::Invalid)?;
    let signing_input = format!("{header_b64}.{payload_b64}");
    let mut mac = HmacSha256::new_from_slice(secret.as_bytes()).map_err(|_| TokenError::Invalid)?;
    mac.update(signing_input.as_bytes());
    mac.verify_slice(&signature).map_err(|_| TokenError::Invalid)?;

    let payload_bytes = URL_SAFE_NO_PAD
        .decode(payload_b64)
        .map_err(|_| TokenError::Invalid)?;
    let payload: Value = serde_json::from_slice(&payload_bytes).map_err(|_| TokenError::Invalid)?;
    let Some(object) = payload.as_object() else {
        return Err(TokenError::Invalid);
    };
    for required in ["exp", "iat", "iss", "jti", "sub", "token_type"] {
        if !object.contains_key(required) {
            return Err(TokenError::Invalid);
        }
    }
    if object.get("iss").and_then(Value::as_str) != Some(TOKEN_ISSUER) {
        return Err(TokenError::Invalid);
    }
    let exp = object
        .get("exp")
        .and_then(Value::as_i64)
        .ok_or(TokenError::Invalid)?;
    let iat = object
        .get("iat")
        .and_then(Value::as_i64)
        .ok_or(TokenError::Invalid)?;
    let now = now_unix();
    if now >= exp {
        return Err(TokenError::Expired);
    }
    if iat > now {
        return Err(TokenError::Invalid);
    }
    Ok(payload)
}

pub fn verify_token(
    settings: &AuthSettings,
    token: &str,
    expected_type: &str,
) -> Result<TokenClaims, TokenError> {
    let payload = decode_and_verify(&settings.jwt_secret_key, token)?;
    let Some(object) = payload.as_object() else {
        return Err(TokenError::Invalid);
    };
    let token_type = object
        .get("token_type")
        .and_then(Value::as_str)
        .ok_or(TokenError::Invalid)?;
    if token_type != expected_type {
        return Err(TokenError::Invalid);
    }
    let user_id = object
        .get("sub")
        .and_then(Value::as_str)
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or(TokenError::Invalid)?;
    let session_id = object
        .get("sid")
        .and_then(Value::as_str)
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or(TokenError::Invalid)?;
    let token_id = object
        .get("jti")
        .and_then(Value::as_str)
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or(TokenError::Invalid)?;
    let expires_at = object
        .get("exp")
        .and_then(Value::as_i64)
        .ok_or(TokenError::Invalid)?;
    Ok(TokenClaims {
        user_id,
        session_id,
        token_id,
        token_type: token_type.to_string(),
        expires_at,
    })
}

pub fn verify_agent_key(settings: &AuthSettings, token: &str) -> Result<AgentKeyClaims, TokenError> {
    let raw = token
        .strip_prefix(AGENT_KEY_PREFIX)
        .ok_or(TokenError::Invalid)?;
    if raw.is_empty() {
        return Err(TokenError::Invalid);
    }
    let payload = decode_and_verify(&settings.jwt_secret_key, raw)?;
    let Some(object) = payload.as_object() else {
        return Err(TokenError::Invalid);
    };
    if object.get("token_type").and_then(Value::as_str) != Some(AGENT_KEY_TOKEN_TYPE) {
        return Err(TokenError::Invalid);
    }
    let user_id = object
        .get("sub")
        .and_then(Value::as_str)
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or(TokenError::Invalid)?;
    let token_id = object
        .get("jti")
        .and_then(Value::as_str)
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or(TokenError::Invalid)?;
    let expires_at = object
        .get("exp")
        .and_then(Value::as_i64)
        .ok_or(TokenError::Invalid)?;
    let label = object
        .get("lbl")
        .and_then(Value::as_str)
        .unwrap_or("ARENA_DUAL_AGENT")
        .to_string();
    Ok(AgentKeyClaims {
        user_id,
        token_id,
        label,
        expires_at,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn settings() -> AuthSettings {
        AuthSettings::new("test-signing-secret-for-authentication-integration").unwrap()
    }

    #[test]
    fn access_token_round_trip_and_claim_contract() {
        let settings = settings();
        let user_id = Uuid::new_v4();
        let session_id = Uuid::new_v4();
        let token = create_access_token(&settings, user_id, session_id, None);
        let claims = verify_token(&settings, &token, ACCESS_TOKEN_TYPE).unwrap();
        assert_eq!(claims.user_id, user_id);
        assert_eq!(claims.session_id, session_id);
        assert_eq!(claims.token_type, ACCESS_TOKEN_TYPE);

        // Reject wrong token type and tampered payload.
        assert_eq!(
            verify_token(&settings, &token, REFRESH_TOKEN_TYPE),
            Err(TokenError::Invalid)
        );
        let mut parts: Vec<&str> = token.split('.').collect();
        parts[1] = "eyJzdWIiOiJ3cm9uZyJ9";
        assert_eq!(
            verify_token(&settings, &parts.join("."), ACCESS_TOKEN_TYPE),
            Err(TokenError::Invalid)
        );
    }

    #[test]
    fn refresh_and_expired_tokens_are_rejected_correctly() {
        let settings = settings();
        let user_id = Uuid::new_v4();
        let session_id = Uuid::new_v4();
        let refresh = create_refresh_token(&settings, user_id, session_id, now_unix() + 3600);
        assert!(verify_token(&settings, &refresh, REFRESH_TOKEN_TYPE).is_ok());
        assert_eq!(
            verify_token(&settings, &refresh, ACCESS_TOKEN_TYPE),
            Err(TokenError::Invalid)
        );

        let expired = create_access_token(&settings, user_id, session_id, Some(now_unix() - 1));
        assert_eq!(
            verify_token(&settings, &expired, ACCESS_TOKEN_TYPE),
            Err(TokenError::Expired)
        );
    }

    #[test]
    fn verifies_python_pyjwt_generated_access_token() {
        // Generated by PyJWT HS256 with the same secret and claim contract,
        // expiring in 2030 so the test remains valid.
        const PYTHON_TOKEN: &str = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE5MDAwMDAwMDAsImlhdCI6MTc2NzIyNTYwMCwiaXNzIjoiZGVlcC1saXF1aWRpdHktYXV0aCIsImp0aSI6IjMzMzMzMzMzLTMzMzMtNDMzMy04MzMzLTMzMzMzMzMzMzMzMyIsInNpZCI6IjIyMjIyMjIyLTIyMjItNDIyMi04MjIyLTIyMjIyMjIyMjIyMiIsInN1YiI6IjExMTExMTExLTExMTEtNDExMS04MTExLTExMTExMTExMTExMSIsInRva2VuX3R5cGUiOiJhY2Nlc3MifQ.7ZGXkq0Ac7TK3lM3PmLcG90ja3OTxKJaMovHQNY2BgM";
        let settings = settings();
        let claims = verify_token(&settings, PYTHON_TOKEN, ACCESS_TOKEN_TYPE).unwrap();
        assert_eq!(claims.user_id.to_string(), "11111111-1111-4111-8111-111111111111");
        assert_eq!(claims.session_id.to_string(), "22222222-2222-4222-8222-222222222222");
        assert_eq!(claims.token_id.to_string(), "33333333-3333-4333-8333-333333333333");
        assert_eq!(claims.expires_at, 1_900_000_000);
    }

    #[test]
    fn agent_key_round_trip_and_prefix_scope() {
        let settings = settings();
        let user_id = Uuid::new_v4();
        let (key, expires_at) = issue_agent_key(&settings, user_id, "MICROFM_P620", 30);
        assert!(key.starts_with(AGENT_KEY_PREFIX));
        assert!(expires_at > now_unix() + 29 * 86_400);
        let claims = verify_agent_key(&settings, &key).unwrap();
        assert_eq!(claims.user_id, user_id);
        assert_eq!(claims.label, "MICROFM_P620");
        assert!(verify_agent_key(&settings, &key[AGENT_KEY_PREFIX.len()..]).is_err());
    }
}
