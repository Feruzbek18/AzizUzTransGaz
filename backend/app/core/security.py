from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings, get_settings

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


def create_access_token(subject: UUID, settings: Settings | None = None) -> str:
    active_settings = settings or get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=active_settings.jwt_access_token_minutes)
    claims = {"sub": str(subject), "iat": now, "exp": expires_at}
    return jwt.encode(
        claims,
        active_settings.jwt_secret_key.get_secret_value(),
        algorithm=active_settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings | None = None) -> UUID:
    active_settings = settings or get_settings()
    claims = jwt.decode(
        token,
        active_settings.jwt_secret_key.get_secret_value(),
        algorithms=[active_settings.jwt_algorithm],
        options={"require": ["exp", "iat", "sub"]},
    )
    return UUID(claims["sub"])