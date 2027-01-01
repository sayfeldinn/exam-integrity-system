from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from models.course import Course
from models.course_instructor import CourseInstructor
from models.enums import ExamStatus, UserRole
from models.exam import Exam
from models.exam_session import ExamSession
from models.face_reference import FaceReference
from models.violation import Violation


async def test_migration_head_and_domain_table_count(db_session):
    head = await db_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert head == "a7c4e9b1d2f3"
    tables = (
        (
            await db_session.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name <> 'alembic_version' "
                    "ORDER BY table_name"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(tables) == 25
    assert {
        "face_references",
        "identity_verifications",
        "liveness_challenges",
        "audit_logs",
    } <= set(tables)


async def test_m1_indexes_and_check_constraints_exist(db_session):
    indexes = (
        await db_session.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = 'public'"
            )
        )
    ).all()
    index_map = {row.indexname: row.indexdef for row in indexes}
    active_def = index_map["uq_face_references_active_student"].lower()
    assert "unique" in active_def
    assert "where is_active" in active_def

    constraints = (
        (
            await db_session.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conname IN ('ck_violations_review_pair', "
                    "'ck_violations_flag_pair', "
                    "'ck_identity_verifications_review_pair', "
                    "'ck_identity_verifications_confidence_range')"
                )
            )
        )
        .scalars()
        .all()
    )
    assert set(constraints) == {
        "ck_violations_review_pair",
        "ck_violations_flag_pair",
        "ck_identity_verifications_review_pair",
        "ck_identity_verifications_confidence_range",
    }


async def test_audit_logs_is_append_only(db_session):
    from sqlalchemy.exc import DBAPIError

    from models.audit_log import AuditLog

    # PUBLIC gets no mutation privileges.
    public_mutations = (
        (
            await db_session.execute(
                text(
                    "SELECT privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_name = 'audit_logs' AND grantee = 'PUBLIC' "
                    "AND privilege_type IN ('UPDATE', 'DELETE', 'TRUNCATE')"
                )
            )
        )
        .scalars()
        .all()
    )
    assert public_mutations == []

    # Append works; UPDATE/DELETE/TRUNCATE are rejected even by superusers.
    row = AuditLog(action="test.append_only", entity_type="test")
    db_session.add(row)
    await db_session.flush()
    row_id = row.id
    await db_session.commit()

    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"),
                {"id": row_id},
            )
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                text("DELETE FROM audit_logs WHERE id = :id"), {"id": row_id}
            )
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(text("TRUNCATE audit_logs"))

    still_there = await db_session.scalar(
        select(AuditLog.action).where(AuditLog.id == row_id)
    )
    assert still_there == "test.append_only"


async def test_partial_unique_allows_only_one_active_face_reference(
    db_session, user_factory
):
    student = await user_factory(
        email="partial@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264001",
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                FaceReference(
                    student_user_id=student.id,
                    embedding_encrypted=b"ciphertext-1",
                    model_version="test-v1",
                    is_active=True,
                )
            )
            await db_session.flush()
            db_session.add(
                FaceReference(
                    student_user_id=student.id,
                    embedding_encrypted=b"ciphertext-2",
                    model_version="test-v1",
                    is_active=True,
                )
            )
            await db_session.flush()


async def test_br10_br11_violation_constraints_enforced(db_session, user_factory):
    instructor = await user_factory(
        email="constraints@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    student = await user_factory(
        email="cstudent@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264002",
    )
    course = Course(course_code="CHK-101", name="Checks", department="QA")
    db_session.add(course)
    await db_session.flush()
    db_session.add(
        CourseInstructor(course_id=course.id, instructor_user_id=instructor.id)
    )
    now = datetime.now(UTC)
    exam = Exam(
        course_id=course.id,
        exam_code="CHK-MID",
        title="Constraint Check",
        status=ExamStatus.DRAFT,
        scheduled_start_at=now,
        scheduled_end_at=now + timedelta(hours=2),
        created_by=instructor.id,
    )
    db_session.add(exam)
    await db_session.flush()
    session = ExamSession(exam_id=exam.id, student_user_id=student.id)
    db_session.add(session)
    await db_session.flush()

    # BR-10: reviewed_by and reviewed_at must be set together.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Violation(
                    exam_session_id=session.id,
                    reviewed_by=instructor.id,
                    reviewed_at=None,
                )
            )
            await db_session.flush()

    # BR-11: is_flagged=true requires flagged_by and flagged_at.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Violation(
                    exam_session_id=session.id,
                    is_flagged=True,
                    flagged_by=None,
                    flagged_at=None,
                )
            )
            await db_session.flush()
