"""add detection tables: ai_events, violations, violation_events

Revision ID: f7a3c9d2e104
Revises: e5f2b8c4d917
Create Date: 2026-12-20 17:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f7a3c9d2e104"
down_revision: str | Sequence[str] | None = "e5f2b8c4d917"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    ai_event_source = postgresql.ENUM(
        "vision", "audio", "client", name="ai_event_source", create_type=False
    )
    ai_event_source.create(bind, checkfirst=True)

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
    ai_event_type.create(bind, checkfirst=True)

    violation_status = postgresql.ENUM(
        "suspected",
        "confirmed",
        "dismissed",
        name="violation_status",
        create_type=False,
    )
    violation_status.create(bind, checkfirst=True)

    op.create_table(
        "ai_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("source", ai_event_source, nullable=False),
        sa.Column("event_type", ai_event_type, nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("model_version", sa.String(length=50), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_ai_events_confidence_range",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_ai_events_idempotency_key"),
    )
    op.create_index(
        "ix_ai_events_exam_session_id", "ai_events", ["exam_session_id"], unique=False
    )

    op.create_table(
        "violations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            violation_status,
            server_default=sa.text("'suspected'"),
            nullable=False,
        ),
        sa.Column(
            "is_flagged", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("flagged_by", sa.Uuid(), nullable=True),
        sa.Column("flagged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["flagged_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_violations_exam_session_id", "violations", ["exam_session_id"], unique=False
    )

    op.create_table(
        "violation_events",
        sa.Column("violation_id", sa.Uuid(), nullable=False),
        sa.Column("ai_event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["violation_id"], ["violations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["ai_event_id"], ["ai_events.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("violation_id", "ai_event_id"),
    )
    op.create_index(
        "ix_violation_events_ai_event_id",
        "violation_events",
        ["ai_event_id"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index("ix_violation_events_ai_event_id", table_name="violation_events")
    op.drop_table("violation_events")
    op.drop_index("ix_violations_exam_session_id", table_name="violations")
    op.drop_table("violations")
    op.drop_index("ix_ai_events_exam_session_id", table_name="ai_events")
    op.drop_table("ai_events")

    postgresql.ENUM(name="violation_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="ai_event_type").drop(bind, checkfirst=True)
    postgresql.ENUM(name="ai_event_source").drop(bind, checkfirst=True)
