"""add incident_reports table

Revision ID: d2a6b9e4f053
Revises: c1f7a5d3e920
Create Date: 2026-12-20 18:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d2a6b9e4f053"
down_revision: str | Sequence[str] | None = "c1f7a5d3e920"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incident_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exam_session_id", sa.Uuid(), nullable=False),
        sa.Column("risk_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("generated_by", sa.Uuid(), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["risk_snapshot_id"], ["risk_snapshots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "risk_snapshot_id", name="uq_incident_reports_risk_snapshot_id"
        ),
    )
    op.create_index(
        "ix_incident_reports_exam_session_id",
        "incident_reports",
        ["exam_session_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_incident_reports_exam_session_id", table_name="incident_reports")
    op.drop_table("incident_reports")
