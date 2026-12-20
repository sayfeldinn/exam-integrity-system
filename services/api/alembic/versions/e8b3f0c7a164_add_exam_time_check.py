"""add check: exam end time must be after start time

Revision ID: e8b3f0c7a164
Revises: d2a6b9e4f053
Create Date: 2026-12-20 18:10:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = "e8b3f0c7a164"
down_revision: Union[str, Sequence[str], None] = "d2a6b9e4f053"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_exams_end_after_start",
        "exams",
        "scheduled_end_at > scheduled_start_at",
    )


def downgrade() -> None:
    op.drop_constraint("ck_exams_end_after_start", "exams", type_="check")