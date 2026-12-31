"""Account provisioning CLI/module (M1-04, database_design §15.3 / D45).

Create users, roles, and student profiles from a CSV file or the built-in demo
seed. Temporary passwords are generated (or read from the CSV), hashed with
bcrypt, and printed once to stdout / optional ``--output`` file. Accounts are
created with ``must_change_password=true`` and never self-register.

Re-running is safe:
- Existing accounts are matched by case-insensitive email.
- Their password and ``must_change_password`` flag are NOT changed.
- Missing roles are added (roles are never revoked by this script).
- New student profiles are created if needed; an existing ``student_code``
  cannot be changed by re-running.

CSV columns:
    full_name,email,roles[,student_code,faculty,academic_year,password]
``roles`` is pipe-separated, e.g. ``student`` or ``instructor|proctor``.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import os
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.security import generate_temporary_password, hash_password
from models.enums import UserRole
from models.student import Student
from models.user import User
from models.user_role import UserRoleAssignment

REQUIRED_COLUMNS = {"full_name", "email", "roles"}
ALLOWED_COLUMNS = REQUIRED_COLUMNS | {
    "student_code",
    "faculty",
    "academic_year",
    "password",
}
VALID_ROLES = {role.value for role in UserRole}
DEMO_PASSWORD_LENGTH = 14


class ProvisioningValidationError(ValueError):
    """One or more CSV rows failed validation."""


@dataclass(frozen=True)
class ProvisioningRow:
    full_name: str
    email: str
    roles: tuple[UserRole, ...]
    student_code: str | None = None
    faculty: str | None = None
    academic_year: int | None = None
    supplied_password: str | None = None


@dataclass(frozen=True)
class ProvisioningResult:
    status: str  # "created" | "exists"
    full_name: str
    email: str
    student_code: str
    roles: str
    temporary_password: str


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _validate_row(raw: dict[str, str], row_number: int) -> ProvisioningRow:
    problems: list[str] = []
    full_name = _clean(raw.get("full_name"))
    if not full_name:
        problems.append("full_name is required")
    elif len(full_name) > 120:
        problems.append("full_name must be at most 120 characters")

    raw_email = _clean(raw.get("email"))
    email = ""
    if not raw_email:
        problems.append("email is required")
    else:
        try:
            email_info = validate_email(raw_email, check_deliverability=False)
            email = email_info.normalized.lower()
        except EmailNotValidError as exc:
            problems.append(f"invalid email: {exc}")

    raw_roles = _clean(raw.get("roles"))
    roles: list[UserRole] = []
    if not raw_roles:
        problems.append("roles is required")
    else:
        for token in raw_roles.split("|"):
            role_name = token.strip().lower()
            if not role_name:
                problems.append("roles contains an empty value")
            elif role_name not in VALID_ROLES:
                problems.append(
                    f"invalid role '{role_name}' (allowed: {', '.join(sorted(VALID_ROLES))})"
                )
            else:
                role = UserRole(role_name)
                if role not in roles:
                    roles.append(role)

    student_code = _clean(raw.get("student_code")) or None
    faculty = _clean(raw.get("faculty")) or None
    raw_year = _clean(raw.get("academic_year"))
    academic_year: int | None = None
    if raw_year:
        try:
            academic_year = int(raw_year)
            if not 1 <= academic_year <= 10:
                problems.append("academic_year must be between 1 and 10")
        except ValueError:
            problems.append("academic_year must be an integer")

    if len(student_code or "") > 20:
        problems.append("student_code must be at most 20 characters")
    if len(faculty or "") > 100:
        problems.append("faculty must be at most 100 characters")

    is_student = UserRole.STUDENT in roles
    if is_student:
        if not student_code:
            problems.append("student_code is required when roles includes student")
    else:
        if student_code:
            problems.append("student_code is only valid for student accounts")
        if faculty or academic_year is not None:
            problems.append("faculty/academic_year are only valid for student accounts")

    raw_password = raw.get("password")
    supplied_password: str | None = None
    if raw_password is not None and raw_password != "":
        if len(raw_password) < settings.PASSWORD_MIN_LENGTH:
            problems.append(
                f"password must be at least {settings.PASSWORD_MIN_LENGTH} characters"
            )
        if len(raw_password.encode("utf-8")) > settings.PASSWORD_MAX_BYTES:
            problems.append(
                f"password must be at most {settings.PASSWORD_MAX_BYTES} UTF-8 bytes"
            )
        supplied_password = raw_password

    if problems:
        raise ProvisioningValidationError(f"Row {row_number}: " + "; ".join(problems))
    return ProvisioningRow(
        full_name=full_name,
        email=email,
        roles=tuple(roles),
        student_code=student_code,
        faculty=faculty,
        academic_year=academic_year,
        supplied_password=supplied_password,
    )


def parse_account_dicts(rows: list[dict[str, str]]) -> list[ProvisioningRow]:
    if not rows:
        raise ProvisioningValidationError("No account rows provided")
    parsed: list[ProvisioningRow] = []
    errors: list[str] = []
    seen_emails: dict[str, int] = {}
    seen_codes: dict[str, int] = {}
    for index, raw in enumerate(rows, start=2):  # header is line 1
        try:
            row = _validate_row(raw, index)
        except ProvisioningValidationError as exc:
            errors.append(str(exc))
            continue
        if row.email in seen_emails:
            errors.append(
                f"Row {index}: duplicate email '{row.email}' "
                f"(first seen on row {seen_emails[row.email]})"
            )
        else:
            seen_emails[row.email] = index
        if row.student_code:
            if row.student_code in seen_codes:
                errors.append(
                    f"Row {index}: duplicate student_code '{row.student_code}' "
                    f"(first seen on row {seen_codes[row.student_code]})"
                )
            else:
                seen_codes[row.student_code] = index
        parsed.append(row)
    if errors:
        raise ProvisioningValidationError("\n".join(errors))
    return parsed


def parse_csv_text(text: str) -> list[ProvisioningRow]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ProvisioningValidationError("CSV is missing a header row")
    headers = {name.strip() for name in reader.fieldnames if name is not None}
    missing = REQUIRED_COLUMNS - headers
    if missing:
        raise ProvisioningValidationError(
            f"CSV missing required columns: {', '.join(sorted(missing))}"
        )
    unknown = headers - ALLOWED_COLUMNS
    if unknown:
        raise ProvisioningValidationError(
            f"CSV contains unsupported columns: {', '.join(sorted(unknown))}"
        )
    rows: list[dict[str, str]] = []
    for raw in reader:
        cleaned = {
            (key.strip() if key else ""): (value if value is not None else "")
            for key, value in raw.items()
        }
        if not any(value.strip() for value in cleaned.values()):
            continue  # skip completely blank lines
        rows.append(cleaned)
    return parse_account_dicts(rows)


def parse_csv_file(path: str | Path) -> list[ProvisioningRow]:
    return parse_csv_text(Path(path).read_text(encoding="utf-8"))


def demo_rows() -> list[ProvisioningRow]:
    return parse_account_dicts(
        [
            {
                "full_name": "Demo Instructor",
                "email": "instructor@example.edu",
                "roles": "instructor",
            },
            {
                "full_name": "Demo Proctor",
                "email": "proctor@example.edu",
                "roles": "proctor",
            },
            {
                "full_name": "Demo Instructor Proctor",
                "email": "instructor.proctor@example.edu",
                "roles": "instructor|proctor",
            },
            {
                "full_name": "Demo Student One",
                "email": "student1@example.edu",
                "roles": "student",
                "student_code": "20260001",
                "faculty": "Computers and Data Science",
                "academic_year": "3",
            },
            {
                "full_name": "Demo Student Two",
                "email": "student2@example.edu",
                "roles": "student",
                "student_code": "20260002",
                "faculty": "Computers and Data Science",
                "academic_year": "2",
            },
        ]
    )


async def provision_accounts(
    session: AsyncSession, rows: list[ProvisioningRow]
) -> list[ProvisioningResult]:
    """Create/update accounts inside the caller's transaction (no commit here)."""
    results: list[ProvisioningResult] = []
    for row in rows:
        existing = (
            await session.execute(
                select(User).where(func.lower(User.email) == row.email)
            )
        ).scalar_one_or_none()

        if existing is None:
            if row.student_code:
                code_owner = await session.scalar(
                    select(Student.user_id).where(
                        Student.student_code == row.student_code
                    )
                )
                if code_owner is not None:
                    raise ProvisioningValidationError(
                        f"student_code '{row.student_code}' is already assigned "
                        "to another account"
                    )
            password = row.supplied_password or generate_temporary_password(
                DEMO_PASSWORD_LENGTH
            )
            user = User(
                full_name=row.full_name,
                email=row.email,
                password_hash=hash_password(password),
                is_active=True,
                must_change_password=True,
            )
            session.add(user)
            await session.flush()
            for role in row.roles:
                session.add(
                    UserRoleAssignment(user_id=user.id, role=role, granted_by=None)
                )
            if UserRole.STUDENT in row.roles:
                session.add(
                    Student(
                        user_id=user.id,
                        student_code=row.student_code,
                        faculty=row.faculty,
                        academic_year=row.academic_year,
                    )
                )
            await session.flush()
            results.append(
                ProvisioningResult(
                    status="created",
                    full_name=user.full_name,
                    email=user.email,
                    student_code=row.student_code or "",
                    roles="|".join(role.value for role in row.roles),
                    temporary_password=password,
                )
            )
            continue

        # Existing account: preserve password/must_change, add missing roles,
        # keep the student_code stable, and update optional profile fields.
        existing.full_name = row.full_name
        existing_roles = set(
            (
                await session.execute(
                    select(UserRoleAssignment.role).where(
                        UserRoleAssignment.user_id == existing.id
                    )
                )
            )
            .scalars()
            .all()
        )
        for role in row.roles:
            if role not in existing_roles:
                session.add(
                    UserRoleAssignment(user_id=existing.id, role=role, granted_by=None)
                )

        if UserRole.STUDENT in row.roles:
            student = await session.get(Student, existing.id)
            if student is None:
                code_owner = await session.scalar(
                    select(Student.user_id).where(
                        Student.student_code == row.student_code
                    )
                )
                if code_owner is not None:
                    raise ProvisioningValidationError(
                        f"student_code '{row.student_code}' is already assigned "
                        "to another account"
                    )
                session.add(
                    Student(
                        user_id=existing.id,
                        student_code=row.student_code,
                        faculty=row.faculty,
                        academic_year=row.academic_year,
                    )
                )
            else:
                if student.student_code != row.student_code:
                    raise ProvisioningValidationError(
                        f"Account {row.email} already has student_code "
                        f"'{student.student_code}' (cannot change to "
                        f"'{row.student_code}')"
                    )
                if row.faculty is not None:
                    student.faculty = row.faculty
                if row.academic_year is not None:
                    student.academic_year = row.academic_year
        await session.flush()
        results.append(
            ProvisioningResult(
                status="exists",
                full_name=existing.full_name,
                email=existing.email,
                student_code=row.student_code or "",
                roles="|".join(role.value for role in row.roles),
                temporary_password="",
            )
        )
    return results


def results_to_csv(results: list[ProvisioningResult]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["status", "full_name", "email", "student_code", "roles", "temporary_password"]
    )
    for result in results:
        writer.writerow(
            [
                result.status,
                result.full_name,
                result.email,
                result.student_code,
                result.roles,
                result.temporary_password,
            ]
        )
    return buffer.getvalue()


async def _run(args: argparse.Namespace) -> int:
    if args.csv:
        rows = parse_csv_file(args.csv)
    else:
        rows = demo_rows()

    # Import lazily so parsing/unit tests do not create a DB engine.
    from core.database import async_session_maker

    async with async_session_maker() as session:
        try:
            results = await provision_accounts(session, rows)
            await session.commit()
        except Exception:
            await session.rollback()
            raise

    output = results_to_csv(results)
    sys.stdout.write(output)
    if args.output:
        out_path = Path(args.output)
        out_path.write_text(output, encoding="utf-8")
        try:
            os.chmod(out_path, 0o600)
        except OSError:
            pass
        print(f"Credentials written to {out_path} (contains one-time secrets).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision exam-integrity accounts (M1-04)"
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv", help="Path to CSV file")
    source.add_argument(
        "--demo", action="store_true", help="Use the built-in demo accounts"
    )
    parser.add_argument(
        "--output",
        help="Write the credentials CSV to this file (chmod 600 when possible)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except ProvisioningValidationError as exc:
        print(f"Provisioning validation failed:\n{exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Provisioning failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
