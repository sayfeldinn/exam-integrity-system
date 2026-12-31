"""Password hashing, JWT access tokens, and opaque refresh-token helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
from jose import JWTError, jwt

from core.config import settings


class InvalidTokenError(Exception):
    """Raised when an access token cannot be verified."""


def utcnow() -> datetime:
    """Timezone-aware UTC now (timestamptz columns require aware datetimes)."""
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (constant-time verification).

    bcrypt only uses the first 72 bytes, so reject longer input instead of
    silently truncating it.
    """
    raw = password.encode("utf-8")
    if len(raw) > settings.PASSWORD_MAX_BYTES:
        raise ValueError(
            f"Password must be at most {settings.PASSWORD_MAX_BYTES} bytes long"
        )
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its bcrypt hash."""
    try:
        raw = password.encode("utf-8")
        if len(raw) > settings.PASSWORD_MAX_BYTES:
            return False
        return bcrypt.checkpw(raw, password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    user_id: str,
    roles: list[str],
    expires_delta: timedelta | None = None,
) -> str:
    """Create a short-lived HS256 access token with role claims."""
    now = utcnow()
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {
        "sub": user_id,
        "roles": roles,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and verify an access token, raising InvalidTokenError on failure."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except JWTError as exc:
        raise InvalidTokenError("Invalid or expired access token") from exc
    if payload.get("type") != "access" or not payload.get("sub"):
        raise InvalidTokenError("Invalid access token")
    return payload


def generate_refresh_token() -> str:
    """Generate a random opaque refresh token (raw value returned once)."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """SHA-256 hex digest stored in refresh_tokens.token_hash."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_temporary_password(length: int = 14) -> str:
    """Generate a random temporary password for provisioned accounts."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(length))
