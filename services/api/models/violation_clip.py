from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ViolationClip(Base):
    __tablename__ = "violation_clips"

    __table_args__ = (
        CheckConstraint(
            "start_offset_seconds >= 0",
            name="ck_violation_clips_start_non_negative",
        ),
        CheckConstraint(
            "end_offset_seconds > start_offset_seconds",
            name="ck_violation_clips_end_after_start",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    violation_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("violations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    recording_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("recordings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # Seconds from the start of the recording.
    start_offset_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
