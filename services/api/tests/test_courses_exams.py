from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from models.course_instructor import CourseInstructor
from models.enums import SessionStatus, UserRole
from models.exam_enrollment import ExamEnrollment
from models.exam_session import ExamSession
from models.proctor_assignment import ProctorAssignment
from tests.conftest import auth_headers


def future_window(days: int = 2) -> tuple[str, str]:
    start = datetime.now(UTC) + timedelta(days=days)
    end = start + timedelta(hours=2)
    return start.isoformat(), end.isoformat()


async def _login(client, identifier: str, password: str = "Password123!") -> dict:
    response = await client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert response.status_code == 200, response.text
    return auth_headers(response.json()["access_token"])


async def test_course_crud_instructors_and_enrollments_rbac(client, user_factory):
    instructor = await user_factory(
        email="instructor@example.edu",
        full_name="Instructor One",
        roles=(UserRole.INSTRUCTOR,),
    )
    await user_factory(
        email="instructor2@example.edu",
        full_name="Instructor Two",
        roles=(UserRole.INSTRUCTOR,),
    )
    await user_factory(
        email="student@example.edu",
        full_name="Student One",
        roles=(UserRole.STUDENT,),
        student_code="20260001",
    )
    await user_factory(email="proctor@example.edu", roles=(UserRole.PROCTOR,))
    ins_headers = await _login(client, "instructor@example.edu")
    ins2_headers = await _login(client, "instructor2@example.edu")
    student_headers = await _login(client, "student@example.edu")
    proctor_headers = await _login(client, "proctor@example.edu")

    forbidden_create = await client.post(
        "/api/v1/courses",
        json={"course_code": "CS-101", "name": "Intro", "department": "CS"},
        headers=student_headers,
    )
    assert forbidden_create.status_code == 403

    created = await client.post(
        "/api/v1/courses",
        json={"course_code": "CS-401", "name": "Algorithms", "department": "CS"},
        headers=ins_headers,
    )
    assert created.status_code == 201, created.text
    course = created.json()
    course_id = course["id"]
    assert course["course_code"] == "CS-401"

    # Creator is automatically linked as course instructor.
    rows = (
        await client.get(
            f"/api/v1/courses/{course_id}/instructors", headers=ins_headers
        )
    ).json()["items"]
    assert [row["instructor_user_id"] for row in rows] == [str(instructor.id)]

    duplicate_course = await client.post(
        "/api/v1/courses",
        json={"course_code": "CS-401", "name": "Duplicate", "department": "CS"},
        headers=ins_headers,
    )
    assert duplicate_course.status_code == 409

    # Listing is scoped by role; proctor has no course list access.
    assert (await client.get("/api/v1/courses", headers=ins_headers)).json()["items"][
        0
    ]["id"] == course_id
    assert (await client.get("/api/v1/courses", headers=ins2_headers)).json()[
        "items"
    ] == []
    assert (await client.get("/api/v1/courses", headers=student_headers)).json()[
        "items"
    ] == []
    assert (
        await client.get("/api/v1/courses", headers=proctor_headers)
    ).status_code == 403

    # Instructor of another course cannot read or update this course.
    assert (
        await client.get(f"/api/v1/courses/{course_id}", headers=ins2_headers)
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/courses/{course_id}",
            json={"name": "Hacked"},
            headers=ins2_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/courses/{course_id}",
            json={"name": "Algorithms II"},
            headers=ins_headers,
        )
    ).json()["name"] == "Algorithms II"

    # Students cannot read a course before enrollment.
    assert (
        await client.get(f"/api/v1/courses/{course_id}", headers=student_headers)
    ).status_code == 403

    # Only course instructors can assign instructors; target must have instructor role.
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/instructors",
            json={"instructor_user_id": str(instructor.id)},
            headers=ins2_headers,
        )
    ).status_code == 403
    proctor_target = (
        await client.get("/api/v1/auth/me", headers=proctor_headers)
    ).json()["id"]
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/instructors",
            json={"instructor_user_id": proctor_target},
            headers=ins_headers,
        )
    ).status_code == 400
    ins2_id = (await client.get("/api/v1/auth/me", headers=ins2_headers)).json()["id"]
    added = await client.post(
        f"/api/v1/courses/{course_id}/instructors",
        json={"instructor_user_id": ins2_id},
        headers=ins_headers,
    )
    assert added.status_code == 201
    duplicate_instructor = await client.post(
        f"/api/v1/courses/{course_id}/instructors",
        json={"instructor_user_id": ins2_id},
        headers=ins_headers,
    )
    assert duplicate_instructor.status_code == 409
    # Instructor Two can now view the course.
    assert (
        await client.get(f"/api/v1/courses/{course_id}", headers=ins2_headers)
    ).status_code == 200
    # Removing instructor 2 works; removing the last instructor fails.
    assert (
        await client.delete(
            f"/api/v1/courses/{course_id}/instructors/{ins2_id}",
            headers=ins_headers,
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/courses/{course_id}/instructors/{instructor.id}",
            headers=ins_headers,
        )
    ).status_code == 409

    # Course enrollment requires instructor of this course + student role.
    student_id = (await client.get("/api/v1/auth/me", headers=student_headers)).json()[
        "id"
    ]
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/enrollments",
            json={"student_user_id": student_id},
            headers=ins2_headers,
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/enrollments",
            json={"student_user_id": ins2_id},
            headers=ins_headers,
        )
    ).status_code == 400
    enrolled = await client.post(
        f"/api/v1/courses/{course_id}/enrollments",
        json={"student_user_id": student_id},
        headers=ins_headers,
    )
    assert enrolled.status_code == 201
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/enrollments",
            json={"student_user_id": student_id},
            headers=ins_headers,
        )
    ).status_code == 409

    # Enrolled student can now read course + instructors.
    assert (
        await client.get(f"/api/v1/courses/{course_id}", headers=student_headers)
    ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/courses/{course_id}/instructors", headers=student_headers
        )
    ).status_code == 200
    roster = await client.get(
        f"/api/v1/courses/{course_id}/students", headers=ins_headers
    )
    assert roster.status_code == 200
    assert [item["student_code"] for item in roster.json()["items"]] == ["20260001"]
    assert (
        await client.get(
            f"/api/v1/courses/{course_id}/students", headers=student_headers
        )
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/courses/{course_id}/students", headers=ins2_headers)
    ).status_code == 403

    # Removal works and missing removal is 404.
    assert (
        await client.delete(
            f"/api/v1/courses/{course_id}/enrollments/{student_id}",
            headers=ins_headers,
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/courses/{course_id}/enrollments/{student_id}",
            headers=ins_headers,
        )
    ).status_code == 404


async def test_exam_lifecycle_publish_snapshot_proctors_and_transitions(
    client, user_factory, db_session
):
    instructor = await user_factory(
        email="teach@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    await user_factory(email="teach2@example.edu", roles=(UserRole.INSTRUCTOR,))
    student1 = await user_factory(
        email="s1@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20261001",
    )
    student2 = await user_factory(
        email="s2@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20261002",
    )
    student3 = await user_factory(
        email="s3@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20261003",
    )
    proctor = await user_factory(email="proctor@example.edu", roles=(UserRole.PROCTOR,))
    await user_factory(email="proctor2@example.edu", roles=(UserRole.PROCTOR,))
    ins = await _login(client, "teach@example.edu")
    ins2 = await _login(client, "teach2@example.edu")
    s1 = await _login(client, "s1@example.edu")
    await _login(client, "s2@example.edu")
    s3 = await _login(client, "s3@example.edu")
    pro = await _login(client, "proctor@example.edu")
    pro2 = await _login(client, "proctor2@example.edu")

    course = (
        await client.post(
            "/api/v1/courses",
            json={"course_code": "CS-402", "name": "Networks", "department": "CS"},
            headers=ins,
        )
    ).json()
    course_id = course["id"]
    for student in (student1, student2):
        response = await client.post(
            f"/api/v1/courses/{course_id}/enrollments",
            json={"student_user_id": str(student.id)},
            headers=ins,
        )
        assert response.status_code == 201

    start, end = future_window()
    invalid = await client.post(
        f"/api/v1/courses/{course_id}/exams",
        json={
            "exam_code": "BAD",
            "title": "Bad",
            "scheduled_start_at": end,
            "scheduled_end_at": start,
        },
        headers=ins,
    )
    assert invalid.status_code == 422
    assert (
        await client.post(
            f"/api/v1/courses/{course_id}/exams",
            json={
                "exam_code": "CS402-MID",
                "title": "Midterm",
                "scheduled_start_at": start,
                "scheduled_end_at": end,
            },
            headers=ins2,
        )
    ).status_code == 403
    created = await client.post(
        f"/api/v1/courses/{course_id}/exams",
        json={
            "exam_code": "CS402-MID",
            "title": "Midterm",
            "scheduled_start_at": start,
            "scheduled_end_at": end,
        },
        headers=ins,
    )
    assert created.status_code == 201, created.text
    exam = created.json()
    exam_id = exam["id"]
    assert exam["status"] == "draft"
    assert exam["created_by"] == str(instructor.id)

    duplicate_exam = await client.post(
        f"/api/v1/courses/{course_id}/exams",
        json={
            "exam_code": "CS402-MID",
            "title": "Duplicate",
            "scheduled_start_at": start,
            "scheduled_end_at": end,
        },
        headers=ins,
    )
    assert duplicate_exam.status_code == 409

    # Draft hidden from enrolled student, visible to course instructor.
    assert (await client.get(f"/api/v1/exams/{exam_id}", headers=s1)).status_code == 403
    assert (await client.get(f"/api/v1/courses/{course_id}/exams", headers=s1)).json()[
        "items"
    ] == []
    assert (
        await client.get(f"/api/v1/exams/{exam_id}", headers=ins)
    ).status_code == 200
    assert (
        await client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"title": "Updated Midterm"},
            headers=ins2,
        )
    ).status_code == 403
    bad_update = await client.patch(
        f"/api/v1/exams/{exam_id}",
        json={"scheduled_end_at": "2020-01-01T00:00:00Z"},
        headers=ins,
    )
    assert bad_update.status_code == 422
    updated = await client.patch(
        f"/api/v1/exams/{exam_id}",
        json={"title": "CS402 Midterm"},
        headers=ins,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "CS402 Midterm"

    # Publish snapshots current course enrollments; repeat publish is idempotent.
    published = await client.post(f"/api/v1/exams/{exam_id}/publish", headers=ins)
    assert published.status_code == 200, published.text
    assert published.json()["exam"]["status"] == "published"
    assert published.json()["exam"]["published_at"] is not None
    assert published.json()["enrolled_count"] == 2
    snapshot_ids = set(
        (
            await db_session.execute(
                select(ExamEnrollment.student_user_id).where(
                    ExamEnrollment.exam_id == exam_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert snapshot_ids == {student1.id, student2.id}

    # Late course enrollment does NOT alter the existing snapshot on republish.
    await client.post(
        f"/api/v1/courses/{course_id}/enrollments",
        json={"student_user_id": str(student3.id)},
        headers=ins,
    )
    republished = await client.post(f"/api/v1/exams/{exam_id}/publish", headers=ins)
    assert republished.status_code == 200
    assert republished.json()["enrolled_count"] == 2
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ExamEnrollment)
            .where(ExamEnrollment.exam_id == exam_id)
        )
    ) == 2

    # Published exam visible to enrolled students, hidden from non-enrolled student.
    student_exam = await client.get(f"/api/v1/exams/{exam_id}", headers=s1)
    assert student_exam.status_code == 200
    assert student_exam.json()["status"] == "published"
    assert (await client.get(f"/api/v1/exams/{exam_id}", headers=s3)).status_code == 403
    listed = await client.get(f"/api/v1/courses/{course_id}/exams", headers=s1)
    assert [item["id"] for item in listed.json()["items"]] == [exam_id]
    assert (
        await client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"title": "After publish"},
            headers=ins,
        )
    ).status_code == 409

    # Exam roster: course instructor + assigned proctor only.
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/students", headers=ins)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/students", headers=pro)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/students", headers=s1)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/students", headers=ins2)
    ).status_code == 403

    # Proctor assignment role check + assigned_by accountability.
    add_proctor = await client.post(
        f"/api/v1/exams/{exam_id}/proctors",
        json={"proctor_user_id": str(proctor.id)},
        headers=ins,
    )
    assert add_proctor.status_code == 201, add_proctor.text
    assignment = add_proctor.json()
    assert assignment["assigned_by"] == str(instructor.id)
    assert (
        await client.post(
            f"/api/v1/exams/{exam_id}/proctors",
            json={"proctor_user_id": str(proctor.id)},
            headers=ins,
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/exams/{exam_id}/proctors",
            json={"proctor_user_id": str(student1.id)},
            headers=ins,
        )
    ).status_code == 400
    assert (
        await client.post(
            f"/api/v1/exams/{exam_id}/proctors",
            json={"proctor_user_id": str(proctor.id)},
            headers=ins2,
        )
    ).status_code == 403
    proctor_roster = await client.get(f"/api/v1/exams/{exam_id}/students", headers=pro)
    assert proctor_roster.status_code == 200
    assert len(proctor_roster.json()["items"]) == 2
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/students", headers=pro2)
    ).status_code == 403
    # Assigned proctor can view the exam and proctor list; unassigned cannot.
    assert (
        await client.get(f"/api/v1/exams/{exam_id}", headers=pro)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/proctors", headers=pro)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/exams/{exam_id}/proctors", headers=pro2)
    ).status_code == 403
    removal = await client.delete(
        f"/api/v1/exams/{exam_id}/proctors/{proctor.id}", headers=ins
    )
    assert removal.status_code == 204
    assert (
        await client.delete(
            f"/api/v1/exams/{exam_id}/proctors/{proctor.id}", headers=ins
        )
    ).status_code == 404
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ProctorAssignment)
            .where(ProctorAssignment.exam_id == exam_id)
        )
    ) == 0

    # Add exam enrollment before start (after publish), duplicate rejected.
    add_late = await client.post(
        f"/api/v1/exams/{exam_id}/enrollments",
        json={"student_user_id": str(student3.id)},
        headers=ins,
    )
    assert add_late.status_code == 201, add_late.text
    assert (
        await client.post(
            f"/api/v1/exams/{exam_id}/enrollments",
            json={"student_user_id": str(student3.id)},
            headers=ins,
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/exams/{exam_id}/enrollments",
            json={"student_user_id": str(student1.id)},
            headers=ins,
        )
    ).status_code == 409
    assert (
        await client.delete(
            f"/api/v1/exams/{exam_id}/enrollments/{student3.id}", headers=ins
        )
    ).status_code == 204

    # Pre-start BR-5 guard: once scheduled_start_at has passed, enrollment is frozen.
    past_start = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    past_end = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    past_exam = (
        await client.post(
            f"/api/v1/courses/{course_id}/exams",
            json={
                "exam_code": "CS402-STARTED",
                "title": "Started Exam",
                "scheduled_start_at": past_start,
                "scheduled_end_at": past_end,
            },
            headers=ins,
        )
    ).json()
    await client.post(f"/api/v1/exams/{past_exam['id']}/publish", headers=ins)
    assert (
        await client.post(
            f"/api/v1/exams/{past_exam['id']}/enrollments",
            json={"student_user_id": str(student3.id)},
            headers=ins,
        )
    ).status_code == 409
    assert (
        await client.delete(
            f"/api/v1/exams/{past_exam['id']}/enrollments/{student1.id}",
            headers=ins,
        )
    ).status_code == 409

    # Cancel transition; cancelled exam cannot be republished or modified.
    cancelled = await client.post(f"/api/v1/exams/{exam_id}/cancel", headers=ins)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert (
        await client.post(f"/api/v1/exams/{exam_id}/cancel", headers=ins)
    ).status_code == 409
    assert (
        await client.post(f"/api/v1/exams/{exam_id}/publish", headers=ins)
    ).status_code == 409
    assert (
        await client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"title": "Nope"},
            headers=ins,
        )
    ).status_code == 409
    assert (await client.get(f"/api/v1/exams/{exam_id}", headers=s1)).status_code == 403


async def test_student_me_profile_exams_hiding_and_cross_student_403(
    client, user_factory, db_session
):
    await user_factory(email="instructor@example.edu", roles=(UserRole.INSTRUCTOR,))
    other_instructor = await user_factory(
        email="other@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    student = await user_factory(
        email="student@example.edu",
        full_name="Student One",
        roles=(UserRole.STUDENT,),
        student_code="20262001",
        faculty="Engineering",
        academic_year=2,
    )
    other_student = await user_factory(
        email="student2@example.edu",
        full_name="Student Two",
        roles=(UserRole.STUDENT,),
        student_code="20262002",
    )
    proctor = await user_factory(email="proctor@example.edu", roles=(UserRole.PROCTOR,))
    await user_factory(email="proctor2@example.edu", roles=(UserRole.PROCTOR,))
    ins = await _login(client, "instructor@example.edu")
    other_ins = await _login(client, "other@example.edu")
    stu = await _login(client, "student@example.edu")
    stu2 = await _login(client, "student2@example.edu")
    pro = await _login(client, "proctor@example.edu")
    pro2 = await _login(client, "proctor2@example.edu")

    me = await client.get("/api/v1/students/me", headers=stu)
    assert me.status_code == 200
    assert me.json() == {
        "user_id": str(student.id),
        "student_code": "20262001",
        "faculty": "Engineering",
        "academic_year": 2,
        "full_name": "Student One",
        "email": "student@example.edu",
    }
    assert (await client.get("/api/v1/students/me", headers=ins)).status_code == 403

    patched = await client.patch(
        "/api/v1/students/me",
        json={"faculty": "Science", "academic_year": 3},
        headers=stu,
    )
    assert patched.status_code == 200
    assert patched.json()["faculty"] == "Science"
    assert patched.json()["academic_year"] == 3
    immutable = await client.patch(
        "/api/v1/students/me",
        json={"student_code": "HACKED"},
        headers=stu,
    )
    assert immutable.status_code == 422

    # A student can only read their own profile; other student IDs give 403.
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=stu)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/students/{other_student.id}", headers=stu)
    ).status_code == 403

    # Build a course with both students enrolled, plus a published/draft/cancelled exam.
    course = (
        await client.post(
            "/api/v1/courses",
            json={"course_code": "CS-410", "name": "Databases", "department": "CS"},
            headers=ins,
        )
    ).json()
    course_id = course["id"]
    for target in (student, other_student):
        await client.post(
            f"/api/v1/courses/{course_id}/enrollments",
            json={"student_user_id": str(target.id)},
            headers=ins,
        )
    start, end = future_window()
    published = (
        await client.post(
            f"/api/v1/courses/{course_id}/exams",
            json={
                "exam_code": "CS410-FINAL",
                "title": "Final",
                "scheduled_start_at": start,
                "scheduled_end_at": end,
            },
            headers=ins,
        )
    ).json()
    await client.post(f"/api/v1/exams/{published['id']}/publish", headers=ins)
    draft = (
        await client.post(
            f"/api/v1/courses/{course_id}/exams",
            json={
                "exam_code": "CS410-DRAFT",
                "title": "Draft",
                "scheduled_start_at": start,
                "scheduled_end_at": end,
            },
            headers=ins,
        )
    ).json()
    cancelled = (
        await client.post(
            f"/api/v1/courses/{course_id}/exams",
            json={
                "exam_code": "CS410-CANCELLED",
                "title": "Cancelled",
                "scheduled_start_at": start,
                "scheduled_end_at": end,
            },
            headers=ins,
        )
    ).json()
    await client.post(f"/api/v1/exams/{cancelled['id']}/publish", headers=ins)
    await client.post(f"/api/v1/exams/{cancelled['id']}/cancel", headers=ins)

    # Add an ExamSession row to verify session status enrichment.
    session = ExamSession(
        exam_id=published["id"],
        student_user_id=student.id,
        status=SessionStatus.WAITING,
    )
    db_session.add(session)
    await db_session.flush()

    exams = await client.get("/api/v1/students/me/exams", headers=stu)
    assert exams.status_code == 200
    items = exams.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["exam_id"] == published["id"]
    assert item["exam_code"] == "CS410-FINAL"
    assert item["course_code"] == "CS-410"
    assert item["course_name"] == "Databases"
    assert item["status"] == "published"
    assert item["session_id"] == str(session.id)
    assert item["session_status"] == "waiting"
    # The draft and cancelled exams are hidden even though both are in exam_enrollments/course.
    assert draft["id"] not in {entry["exam_id"] for entry in items}
    assert cancelled["id"] not in {entry["exam_id"] for entry in items}
    assert (
        await client.get("/api/v1/students/me/exams", headers=ins)
    ).status_code == 403
    stu2_exams = await client.get("/api/v1/students/me/exams", headers=stu2)
    assert stu2_exams.status_code == 200
    assert len(stu2_exams.json()["items"]) == 1
    assert stu2_exams.json()["items"][0]["exam_id"] == published["id"]
    assert stu2_exams.json()["items"][0]["session_id"] is None

    # Student ID access for instructors/proctors follows shared-course/assigned-exam scope.
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=ins)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=other_ins)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=pro)
    ).status_code == 403
    assigned = await client.post(
        f"/api/v1/exams/{published['id']}/proctors",
        json={"proctor_user_id": str(proctor.id)},
        headers=ins,
    )
    assert assigned.status_code == 201
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=pro)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/students/{student.id}", headers=pro2)
    ).status_code == 403

    # Sanity: course has exactly two instructors only in the DB fixture.
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(CourseInstructor)
            .where(CourseInstructor.course_id == course_id)
        )
    ) == 1
    assert other_instructor is not None
    assert other_student is not None
