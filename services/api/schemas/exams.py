"""Exam management and proctor assignment schemas (M1-05/M1-06)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from models.enums import ExamStatus


def _require_tz(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone offset")
    return value


class ExamCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "exam_code": "CS401-MID",
                "title": "CS401 Midterm",
                "scheduled_start_at": "2027-01-10T09:00:00Z",
                "scheduled_end_at": "2027-01-10T11:00:00Z",
            }
        },
    )

    exam_code: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=200)
    scheduled_start_at: datetime
    scheduled_end_at: datetime

    @field_validator("scheduled_start_at", "scheduled_end_at")
    @classmethod
    def validate_tz(cls, value: datetime) -> datetime:
        return _require_tz(value)

    @model_validator(mode="after")
    def end_after_start(self) -> ExamCreate:
        if self.scheduled_end_at <= self.scheduled_start_at:
            raise ValueError("scheduled_end_at must be after scheduled_start_at")
        return self


class ExamUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exam_code: str | None = Field(default=None, min_length=1, max_length=20)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    scheduled_start_at: datetime | None = None
    scheduled_end_at: datetime | None = None

    @field_validator("scheduled_start_at", "scheduled_end_at")
    @classmethod
    def validate_tz(cls, value: datetime | None) -> datetime | None:
        return _require_tz(value) if value is not None else value


class ExamResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
                "course_id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
                "exam_code": "CS401-MID",
                "title": "CS401 Midterm",
                "status": "draft",
                "scheduled_start_at": "2027-01-10T09:00:00Z",
                "scheduled_end_at": "2027-01-10T11:00:00Z",
                "created_by": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
                "published_at": None,
                "created_at": "2026-12-30T08:00:00Z",
                "updated_at": "2026-12-30T08:00:00Z",
            }
        },
    )

    id: UUID
    course_id: UUID
    exam_code: str
    title: str
    status: ExamStatus
    scheduled_start_at: datetime
    scheduled_end_at: datetime
    created_by: UUID
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ExamList(BaseModel):
    items: list[ExamResponse]


class ExamPublishResponse(BaseModel):
    exam: ExamResponse
    enrolled_count: int = Field(ge=0)


class ExamEnrollmentRequest(BaseModel):
    student_user_id: UUID


class ExamEnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    exam_id: UUID
    student_user_id: UUID
    created_at: datetime


class ProctorAssignmentRequest(BaseModel):
    proctor_user_id: UUID


class ProctorAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    exam_id: UUID
    proctor_user_id: UUID
    assigned_by: UUID
    created_at: datetime


class ProctorAssignmentList(BaseModel):
    items: list[ProctorAssignmentResponse]
