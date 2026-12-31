"""Student profile and enrollment-facing schemas (M1-05/M1-07)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from models.enums import ExamStatus, SessionStatus


class StudentProfileResponse(BaseModel):
    """Student profile plus account display fields (never exposes hashes)."""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
                "student_code": "20210123",
                "faculty": "Computers and Data Science",
                "academic_year": 4,
                "full_name": "Ahmed Ali",
                "email": "ahmed.ali@example.edu",
            }
        },
    )

    user_id: UUID
    student_code: str
    faculty: str | None
    academic_year: int | None
    full_name: str
    email: str


class StudentProfileUpdate(BaseModel):
    """Only faculty and academic_year are editable; student_code is immutable."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": {"faculty": "Engineering", "academic_year": 3}},
    )

    faculty: str | None = Field(default=None, max_length=100)
    academic_year: int | None = Field(default=None, ge=1, le=10)


class StudentExamItem(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "exam_id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
                "exam_code": "CS401-MID",
                "title": "CS401 Midterm",
                "course_id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
                "course_code": "CS-401",
                "course_name": "Algorithms",
                "status": "published",
                "scheduled_start_at": "2027-01-10T09:00:00Z",
                "scheduled_end_at": "2027-01-10T11:00:00Z",
                "published_at": "2027-01-02T10:00:00Z",
                "enrolled_at": "2027-01-02T10:00:00Z",
                "session_id": None,
                "session_status": None,
            }
        },
    )

    exam_id: UUID
    exam_code: str
    title: str
    course_id: UUID
    course_code: str
    course_name: str
    status: ExamStatus
    scheduled_start_at: datetime
    scheduled_end_at: datetime
    published_at: datetime | None
    enrolled_at: datetime
    session_id: UUID | None
    session_status: SessionStatus | None


class StudentExamList(BaseModel):
    items: list[StudentExamItem]


class RosterStudentItem(BaseModel):
    student_user_id: UUID
    student_code: str
    full_name: str
    email: str
    faculty: str | None
    academic_year: int | None
    enrolled_at: datetime


class RosterList(BaseModel):
    items: list[RosterStudentItem]
