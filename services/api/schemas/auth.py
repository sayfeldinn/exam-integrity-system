"""Authentication request/response schemas (M1-02/M1-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from models.enums import UserRole


class LoginRequest(BaseModel):
    """Login with an email address or a student code (database_design P2)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "identifier": "student@example.edu",
                "password": "TempPassword1!",
            }
        }
    )

    identifier: str = Field(
        min_length=1, max_length=255, description="Email or Student ID"
    )
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"refresh_token": "opaque-refresh-token"}}
    )

    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"refresh_token": "opaque-refresh-token"}}
    )

    refresh_token: str = Field(min_length=1)


class ChangePasswordRequest(BaseModel):
    """Change the current user's password (minimum 8 chars, max 72 bytes)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "current_password": "TempPassword1!",
                "new_password": "NewSecurePass9!",
            }
        }
    )

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: str
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    roles: list[UserRole] = Field(default_factory=list)


class AuthTokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(
        description="Access token lifetime in seconds (900 = 15 min)"
    )


class LoginResponse(AuthTokens):
    must_change_password: bool
    user: UserResponse


class RefreshResponse(AuthTokens):
    must_change_password: bool
    user: UserResponse


class ChangePasswordResponse(BaseModel):
    message: str = "Password changed"
    must_change_password: bool = False


class MessageResponse(BaseModel):
    message: str
