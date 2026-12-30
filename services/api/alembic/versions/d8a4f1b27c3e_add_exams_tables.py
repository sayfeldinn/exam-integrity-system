"""add exams tables: exams, exam_enrollments, proctor_assignments

Revision ID: d8a4f1b27c3e
Revises: c3d9a0f7e215
Create Date: 2026-12-18 19:50:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d8a4f1b27c3e"
down_revision: str | Sequence[str] | None = "c3d9a0f7e215"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    exam_status = postgresql.ENUM(
        "draft", "published", "cancelled", name="exam_status", create_type=False
    )
    exam_status.create(bind, checkfirst=True)

    op.create_table(
        "exams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("exam_code", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "status", exam_status, server_default=sa.text("'draft'"), nullable=False
        ),
        sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exam_code", name="uq_exams_exam_code"),
    )
    op.create_index("ix_exams_course_id", "exams", ["course_id"], unique=False)

    op.create_table(
        "exam_enrollments",
        sa.Column("exam_id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["student_user_id"], ["students.user_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("exam_id", "student_user_id"),
    )
    op.create_index(
        "ix_exam_enrollments_student_user_id",
        "exam_enrollments",
        ["student_user_id"],
        unique=False,
    )

    op.create_table(
        "proctor_assignments",
        sa.Column("exam_id", sa.Uuid(), nullable=False),
        sa.Column("proctor_user_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["proctor_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("exam_id", "proctor_user_id"),
    )
    op.create_index(
        "ix_proctor_assignments_proctor_user_id",
        "proctor_assignments",
        ["proctor_user_id"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index(
        "ix_proctor_assignments_proctor_user_id", table_name="proctor_assignments"
    )
    op.drop_table("proctor_assignments")
    op.drop_index("ix_exam_enrollments_student_user_id", table_name="exam_enrollments")
    op.drop_table("exam_enrollments")
    op.drop_index("ix_exams_course_id", table_name="exams")
    op.drop_table("exams")

    postgresql.ENUM(name="exam_status").drop(bind, checkfirst=True)
