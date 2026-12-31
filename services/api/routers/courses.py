"""Course management endpoints (M1-06)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import (
    bad_request,
    conflict,
    course_roster_items,
    forbidden,
    get_course_or_404,
    is_course_instructor,
    is_enrolled_in_course,
    not_found,
    require_course_instructor,
    require_user_with_role,
)
from core.database import get_db
from core.deps import AuthenticatedUser, require_roles
from models.course import Course
from models.course_enrollment import CourseEnrollment
from models.course_instructor import CourseInstructor
from models.enums import UserRole
from models.student import Student
from schemas.courses import (
    CourseCreate,
    CourseEnrollmentRequest,
    CourseEnrollmentResponse,
    CourseList,
    CourseResponse,
    CourseUpdate,
    InstructorAssignmentRequest,
    InstructorList,
    InstructorResponse,
)
from schemas.users import RosterList

router = APIRouter(prefix="/courses", tags=["courses"])


def _instructor_response(row: CourseInstructor) -> InstructorResponse:
    return InstructorResponse.model_validate(row)


@router.post("", response_model=CourseResponse, status_code=status.HTTP_201_CREATED)
async def create_course(
    payload: CourseCreate,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    existing = await db.execute(
        select(Course.id).where(Course.course_code == payload.course_code)
    )
    if existing.scalar_one_or_none() is not None:
        raise conflict("Course code already exists")

    course = Course(
        course_code=payload.course_code,
        name=payload.name,
        department=payload.department,
    )
    db.add(course)
    await db.flush()
    # The creator becomes an instructor of the new course (no admin role yet).
    db.add(CourseInstructor(course_id=course.id, instructor_user_id=current_user.id))
    await db.commit()
    await db.refresh(course)
    return course


@router.get("", response_model=CourseList)
async def list_courses(
    current_user: Annotated[
        AuthenticatedUser,
        Depends(require_roles(UserRole.INSTRUCTOR, UserRole.STUDENT)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    conditions = []
    if current_user.has_role(UserRole.INSTRUCTOR):
        conditions.append(
            exists().where(
                CourseInstructor.course_id == Course.id,
                CourseInstructor.instructor_user_id == current_user.id,
            )
        )
    if current_user.has_role(UserRole.STUDENT):
        conditions.append(
            exists().where(
                CourseEnrollment.course_id == Course.id,
                CourseEnrollment.student_user_id == current_user.id,
            )
        )
    result = await db.execute(
        select(Course).where(or_(*conditions)).order_by(Course.course_code.asc())
    )
    return CourseList(items=list(result.scalars().all()))


@router.get("/{course_id}", response_model=CourseResponse)
async def get_course(
    course_id: UUID,
    current_user: Annotated[
        AuthenticatedUser,
        Depends(require_roles(UserRole.INSTRUCTOR, UserRole.STUDENT)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    course = await get_course_or_404(db, course_id)
    allowed = False
    if current_user.has_role(UserRole.INSTRUCTOR) and await is_course_instructor(
        db, course_id, current_user.id
    ):
        allowed = True
    if (
        not allowed
        and current_user.has_role(UserRole.STUDENT)
        and await is_enrolled_in_course(db, course_id, current_user.id)
    ):
        allowed = True
    if not allowed:
        raise forbidden("Not authorized to view this course")
    return course


@router.patch("/{course_id}", response_model=CourseResponse)
async def update_course(
    course_id: UUID,
    payload: CourseUpdate,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    course = await require_course_instructor(db, course_id, current_user)
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "course_code" in updates and updates["course_code"] != course.course_code:
        existing = await db.execute(
            select(Course.id).where(
                Course.course_code == updates["course_code"], Course.id != course.id
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise conflict("Course code already exists")
    for field, value in updates.items():
        setattr(course, field, value)
    await db.commit()
    await db.refresh(course)
    return course


@router.get("/{course_id}/instructors", response_model=InstructorList)
async def list_course_instructors(
    course_id: UUID,
    current_user: Annotated[
        AuthenticatedUser,
        Depends(require_roles(UserRole.INSTRUCTOR, UserRole.STUDENT)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await get_course_or_404(db, course_id)
    allowed = (
        current_user.has_role(UserRole.INSTRUCTOR)
        and await is_course_instructor(db, course_id, current_user.id)
    ) or (
        current_user.has_role(UserRole.STUDENT)
        and await is_enrolled_in_course(db, course_id, current_user.id)
    )
    if not allowed:
        raise forbidden("Not authorized to view this course")
    rows = (
        (
            await db.execute(
                select(CourseInstructor)
                .where(CourseInstructor.course_id == course_id)
                .order_by(CourseInstructor.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return InstructorList(items=[_instructor_response(row) for row in rows])


@router.post(
    "/{course_id}/instructors",
    response_model=InstructorResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_course_instructor(
    course_id: UUID,
    payload: InstructorAssignmentRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await require_course_instructor(db, course_id, current_user)
    await require_user_with_role(
        db, payload.instructor_user_id, UserRole.INSTRUCTOR, "Instructor"
    )
    existing = await db.get(
        CourseInstructor,
        {
            "course_id": course_id,
            "instructor_user_id": payload.instructor_user_id,
        },
    )
    if existing is not None:
        raise conflict("User is already an instructor of this course")
    row = CourseInstructor(
        course_id=course_id, instructor_user_id=payload.instructor_user_id
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.delete(
    "/{course_id}/instructors/{instructor_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_course_instructor(
    course_id: UUID,
    instructor_user_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await require_course_instructor(db, course_id, current_user)
    row = await db.get(
        CourseInstructor,
        {"course_id": course_id, "instructor_user_id": instructor_user_id},
    )
    if row is None:
        raise not_found("Instructor assignment not found")
    count = await db.scalar(
        select(func.count())
        .select_from(CourseInstructor)
        .where(CourseInstructor.course_id == course_id)
    )
    if count is not None and count <= 1:
        raise conflict("Course must retain at least one instructor")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{course_id}/enrollments",
    response_model=CourseEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def enroll_student(
    course_id: UUID,
    payload: CourseEnrollmentRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await require_course_instructor(db, course_id, current_user)
    await require_user_with_role(
        db, payload.student_user_id, UserRole.STUDENT, "Student"
    )
    student = await db.get(Student, payload.student_user_id)
    if student is None:
        raise bad_request("Student profile is missing for this user (BR-2)")
    existing = await db.get(
        CourseEnrollment,
        {"course_id": course_id, "student_user_id": payload.student_user_id},
    )
    if existing is not None:
        raise conflict("Student is already enrolled in this course")
    row = CourseEnrollment(course_id=course_id, student_user_id=payload.student_user_id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.delete(
    "/{course_id}/enrollments/{student_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_course_enrollment(
    course_id: UUID,
    student_user_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    await require_course_instructor(db, course_id, current_user)
    row = await db.get(
        CourseEnrollment,
        {"course_id": course_id, "student_user_id": student_user_id},
    )
    if row is None:
        raise not_found("Course enrollment not found")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{course_id}/students", response_model=RosterList)
async def get_course_students(
    course_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.INSTRUCTOR))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await require_course_instructor(db, course_id, current_user)
    return RosterList(items=await course_roster_items(db, course_id))
