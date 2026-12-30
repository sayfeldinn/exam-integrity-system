from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, SmallInteger, Uuid, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.enums import RiskBand


class RiskSnapshot(Base):
    __tablename__ = "risk_snapshots"

    __table_args__ = (
        CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_risk_snapshots_score_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    exam_session_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exam_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # Frozen at generation time. The live score is computed on demand (P16).
    risk_score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    risk_band: Mapped[RiskBand] = mapped_column(
        SqlEnum(
            RiskBand,
            name="risk_band",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    # Version of the weights used. Plain column for now (Q6 is still open).
    weights_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    generated_by: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
