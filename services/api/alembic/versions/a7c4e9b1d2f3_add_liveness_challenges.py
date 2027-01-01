"""add liveness_challenges table (M2-02)

Revision ID: a7c4e9b1d2f3
Revises: f3a1b2c4d5e6
Create Date: 2026-12-31 14:00:00

M2-02: one-time randomized liveness challenges bound to student + exam session
(database_design §7.2). Stores action sequence and lifecycle timestamps only —
never raw frames, embeddings, or landmark streams.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a7c4e9b1d2f3"
down_revision: str | Sequence[str] | None = "f3a1b2c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "liveness_challenges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "actions",
            postgresql.ARRAY(sa.String(length=32)),
            nullable=False,
        ),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cardinality(actions) BETWEEN 1 AND 5",
            name="ck_liveness_challenges_actions_count",
        ),
        sa.CheckConstraint(
            "expires_at > issued_at",
            name="ck_liveness_challenges_expiry_after_issue",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"],
            ["exam_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_user_id"],
            ["students.user_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_liveness_challenges_exam_session_id",
        "liveness_challenges",
        ["exam_session_id"],
        unique=False,
    )
    op.create_index(
        "ix_liveness_challenges_student_user_id",
        "liveness_challenges",
        ["student_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_liveness_challenges_student_user_id",
        table_name="liveness_challenges",
    )
    op.drop_index(
        "ix_liveness_challenges_exam_session_id",
        table_name="liveness_challenges",
    )
    op.drop_table("liveness_challenges")
