from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ProctorAssignment(Base):
    __tablename__ = "proctor_assignments"

    exam_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exams.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Points to users.id. The proctor role is checked in the service layer.
    proctor_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    # Who made the assignment. Kept for accountability.
    # An instructor may assign themselves (decided), so this can equal the instructor's own id.
    assigned_by: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
