from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "e5f2b8c4d917"
down_revision: str | Sequence[str] | None = "d8a4f1b27c3e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    session_status = postgresql.ENUM(
        "waiting",
        "in_progress",
        "submitted",
        "terminated",
        name="session_status",
        create_type=False,
    )
    session_status.create(bind, checkfirst=True)

    connection_event_type = postgresql.ENUM(
        "network_loss",
        "client_closed",
        name="connection_event_type",
        create_type=False,
    )
    connection_event_type.create(bind, checkfirst=True)

    op.create_table(
        "exam_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            session_status,
            server_default=sa.text("'waiting'"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["student_user_id"], ["students.user_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exam_id", "student_user_id", name="uq_exam_sessions_exam_student"
        ),
    )
    op.create_index(
        "ix_exam_sessions_student_user_id",
        "exam_sessions",
        ["student_user_id"],
        unique=False,
    )

    op.create_table(
        "connection_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", connection_event_type, nullable=False),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reconnected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reconnected_at IS NULL OR reconnected_at >= disconnected_at",
            name="ck_connection_events_time_order",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_connection_events_exam_session_id",
        "connection_events",
        ["exam_session_id"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index(
        "ix_connection_events_exam_session_id", table_name="connection_events"
    )
    op.drop_table("connection_events")
    op.drop_index("ix_exam_sessions_student_user_id", table_name="exam_sessions")
    op.drop_table("exam_sessions")

    postgresql.ENUM(name="connection_event_type").drop(bind, checkfirst=True)
    postgresql.ENUM(name="session_status").drop(bind, checkfirst=True)
