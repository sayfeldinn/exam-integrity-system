"""Auth endpoints: login, refresh, logout, me, change-password (M1-02/M1-03)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_db
from core.deps import AuthenticatedUser, get_authenticated_user
from core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    utcnow,
    verify_password,
)
from models.refresh_token import RefreshToken
from models.student import Student
from models.user import User
from models.user_role import UserRoleAssignment
from schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    LoginRequest,
    LoginResponse,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RefreshResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_response(user: User, roles: set) -> UserResponse:
    return UserResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
        roles=sorted(roles, key=lambda role: role.value),
    )


async def _roles_for(db: AsyncSession, user_id) -> set:
    result = await db.execute(
        select(UserRoleAssignment.role).where(UserRoleAssignment.user_id == user_id)
    )
    return set(result.scalars().all())


async def _issue_tokens(db: AsyncSession, user: User, roles: set) -> dict:
    now = utcnow()
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    access_token = create_access_token(
        str(user.id),
        [role.value for role in sorted(roles, key=lambda r: r.value)],
    )
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    identifier = payload.identifier.strip()
    if "@" in identifier:
        result = await db.execute(
            select(User).where(func.lower(User.email) == identifier.lower())
        )
    else:
        result = await db.execute(
            select(User)
            .join(Student, Student.user_id == User.id)
            .where(Student.student_code == identifier)
        )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid identifier or password",
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid identifier or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive",
        )

    roles = await _roles_for(db, user.id)
    tokens = await _issue_tokens(db, user, roles)
    user.last_login_at = utcnow()
    await db.commit()
    await db.refresh(user)

    return LoginResponse(
        **tokens,
        must_change_password=user.must_change_password,
        user=_user_response(user, roles),
    )


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    payload: RefreshRequest, db: Annotated[AsyncSession, Depends(get_db)]
):
    now = utcnow()
    token_hash = hash_refresh_token(payload.refresh_token)
    result = await db.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    stored = result.scalar_one_or_none()
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = await db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive",
        )

    # Rotate: revoke the presented token and issue a fresh pair atomically.
    stored.revoked_at = now
    roles = await _roles_for(db, user.id)
    tokens = await _issue_tokens(db, user, roles)
    await db.commit()
    await db.refresh(user)

    return RefreshResponse(
        **tokens,
        must_change_password=user.must_change_password,
        user=_user_response(user, roles),
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(
    payload: LogoutRequest,
    auth_user: Annotated[AuthenticatedUser, Depends(get_authenticated_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(payload.refresh_token),
            RefreshToken.user_id == auth_user.id,
        )
    )
    stored = result.scalar_one_or_none()
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        await db.commit()
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=UserResponse)
async def me(
    auth_user: Annotated[AuthenticatedUser, Depends(get_authenticated_user)],
):
    return _user_response(auth_user.user, auth_user.roles)


@router.post("/change-password", response_model=ChangePasswordResponse)
async def change_password(
    payload: ChangePasswordRequest,
    auth_user: Annotated[AuthenticatedUser, Depends(get_authenticated_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not verify_password(payload.current_password, auth_user.user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    new_password = payload.new_password
    if len(new_password) < settings.PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"New password must be at least {settings.PASSWORD_MIN_LENGTH} characters",
        )
    if len(new_password.encode("utf-8")) > settings.PASSWORD_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "New password must be at most "
                f"{settings.PASSWORD_MAX_BYTES} UTF-8 bytes"
            ),
        )
    if new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must differ from the current password",
        )

    auth_user.user.password_hash = hash_password(new_password)
    auth_user.user.must_change_password = False
    await db.commit()
    return ChangePasswordResponse(
        message="Password changed", must_change_password=False
    )
