from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, SecretStr, field_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: SecretStr

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).casefold()


class RefreshTokenRequest(BaseModel):
    refresh_token: SecretStr


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int


class AuthenticatedIdentityResponse(BaseModel):
    user_id: UUID
