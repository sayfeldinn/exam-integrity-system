"""Shared authentication/RBAC dependencies (M1-03).

Deny by default: only health, login, and refresh are public. Every other
`/api/v1/*` route depends on `get_current_user` or `require_roles(...)`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.security import InvalidTokenError, decode_access_token
from models.enums import UserRole
from models.user import User
from models.user_role import UserRoleAssignment

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    """Authenticated principal loaded fresh from the database on every request."""

    user: User
    roles: set[UserRole]

    @property
    def id(self) -> UUID:
        return self.user.id

    def has_role(self, *roles: UserRole) -> bool:
        return bool(self.roles.intersection(roles))


async def _load_roles(db: AsyncSession, user_id: UUID) -> set[UserRole]:
    result = await db.execute(
        select(UserRoleAssignment.role).where(UserRoleAssignment.user_id == user_id)
    )
    return set(result.scalars().all())


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_authenticated_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthenticatedUser:
    """Verify the access JWT and load the active user + roles from the DB.

    This variant allows users with ``must_change_password=True`` so they can
    call ``/auth/me`` and ``/auth/change-password``. All application routes
    use ``get_current_user`` instead, which blocks must-change accounts.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Not authenticated")
    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise _unauthorized(str(exc)) from exc
    try:
        user_id = UUID(str(payload["sub"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise _unauthorized("Invalid authentication credentials") from exc

    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized("Invalid authentication credentials")
    if not user.is_active:
        raise _unauthorized("Inactive user account")

    roles = await _load_roles(db, user_id)
    return AuthenticatedUser(user=user, roles=roles)


async def get_current_user(
    auth_user: Annotated[AuthenticatedUser, Depends(get_authenticated_user)],
) -> AuthenticatedUser:
    """Default protected-route dependency (blocks forced-password-change accounts)."""
    if auth_user.user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required before accessing this resource",
        )
    return auth_user


def require_roles(*required_roles: UserRole):
    """Dependency factory: require at least one of the given roles (403 otherwise)."""

    async def _dependency(
        current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> AuthenticatedUser:
        if not current_user.has_role(*required_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role for this action",
            )
        return current_user

    return _dependency
