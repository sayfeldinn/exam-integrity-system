"""Course and enrollment management schemas (M1-05/M1-06)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CourseCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "course_code": "CS-401",
                "name": "Algorithms",
                "department": "Computers and Data Science",
            }
        },
    )

    course_code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=100)


class CourseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_code: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    department: str | None = Field(default=None, min_length=1, max_length=100)


class CourseResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
                "course_code": "CS-401",
                "name": "Algorithms",
                "department": "Computers and Data Science",
                "created_at": "2026-12-30T08:00:00Z",
                "updated_at": "2026-12-30T08:00:00Z",
            }
        },
    )

    id: UUID
    course_code: str
    name: str
    department: str
    created_at: datetime
    updated_at: datetime


class CourseList(BaseModel):
    items: list[CourseResponse]


class InstructorAssignmentRequest(BaseModel):
    instructor_user_id: UUID


class InstructorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    course_id: UUID
    instructor_user_id: UUID
    created_at: datetime


class InstructorList(BaseModel):
    items: list[InstructorResponse]


class CourseEnrollmentRequest(BaseModel):
    student_user_id: UUID


class CourseEnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    course_id: UUID
    student_user_id: UUID
    created_at: datetime
