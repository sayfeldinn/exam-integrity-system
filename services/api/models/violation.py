from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Uuid,
    false,
    func,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import ViolationStatus


class Violation(Base):
    __tablename__ = "violations"

    __table_args__ = (
        # BR-10: reviewed_by and reviewed_at are set together (or both null).
        CheckConstraint(
            "(reviewed_by IS NULL) = (reviewed_at IS NULL)",
            name="ck_violations_review_pair",
        ),
        # BR-11: flagged_by and flagged_at are set together with is_flagged=true.
        CheckConstraint(
            "(is_flagged = false AND flagged_by IS NULL AND flagged_at IS NULL) OR "
            "(is_flagged = true AND flagged_by IS NOT NULL AND flagged_at IS NOT NULL)",
            name="ck_violations_flag_pair",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # Duplicated from ai_events on purpose: makes "violations in this session" fast.
    exam_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[ViolationStatus] = mapped_column(
        SqlEnum(
            ViolationStatus,
            name="violation_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=ViolationStatus.SUSPECTED,
        server_default=ViolationStatus.SUSPECTED.value,
    )
    # A separate marker for review, not a status (P14).
    is_flagged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    flagged_by: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    flagged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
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
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
