from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Uuid,
    func,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import VerificationStatus, VerificationType


class IdentityVerification(Base):
    __tablename__ = "identity_verifications"

    __table_args__ = (
        # BR-10: reviewed_by and reviewed_at are set together (or both null).
        CheckConstraint(
            "(reviewed_by IS NULL) = (reviewed_at IS NULL)",
            name="ck_identity_verifications_review_pair",
        ),
        # BR-13: confidence scores are between 0 and 1 when present.
        CheckConstraint(
            "confidence_score IS NULL OR "
            "(confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_identity_verifications_confidence_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    student_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("students.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    face_reference_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("face_references.id", ondelete="SET NULL"),
        nullable=True,
    )
    exam_session_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    verification_type: Mapped[VerificationType] = mapped_column(
        SqlEnum(
            VerificationType,
            name="verification_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    status: Mapped[VerificationStatus] = mapped_column(
        SqlEnum(
            VerificationStatus,
            name="verification_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    # Decimal matches numeric(5,4) in PostgreSQL (0..1).
    confidence_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    model_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    reviewed_by: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
