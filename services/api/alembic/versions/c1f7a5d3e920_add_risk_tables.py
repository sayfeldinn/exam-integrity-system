"""add risk tables: risk_weights, risk_snapshots

Revision ID: c1f7a5d3e920
Revises: b4c8e2a9f671
Create Date: 2026-12-20 17:55:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c1f7a5d3e920"
down_revision: str | Sequence[str] | None = "b4c8e2a9f671"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    risk_band = postgresql.ENUM(
        "normal", "review", "high", name="risk_band", create_type=False
    )
    risk_band.create(bind, checkfirst=True)

    # ai_event_type already exists (created with the detection tables).
    ai_event_type = postgresql.ENUM(
        "phone_detected",
        "multiple_faces",
        "face_absent",
        "head_turn",
        "voice_detected",
        "tab_switch",
        name="ai_event_type",
        create_type=False,
    )

    op.create_table(
        "risk_weights",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_type", ai_event_type, nullable=False),
        sa.Column("weight", sa.SmallInteger(), nullable=False),
        sa.Column("version", sa.SmallInteger(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "weight >= 0 AND weight <= 100", name="ck_risk_weights_weight_range"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_type", "version", name="uq_risk_weights_event_type_version"
        ),
    )

    op.create_table(
        "risk_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("risk_score", sa.SmallInteger(), nullable=False),
        sa.Column("risk_band", risk_band, nullable=False),
        sa.Column("weights_version", sa.SmallInteger(), nullable=False),
        sa.Column("generated_by", sa.Uuid(), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100",
            name="ck_risk_snapshots_score_range",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_risk_snapshots_exam_session_id",
        "risk_snapshots",
        ["exam_session_id"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index("ix_risk_snapshots_exam_session_id", table_name="risk_snapshots")
    op.drop_table("risk_snapshots")
    op.drop_table("risk_weights")

    postgresql.ENUM(name="risk_band").drop(bind, checkfirst=True)
