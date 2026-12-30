from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ExamEnrollment(Base):
    __tablename__ = "exam_enrollments"

    exam_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exams.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Points to students.user_id: only students can take an exam.
    student_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("students.user_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    # Time of the snapshot copy from course_enrollments (made at publish time).
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
