//! In-memory auth backend used for pure unit tests and DB-less local runs.

use std::collections::HashMap;
use std::sync::Mutex;

use chrono::{DateTime, Utc};
use serde_json::json;
use uuid::Uuid;

use crate::jwt::TokenClaims;
use crate::models::{
    now_iso, PlayerProfileResponse, ProfilePatch, RegistrationInput, RegistrationResponse,
    TokenResponse,
};
use crate::password::{hash_password, verify_password};
use crate::service::{issue_session, AuthError, AuthSettings, Principal};

#[derive(Debug, Clone)]
struct MemoryUser {
    id: Uuid,
    username: String,
    password_hash: String,
    status: String,
}

#[derive(Debug, Clone)]
struct MemoryProfile {
    display_name: String,
    avatar_url: Option<String>,
    level: i64,
    xp: i64,
}

#[derive(Debug, Clone)]
struct MemorySession {
    id: Uuid,
    user_id: Uuid,
    refresh_token_hash: String,
    device_info: String,
    expires_at: DateTime<Utc>,
    revoked_at: Option<DateTime<Utc>>,
}

#[derive(Debug, Default)]
struct MemoryState {
    users_by_id: HashMap<Uuid, MemoryUser>,
    user_id_by_email: HashMap<String, Uuid>,
    user_id_by_username: HashMap<String, Uuid>,
    profiles: HashMap<Uuid, MemoryProfile>,
    sessions: HashMap<Uuid, MemorySession>,
    audits: Vec<(Option<Uuid>, String, serde_json::Value)>,
}

#[derive(Debug, Default)]
pub struct MemoryAuthBackend {
    state: Mutex<MemoryState>,
}

impl MemoryAuthBackend {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn audit_events(&self, user_id: Option<Uuid>) -> Vec<String> {
        let guard = self.state.lock().expect("memory auth state poisoned");
        guard
            .audits
            .iter()
            .filter(|(audit_user, _, _)| audit_user == &user_id)
            .map(|(_, event, _)| event.clone())
            .collect()
    }

    pub fn audit_metadata(&self, user_id: Uuid, event_type: &str) -> Vec<serde_json::Value> {
        let guard = self.state.lock().expect("memory auth state poisoned");
        guard
            .audits
            .iter()
            .filter(|(audit_user, event, _)| {
                *audit_user == Some(user_id) && event == event_type
            })
            .map(|(_, _, metadata)| metadata.clone())
            .collect()
    }

    pub fn register(
        &self,
        input: RegistrationInput,
    ) -> Result<RegistrationResponse, AuthError> {
        let password_hash = hash_password(&input.password);
        let mut guard = self.state.lock().expect("memory auth state poisoned");
        if guard.user_id_by_email.contains_key(&input.email)
            || guard.user_id_by_username.contains_key(&input.username)
        {
            return Err(AuthError::IdentityExists);
        }
        let user_id = Uuid::new_v4();
        let created_at = now_iso();
        guard.users_by_id.insert(
            user_id,
            MemoryUser {
                id: user_id,
                username: input.username.clone(),
                password_hash,
                status: "active".to_string(),
            },
        );
        guard.user_id_by_email.insert(input.email, user_id);
        guard
            .user_id_by_username
            .insert(input.username.clone(), user_id);
        guard.profiles.insert(
            user_id,
            MemoryProfile {
                display_name: input.username.clone(),
                avatar_url: None,
                level: 1,
                xp: 0,
            },
        );
        guard.audits.push((
            Some(user_id),
            "USER_REGISTERED".to_string(),
            json!({"source": "auth-service"}),
        ));
        guard.audits.push((
            Some(user_id),
            "PLAYER_PROFILE_CREATED".to_string(),
            json!({"source": "registration"}),
        ));
        Ok(RegistrationResponse {
            user_id,
            username: input.username,
            created_at,
        })
    }

    pub fn login(
        &self,
        settings: &AuthSettings,
        email: &str,
        password: &str,
        device_info: &str,
    ) -> Result<TokenResponse, AuthError> {
        let user_snapshot = {
            let guard = self.state.lock().expect("memory auth state poisoned");
            guard
                .user_id_by_email
                .get(email)
                .and_then(|user_id| guard.users_by_id.get(user_id))
                .cloned()
        };
        let password_ok = user_snapshot
            .as_ref()
            .filter(|user| user.status == "active")
            .map(|user| verify_password(password, &user.password_hash))
            .unwrap_or(false);
        if !password_ok {
            let mut guard = self.state.lock().expect("memory auth state poisoned");
            guard.audits.push((
                user_snapshot.as_ref().map(|user| user.id),
                "USER_LOGIN_FAILED".to_string(),
                json!({"reason": "invalid_credentials"}),
            ));
            return Err(AuthError::InvalidCredentials);
        }
        let user = user_snapshot.expect("checked above");
        let issued = issue_session(settings, user.id);
        let mut guard = self.state.lock().expect("memory auth state poisoned");
        guard.sessions.insert(
            issued.session_id,
            MemorySession {
                id: issued.session_id,
                user_id: user.id,
                refresh_token_hash: issued.refresh_token_hash,
                device_info: device_info.to_string(),
                expires_at: issued.expires_at,
                revoked_at: None,
            },
        );
        guard.audits.push((
            Some(user.id),
            "USER_LOGIN_SUCCESS".to_string(),
            json!({"source": "auth-service"}),
        ));
        Ok(issued.tokens)
    }

    pub fn rotate_refresh(
        &self,
        settings: &AuthSettings,
        claims: TokenClaims,
        raw_refresh_token: &str,
    ) -> Result<TokenResponse, AuthError> {
        let now = Utc::now();
        let mut guard = self.state.lock().expect("memory auth state poisoned");
        let session_snapshot = guard.sessions.get(&claims.session_id).cloned();
        let user_snapshot = guard.users_by_id.get(&claims.user_id).cloned();
        let Some(session) = session_snapshot else {
            return Err(AuthError::InvalidSession);
        };
        if user_snapshot.is_none()
            || user_snapshot
                .as_ref()
                .map(|user| user.status != "active")
                .unwrap_or(true)
            || session.user_id != claims.user_id
            || session.revoked_at.is_some()
        {
            return Err(AuthError::InvalidSession);
        }
        if session.expires_at <= now {
            if let Some(stored) = guard.sessions.get_mut(&session.id) {
                stored.revoked_at = Some(now);
            }
            guard.audits.push((
                Some(claims.user_id),
                "SESSION_REVOKED".to_string(),
                json!({"reason": "expired"}),
            ));
            return Err(AuthError::InvalidSession);
        }
        if !verify_password(raw_refresh_token, &session.refresh_token_hash) {
            if let Some(stored) = guard.sessions.get_mut(&session.id) {
                stored.revoked_at = Some(now);
            }
            guard.audits.push((
                Some(claims.user_id),
                "SESSION_REVOKED".to_string(),
                json!({"reason": "invalid_refresh_token"}),
            ));
            return Err(AuthError::InvalidSession);
        }
        if let Some(stored) = guard.sessions.get_mut(&session.id) {
            stored.revoked_at = Some(now);
        }
        guard.audits.push((
            Some(claims.user_id),
            "SESSION_REVOKED".to_string(),
            json!({"reason": "refresh_rotation"}),
        ));
        let issued = issue_session(settings, claims.user_id);
        guard.sessions.insert(
            issued.session_id,
            MemorySession {
                id: issued.session_id,
                user_id: claims.user_id,
                refresh_token_hash: issued.refresh_token_hash,
                device_info: session.device_info,
                expires_at: issued.expires_at,
                revoked_at: None,
            },
        );
        Ok(issued.tokens)
    }

    pub fn authenticate(&self, claims: &TokenClaims) -> Result<Principal, AuthError> {
        let now = Utc::now();
        let guard = self.state.lock().expect("memory auth state poisoned");
        let user = guard.users_by_id.get(&claims.user_id);
        let session = guard.sessions.get(&claims.session_id);
        let valid = match (user, session) {
            (Some(user), Some(session)) => {
                user.status == "active"
                    && session.user_id == claims.user_id
                    && session.revoked_at.is_none()
                    && session.expires_at > now
            }
            _ => false,
        };
        if !valid {
            return Err(AuthError::AuthenticationRequired);
        }
        Ok(Principal {
            user_id: claims.user_id,
            session_id: Some(claims.session_id),
            is_agent_key: false,
            agent_label: None,
        })
    }

    pub fn user_is_active(&self, user_id: Uuid) -> bool {
        let guard = self.state.lock().expect("memory auth state poisoned");
        guard
            .users_by_id
            .get(&user_id)
            .map(|user| user.status == "active")
            .unwrap_or(false)
    }

    pub fn logout(&self, user_id: Uuid, session_id: Uuid) -> Result<(), AuthError> {
        let now = Utc::now();
        let mut guard = self.state.lock().expect("memory auth state poisoned");
        let Some(session) = guard.sessions.get_mut(&session_id) else {
            return Err(AuthError::InvalidSession);
        };
        if session.user_id != user_id || session.revoked_at.is_some() {
            return Err(AuthError::InvalidSession);
        }
        session.revoked_at = Some(now);
        guard.audits.push((
            Some(user_id),
            "USER_LOGOUT".to_string(),
            json!({"source": "auth-service"}),
        ));
        guard.audits.push((
            Some(user_id),
            "SESSION_REVOKED".to_string(),
            json!({"reason": "logout"}),
        ));
        Ok(())
    }

    pub fn get_profile(&self, user_id: Uuid) -> Result<PlayerProfileResponse, AuthError> {
        let guard = self.state.lock().expect("memory auth state poisoned");
        let user = guard
            .users_by_id
            .get(&user_id)
            .ok_or(AuthError::ProfileNotFound)?;
        let profile = guard
            .profiles
            .get(&user_id)
            .ok_or(AuthError::ProfileNotFound)?;
        Ok(PlayerProfileResponse {
            username: user.username.clone(),
            display_name: profile.display_name.clone(),
            avatar: profile.avatar_url.clone(),
            level: profile.level,
            xp: profile.xp,
            ranking: None,
            achievements: Vec::new(),
            statistics: PlayerProfileResponse::empty_statistics(),
        })
    }

    pub fn update_profile(
        &self,
        user_id: Uuid,
        patch: ProfilePatch,
    ) -> Result<PlayerProfileResponse, AuthError> {
        let fields = patch.fields();
        {
            let mut guard = self.state.lock().expect("memory auth state poisoned");
            if !guard.users_by_id.contains_key(&user_id) {
                return Err(AuthError::ProfileNotFound);
            }
            let Some(profile) = guard.profiles.get_mut(&user_id) else {
                return Err(AuthError::ProfileNotFound);
            };
            match patch {
                ProfilePatch::DisplayName(display_name) => {
                    profile.display_name = display_name;
                }
                ProfilePatch::AvatarUrl(avatar_url) => {
                    profile.avatar_url = avatar_url;
                }
                ProfilePatch::DisplayNameAndAvatar {
                    display_name,
                    avatar_url,
                } => {
                    profile.display_name = display_name;
                    profile.avatar_url = avatar_url;
                }
            }
            guard.audits.push((
                Some(user_id),
                "PLAYER_PROFILE_UPDATED".to_string(),
                json!({"fields": fields}),
            ));
        }
        self.get_profile(user_id)
    }
}
