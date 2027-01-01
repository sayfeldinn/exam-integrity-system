"""Pydantic response/request schemas for cv-identity (M2-04)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LivenessAction = Literal["blink_twice", "turn_head_left", "turn_head_right"]


def _require_tz(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone offset")
    return value


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    embedder: str
    model_version: str


class EmbeddingResponse(BaseModel):
    embedding: list[float]
    model_version: str
    dimension: int


class LivenessEventProof(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: LivenessAction
    started_at: datetime
    completed_at: datetime

    @field_validator("started_at", "completed_at")
    @classmethod
    def validate_tz(cls, value: datetime) -> datetime:
        return _require_tz(value)

    @model_validator(mode="after")
    def completed_after_started(self) -> LivenessEventProof:
        if self.completed_at <= self.started_at:
            raise ValueError("completed_at must be after started_at")
        return self


class LivenessProof(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: UUID
    events: list[LivenessEventProof] = Field(min_length=1, max_length=5)
    fps: float = Field(gt=0, le=240)
    completed_at: datetime

    @field_validator("completed_at")
    @classmethod
    def validate_tz(cls, value: datetime) -> datetime:
        return _require_tz(value)

    @model_validator(mode="after")
    def completed_after_events(self) -> LivenessProof:
        last = max(event.completed_at for event in self.events)
        if self.completed_at < last:
            raise ValueError("completed_at must not precede the last action event")
        return self


class LivenessVerifyResponse(BaseModel):
    liveness_passed: bool
    reason: str | None = None
    embedding: list[float] | None = None
    model_version: str
