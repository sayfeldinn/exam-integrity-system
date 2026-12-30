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
from models.enums import AiEventSource, AiEventType


class AiEvent(Base):
    __tablename__ = "ai_events"

    __table_args__ = (
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_ai_events_confidence_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    exam_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source: Mapped[AiEventSource] = mapped_column(
        SqlEnum(
            AiEventSource,
            name="ai_event_source",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    event_type: Mapped[AiEventType] = mapped_column(
        SqlEnum(
            AiEventType,
            name="ai_event_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    # Null for client events (they are not produced by a model).
    confidence_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    model_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # Unique: a retried event with the same key is rejected instead of duplicated.
    idempotency_key: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )
