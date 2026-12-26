use serde_json::json;
use sniped_auth::{
    AuthError, AuthService, AuthSettings, MemoryAuthBackend, ProfilePatch, RegistrationInput,
    UpdatePlayerProfileRequest,
};

fn memory_service() -> (AuthService, AuthSettings) {
    let settings = AuthSettings::new("test-signing-secret-for-authentication-integration")
        .expect("valid secret");
    let service = AuthService::memory(settings.clone());
    (service, settings)
}

fn registration() -> RegistrationInput {
    RegistrationInput {
        email: "Pilot@Example.com".to_string(),
        username: "Pilot_User".to_string(),
        password: "SecurePilot123".to_string(),
    }
}

#[tokio::test]
async fn registration_login_profile_logout_flow_matches_python_contract() {
    let (service, _settings) = memory_service();
    let created = service.register(registration()).await.unwrap();
    assert_eq!(created.username, "pilot_user");
    assert!(!created.created_at.is_empty());

    let duplicate = service.register(registration()).await;
    assert!(matches!(duplicate, Err(AuthError::IdentityExists)));

    let wrong = service
        .login("pilot@example.com", "IncorrectPilot123", None)
        .await;
    assert!(matches!(wrong, Err(AuthError::InvalidCredentials)));

    let tokens = service
        .login(
            "PILOT@example.com",
            "SecurePilot123",
            Some("arena integration test"),
        )
        .await
        .unwrap();
    assert_eq!(tokens.expires_in, 900);
    assert!(!tokens.access_token.is_empty());
    assert!(!tokens.refresh_token.is_empty());

    let principal = service.authenticate(&tokens.access_token).await.unwrap();
    assert_eq!(principal.user_id, created.user_id);
    assert!(!principal.is_agent_key);
    assert!(principal.session_id.is_some());

    let profile = service.get_profile(created.user_id).await.unwrap();
    assert_eq!(profile.username, "pilot_user");
    assert_eq!(profile.display_name, "pilot_user");
    assert_eq!(profile.avatar, None);
    assert_eq!(profile.level, 1);
    assert_eq!(profile.xp, 0);
    assert_eq!(profile.ranking, None);
    assert!(profile.achievements.is_empty());
    assert_eq!(profile.statistics, json!({}));

    let updated = service
        .update_profile_from_request(
            created.user_id,
            UpdatePlayerProfileRequest {
                display_name: Some(json!("Chart Pilot")),
                avatar_url: Some(json!("https://cdn.example.com/avatars/pilot.png")),
            },
        )
        .await
        .unwrap();
    assert_eq!(updated.display_name, "Chart Pilot");
    assert_eq!(
        updated.avatar.as_deref(),
        Some("https://cdn.example.com/avatars/pilot.png")
    );

    let updated_only_avatar = service
        .update_profile(created.user_id, ProfilePatch::AvatarUrl(None))
        .await
        .unwrap();
    assert_eq!(updated_only_avatar.avatar, None);
    assert_eq!(updated_only_avatar.display_name, "Chart Pilot");

    service.logout(&tokens.access_token).await.unwrap();
    let after_logout = service.authenticate(&tokens.access_token).await;
    assert!(matches!(
        after_logout,
        Err(AuthError::AuthenticationRequired)
    ));
    let refresh_after_logout = service.refresh(&tokens.refresh_token).await;
    assert!(matches!(
        refresh_after_logout,
        Err(AuthError::InvalidSession)
    ));
}

#[tokio::test]
async fn refresh_rotation_revokes_previous_session() {
    let (service, _settings) = memory_service();
    service.register(registration()).await.unwrap();
    let initial = service
        .login("pilot@example.com", "SecurePilot123", None)
        .await
        .unwrap();
    let rotated = service.refresh(&initial.refresh_token).await.unwrap();
    assert_ne!(rotated.access_token, initial.access_token);
    assert_ne!(rotated.refresh_token, initial.refresh_token);

    let old_refresh = service.refresh(&initial.refresh_token).await;
    assert!(matches!(old_refresh, Err(AuthError::InvalidSession)));
    let old_access = service.authenticate(&initial.access_token).await;
    assert!(matches!(old_access, Err(AuthError::AuthenticationRequired)));
    assert!(service.authenticate(&rotated.access_token).await.is_ok());
}

#[tokio::test]
async fn profile_patch_validation_matches_pydantic_rules() {
    let (service, _settings) = memory_service();
    let created = service.register(registration()).await.unwrap();

    let empty = UpdatePlayerProfileRequest {
        display_name: None,
        avatar_url: None,
    };
    assert!(matches!(
        service.update_profile_from_request(created.user_id, empty).await,
        Err(AuthError::Validation(_))
    ));

    let null_display = UpdatePlayerProfileRequest {
        display_name: Some(serde_json::Value::Null),
        avatar_url: None,
    };
    assert!(matches!(
        service
            .update_profile_from_request(created.user_id, null_display)
            .await,
        Err(AuthError::Validation(_))
    ));

    let too_short = UpdatePlayerProfileRequest {
        display_name: Some(json!(" ab ")),
        avatar_url: None,
    };
    assert!(matches!(
        service
            .update_profile_from_request(created.user_id, too_short)
            .await,
        Err(AuthError::Validation(_))
    ));

    let bad_avatar = UpdatePlayerProfileRequest {
        display_name: None,
        avatar_url: Some(json!("ftp://example.com/avatar.png")),
    };
    assert!(matches!(
        service
            .update_profile_from_request(created.user_id, bad_avatar)
            .await,
        Err(AuthError::Validation(_))
    ));

    let extra_unknown: Result<UpdatePlayerProfileRequest, _> =
        serde_json::from_value(json!({"level": 99, "xp": 12345}));
    assert!(extra_unknown.is_err());
}

#[tokio::test]
async fn agent_key_scope_and_memory_audits() {
    let settings = AuthSettings::new("test-signing-secret-for-authentication-integration")
        .expect("valid secret");
    let backend = std::sync::Arc::new(MemoryAuthBackend::new());
    let service = AuthService::new(settings.clone(), sniped_auth::service_backend_memory(backend.clone()));
    let created = service.register(registration()).await.unwrap();
    let _ = service
        .login("pilot@example.com", "SecurePilot123", None)
        .await
        .unwrap();
    let events = backend.audit_events(Some(created.user_id));
    assert!(events.contains(&"USER_REGISTERED".to_string()));
    assert!(events.contains(&"PLAYER_PROFILE_CREATED".to_string()));
    assert!(events.contains(&"USER_LOGIN_SUCCESS".to_string()));

    let (key, expires_at) = service.issue_agent_key(created.user_id, "MICROFM_P620", 30);
    assert!(key.starts_with("dl_ak_"));
    assert!(expires_at > 0);
    let denied = service.authenticate_or_agent_key(&key, false).await;
    assert!(matches!(denied, Err(AuthError::AuthenticationRequired)));
    let allowed = service.authenticate_or_agent_key(&key, true).await.unwrap();
    assert!(allowed.is_agent_key);
    assert_eq!(allowed.user_id, created.user_id);
    assert_eq!(allowed.agent_label.as_deref(), Some("MICROFM_P620"));

    let (short_key, _) = sniped_auth::issue_agent_key(&settings, created.user_id, "SHORT", 1);
    assert!(service.authenticate_or_agent_key(&short_key, true).await.is_ok());
}
