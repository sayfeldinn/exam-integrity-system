from __future__ import annotations

from uuid import UUID

from sqlalchemy import ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ViolationEvent(Base):
    __tablename__ = "violation_events"

    violation_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("violations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # RESTRICT: a detection is evidence, so it cannot be deleted while linked.
    ai_event_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("ai_events.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
