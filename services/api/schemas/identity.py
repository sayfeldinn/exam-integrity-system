"""Identity verification and face-reference response schemas (M1-05/M1-10)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from models.enums import VerificationStatus, VerificationType


class IdentityVerificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_user_id: UUID
    face_reference_id: UUID | None
    exam_session_id: UUID | None
    verification_type: VerificationType
    status: VerificationStatus
    confidence_score: float | None
    model_version: str | None
    verified_at: datetime
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class FaceReferenceResponse(BaseModel):
    """Enrollment result: active reference metadata + verification row.

    The raw image and the embedding vector are never returned or stored; only
    metadata and the verification outcome are part of the API payload.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
                "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
                "model_version": "insightface-buffalo_l-v1",
                "is_active": True,
                "created_at": "2026-12-30T09:00:00Z",
                "verification": {
                    "id": "d1e2f3a4-b5c6-4d7e-8f90-1a2b3c4d5e6f",
                    "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
                    "face_reference_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
                    "exam_session_id": None,
                    "verification_type": "enrollment",
                    "status": "passed",
                    "confidence_score": None,
                    "model_version": "insightface-buffalo_l-v1",
                    "verified_at": "2026-12-30T09:00:00Z",
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "created_at": "2026-12-30T09:00:00Z",
                },
            }
        }
    )

    id: UUID
    student_user_id: UUID
    model_version: str
    is_active: bool
    created_at: datetime
    verification: IdentityVerificationResponse


class FaceEnrollmentResult(BaseModel):
    """Internal outcome returned by the enrollment service."""

    face_reference_id: UUID
    identity_verification_id: UUID
    status: VerificationStatus
    confidence_score: float | None
    model_version: str
    previous_reference_id: UUID | None = None
    similarity: float | None = Field(default=None, ge=0, le=1)
