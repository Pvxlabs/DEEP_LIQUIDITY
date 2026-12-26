//! `/auth/*` and `/api/v1/user/profile` handlers.

use axum::body::Bytes;
use axum::extract::State;
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::Json;
use serde::Deserialize;
use sniped_auth::{
    AuthenticatedIdentityResponse, RegistrationInput, UpdatePlayerProfileRequest,
};

use crate::state::{
    extract_bearer_token, map_auth_error, parse_json_body, require_principal, AppState,
};

#[derive(Debug, Deserialize)]
struct RegistrationRequest {
    email: String,
    username: String,
    password: String,
}

#[derive(Debug, Deserialize)]
struct LoginRequest {
    email: String,
    password: String,
}

#[derive(Debug, Deserialize)]
struct RefreshTokenRequest {
    refresh_token: String,
}

pub async fn register(State(state): State<AppState>, body: Bytes) -> Response {
    let payload: RegistrationRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    let input = RegistrationInput {
        email: payload.email,
        username: payload.username,
        password: payload.password,
    };
    match state.auth.register(input).await {
        Ok(response) => (StatusCode::CREATED, Json(response)).into_response(),
        Err(error) => map_auth_error(error),
    }
}

pub async fn login(State(state): State<AppState>, headers: HeaderMap, body: Bytes) -> Response {
    let payload: LoginRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    let device_info = headers
        .get(axum::http::header::USER_AGENT)
        .and_then(|value| value.to_str().ok());
    match state
        .auth
        .login(&payload.email, &payload.password, device_info)
        .await
    {
        Ok(tokens) => Json(tokens).into_response(),
        Err(error) => map_auth_error(error),
    }
}

pub async fn refresh(State(state): State<AppState>, body: Bytes) -> Response {
    let payload: RefreshTokenRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    match state.auth.refresh(&payload.refresh_token).await {
        Ok(tokens) => Json(tokens).into_response(),
        Err(error) => map_auth_error(error),
    }
}

pub async fn logout(State(state): State<AppState>, headers: HeaderMap) -> Response {
    let token = match extract_bearer_token(&headers) {
        Ok(token) => token,
        Err(response) => return response,
    };
    match state.auth.logout(&token).await {
        Ok(()) => StatusCode::NO_CONTENT.into_response(),
        Err(error) => map_auth_error(error),
    }
}

pub async fn me(State(state): State<AppState>, headers: HeaderMap) -> Response {
    let principal = match require_principal(&state, &headers, false).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    Json(AuthenticatedIdentityResponse {
        user_id: principal.user_id,
    })
    .into_response()
}

pub async fn get_profile(State(state): State<AppState>, headers: HeaderMap) -> Response {
    let principal = match require_principal(&state, &headers, false).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    match state.auth.get_profile(principal.user_id).await {
        Ok(profile) => Json(profile).into_response(),
        Err(error) => map_auth_error(error),
    }
}

pub async fn patch_profile(
    State(state): State<AppState>,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let principal = match require_principal(&state, &headers, false).await {
        Ok(principal) => principal,
        Err(response) => return response,
    };
    let payload: UpdatePlayerProfileRequest = match parse_json_body(&body) {
        Ok(payload) => payload,
        Err(response) => return response,
    };
    match state
        .auth
        .update_profile_from_request(principal.user_id, payload)
        .await
    {
        Ok(profile) => Json(profile).into_response(),
        Err(error) => map_auth_error(error),
    }
}
