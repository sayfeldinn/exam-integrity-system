"""add periodic value to verification_type (M3-02)

Revision ID: b3e7c1a4d9f2
Revises: a7c4e9b1d2f3
Create Date: 2027-01-01 16:00:00

M3-02: periodic in-exam identity re-verification rows reuse the existing
``identity_verifications`` table and only extend the ``verification_type``
enum with ``periodic``. No new tables/columns are added; frames and embeddings
remain unpersisted (NFR-7).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b3e7c1a4d9f2"
down_revision: str | Sequence[str] | None = "a7c4e9b1d2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE must run outside the migration transaction on
    # PostgreSQL versions where the new value cannot be used before commit.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE verification_type ADD VALUE IF NOT EXISTS 'periodic'")


def downgrade() -> None:
    bind = op.get_bind()
    periodic_rows = bind.execute(
        sa.text(
            "SELECT count(*) FROM identity_verifications "
            "WHERE verification_type::text = 'periodic'"
        )
    ).scalar_one()
    if periodic_rows:
        raise RuntimeError(
            "Cannot downgrade verification_type: "
            f"{periodic_rows} periodic identity_verifications row(s) exist"
        )

    # PostgreSQL enums cannot drop a value in place; rebuild the type with the
    # M2 value set and re-point the column.
    op.execute("ALTER TYPE verification_type RENAME TO verification_type_old")
    op.execute("CREATE TYPE verification_type AS ENUM ('enrollment', 'exam_entry')")
    op.execute(
        "ALTER TABLE identity_verifications "
        "ALTER COLUMN verification_type TYPE verification_type "
        "USING verification_type::text::verification_type"
    )
    op.execute("DROP TYPE verification_type_old")
