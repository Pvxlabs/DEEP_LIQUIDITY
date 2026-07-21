from __future__ import annotations

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import AuditLog, User, UserProfile
from ..schemas import RegistrationRequest
from .player_profile import PLAYER_PROFILE_CREATED

USER_REGISTERED = "USER_REGISTERED"
_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


class IdentityAlreadyExistsError(ValueError):
    """Raised when a normalized email or username is already registered."""


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def register_identity(session: Session, request: RegistrationRequest) -> User:
    """Persist the identity, minimal profile, and audit event as one transaction."""

    email = str(request.email)
    username = request.username

    try:
        with session.begin():
            if session.scalar(select(User.id).where(User.email == email)) is not None:
                raise IdentityAlreadyExistsError("Email or username is already registered.")
            if session.scalar(select(User.id).where(User.username == username)) is not None:
                raise IdentityAlreadyExistsError("Email or username is already registered.")

            user = User(
                email=email,
                username=username,
                password_hash=hash_password(request.password.get_secret_value()),
                status="active",
            )
            session.add(user)
            session.flush()

            session.add(
                UserProfile(
                    user_id=user.id,
                    display_name=user.username,
                    level=1,
                    xp=0,
                )
            )
            session.add(
                AuditLog(
                    user_id=user.id,
                    event_type=USER_REGISTERED,
                    event_metadata={"source": "auth-service"},
                )
            )
            session.add(
                AuditLog(
                    user_id=user.id,
                    event_type=PLAYER_PROFILE_CREATED,
                    event_metadata={"source": "registration"},
                )
            )

        return user
    except IntegrityError as error:
        raise IdentityAlreadyExistsError("Email or username is already registered.") from error
