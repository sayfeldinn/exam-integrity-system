"""Exam management, publish snapshot, proctor assignments (M1-06/M1-07)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import (
    bad_request,
    conflict,
    exam_roster_items,
    forbidden,
    get_course_or_404,
    get_exam_or_404,
    is_course_instructor,
    is_enrolled_in_course,
    is_enrolled_in_exam,
    is_proctor_assigned,
    not_found,
    require_course_instructor,
    require_exam_instructor,
    require_user_with_role,
)
from core.database import get_db
from core.deps import (
    AuthenticatedUser,
    get_current_user,
    require_roles,
)
from core.security import utcnow
from models.course_enrollment import CourseEnrollment
from models.enums import ExamStatus, UserRole
from models.exam import Exam
from models.exam_enrollment import ExamEnrollment
from models.proctor_assignment import ProctorAssignment
from models.student import Student
from schemas.exams import (
    ExamCreate,
    ExamEnrollmentRequest,
    ExamEnrollmentResponse,
    ExamList,
    ExamPublishResponse,
    ExamResponse,
    ExamUpdate,
    ProctorAssignmentList,
    ProctorAssignmentRequest,
    ProctorAssignmentResponse,
)
from schemas.users import RosterList

router = APIRouter(tags=["exams"])


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


async def _can_view_exam(
    db: AsyncSession, exam: Exam, current_user: AuthenticatedUser
) -> bool:
    if current_user.has_role(UserRole.INSTRUCTOR) and await is_course_instructor(
        db, exam.course_id, current_user.id
    ):
        return True
    if current_user.has_role(UserRole.PROCTOR) and await is_proctor_assigned(
        db, exam.id, current_user.id
    ):
        return True
    return (
        current_user.has_role(UserRole.STUDENT)
        and exam.status == ExamStatus.PUBLISHED
        and await is_enrolled_in_exam(db, exam.id, current_user.id)
    )


@router.post(
    "/courses/{course_id}/exams",
    response_model=ExamResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_exam(
    course_id: UUID,
    payload: ExamCreate,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await require_course_instructor(db, course_id, current_user)
    existing = await db.execute(
        select(Exam.id).where(Exam.exam_code == payload.exam_code)
    )
    if existing.scalar_one_or_none() is not None:
        raise conflict("Exam code already exists (Q15: uniqueness is global for now)")
    exam = Exam(
        course_id=course_id,
        exam_code=payload.exam_code,
        title=payload.title,
        status=ExamStatus.DRAFT,
        scheduled_start_at=payload.scheduled_start_at,
        scheduled_end_at=payload.scheduled_end_at,
        created_by=current_user.id,
    )
    db.add(exam)
    await db.commit()
    await db.refresh(exam)
    return exam


@router.get("/courses/{course_id}/exams", response_model=ExamList)
async def list_course_exams(
    course_id: UUID,
    current_user: Annotated[
        AuthenticatedUser,
        Depends(require_roles(UserRole.INSTRUCTOR, UserRole.STUDENT)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await get_course_or_404(db, course_id)
    stmt = select(Exam).where(Exam.course_id == course_id)
    if current_user.has_role(UserRole.INSTRUCTOR) and await is_course_instructor(
        db, course_id, current_user.id
    ):
        pass
    elif current_user.has_role(UserRole.STUDENT) and await is_enrolled_in_course(
        db, course_id, current_user.id
    ):
        stmt = stmt.where(Exam.status == ExamStatus.PUBLISHED)
    else:
        raise forbidden("Not authorized to view exams for this course")
    result = await db.execute(stmt.order_by(Exam.scheduled_start_at.asc()))
    return ExamList(items=list(result.scalars().all()))


@router.get("/exams/{exam_id}", response_model=ExamResponse)
async def get_exam(
    exam_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await get_exam_or_404(db, exam_id)
    if not await _can_view_exam(db, exam, current_user):
        raise forbidden("Not authorized to view this exam")
    return exam


@router.patch("/exams/{exam_id}", response_model=ExamResponse)
async def update_exam(
    exam_id: UUID,
    payload: ExamUpdate,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await require_exam_instructor(db, exam_id, current_user)
    if exam.status != ExamStatus.DRAFT:
        raise conflict("Only draft exams can be updated")
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "exam_code" in updates and updates["exam_code"] != exam.exam_code:
        existing = await db.execute(
            select(Exam.id).where(
                Exam.exam_code == updates["exam_code"], Exam.id != exam.id
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise conflict(
                "Exam code already exists (Q15: uniqueness is global for now)"
            )
    start = updates.get("scheduled_start_at", exam.scheduled_start_at)
    end = updates.get("scheduled_end_at", exam.scheduled_end_at)
    if end <= start:
        raise _unprocessable("scheduled_end_at must be after scheduled_start_at")
    for field, value in updates.items():
        setattr(exam, field, value)
    await db.commit()
    await db.refresh(exam)
    return exam


@router.post("/exams/{exam_id}/publish", response_model=ExamPublishResponse)
async def publish_exam(
    exam_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(Exam).where(Exam.id == exam_id).with_for_update())
    exam = result.scalar_one_or_none()
    if exam is None:
        raise not_found("Exam not found")
    if not await is_course_instructor(db, exam.course_id, current_user.id):
        raise forbidden("Instructor access required for this course")
    if exam.status == ExamStatus.CANCELLED:
        raise conflict("Cancelled exams cannot be published")

    if exam.status == ExamStatus.PUBLISHED:
        count = await db.scalar(
            select(func.count())
            .select_from(ExamEnrollment)
            .where(ExamEnrollment.exam_id == exam.id)
        )
        return ExamPublishResponse(
            exam=ExamResponse.model_validate(exam), enrolled_count=count or 0
        )

    now = utcnow()
    exam.status = ExamStatus.PUBLISHED
    exam.published_at = now

    snapshot_select = select(
        literal(exam.id).label("exam_id"),
        CourseEnrollment.student_user_id.label("student_user_id"),
        func.now().label("created_at"),
    ).where(CourseEnrollment.course_id == exam.course_id)
    insert_stmt = (
        pg_insert(ExamEnrollment)
        .from_select(["exam_id", "student_user_id", "created_at"], snapshot_select)
        .on_conflict_do_nothing(index_elements=["exam_id", "student_user_id"])
    )
    await db.execute(insert_stmt)
    await db.flush()
    count = await db.scalar(
        select(func.count())
        .select_from(ExamEnrollment)
        .where(ExamEnrollment.exam_id == exam.id)
    )
    await db.commit()
    await db.refresh(exam)
    return ExamPublishResponse(
        exam=ExamResponse.model_validate(exam), enrolled_count=count or 0
    )


@router.post("/exams/{exam_id}/cancel", response_model=ExamResponse)
async def cancel_exam(
    exam_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await require_exam_instructor(db, exam_id, current_user)
    if exam.status == ExamStatus.CANCELLED:
        raise conflict("Exam is already cancelled")
    exam.status = ExamStatus.CANCELLED
    await db.commit()
    await db.refresh(exam)
    return exam


@router.get("/exams/{exam_id}/proctors", response_model=ProctorAssignmentList)
async def list_exam_proctors(
    exam_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await get_exam_or_404(db, exam_id)
    allowed = (
        current_user.has_role(UserRole.INSTRUCTOR)
        and await is_course_instructor(db, exam.course_id, current_user.id)
    ) or (
        current_user.has_role(UserRole.PROCTOR)
        and await is_proctor_assigned(db, exam.id, current_user.id)
    )
    if not allowed:
        raise forbidden("Not authorized to view proctor assignments for this exam")
    rows = (
        (
            await db.execute(
                select(ProctorAssignment)
                .where(ProctorAssignment.exam_id == exam_id)
                .order_by(ProctorAssignment.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return ProctorAssignmentList(
        items=[ProctorAssignmentResponse.model_validate(row) for row in rows]
    )


@router.post(
    "/exams/{exam_id}/proctors",
    response_model=ProctorAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_exam_proctor(
    exam_id: UUID,
    payload: ProctorAssignmentRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await require_exam_instructor(db, exam_id, current_user)
    await require_user_with_role(
        db, payload.proctor_user_id, UserRole.PROCTOR, "Proctor"
    )
    existing = await db.get(
        ProctorAssignment,
        {"exam_id": exam_id, "proctor_user_id": payload.proctor_user_id},
    )
    if existing is not None:
        raise conflict("User is already assigned as a proctor for this exam")
    row = ProctorAssignment(
        exam_id=exam_id,
        proctor_user_id=payload.proctor_user_id,
        assigned_by=current_user.id,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.delete(
    "/exams/{exam_id}/proctors/{proctor_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_exam_proctor(
    exam_id: UUID,
    proctor_user_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await require_exam_instructor(db, exam_id, current_user)
    row = await db.get(
        ProctorAssignment,
        {"exam_id": exam_id, "proctor_user_id": proctor_user_id},
    )
    if row is None:
        raise not_found("Proctor assignment not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/exams/{exam_id}/enrollments",
    response_model=ExamEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_exam_enrollment(
    exam_id: UUID,
    payload: ExamEnrollmentRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await require_exam_instructor(db, exam_id, current_user)
    if exam.status != ExamStatus.PUBLISHED:
        raise conflict("Exam must be published before adding exam enrollments")
    if utcnow() >= exam.scheduled_start_at:
        raise conflict(
            "Cannot change exam enrollment after the exam has started (BR-5)"
        )
    await require_user_with_role(
        db, payload.student_user_id, UserRole.STUDENT, "Student"
    )
    student = await db.get(Student, payload.student_user_id)
    if student is None:
        raise bad_request("Student profile is missing for this user (BR-2)")
    if not await is_enrolled_in_course(db, exam.course_id, payload.student_user_id):
        raise bad_request("Student is not enrolled in the exam's course")
    existing = await db.get(
        ExamEnrollment,
        {"exam_id": exam_id, "student_user_id": payload.student_user_id},
    )
    if existing is not None:
        raise conflict("Student is already enrolled in this exam")
    row = ExamEnrollment(exam_id=exam_id, student_user_id=payload.student_user_id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.delete(
    "/exams/{exam_id}/enrollments/{student_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_exam_enrollment(
    exam_id: UUID,
    student_user_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    exam = await require_exam_instructor(db, exam_id, current_user)
    if utcnow() >= exam.scheduled_start_at:
        raise conflict(
            "Cannot change exam enrollment after the exam has started (BR-5)"
        )
    row = await db.get(
        ExamEnrollment,
        {"exam_id": exam_id, "student_user_id": student_user_id},
    )
    if row is None:
        raise not_found("Exam enrollment not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/exams/{exam_id}/students", response_model=RosterList)
async def get_exam_students(
    exam_id: UUID,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await get_exam_or_404(db, exam_id)
    allowed = (
        current_user.has_role(UserRole.INSTRUCTOR)
        and await is_course_instructor(db, exam.course_id, current_user.id)
    ) or (
        current_user.has_role(UserRole.PROCTOR)
        and await is_proctor_assigned(db, exam.id, current_user.id)
    )
    if not allowed:
        raise forbidden("Not authorized to view this exam roster")
    return RosterList(items=await exam_roster_items(db, exam_id))
