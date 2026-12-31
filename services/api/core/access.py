"""Resource-scope authorization helpers (database_design §3.1)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import AuthenticatedUser
from models.course import Course
from models.course_instructor import CourseInstructor
from models.enums import UserRole
from models.exam import Exam
from models.proctor_assignment import ProctorAssignment
from models.student import Student
from models.user import User
from models.user_role import UserRoleAssignment


def forbidden(detail: str = "Not authorized for this resource") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def not_found(detail: str = "Resource not found") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


async def get_course_or_404(db: AsyncSession, course_id: UUID) -> Course:
    course = await db.get(Course, course_id)
    if course is None:
        raise not_found("Course not found")
    return course


async def get_exam_or_404(db: AsyncSession, exam_id: UUID) -> Exam:
    exam = await db.get(Exam, exam_id)
    if exam is None:
        raise not_found("Exam not found")
    return exam


async def is_course_instructor(
    db: AsyncSession, course_id: UUID, user_id: UUID
) -> bool:
    result = await db.execute(
        select(CourseInstructor.course_id).where(
            CourseInstructor.course_id == course_id,
            CourseInstructor.instructor_user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def require_course_instructor(
    db: AsyncSession, course_id: UUID, current_user: AuthenticatedUser
) -> Course:
    course = await get_course_or_404(db, course_id)
    if not await is_course_instructor(db, course_id, current_user.id):
        raise forbidden("Instructor access required for this course")
    return course


async def require_exam_instructor(
    db: AsyncSession, exam_id: UUID, current_user: AuthenticatedUser
) -> Exam:
    exam = await get_exam_or_404(db, exam_id)
    if not await is_course_instructor(db, exam.course_id, current_user.id):
        raise forbidden("Instructor access required for this course")
    return exam


async def is_proctor_assigned(db: AsyncSession, exam_id: UUID, user_id: UUID) -> bool:
    result = await db.execute(
        select(ProctorAssignment.exam_id).where(
            ProctorAssignment.exam_id == exam_id,
            ProctorAssignment.proctor_user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def is_enrolled_in_course(
    db: AsyncSession, course_id: UUID, student_user_id: UUID
) -> bool:
    from models.course_enrollment import CourseEnrollment

    result = await db.execute(
        select(CourseEnrollment.course_id).where(
            CourseEnrollment.course_id == course_id,
            CourseEnrollment.student_user_id == student_user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def is_enrolled_in_exam(
    db: AsyncSession, exam_id: UUID, student_user_id: UUID
) -> bool:
    from models.exam_enrollment import ExamEnrollment

    result = await db.execute(
        select(ExamEnrollment.exam_id).where(
            ExamEnrollment.exam_id == exam_id,
            ExamEnrollment.student_user_id == student_user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def require_user_with_role(
    db: AsyncSession,
    user_id: UUID,
    role: UserRole,
    label: str,
) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise not_found(f"{label} user not found")
    if not user.is_active:
        raise bad_request(f"{label} account is inactive")
    result = await db.execute(
        select(UserRoleAssignment.role).where(
            UserRoleAssignment.user_id == user_id,
            UserRoleAssignment.role == role,
        )
    )
    if result.scalar_one_or_none() is None:
        raise bad_request(f"User does not have the {role.value} role")
    return user


async def get_student_or_404(db: AsyncSession, student_user_id: UUID) -> Student:
    student = await db.get(Student, student_user_id)
    if student is None:
        raise not_found("Student profile not found")
    return student


async def student_profile_response(db: AsyncSession, student: Student):
    """Build StudentProfileResponse from a Student row + Users row."""
    from schemas.users import StudentProfileResponse

    user = await db.get(User, student.user_id)
    if user is None:
        raise not_found("Student user not found")
    return StudentProfileResponse(
        user_id=student.user_id,
        student_code=student.student_code,
        faculty=student.faculty,
        academic_year=student.academic_year,
        full_name=user.full_name,
        email=user.email,
    )


async def course_roster_items(db: AsyncSession, course_id: UUID):
    """Course roster (course_enrollments joined to student + user profile)."""
    from models.course_enrollment import CourseEnrollment
    from schemas.users import RosterStudentItem

    rows = (
        await db.execute(
            select(
                CourseEnrollment.student_user_id,
                Student.student_code,
                User.full_name,
                User.email,
                Student.faculty,
                Student.academic_year,
                CourseEnrollment.created_at,
            )
            .join(Student, Student.user_id == CourseEnrollment.student_user_id)
            .join(User, User.id == Student.user_id)
            .where(CourseEnrollment.course_id == course_id)
            .order_by(User.full_name.asc(), Student.student_code.asc())
        )
    ).all()
    return [
        RosterStudentItem(
            student_user_id=row.student_user_id,
            student_code=row.student_code,
            full_name=row.full_name,
            email=row.email,
            faculty=row.faculty,
            academic_year=row.academic_year,
            enrolled_at=row.created_at,
        )
        for row in rows
    ]


async def exam_roster_items(db: AsyncSession, exam_id: UUID):
    """Exam roster snapshot (exam_enrollments joined to student + user profile)."""
    from models.exam_enrollment import ExamEnrollment
    from schemas.users import RosterStudentItem

    rows = (
        await db.execute(
            select(
                ExamEnrollment.student_user_id,
                Student.student_code,
                User.full_name,
                User.email,
                Student.faculty,
                Student.academic_year,
                ExamEnrollment.created_at,
            )
            .join(Student, Student.user_id == ExamEnrollment.student_user_id)
            .join(User, User.id == Student.user_id)
            .where(ExamEnrollment.exam_id == exam_id)
            .order_by(User.full_name.asc(), Student.student_code.asc())
        )
    ).all()
    return [
        RosterStudentItem(
            student_user_id=row.student_user_id,
            student_code=row.student_code,
            full_name=row.full_name,
            email=row.email,
            faculty=row.faculty,
            academic_year=row.academic_year,
            enrolled_at=row.created_at,
        )
        for row in rows
    ]
