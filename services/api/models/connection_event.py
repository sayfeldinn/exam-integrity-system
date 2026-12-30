from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Uuid, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import ConnectionEventType


class ConnectionEvent(Base):
    __tablename__ = "connection_events"

    __table_args__ = (
        # Added here: a reconnect cannot happen before its disconnect.
        CheckConstraint(
            "reconnected_at IS NULL OR reconnected_at >= disconnected_at",
            name="ck_connection_events_time_order",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    exam_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[ConnectionEventType] = mapped_column(
        SqlEnum(
            ConnectionEventType,
            name="connection_event_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    disconnected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    # Null while still disconnected, or if the student never came back.
    reconnected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
