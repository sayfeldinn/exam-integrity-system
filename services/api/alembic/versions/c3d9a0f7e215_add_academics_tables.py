"""add academics tables: courses, course_enrollments, course_instructors

Revision ID: c3d9a0f7e215
Revises: b7c2e91a4f10
Create Date: 2026-12-18 19:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3d9a0f7e215"
down_revision: str | Sequence[str] | None = "b7c2e91a4f10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "courses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("course_code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("course_code", name="uq_courses_course_code"),
    )

    op.create_table(
        "course_enrollments",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["student_user_id"], ["students.user_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("course_id", "student_user_id"),
    )
    op.create_index(
        "ix_course_enrollments_student_user_id",
        "course_enrollments",
        ["student_user_id"],
        unique=False,
    )

    op.create_table(
        "course_instructors",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("instructor_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["instructor_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("course_id", "instructor_user_id"),
    )
    op.create_index(
        "ix_course_instructors_instructor_user_id",
        "course_instructors",
        ["instructor_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_course_instructors_instructor_user_id", table_name="course_instructors"
    )
    op.drop_table("course_instructors")
    op.drop_index(
        "ix_course_enrollments_student_user_id", table_name="course_enrollments"
    )
    op.drop_table("course_enrollments")
    op.drop_table("courses")
