from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import AiEventType


class RiskWeight(Base):
    __tablename__ = "risk_weights"

    __table_args__ = (
        # One weight per event type per version.
        UniqueConstraint(
            "event_type", "version", name="uq_risk_weights_event_type_version"
        ),
        CheckConstraint(
            "weight >= 0 AND weight <= 100", name="ck_risk_weights_weight_range"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_type: Mapped[AiEventType] = mapped_column(
        SqlEnum(
            AiEventType,
            name="ai_event_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    weight: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Rows are never edited. A new version is added instead (P18).
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_by: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
