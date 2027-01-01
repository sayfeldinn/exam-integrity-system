from __future__ import annotations

import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg2
import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from core.config import settings
from models.enums import LivenessAction, UserRole
from models.exam_session import ExamSession
from models.liveness_challenge import LivenessChallenge

API_ROOT = Path(__file__).resolve().parent.parent


async def test_liveness_challenges_table_constraints_and_array_roundtrip(
    db_session, user_factory
):
    tables = (
        await db_session.execute(
            text(
                "SELECT column_name, data_type, is_nullable "
                "FROM information_schema.columns "
                "WHERE table_name = 'liveness_challenges' "
                "ORDER BY ordinal_position"
            )
        )
    ).all()
    columns = {row.column_name: row for row in tables}
    assert set(columns) == {
        "id",
        "exam_session_id",
        "student_user_id",
        "actions",
        "issued_at",
        "expires_at",
        "consumed_at",
        "invalidated_at",
        "created_at",
    }
    assert columns["actions"].data_type == "ARRAY"

    constraints = (
        (
            await db_session.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conname IN ("
                    "'ck_liveness_challenges_actions_count', "
                    "'ck_liveness_challenges_expiry_after_issue')"
                )
            )
        )
        .scalars()
        .all()
    )
    assert set(constraints) == {
        "ck_liveness_challenges_actions_count",
        "ck_liveness_challenges_expiry_after_issue",
    }

    indexes = (
        (
            await db_session.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE tablename = 'liveness_challenges'"
                )
            )
        )
        .scalars()
        .all()
    )
    assert "ix_liveness_challenges_exam_session_id" in indexes
    assert "ix_liveness_challenges_student_user_id" in indexes

    # Exercise the model: actions roundtrip as a list and need no email data.
    instructor = await user_factory(
        email="m2ins@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    student = await user_factory(
        email="m2stu@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20266001",
    )
    from models.course import Course
    from models.exam import Exam

    course = Course(course_code="M2-101", name="M2 Checks", department="QA")
    db_session.add(course)
    await db_session.flush()
    now = datetime.now(UTC)
    exam = Exam(
        course_id=course.id,
        exam_code="M2-MID",
        title="M2 Migration Check",
        scheduled_start_at=now,
        scheduled_end_at=now + timedelta(hours=2),
        created_by=instructor.id,
    )
    db_session.add(exam)
    await db_session.flush()
    session = ExamSession(exam_id=exam.id, student_user_id=student.id)
    db_session.add(session)
    await db_session.flush()
    challenge = LivenessChallenge(
        exam_session_id=session.id,
        student_user_id=student.id,
        actions=[LivenessAction.BLINK_TWICE.value, LivenessAction.TURN_HEAD_LEFT.value],
        issued_at=now,
        expires_at=now + timedelta(seconds=120),
    )
    db_session.add(challenge)
    await db_session.flush()
    row = (
        await db_session.execute(
            select(LivenessChallenge).where(LivenessChallenge.id == challenge.id)
        )
    ).scalar_one()
    assert row.actions == ["blink_twice", "turn_head_left"]
    assert row.consumed_at is None
    assert row.invalidated_at is None

    # CHECK: expiry must be after issue.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                LivenessChallenge(
                    exam_session_id=session.id,
                    student_user_id=student.id,
                    actions=["blink_twice"],
                    issued_at=now,
                    expires_at=now - timedelta(seconds=1),
                )
            )
            await db_session.flush()

    # CHECK: at least one action.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                LivenessChallenge(
                    exam_session_id=session.id,
                    student_user_id=student.id,
                    actions=[],
                    issued_at=now,
                    expires_at=now + timedelta(seconds=120),
                )
            )
            await db_session.flush()


def test_m2_migration_upgrade_downgrade_upgrade_is_clean():
    """Run the new migration up, down, and up again on an isolated DB."""
    base_url = make_url(settings.DATABASE_URL)
    db_name = f"m2_mig_{uuid.uuid4().hex[:10]}"
    params = {
        "host": base_url.host or "localhost",
        "port": base_url.port or 5432,
        "user": base_url.username,
        "password": base_url.password,
        "dbname": "postgres",
    }
    conn = psycopg2.connect(**params)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{db_name}"')
    conn.close()
    test_url = base_url.set(database=db_name).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["DATABASE_URL"] = test_url

    def run(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=API_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"{args}\n{result.stdout}\n{result.stderr}"

    def table_exists() -> bool:
        c = psycopg2.connect(
            host=params["host"],
            port=params["port"],
            user=params["user"],
            password=params["password"],
            dbname=db_name,
        )
        try:
            with c.cursor() as cur:
                cur.execute(
                    "SELECT to_regclass('public.liveness_challenges') IS NOT NULL"
                )
                return bool(cur.fetchone()[0])
        finally:
            c.close()

    try:
        run("upgrade", "head")
        assert table_exists()
        run("downgrade", "f3a1b2c4d5e6")
        assert not table_exists()
        run("upgrade", "head")
        assert table_exists()
    finally:
        cleanup = psycopg2.connect(**params)
        cleanup.autocommit = True
        try:
            with cleanup.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (db_name,),
                )
                cur.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        finally:
            cleanup.close()
