//! PostgreSQL auth backend backed by `sqlx` against the existing Python schema.

use chrono::{DateTime, Utc};
use serde_json::{json, Value};
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{PgPool, Postgres, Row, Transaction};
use uuid::Uuid;

use crate::jwt::TokenClaims;
use crate::models::{
    format_timestamp, PlayerAchievementResponse, PlayerProfileResponse, ProfilePatch,
    RegistrationInput, RegistrationResponse, TokenResponse,
};
use crate::password::{hash_password, verify_password};
use crate::service::{issue_session, AuthError, AuthSettings, Principal};

#[derive(Debug, Clone)]
pub struct PostgresAuthBackend {
    pool: PgPool,
}

impl PostgresAuthBackend {
    pub async fn connect(database_url: &str) -> Result<Self, sqlx::Error> {
        let pool = PgPoolOptions::new()
            .max_connections(10)
            .connect(database_url)
            .await?;
        Ok(Self { pool })
    }

    pub fn from_pool(pool: PgPool) -> Self {
        Self { pool }
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }

    pub async fn register(
        &self,
        input: RegistrationInput,
    ) -> Result<RegistrationResponse, AuthError> {
        let password_hash = hash_password(&input.password);
        let mut tx = self.pool.begin().await.map_err(db_error)?;
        let email_exists: Option<Uuid> = sqlx::query_scalar("SELECT id FROM users WHERE email = $1")
            .bind(&input.email)
            .fetch_optional(&mut *tx)
            .await
            .map_err(db_error)?;
        if email_exists.is_some() {
            return Err(AuthError::IdentityExists);
        }
        let username_exists: Option<Uuid> =
            sqlx::query_scalar("SELECT id FROM users WHERE username = $1")
                .bind(&input.username)
                .fetch_optional(&mut *tx)
                .await
                .map_err(db_error)?;
        if username_exists.is_some() {
            return Err(AuthError::IdentityExists);
        }

        let user_id = Uuid::new_v4();
        let created_at: DateTime<Utc> = sqlx::query(
            "INSERT INTO users (id, email, username, password_hash, status) \
             VALUES ($1, $2, $3, $4, 'active') RETURNING created_at",
        )
        .bind(user_id)
        .bind(&input.email)
        .bind(&input.username)
        .bind(&password_hash)
        .fetch_one(&mut *tx)
        .await
        .map_err(map_identity_error)?
        .try_get("created_at")
        .map_err(db_error)?;

        sqlx::query(
            "INSERT INTO user_profiles (user_id, display_name, level, xp) VALUES ($1, $2, 1, 0)",
        )
        .bind(user_id)
        .bind(&input.username)
        .execute(&mut *tx)
        .await
        .map_err(db_error)?;

        insert_audit(
            &mut tx,
            Some(user_id),
            "USER_REGISTERED",
            json!({"source": "auth-service"}),
        )
        .await?;
        insert_audit(
            &mut tx,
            Some(user_id),
            "PLAYER_PROFILE_CREATED",
            json!({"source": "registration"}),
        )
        .await?;

        tx.commit().await.map_err(map_identity_error)?;
        Ok(RegistrationResponse {
            user_id,
            username: input.username,
            created_at: format_timestamp(created_at),
        })
    }

    pub async fn login(
        &self,
        settings: &AuthSettings,
        email: &str,
        password: &str,
        device_info: &str,
    ) -> Result<TokenResponse, AuthError> {
        let user_row = sqlx::query("SELECT id, password_hash, status FROM users WHERE email = $1")
            .bind(email)
            .fetch_optional(&self.pool)
            .await
            .map_err(db_error)?;
        let Some(row) = user_row else {
            insert_audit_pool(
                &self.pool,
                None,
                "USER_LOGIN_FAILED",
                json!({"reason": "invalid_credentials"}),
            )
            .await?;
            return Err(AuthError::InvalidCredentials);
        };
        let user_id: Uuid = row.try_get("id").map_err(db_error)?;
        let stored_hash: String = row.try_get("password_hash").map_err(db_error)?;
        let status: String = row.try_get("status").map_err(db_error)?;
        if status != "active" || !verify_password(password, &stored_hash) {
            insert_audit_pool(
                &self.pool,
                Some(user_id),
                "USER_LOGIN_FAILED",
                json!({"reason": "invalid_credentials"}),
            )
            .await?;
            return Err(AuthError::InvalidCredentials);
        }

        let issued = issue_session(settings, user_id);
        let mut tx = self.pool.begin().await.map_err(db_error)?;
        sqlx::query(
            "INSERT INTO user_sessions \
             (id, user_id, refresh_token_hash, device_info, expires_at) \
             VALUES ($1, $2, $3, $4, $5)",
        )
        .bind(issued.session_id)
        .bind(user_id)
        .bind(&issued.refresh_token_hash)
        .bind(device_info)
        .bind(issued.expires_at)
        .execute(&mut *tx)
        .await
        .map_err(db_error)?;
        insert_audit(
            &mut tx,
            Some(user_id),
            "USER_LOGIN_SUCCESS",
            json!({"source": "auth-service"}),
        )
        .await?;
        tx.commit().await.map_err(db_error)?;
        Ok(issued.tokens)
    }

    pub async fn rotate_refresh(
        &self,
        settings: &AuthSettings,
        claims: TokenClaims,
        raw_refresh_token: &str,
    ) -> Result<TokenResponse, AuthError> {
        let now = Utc::now();
        let mut tx = self.pool.begin().await.map_err(db_error)?;
        let session_row = sqlx::query(
            "SELECT id, user_id, refresh_token_hash, device_info, expires_at, revoked_at \
             FROM user_sessions WHERE id = $1 FOR UPDATE",
        )
        .bind(claims.session_id)
        .fetch_optional(&mut *tx)
        .await
        .map_err(db_error)?;
        let user_row = sqlx::query("SELECT id, status FROM users WHERE id = $1")
            .bind(claims.user_id)
            .fetch_optional(&mut *tx)
            .await
            .map_err(db_error)?;
        let (Some(session_row), Some(user_row)) = (session_row, user_row) else {
            return Err(AuthError::InvalidSession);
        };
        let session_user_id: Uuid = session_row.try_get("user_id").map_err(db_error)?;
        let revoked_at: Option<DateTime<Utc>> = session_row.try_get("revoked_at").map_err(db_error)?;
        let user_status: String = user_row.try_get("status").map_err(db_error)?;
        if session_user_id != claims.user_id || revoked_at.is_some() || user_status != "active" {
            return Err(AuthError::InvalidSession);
        }
        let expires_at: DateTime<Utc> = session_row.try_get("expires_at").map_err(db_error)?;
        let device_info: String = session_row.try_get("device_info").map_err(db_error)?;
        if expires_at <= now {
            revoke_session_in_tx(
                &mut tx,
                claims.session_id,
                claims.user_id,
                now,
                "expired",
            )
            .await?;
            tx.commit().await.map_err(db_error)?;
            return Err(AuthError::InvalidSession);
        }
        let stored_hash: String = session_row.try_get("refresh_token_hash").map_err(db_error)?;
        if !verify_password(raw_refresh_token, &stored_hash) {
            revoke_session_in_tx(
                &mut tx,
                claims.session_id,
                claims.user_id,
                now,
                "invalid_refresh_token",
            )
            .await?;
            tx.commit().await.map_err(db_error)?;
            return Err(AuthError::InvalidSession);
        }
        revoke_session_in_tx(
            &mut tx,
            claims.session_id,
            claims.user_id,
            now,
            "refresh_rotation",
        )
        .await?;

        let issued = issue_session(settings, claims.user_id);
        sqlx::query(
            "INSERT INTO user_sessions \
             (id, user_id, refresh_token_hash, device_info, expires_at) \
             VALUES ($1, $2, $3, $4, $5)",
        )
        .bind(issued.session_id)
        .bind(claims.user_id)
        .bind(&issued.refresh_token_hash)
        .bind(&device_info)
        .bind(issued.expires_at)
        .execute(&mut *tx)
        .await
        .map_err(db_error)?;
        tx.commit().await.map_err(db_error)?;
        Ok(issued.tokens)
    }

    pub async fn authenticate(&self, claims: &TokenClaims) -> Result<Principal, AuthError> {
        let now = Utc::now();
        let user_row = sqlx::query("SELECT id, status FROM users WHERE id = $1")
            .bind(claims.user_id)
            .fetch_optional(&self.pool)
            .await
            .map_err(db_error)?;
        let session_row = sqlx::query(
            "SELECT id, user_id, expires_at, revoked_at FROM user_sessions WHERE id = $1",
        )
        .bind(claims.session_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(db_error)?;
        let (Some(user_row), Some(session_row)) = (user_row, session_row) else {
            return Err(AuthError::AuthenticationRequired);
        };
        let status: String = user_row.try_get("status").map_err(db_error)?;
        let session_user_id: Uuid = session_row.try_get("user_id").map_err(db_error)?;
        let expires_at: DateTime<Utc> = session_row.try_get("expires_at").map_err(db_error)?;
        let revoked_at: Option<DateTime<Utc>> = session_row.try_get("revoked_at").map_err(db_error)?;
        if status == "active"
            && session_user_id == claims.user_id
            && revoked_at.is_none()
            && expires_at > now
        {
            Ok(Principal {
                user_id: claims.user_id,
                session_id: Some(claims.session_id),
                is_agent_key: false,
                agent_label: None,
            })
        } else {
            Err(AuthError::AuthenticationRequired)
        }
    }

    pub async fn user_is_active(&self, user_id: Uuid) -> Result<bool, AuthError> {
        let row = sqlx::query("SELECT status FROM users WHERE id = $1")
            .bind(user_id)
            .fetch_optional(&self.pool)
            .await
            .map_err(db_error)?;
        Ok(row
            .map(|row| row.try_get::<String, _>("status").map(|value| value == "active"))
            .transpose()
            .map_err(db_error)?
            .unwrap_or(false))
    }

    pub async fn logout(&self, user_id: Uuid, session_id: Uuid) -> Result<(), AuthError> {
        let now = Utc::now();
        let mut tx = self.pool.begin().await.map_err(db_error)?;
        let session_row = sqlx::query(
            "SELECT id, user_id, revoked_at FROM user_sessions WHERE id = $1 FOR UPDATE",
        )
        .bind(session_id)
        .fetch_optional(&mut *tx)
        .await
        .map_err(db_error)?;
        let Some(session_row) = session_row else {
            return Err(AuthError::InvalidSession);
        };
        let session_user_id: Uuid = session_row.try_get("user_id").map_err(db_error)?;
        let revoked_at: Option<DateTime<Utc>> = session_row.try_get("revoked_at").map_err(db_error)?;
        if session_user_id != user_id || revoked_at.is_some() {
            return Err(AuthError::InvalidSession);
        }
        insert_audit(
            &mut tx,
            Some(user_id),
            "USER_LOGOUT",
            json!({"source": "auth-service"}),
        )
        .await?;
        revoke_session_in_tx(&mut tx, session_id, user_id, now, "logout").await?;
        tx.commit().await.map_err(db_error)?;
        Ok(())
    }

    pub async fn get_profile(&self, user_id: Uuid) -> Result<PlayerProfileResponse, AuthError> {
        let row = sqlx::query(
            "SELECT u.username, p.display_name, p.avatar_url, p.level, p.xp \
             FROM users u JOIN user_profiles p ON p.user_id = u.id WHERE u.id = $1",
        )
        .bind(user_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(db_error)?;
        let Some(row) = row else {
            return Err(AuthError::ProfileNotFound);
        };
        let username: String = row.try_get("username").map_err(db_error)?;
        let display_name: String = row.try_get("display_name").map_err(db_error)?;
        let avatar: Option<String> = row.try_get("avatar_url").map_err(db_error)?;
        let level: i32 = row.try_get("level").map_err(db_error)?;
        let xp: i32 = row.try_get("xp").map_err(db_error)?;

        let achievements = sqlx::query(
            "SELECT achievements.code, achievements.name, achievements.description, \
                    achievements.version, user_achievements.session_id, \
                    user_achievements.unlocked_at \
             FROM user_achievements \
             INNER JOIN achievement_unlock_events \
                ON achievement_unlock_events.event_id = user_achievements.event_id \
                AND achievement_unlock_events.user_id = user_achievements.user_id \
                AND achievement_unlock_events.achievement_id = user_achievements.achievement_id \
             INNER JOIN achievements \
                ON achievements.id = user_achievements.achievement_id \
             WHERE user_achievements.user_id = $1 \
             ORDER BY user_achievements.unlocked_at, achievements.code",
        )
        .bind(user_id)
        .fetch_all(&self.pool)
        .await
        .map_err(db_error)?;
        let achievements = achievements
            .into_iter()
            .map(|row| -> Result<PlayerAchievementResponse, sqlx::Error> {
                Ok(PlayerAchievementResponse {
                    code: row.try_get("code")?,
                    name: row.try_get("name")?,
                    description: row.try_get("description")?,
                    version: row.try_get("version")?,
                    session_id: row.try_get("session_id")?,
                    unlocked_at: format_timestamp(row.try_get::<DateTime<Utc>, _>("unlocked_at")?),
                })
            })
            .collect::<Result<Vec<_>, _>>()
            .map_err(db_error)?;

        Ok(PlayerProfileResponse {
            username,
            display_name,
            avatar,
            level: i64::from(level),
            xp: i64::from(xp),
            ranking: None,
            achievements,
            statistics: PlayerProfileResponse::empty_statistics(),
        })
    }

    pub async fn update_profile(
        &self,
        user_id: Uuid,
        patch: ProfilePatch,
    ) -> Result<PlayerProfileResponse, AuthError> {
        let fields = patch.fields();
        let mut tx = self.pool.begin().await.map_err(db_error)?;
        let exists: Option<Uuid> =
            sqlx::query_scalar("SELECT user_id FROM user_profiles WHERE user_id = $1 FOR UPDATE")
                .bind(user_id)
                .fetch_optional(&mut *tx)
                .await
                .map_err(db_error)?;
        if exists.is_none() {
            return Err(AuthError::ProfileNotFound);
        }
        match patch {
            ProfilePatch::DisplayName(display_name) => {
                sqlx::query(
                    "UPDATE user_profiles SET display_name = $2, updated_at = now() WHERE user_id = $1",
                )
                .bind(user_id)
                .bind(display_name)
                .execute(&mut *tx)
                .await
                .map_err(db_error)?;
            }
            ProfilePatch::AvatarUrl(avatar_url) => {
                sqlx::query(
                    "UPDATE user_profiles SET avatar_url = $2, updated_at = now() WHERE user_id = $1",
                )
                .bind(user_id)
                .bind(avatar_url)
                .execute(&mut *tx)
                .await
                .map_err(db_error)?;
            }
            ProfilePatch::DisplayNameAndAvatar {
                display_name,
                avatar_url,
            } => {
                sqlx::query(
                    "UPDATE user_profiles SET display_name = $2, avatar_url = $3, \
                     updated_at = now() WHERE user_id = $1",
                )
                .bind(user_id)
                .bind(display_name)
                .bind(avatar_url)
                .execute(&mut *tx)
                .await
                .map_err(db_error)?;
            }
        }
        insert_audit(
            &mut tx,
            Some(user_id),
            "PLAYER_PROFILE_UPDATED",
            json!({"fields": fields}),
        )
        .await?;
        tx.commit().await.map_err(db_error)?;
        self.get_profile(user_id).await
    }
}

fn db_error(error: sqlx::Error) -> AuthError {
    AuthError::Internal(error.to_string())
}

fn is_unique_violation(error: &sqlx::Error) -> bool {
    if let sqlx::Error::Database(database_error) = error {
        return database_error.code().as_deref() == Some("23505");
    }
    false
}

fn map_identity_error(error: sqlx::Error) -> AuthError {
    if is_unique_violation(&error) {
        AuthError::IdentityExists
    } else {
        db_error(error)
    }
}

async fn insert_audit(
    tx: &mut Transaction<'_, Postgres>,
    user_id: Option<Uuid>,
    event_type: &str,
    metadata: Value,
) -> Result<(), AuthError> {
    sqlx::query(
        "INSERT INTO audit_logs (id, user_id, event_type, metadata) VALUES ($1, $2, $3, $4)",
    )
    .bind(Uuid::new_v4())
    .bind(user_id)
    .bind(event_type)
    .bind(Json(metadata))
    .execute(&mut **tx)
    .await
    .map_err(db_error)?;
    Ok(())
}

async fn insert_audit_pool(
    pool: &PgPool,
    user_id: Option<Uuid>,
    event_type: &str,
    metadata: Value,
) -> Result<(), AuthError> {
    sqlx::query(
        "INSERT INTO audit_logs (id, user_id, event_type, metadata) VALUES ($1, $2, $3, $4)",
    )
    .bind(Uuid::new_v4())
    .bind(user_id)
    .bind(event_type)
    .bind(Json(metadata))
    .execute(pool)
    .await
    .map_err(db_error)?;
    Ok(())
}

async fn revoke_session_in_tx(
    tx: &mut Transaction<'_, Postgres>,
    session_id: Uuid,
    user_id: Uuid,
    revoked_at: DateTime<Utc>,
    reason: &str,
) -> Result<(), AuthError> {
    sqlx::query("UPDATE user_sessions SET revoked_at = $2, updated_at = now() WHERE id = $1")
        .bind(session_id)
        .bind(revoked_at)
        .execute(&mut **tx)
        .await
        .map_err(db_error)?;
    insert_audit(
        tx,
        Some(user_id),
        "SESSION_REVOKED",
        json!({"reason": reason}),
    )
    .await?;
    Ok(())
}

