from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, EmailStr, SecretStr, StringConstraints, field_validator

Username = Annotated[
    str,
    StringConstraints(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_]+$"),
]


class RegistrationRequest(BaseModel):
    email: EmailStr
    username: Username
    password: SecretStr

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).casefold()

    @field_validator("username", mode="after")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.casefold()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if len(password) < 12:
            raise ValueError("password must be at least 12 characters")
        if not any(character.isalpha() for character in password):
            raise ValueError("password must include a letter")
        if not any(character.isdigit() for character in password):
            raise ValueError("password must include a digit")
        return value


class RegistrationResponse(BaseModel):
    user_id: UUID
    username: str
    created_at: datetime
