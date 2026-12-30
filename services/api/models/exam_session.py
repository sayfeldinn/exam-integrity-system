from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, Uuid, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import SessionStatus


class ExamSession(Base):
    __tablename__ = "exam_sessions"

    __table_args__ = (
        # One attempt per student per exam.
        UniqueConstraint(
            "exam_id", "student_user_id", name="uq_exam_sessions_exam_student"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # RESTRICT: an attempt is evidence, so it must not disappear silently.
    exam_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exams.id", ondelete="RESTRICT"),
        nullable=False,
    )
    student_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("students.user_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[SessionStatus] = mapped_column(
        SqlEnum(
            SessionStatus,
            name="session_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=SessionStatus.WAITING,
        server_default=SessionStatus.WAITING.value,
    )
    # Actual entry time. Null until the student enters.
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Submission or termination time. Null while still active.
    ended_at: Mapped[datetime | None] = mapped_column(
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
