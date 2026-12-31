"""Health check response schema (contract unchanged from v0.2.0)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = Field(
        description="'ok' only when the database query succeeds"
    )
    database: str = Field(description="'healthy' or 'unhealthy: <error>'")
