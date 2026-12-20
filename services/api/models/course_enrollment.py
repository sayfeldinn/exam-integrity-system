from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class CourseEnrollment(Base):
    __tablename__ = "course_enrollments"

    course_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("courses.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Points to students.user_id, not users.id: only students can be enrolled.
    student_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("students.user_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
