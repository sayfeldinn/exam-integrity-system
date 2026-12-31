"""add identity tables, integrity checks, and audit append-only privileges

Revision ID: f3a1b2c4d5e6
Revises: e8b3f0c7a164
Create Date: 2026-12-30 18:30:00

M1-01: face_references + identity_verifications (database_design §7.2), plus
BR-10/BR-11 CHECK constraints on violations, BR-14 partial unique active face
reference index, and BR-15 append-only privileges on audit_logs.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f3a1b2c4d5e6"
down_revision: str | Sequence[str] | None = "e8b3f0c7a164"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    verification_type = postgresql.ENUM(
        "enrollment",
        "exam_entry",
        name="verification_type",
        create_type=False,
    )
    verification_type.create(bind, checkfirst=True)

    verification_status = postgresql.ENUM(
        "passed",
        "failed",
        "needs_review",
        name="verification_status",
        create_type=False,
    )
    verification_status.create(bind, checkfirst=True)

    op.create_table(
        "face_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column("embedding_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("model_version", sa.String(length=50), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["student_user_id"],
            ["students.user_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_face_references_student_user_id",
        "face_references",
        ["student_user_id"],
        unique=False,
    )
    # BR-14: at most one active reference per student.
    op.create_index(
        "uq_face_references_active_student",
        "face_references",
        ["student_user_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "identity_verifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_user_id", sa.Uuid(), nullable=False),
        sa.Column("face_reference_id", sa.Uuid(), nullable=True),
        sa.Column("exam_session_id", sa.Uuid(), nullable=True),
        sa.Column("verification_type", verification_type, nullable=False),
        sa.Column("status", verification_status, nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("model_version", sa.String(length=50), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(reviewed_by IS NULL) = (reviewed_at IS NULL)",
            name="ck_identity_verifications_review_pair",
        ),
        sa.CheckConstraint(
            "confidence_score IS NULL OR "
            "(confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_identity_verifications_confidence_range",
        ),
        sa.ForeignKeyConstraint(
            ["student_user_id"],
            ["students.user_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["face_reference_id"],
            ["face_references.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"],
            ["exam_sessions.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_identity_verifications_student_user_id",
        "identity_verifications",
        ["student_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_identity_verifications_exam_session_id",
        "identity_verifications",
        ["exam_session_id"],
        unique=False,
    )

    # BR-10 / BR-11 on violations (already modeled, not yet enforced in DB).
    op.create_check_constraint(
        "ck_violations_review_pair",
        "violations",
        "(reviewed_by IS NULL) = (reviewed_at IS NULL)",
    )
    op.create_check_constraint(
        "ck_violations_flag_pair",
        "violations",
        "(is_flagged = false AND flagged_by IS NULL AND flagged_at IS NULL) OR "
        "(is_flagged = true AND flagged_by IS NOT NULL AND flagged_at IS NOT NULL)",
    )

    # BR-15: audit logs are append-only.
    # 1) Revoke mutation privileges from PUBLIC and the migration/application
    #    owner (defense in depth for non-superuser roles).
    # 2) Add triggers that reject UPDATE/DELETE/TRUNCATE. PostgreSQL superusers
    #    (the default local compose user) bypass privilege revokes, so the
    #    trigger is what guarantees append-only behavior for every role.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM PUBLIC")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM CURRENT_USER")
    op.execute("""
        CREATE FUNCTION audit_logs_block_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only (BR-15)';
        END;
        $$
        """)
    op.execute(
        "CREATE TRIGGER audit_logs_no_update_delete "
        "BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_block_mutation()"
    )
    op.execute(
        "CREATE TRIGGER audit_logs_no_truncate "
        "BEFORE TRUNCATE ON audit_logs "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_block_mutation()"
    )


def downgrade() -> None:
    bind = op.get_bind()

    # Remove append-only triggers and restore privileges (no data loss).
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update_delete ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_block_mutation()")
    op.execute("GRANT UPDATE, DELETE, TRUNCATE ON TABLE audit_logs TO CURRENT_USER")

    op.drop_constraint("ck_violations_flag_pair", "violations", type_="check")
    op.drop_constraint("ck_violations_review_pair", "violations", type_="check")

    op.drop_index(
        "ix_identity_verifications_exam_session_id",
        table_name="identity_verifications",
    )
    op.drop_index(
        "ix_identity_verifications_student_user_id",
        table_name="identity_verifications",
    )
    op.drop_table("identity_verifications")

    op.drop_index("uq_face_references_active_student", table_name="face_references")
    op.drop_index("ix_face_references_student_user_id", table_name="face_references")
    op.drop_table("face_references")

    postgresql.ENUM(name="verification_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="verification_type").drop(bind, checkfirst=True)
