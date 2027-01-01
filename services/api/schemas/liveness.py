"""Exam-session bootstrap, liveness challenge and proof schemas (M2-02)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from models.enums import LivenessAction, SessionStatus


def _require_tz(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone offset")
    return value


class ExamSessionResponse(BaseModel):
    """Exam session row returned by the pre-exam bootstrap endpoint."""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                "exam_id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
                "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
                "status": "waiting",
                "started_at": None,
                "ended_at": None,
                "created_at": "2026-12-31T12:00:00Z",
                "updated_at": "2026-12-31T12:00:00Z",
            }
        },
    )

    id: UUID
    exam_id: UUID
    student_user_id: UUID
    status: SessionStatus
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class LivenessChallengeResponse(BaseModel):
    """A one-time liveness challenge issued to the owning student."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "challenge_id": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d",
                "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                "actions": ["blink_twice", "turn_head_right"],
                "issued_at": "2026-12-31T12:00:00Z",
                "expires_at": "2026-12-31T12:02:00Z",
                "ttl_seconds": 120,
            }
        }
    )

    challenge_id: UUID
    exam_session_id: UUID
    actions: list[LivenessAction] = Field(min_length=1, max_length=5)
    issued_at: datetime
    expires_at: datetime
    ttl_seconds: int = Field(gt=0)


class LivenessEvent(BaseModel):
    """Completed action event produced by the client landmark loop."""

    model_config = ConfigDict(extra="forbid")

    action: LivenessAction
    started_at: datetime
    completed_at: datetime

    @field_validator("started_at", "completed_at")
    @classmethod
    def validate_tz(cls, value: datetime) -> datetime:
        return _require_tz(value)

    @model_validator(mode="after")
    def completed_after_started(self) -> LivenessEvent:
        if self.completed_at <= self.started_at:
            raise ValueError("completed_at must be after started_at")
        return self


class LivenessProof(BaseModel):
    """Compact client proof validated server-side by cv-identity.

    No frames or landmark streams are included — only completed action
    timestamps and measured processing FPS.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "challenge_id": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d",
                "events": [
                    {
                        "action": "blink_twice",
                        "started_at": "2026-12-31T12:00:01Z",
                        "completed_at": "2026-12-31T12:00:03Z",
                    }
                ],
                "fps": 24.5,
                "completed_at": "2026-12-31T12:00:04Z",
            }
        },
    )

    challenge_id: UUID
    events: list[LivenessEvent] = Field(min_length=1, max_length=5)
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
