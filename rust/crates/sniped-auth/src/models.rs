//! Request / response models shared by the memory and PostgreSQL backends.

use chrono::{DateTime, SecondsFormat, Utc};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use url::Url;
use uuid::Uuid;

/// Format a timestamp like Python `datetime.isoformat()` with `+00:00`.
pub fn format_timestamp(value: DateTime<Utc>) -> String {
    value.to_rfc3339_opts(SecondsFormat::AutoSi, false)
}

/// Current UTC timestamp formatted like Python `datetime.now(UTC).isoformat()`.
pub fn now_iso() -> String {
    format_timestamp(Utc::now())
}

#[derive(Debug, Clone, Serialize)]
pub struct TokenResponse {
    pub access_token: String,
    pub refresh_token: String,
    pub expires_in: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct RegistrationResponse {
    pub user_id: Uuid,
    pub username: String,
    pub created_at: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct AuthenticatedIdentityResponse {
    pub user_id: Uuid,
}

#[derive(Debug, Clone, Serialize)]
pub struct PlayerAchievementResponse {
    pub code: String,
    pub name: String,
    pub description: String,
    pub version: String,
    pub session_id: Uuid,
    pub unlocked_at: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PlayerProfileResponse {
    pub username: String,
    pub display_name: String,
    pub avatar: Option<String>,
    pub level: i64,
    pub xp: i64,
    pub ranking: Option<i64>,
    pub achievements: Vec<PlayerAchievementResponse>,
    pub statistics: Value,
}

impl PlayerProfileResponse {
    pub fn empty_statistics() -> Value {
        Value::Object(serde_json::Map::new())
    }
}

#[derive(Debug, Clone)]
pub struct RegistrationInput {
    pub email: String,
    pub username: String,
    pub password: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ProfilePatch {
    DisplayName(String),
    AvatarUrl(Option<String>),
    DisplayNameAndAvatar {
        display_name: String,
        avatar_url: Option<String>,
    },
}

impl ProfilePatch {
    pub fn fields(&self) -> Vec<&'static str> {
        match self {
            ProfilePatch::DisplayName(_) => vec!["display_name"],
            ProfilePatch::AvatarUrl(_) => vec!["avatar_url"],
            ProfilePatch::DisplayNameAndAvatar { .. } => vec!["display_name", "avatar_url"],
        }
    }
}

/// Wire-level PATCH payload with `deny_unknown_fields` matching Pydantic.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpdatePlayerProfileRequest {
    #[serde(default)]
    pub display_name: Option<Value>,
    #[serde(default)]
    pub avatar_url: Option<Value>,
}

impl UpdatePlayerProfileRequest {
    pub fn into_patch(self) -> Result<ProfilePatch, String> {
        let has_display = self.display_name.is_some();
        let has_avatar = self.avatar_url.is_some();
        if !has_display && !has_avatar {
            return Err("at least one profile field must be supplied".to_string());
        }
        let display_name = match self.display_name {
            None => None,
            Some(Value::Null) => return Err("display_name cannot be null".to_string()),
            Some(Value::String(value)) => {
                let trimmed = value.trim().to_string();
                let length = trimmed.chars().count();
                if !(3..=32).contains(&length) {
                    return Err("display_name must be between 3 and 32 characters".to_string());
                }
                Some(trimmed)
            }
            Some(_) => return Err("display_name must be a string".to_string()),
        };
        let avatar_url = match self.avatar_url {
            None => None,
            Some(Value::Null) => Some(None),
            Some(Value::String(value)) => {
                let parsed = Url::parse(&value)
                    .map_err(|_| "avatar_url must be a valid URL".to_string())?;
                if !matches!(parsed.scheme(), "http" | "https") {
                    return Err("avatar_url must be an http(s) URL".to_string());
                }
                if value.chars().count() > 2048 {
                    return Err("avatar_url must be at most 2048 characters".to_string());
                }
                Some(Some(value))
            }
            Some(_) => return Err("avatar_url must be a string or null".to_string()),
        };
        match (display_name, avatar_url) {
            (Some(display_name), Some(avatar_url)) => {
                Ok(ProfilePatch::DisplayNameAndAvatar {
                    display_name,
                    avatar_url,
                })
            }
            (Some(display_name), None) => Ok(ProfilePatch::DisplayName(display_name)),
            (None, Some(avatar_url)) => Ok(ProfilePatch::AvatarUrl(avatar_url)),
            (None, None) => Err("at least one profile field must be supplied".to_string()),
        }
    }
}
