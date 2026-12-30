"""add recording tables: recordings, violation_clips

Revision ID: a9e4d6f1c382
Revises: f7a3c9d2e104
Create Date: 2026-12-20 17:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a9e4d6f1c382"
down_revision: str | Sequence[str] | None = "f7a3c9d2e104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recordings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("storage_provider", sa.String(length=20), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ck_recordings_time_order",
        ),
        sa.CheckConstraint(
            "retention_until > started_at",
            name="ck_recordings_retention_after_start",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_recordings_storage_key"),
    )
    op.create_index(
        "ix_recordings_exam_session_id", "recordings", ["exam_session_id"], unique=False
    )

    op.create_table(
        "violation_clips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("violation_id", sa.Uuid(), nullable=False),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("start_offset_seconds", sa.Integer(), nullable=False),
        sa.Column("end_offset_seconds", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "start_offset_seconds >= 0",
            name="ck_violation_clips_start_non_negative",
        ),
        sa.CheckConstraint(
            "end_offset_seconds > start_offset_seconds",
            name="ck_violation_clips_end_after_start",
        ),
        sa.ForeignKeyConstraint(
            ["violation_id"], ["violations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["recording_id"], ["recordings.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_violation_clips_storage_key"),
    )
    op.create_index(
        "ix_violation_clips_violation_id",
        "violation_clips",
        ["violation_id"],
        unique=False,
    )
    op.create_index(
        "ix_violation_clips_recording_id",
        "violation_clips",
        ["recording_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_violation_clips_recording_id", table_name="violation_clips")
    op.drop_index("ix_violation_clips_violation_id", table_name="violation_clips")
    op.drop_table("violation_clips")
    op.drop_index("ix_recordings_exam_session_id", table_name="recordings")
    op.drop_table("recordings")
