"""Student self-service and roster-facing read endpoints (M1-07)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import and_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import forbidden, not_found, student_profile_response
from core.database import get_db
from core.deps import AuthenticatedUser, get_current_user, require_roles
from models.course import Course
from models.course_enrollment import CourseEnrollment
from models.course_instructor import CourseInstructor
from models.enums import ExamStatus, UserRole
from models.exam import Exam
from models.exam_enrollment import ExamEnrollment
from models.exam_session import ExamSession
from models.proctor_assignment import ProctorAssignment
from models.student import Student
from schemas.users import (
    StudentExamItem,
    StudentExamList,
    StudentProfileResponse,
    StudentProfileUpdate,
)

router = APIRouter(prefix="/students", tags=["students"])


async def _own_student(db: AsyncSession, current_user: AuthenticatedUser) -> Student:
    student = await db.get(Student, current_user.id)
    if student is None:
        raise not_found("Student profile not found")
    return student


@router.get("/me", response_model=StudentProfileResponse)
async def get_my_profile(
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    student = await _own_student(db, current_user)
    return await student_profile_response(db, student)


@router.patch("/me", response_model=StudentProfileResponse)
async def update_my_profile(
    payload: StudentProfileUpdate,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    student = await _own_student(db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(student, field, value)
    await db.commit()
    await db.refresh(student)
    return await student_profile_response(db, student)


@router.get("/me/exams", response_model=StudentExamList)
async def get_my_exams(
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    student = await _own_student(db, current_user)
    rows = (
        await db.execute(
            select(
                Exam.id,
                Exam.exam_code,
                Exam.title,
                Exam.course_id,
                Course.course_code,
                Course.name.label("course_name"),
                Exam.status,
                Exam.scheduled_start_at,
                Exam.scheduled_end_at,
                Exam.published_at,
                ExamEnrollment.created_at.label("enrolled_at"),
                ExamSession.id.label("session_id"),
                ExamSession.status.label("session_status"),
            )
            .join(Course, Course.id == Exam.course_id)
            .join(
                ExamEnrollment,
                and_(
                    ExamEnrollment.exam_id == Exam.id,
                    ExamEnrollment.student_user_id == student.user_id,
                ),
            )
            .outerjoin(
                ExamSession,
                and_(
                    ExamSession.exam_id == Exam.id,
                    ExamSession.student_user_id == student.user_id,
                ),
            )
            .where(Exam.status == ExamStatus.PUBLISHED)
            .order_by(Exam.scheduled_start_at.asc())
        )
    ).all()
    items = [
        StudentExamItem(
            exam_id=row.id,
            exam_code=row.exam_code,
            title=row.title,
            course_id=row.course_id,
            course_code=row.course_code,
            course_name=row.course_name,
            status=row.status,
            scheduled_start_at=row.scheduled_start_at,
            scheduled_end_at=row.scheduled_end_at,
            published_at=row.published_at,
            enrolled_at=row.enrolled_at,
            session_id=row.session_id,
            session_status=row.session_status,
        )
        for row in rows
    ]
    return StudentExamList(items=items)


@router.get("/{student_user_id}", response_model=StudentProfileResponse)
async def get_student_by_id(
    student_user_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    student = await db.get(Student, student_user_id)
    if student is None:
        raise not_found("Student profile not found")

    allowed = False
    if current_user.has_role(UserRole.STUDENT) and current_user.id == student_user_id:
        allowed = True
    if not allowed and current_user.has_role(UserRole.INSTRUCTOR):
        shared_course = await db.scalar(
            select(
                exists().where(
                    CourseInstructor.instructor_user_id == current_user.id,
                    CourseEnrollment.course_id == CourseInstructor.course_id,
                    CourseEnrollment.student_user_id == student_user_id,
                )
            )
        )
        if shared_course:
            allowed = True
        if not allowed:
            shared_exam = await db.scalar(
                select(
                    exists().where(
                        CourseInstructor.instructor_user_id == current_user.id,
                        Exam.course_id == CourseInstructor.course_id,
                        ExamEnrollment.exam_id == Exam.id,
                        ExamEnrollment.student_user_id == student_user_id,
                    )
                )
            )
            if shared_exam:
                allowed = True
    if not allowed and current_user.has_role(UserRole.PROCTOR):
        assigned_exam = await db.scalar(
            select(
                exists().where(
                    ProctorAssignment.proctor_user_id == current_user.id,
                    ExamEnrollment.exam_id == ProctorAssignment.exam_id,
                    ExamEnrollment.student_user_id == student_user_id,
                )
            )
        )
        if assigned_exam:
            allowed = True

    if not allowed:
        raise forbidden("Not authorized to view this student")
    return await student_profile_response(db, student)
