from __future__ import annotations

import pytest
from sqlalchemy import func, select

from core.security import verify_password
from models.enums import UserRole
from models.student import Student
from models.user import User
from models.user_role import UserRoleAssignment
from scripts.seed_accounts import (
    ProvisioningValidationError,
    demo_rows,
    parse_account_dicts,
    parse_csv_text,
    provision_accounts,
    results_to_csv,
)

VALID_CSV = """full_name,email,roles,student_code,faculty,academic_year,password
Alice Student,ALICE@Example.edu,student,20260011,Engineering,3,
Instructor One,instructor@example.edu,instructor,,,,Password123!
Proctor One,proctor@example.edu,proctor,,,,
Dual Role,dual@example.edu,instructor|proctor,,,,
"""


def test_parse_csv_validates_normalizes_and_parses_roles():
    rows = parse_csv_text(VALID_CSV)
    assert [row.email for row in rows] == [
        "alice@example.edu",
        "instructor@example.edu",
        "proctor@example.edu",
        "dual@example.edu",
    ]
    student = rows[0]
    assert student.roles == (UserRole.STUDENT,)
    assert student.student_code == "20260011"
    assert student.faculty == "Engineering"
    assert student.academic_year == 3
    assert student.supplied_password is None
    assert rows[1].supplied_password == "Password123!"
    assert rows[3].roles == (UserRole.INSTRUCTOR, UserRole.PROCTOR)
    assert len(demo_rows()) >= 5
    assert {role for row in demo_rows() for role in row.roles} == {
        UserRole.STUDENT,
        UserRole.INSTRUCTOR,
        UserRole.PROCTOR,
    }


def test_parse_csv_rejects_bad_rows_and_duplicates():
    with pytest.raises(ProvisioningValidationError) as bad_role:
        parse_account_dicts(
            [
                {
                    "full_name": "Bad Role",
                    "email": "bad@example.edu",
                    "roles": "admin",
                }
            ]
        )
    assert "invalid role" in str(bad_role.value)

    with pytest.raises(ProvisioningValidationError) as student_missing_code:
        parse_account_dicts(
            [
                {
                    "full_name": "No Code",
                    "email": "nocode@example.edu",
                    "roles": "student",
                }
            ]
        )
    assert "student_code is required" in str(student_missing_code.value)

    with pytest.raises(ProvisioningValidationError) as non_student_code:
        parse_account_dicts(
            [
                {
                    "full_name": "Instructor Code",
                    "email": "inst@example.edu",
                    "roles": "instructor",
                    "student_code": "12345",
                }
            ]
        )
    assert "only valid for student accounts" in str(non_student_code.value)

    with pytest.raises(ProvisioningValidationError) as bad_year:
        parse_account_dicts(
            [
                {
                    "full_name": "Bad Year",
                    "email": "year@example.edu",
                    "roles": "student",
                    "student_code": "20260012",
                    "academic_year": "0",
                }
            ]
        )
    assert "academic_year" in str(bad_year.value)

    with pytest.raises(ProvisioningValidationError) as duplicates:
        parse_account_dicts(
            [
                {
                    "full_name": "One",
                    "email": "Dup@Example.edu",
                    "roles": "student",
                    "student_code": "20260013",
                },
                {
                    "full_name": "Two",
                    "email": "dup@example.edu",
                    "roles": "student",
                    "student_code": "20260013",
                },
            ]
        )
    message = str(duplicates.value)
    assert "duplicate email" in message
    assert "duplicate student_code" in message

    with pytest.raises(ProvisioningValidationError) as missing_columns:
        parse_csv_text("full_name,email\nA,a@example.edu\n")
    assert "roles" in str(missing_columns.value)

    with pytest.raises(ProvisioningValidationError) as short_password:
        parse_account_dicts(
            [
                {
                    "full_name": "Short",
                    "email": "short@example.edu",
                    "roles": "instructor",
                    "password": "short",
                }
            ]
        )
    assert "at least 8" in str(short_password.value)


async def test_provision_accounts_creates_hashes_roles_and_is_idempotent(
    db_session,
):
    rows = parse_csv_text(VALID_CSV)
    results = await provision_accounts(db_session, rows)
    await db_session.commit()

    assert [result.status for result in results] == ["created"] * 4
    assert all(result.temporary_password for result in results)
    for result in results:
        assert "example.edu" in result.email
        if result.email == "instructor@example.edu":
            assert result.temporary_password == "Password123!"
        else:
            assert len(result.temporary_password) == 14

    users = (await db_session.execute(select(User))).scalars().all()
    assert len(users) == 4
    by_email = {user.email: user for user in users}
    alice = by_email["alice@example.edu"]
    assert alice.must_change_password is True
    assert alice.password_hash.startswith("$2")
    assert verify_password(
        next(r.temporary_password for r in results if r.email == alice.email),
        alice.password_hash,
    )

    alice_roles = (
        (
            await db_session.execute(
                select(UserRoleAssignment.role).where(
                    UserRoleAssignment.user_id == alice.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert alice_roles == [UserRole.STUDENT]
    student = await db_session.get(Student, alice.id)
    assert student.student_code == "20260011"
    assert student.faculty == "Engineering"
    assert student.academic_year == 3

    csv_output = results_to_csv(results)
    assert "temporary_password" in csv_output
    assert "alice@example.edu" in csv_output

    # Re-run: no new users, no password reset, no duplicate roles.
    old_hash = alice.password_hash
    rerun_results = await provision_accounts(db_session, rows)
    await db_session.commit()
    assert [r.status for r in rerun_results] == ["exists"] * 4
    assert all(r.temporary_password == "" for r in rerun_results)
    assert await db_session.scalar(select(func.count()).select_from(User)) == 4
    assert await db_session.scalar(select(func.count()).select_from(Student)) == 1
    role_rows = (
        (
            await db_session.execute(
                select(UserRoleAssignment).where(UserRoleAssignment.user_id == alice.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(role_rows) == 1
    refreshed = await db_session.get(User, alice.id)
    await db_session.refresh(refreshed)
    assert refreshed.password_hash == old_hash

    # Adding a missing role on an existing account is additive, not destructive.
    updated_rows = parse_account_dicts(
        [
            {
                "full_name": "Alice Student",
                "email": "alice@example.edu",
                "roles": "student|proctor",
                "student_code": "20260011",
                "faculty": "Science",
                "academic_year": "4",
            }
        ]
    )
    update_results = await provision_accounts(db_session, updated_rows)
    assert update_results[0].status == "exists"
    roles_after = set(
        (
            await db_session.execute(
                select(UserRoleAssignment.role).where(
                    UserRoleAssignment.user_id == alice.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert roles_after == {UserRole.STUDENT, UserRole.PROCTOR}
    await db_session.refresh(student)
    assert student.faculty == "Science"
    assert student.academic_year == 4


async def test_provision_accounts_rejects_changed_student_code_and_duplicate_code(
    db_session, user_factory
):
    await user_factory(
        email="existing@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20260021",
    )
    rows = parse_account_dicts(
        [
            {
                "full_name": "Existing",
                "email": "existing@example.edu",
                "roles": "student",
                "student_code": "20260022",
            }
        ]
    )
    with pytest.raises(ProvisioningValidationError) as mismatch:
        await provision_accounts(db_session, rows)
    assert "cannot change" in str(mismatch.value)

    new_rows = parse_account_dicts(
        [
            {
                "full_name": "New Student",
                "email": "new@example.edu",
                "roles": "student",
                "student_code": "20260021",
            }
        ]
    )
    with pytest.raises(ProvisioningValidationError) as taken:
        await provision_accounts(db_session, new_rows)
    assert "already assigned" in str(taken.value)
