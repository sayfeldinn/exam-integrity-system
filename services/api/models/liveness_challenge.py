from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class LivenessChallenge(Base):
    """One-time randomized liveness challenge bound to a student exam session.

    Stores no biometric payload: only the expected action sequence, lifecycle
    timestamps, and ownership links. The client submits a proof + final frame
    separately; the frame is processed in memory and never persisted.
    """

    __tablename__ = "liveness_challenges"

    __table_args__ = (
        CheckConstraint(
            "cardinality(actions) BETWEEN 1 AND 5",
            name="ck_liveness_challenges_actions_count",
        ),
        CheckConstraint(
            "expires_at > issued_at",
            name="ck_liveness_challenges_expiry_after_issue",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    exam_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Denormalized owner for scoping/audit; must match the session's student.
    student_user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("students.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actions: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
