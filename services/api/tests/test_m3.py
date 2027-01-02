from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select, text

from core.config import settings
from core.crypto import encrypt_embedding
from core.security import utcnow
from main import app
from models.ai_event import AiEvent
from models.audit_log import AuditLog
from models.course import Course
from models.enums import (
    AiEventSource,
    AiEventType,
    ExamStatus,
    SessionStatus,
    UserRole,
    VerificationStatus,
    VerificationType,
)
from models.exam import Exam
from models.exam_enrollment import ExamEnrollment
from models.exam_session import ExamSession
from models.face_reference import FaceReference
from models.identity_verification import IdentityVerification
from services.cv_identity import EmbeddingResult, get_cv_identity_client
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbeddingError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
)
from tests.conftest import auth_headers

VECTOR_A = [1.0] + [0.0] * 511
VECTOR_REVIEW = [0.5, 0.8660254037844386] + [0.0] * 510  # cosine = 0.5
VECTOR_FAIL = [0.0, 0.0, 1.0] + [0.0] * 509  # cosine = 0.0


def make_png(color=(120, 140, 160)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeEmbeddingCvClient:
    def __init__(
        self,
        embedding: list[float] | None = None,
        model_version: str = "test-model-v1",
        error: Exception | None = None,
    ):
        self.embedding = embedding if embedding is not None else VECTOR_A
        self.model_version = model_version
        self.error = error
        self.calls: list[dict] = []

    async def extract_embedding(
        self,
        image_bytes: bytes,
        *,
        content_type: str = "image/jpeg",
        filename: str = "face.jpg",
    ) -> EmbeddingResult:
        self.calls.append(
            {
                "bytes": image_bytes,
                "content_type": content_type,
                "filename": filename,
            }
        )
        if self.error is not None:
            raise self.error
        return EmbeddingResult(
            embedding=self.embedding,
            model_version=self.model_version,
        )


def _override_cv(fake):
    app.dependency_overrides[get_cv_identity_client] = lambda: fake


@pytest.fixture(autouse=True)
def clear_cv_override():
    yield
    app.dependency_overrides.pop(get_cv_identity_client, None)


async def _login(client, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "Password123!"},
    )
    assert response.status_code == 200, response.text
    return auth_headers(response.json()["access_token"])


async def _seed_user(
    user_factory,
    *,
    email: str,
    role: UserRole = UserRole.STUDENT,
    student_code: str | None = None,
):
    if role == UserRole.STUDENT:
        return await user_factory(
            email=email,
            roles=(UserRole.STUDENT,),
            student_code=student_code or f"S{uuid4().hex[:7]}",
            full_name="M3 Student",
        )
    return await user_factory(email=email, roles=(role,))


async def _seed_exam(
    db_session,
    *,
    instructor,
    student,
    status: ExamStatus = ExamStatus.PUBLISHED,
    enrolled: bool = True,
    reference_vector: list[float] | None = VECTOR_A,
    model_version: str = "test-model-v1",
    corrupt_reference: bool = False,
):
    suffix = uuid4().hex[:8]
    now = datetime.now(UTC)
    course = Course(
        course_code=f"M3-{suffix}",
        name="Continuous Verification",
        department="CS",
    )
    db_session.add(course)
    await db_session.flush()
    exam = Exam(
        course_id=course.id,
        exam_code=f"EX-{suffix}",
        title="M3 Exam",
        status=status,
        scheduled_start_at=now + timedelta(hours=1),
        scheduled_end_at=now + timedelta(hours=3),
        created_by=instructor.id,
        published_at=now if status == ExamStatus.PUBLISHED else None,
    )
    db_session.add(exam)
    await db_session.flush()
    if enrolled:
        db_session.add(ExamEnrollment(exam_id=exam.id, student_user_id=student.id))
    reference = None
    if reference_vector is not None or corrupt_reference:
        encrypted = (
            b"not-a-valid-fernet-token"
            if corrupt_reference
            else encrypt_embedding(reference_vector)
        )
        reference = FaceReference(
            student_user_id=student.id,
            embedding_encrypted=encrypted,
            model_version=model_version,
            is_active=True,
            created_at=now,
        )
        db_session.add(reference)
    await db_session.flush()
    return exam, reference


async def _bootstrap(client, exam_id, headers):
    response = await client.post(f"/api/v1/exams/{exam_id}/sessions", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def _add_exam_entry(
    db_session,
    *,
    student,
    session_id,
    reference=None,
    status: VerificationStatus = VerificationStatus.PASSED,
    verified_at: datetime | None = None,
):
    row = IdentityVerification(
        id=uuid4(),
        student_user_id=student.id,
        face_reference_id=reference.id if reference is not None else None,
        exam_session_id=session_id,
        verification_type=VerificationType.EXAM_ENTRY,
        status=status,
        confidence_score=(
            Decimal("0.9000") if status == VerificationStatus.PASSED else None
        ),
        model_version="test-model-v1",
        verified_at=verified_at or utcnow(),
    )
    db_session.add(row)
    await db_session.flush()
    return row


async def _start(client, session_id, headers):
    return await client.post(f"/api/v1/sessions/{session_id}/start", headers=headers)


async def _submit(client, session_id, headers):
    return await client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)


async def _reverify(
    client,
    session_id,
    headers,
    *,
    image: bytes | None = None,
    content_type: str = "image/png",
    filename: str = "frame.png",
):
    return await client.post(
        f"/api/v1/sessions/{session_id}/reverification",
        files={
            "file": (filename, image if image is not None else make_png(), content_type)
        },
        headers=headers,
    )


async def _ready_session(
    client, db_session, user_factory, *, email="student@example.edu"
):
    instructor = await _seed_user(
        user_factory,
        email=f"instructor-{uuid4().hex[:6]}@example.edu",
        role=UserRole.INSTRUCTOR,
    )
    student = await _seed_user(user_factory, email=email)
    exam, reference = await _seed_exam(
        db_session, instructor=instructor, student=student
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)
    exam_entry = await _add_exam_entry(
        db_session, student=student, session_id=session["id"], reference=reference
    )
    started = await _start(client, session["id"], headers)
    assert started.status_code == 200, started.text
    return {
        "instructor": instructor,
        "student": student,
        "exam": exam,
        "reference": reference,
        "headers": headers,
        "session": started.json(),
        "session_id": session["id"],
        "exam_entry": exam_entry,
    }


async def _periodic_count(db_session, session_id) -> int:
    return int(
        await db_session.scalar(
            select(func.count())
            .select_from(IdentityVerification)
            .where(
                IdentityVerification.exam_session_id == session_id,
                IdentityVerification.verification_type == VerificationType.PERIODIC,
            )
        )
    )


async def _audit_count(db_session, entity_id) -> int:
    return int(
        await db_session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.entity_id == entity_id)
        )
    )


# --- M3-03 session lifecycle -----------------------------------------------


async def test_session_start_and_submit_happy_path_with_audit(
    client, user_factory, db_session
):
    instructor = await _seed_user(
        user_factory, email="instructor@example.edu", role=UserRole.INSTRUCTOR
    )
    student = await _seed_user(user_factory, email="student@example.edu")
    exam, reference = await _seed_exam(
        db_session, instructor=instructor, student=student
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)
    assert session["status"] == "waiting"
    assert session["started_at"] is None

    # No exam-entry verification yet -> 409 and no state change.
    no_pass = await _start(client, session["id"], headers)
    assert no_pass.status_code == 409
    assert "exam-entry" in no_pass.json()["detail"].lower()
    row = await db_session.get(ExamSession, session["id"])
    await db_session.refresh(row)
    assert row.status == SessionStatus.WAITING
    assert row.started_at is None

    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.PASSED,
    )

    started = await _start(client, session["id"], headers)
    assert started.status_code == 200, started.text
    started_body = started.json()
    assert started_body["id"] == session["id"]
    assert started_body["status"] == "in_progress"
    started_at = datetime.fromisoformat(started_body["started_at"])
    assert started_at.tzinfo is not None
    assert started_body["ended_at"] is None

    await db_session.refresh(row)
    assert row.status == SessionStatus.IN_PROGRESS
    assert row.started_at is not None

    start_audits = (
        (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.entity_id == row.id,
                    AuditLog.action == "exam_session_started",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(start_audits) == 1
    assert start_audits[0].details == {
        "previous_status": "waiting",
        "status": "in_progress",
    }

    # Repeated start is a defined 409 and does not move timestamps.
    repeated_start = await _start(client, session["id"], headers)
    assert repeated_start.status_code == 409
    await db_session.refresh(row)
    assert row.started_at == started_at

    submitted = await _submit(client, session["id"], headers)
    assert submitted.status_code == 200, submitted.text
    submitted_body = submitted.json()
    assert submitted_body["status"] == "submitted"
    assert datetime.fromisoformat(submitted_body["started_at"]) == started_at
    ended_at = datetime.fromisoformat(submitted_body["ended_at"])
    assert ended_at >= started_at
    await db_session.refresh(row)
    assert row.status == SessionStatus.SUBMITTED
    assert row.ended_at is not None

    submit_audits = (
        (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.entity_id == row.id,
                    AuditLog.action == "exam_session_submitted",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(submit_audits) == 1
    assert submit_audits[0].details == {
        "previous_status": "in_progress",
        "status": "submitted",
    }

    assert (await _start(client, session["id"], headers)).status_code == 409
    assert (await _submit(client, session["id"], headers)).status_code == 409


async def test_session_lifecycle_latest_pass_and_state_negatives(
    client, user_factory, db_session
):
    instructor = await _seed_user(
        user_factory, email="instructor@example.edu", role=UserRole.INSTRUCTOR
    )
    student = await _seed_user(user_factory, email="student@example.edu")
    other = await _seed_user(user_factory, email="other@example.edu")
    exam, reference = await _seed_exam(
        db_session, instructor=instructor, student=student
    )
    headers = await _login(client, student.email)
    other_headers = await _login(client, other.email)
    ins_headers = await _login(client, instructor.email)
    session = await _bootstrap(client, exam.id, headers)

    # Only PASSED writes must be rejected on malformed path and RBAC.
    assert (
        await client.post(f"/api/v1/sessions/{session['id']}/start")
    ).status_code == 401
    assert (
        await client.post(f"/api/v1/sessions/{session['id']}/submit")
    ).status_code == 401
    for path in ("start", "submit"):
        assert (
            await client.post(
                f"/api/v1/sessions/{session['id']}/{path}", headers=other_headers
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/sessions/{session['id']}/{path}", headers=ins_headers
            )
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/sessions/{uuid4()}/{path}", headers=headers)
        ).status_code == 404
        malformed = await client.post(
            f"/api/v1/sessions/not-a-uuid/{path}", headers=headers
        )
        assert malformed.status_code == 422

    # Submit from waiting -> 409, then an unpassed latest verification blocks start.
    assert (await _submit(client, session["id"], headers)).status_code == 409
    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.NEEDS_REVIEW,
        verified_at=utcnow() - timedelta(seconds=10),
    )
    assert (await _start(client, session["id"], headers)).status_code == 409

    # A passed row followed by a newer failed row keeps the gate closed.
    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.PASSED,
        verified_at=utcnow() - timedelta(seconds=5),
    )
    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.FAILED,
        verified_at=utcnow(),
    )
    latest_failed = await _start(client, session["id"], headers)
    assert latest_failed.status_code == 409

    # A newer passed row unlocks start.
    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.PASSED,
        verified_at=utcnow() + timedelta(seconds=1),
    )
    assert (await _start(client, session["id"], headers)).status_code == 200
    assert (await _submit(client, session["id"], headers)).status_code == 200

    # Terminated session cannot start/submit.
    row = await db_session.get(ExamSession, session["id"])
    row.status = SessionStatus.TERMINATED
    await db_session.flush()
    assert (await _start(client, session["id"], headers)).status_code == 409
    assert (await _submit(client, session["id"], headers)).status_code == 409

    # Draft/cancelled exam blocks start even with a passed verification.
    for status in (ExamStatus.DRAFT, ExamStatus.CANCELLED):
        blocked_exam, _ = await _seed_exam(
            db_session,
            instructor=instructor,
            student=student,
            status=status,
            reference_vector=None,
        )
        blocked_session = ExamSession(
            exam_id=blocked_exam.id,
            student_user_id=student.id,
            status=SessionStatus.WAITING,
        )
        db_session.add(blocked_session)
        await db_session.flush()
        await _add_exam_entry(
            db_session,
            student=student,
            session_id=blocked_session.id,
            reference=None,
            status=VerificationStatus.PASSED,
        )
        response = await _start(client, blocked_session.id, headers)
        assert response.status_code == 409
        assert "published" in response.json()["detail"].lower()


# --- M3-04 periodic re-verification ----------------------------------------


@pytest.mark.parametrize(
    ("embedding", "expected_status", "expected_confidence"),
    [
        (VECTOR_A, "passed", 1.0),
        (VECTOR_REVIEW, "needs_review", 0.5),
        (VECTOR_FAIL, "failed", 0.0),
    ],
)
async def test_reverification_thresholds_persistence_and_audit(
    client,
    user_factory,
    db_session,
    embedding,
    expected_status,
    expected_confidence,
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]
    fake = FakeEmbeddingCvClient(embedding=embedding, model_version="test-model-v1")
    _override_cv(fake)

    response = await _reverify(client, session_id, headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verification_type"] == "periodic"
    assert body["student_user_id"] == str(ctx["student"].id)
    assert body["exam_session_id"] == session_id
    assert body["face_reference_id"] == str(ctx["reference"].id)
    assert body["status"] == expected_status
    assert body["model_version"] == "test-model-v1"
    assert body["reviewed_by"] is None
    assert body["reviewed_at"] is None
    if expected_confidence == 0.0:
        assert body["confidence_score"] == pytest.approx(0.0)
    else:
        assert body["confidence_score"] == pytest.approx(expected_confidence)
    assert "embedding" not in response.text
    assert "base64" not in response.text

    assert len(fake.calls) == 1
    assert fake.calls[0]["content_type"] == "image/png"
    assert fake.calls[0]["filename"] == "frame.png"
    assert fake.calls[0]["bytes"] == make_png()

    rows = (
        (
            await db_session.execute(
                select(IdentityVerification).where(
                    IdentityVerification.id == body["id"]
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.verification_type == VerificationType.PERIODIC
    assert row.status.value == expected_status
    assert row.exam_session_id is not None
    assert str(row.exam_session_id) == session_id
    assert row.confidence_score == Decimal(str(round(expected_confidence, 4)))

    audits = (
        (await db_session.execute(select(AuditLog).where(AuditLog.entity_id == row.id)))
        .scalars()
        .all()
    )
    assert len(audits) == 1
    assert audits[0].action == f"identity_verification_{expected_status}"
    assert audits[0].details["verification_type"] == "periodic"
    assert audits[0].details["exam_session_id"] == session_id
    serialized = json.dumps(audits[0].details)
    assert "embedding" not in serialized
    assert "image" not in serialized
    assert "base64" not in serialized

    # M2's default read still returns the exam_entry gate row.
    latest_entry = await client.get(
        f"/api/v1/sessions/{session_id}/identity-verification", headers=headers
    )
    assert latest_entry.status_code == 200
    assert latest_entry.json()["id"] == str(ctx["exam_entry"].id)
    assert latest_entry.json()["verification_type"] == "exam_entry"

    # Additive query returns the latest periodic row for reload restore.
    latest_periodic = await client.get(
        f"/api/v1/sessions/{session_id}/identity-verification",
        params={"verification_type": "periodic"},
        headers=headers,
    )
    assert latest_periodic.status_code == 200
    assert latest_periodic.json()["id"] == body["id"]
    assert latest_periodic.json()["verification_type"] == "periodic"


async def test_reverification_model_mismatch_and_corrupt_reference(
    client, user_factory, db_session, monkeypatch
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]

    mismatch_fake = FakeEmbeddingCvClient(embedding=VECTOR_A, model_version="model-b")
    _override_cv(mismatch_fake)
    mismatch = await _reverify(client, session_id, headers)
    assert mismatch.status_code == 201, mismatch.text
    mismatch_body = mismatch.json()
    assert mismatch_body["status"] == "needs_review"
    assert mismatch_body["confidence_score"] is None
    assert mismatch_body["model_version"] == "model-b"
    mismatch_audit = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.entity_id == mismatch_body["id"])
        )
    ).scalar_one()
    assert mismatch_audit.details["reason"] == "model_version_mismatch"

    # Corrupt encrypted reference routes to needs_review with null confidence.
    reference = await db_session.get(FaceReference, ctx["reference"].id)
    reference.embedding_encrypted = b"not-a-valid-fernet-token"
    await db_session.flush()
    monkeypatch.setattr(settings, "REVERIFICATION_COOLDOWN_SECONDS", 0)
    corrupt_fake = FakeEmbeddingCvClient(
        embedding=VECTOR_A, model_version="test-model-v1"
    )
    _override_cv(corrupt_fake)
    corrupt = await _reverify(client, session_id, headers)
    assert corrupt.status_code == 201, corrupt.text
    assert corrupt.json()["status"] == "needs_review"
    assert corrupt.json()["confidence_score"] is None
    corrupt_audit = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.entity_id == corrupt.json()["id"])
        )
    ).scalar_one()
    assert corrupt_audit.details["reason"] == "reference_incomparable"


async def test_reverification_validation_errors_leave_no_rows(
    client, user_factory, db_session, monkeypatch
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]
    fake = FakeEmbeddingCvClient()
    _override_cv(fake)

    wrong_type = await _reverify(
        client,
        session_id,
        headers,
        image=b"hello",
        content_type="text/plain",
        filename="notes.txt",
    )
    assert wrong_type.status_code == 415

    corrupt = await _reverify(client, session_id, headers, image=b"not an image")
    assert corrupt.status_code == 400

    original_max = settings.FACE_MAX_UPLOAD_BYTES
    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 100)
    oversized = await _reverify(client, session_id, headers)
    assert oversized.status_code == 413
    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", original_max)
    assert fake.calls == []

    # No active reference -> 409.
    reference = await db_session.get(FaceReference, ctx["reference"].id)
    reference.is_active = False
    await db_session.flush()
    no_reference = await _reverify(client, session_id, headers)
    assert no_reference.status_code == 409
    assert "face reference" in no_reference.json()["detail"].lower()
    reference.is_active = True
    await db_session.flush()
    assert fake.calls == []

    error_cases = [
        (NoFaceDetectedError("No face detected in the image"), 422),
        (
            MultipleFacesDetectedError(
                "Multiple faces detected; capture exactly one person"
            ),
            422,
        ),
        (FaceEmbeddingError("cv-identity rejected request"), 422),
        (EmbedderUnavailableError("Face verification service unavailable"), 503),
        (EmbedderUnavailableError("Face verification service timed out"), 503),
        (ValueError("incomplete vector"), 503),
    ]
    for error, expected_status in error_cases:
        fake.error = error
        response = await _reverify(client, session_id, headers)
        assert response.status_code == expected_status, error
        assert await _periodic_count(db_session, session_id) == 0
        assert "incomplete vector" not in response.text
        assert "0.1" not in response.text

    # Rejected attempts did not consume cooldown; recovery succeeds.
    fake.error = None
    recovered = await _reverify(client, session_id, headers)
    assert recovered.status_code == 201, recovered.text
    assert recovered.json()["status"] == "passed"
    assert await _periodic_count(db_session, session_id) == 1


async def test_reverification_cooldown_enforced_server_side(
    client, user_factory, db_session
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]
    fake = FakeEmbeddingCvClient()
    _override_cv(fake)

    first = await _reverify(client, session_id, headers)
    assert first.status_code == 201, first.text
    assert len(fake.calls) == 1

    blocked = await _reverify(client, session_id, headers)
    assert blocked.status_code == 409
    detail = blocked.json()["detail"]
    assert "cooldown" in detail.lower()
    assert "retry after" in detail.lower()
    assert len(fake.calls) == 1
    assert await _periodic_count(db_session, session_id) == 1

    # Waiting past the configured cooldown allows the next persisted row.
    row = await db_session.get(IdentityVerification, first.json()["id"])
    row.verified_at = utcnow() - timedelta(
        seconds=settings.REVERIFICATION_COOLDOWN_SECONDS + 1
    )
    await db_session.flush()
    second = await _reverify(client, session_id, headers)
    assert second.status_code == 201, second.text
    assert len(fake.calls) == 2
    assert await _periodic_count(db_session, session_id) == 2


async def test_reverification_state_and_rbac_negatives(
    client, user_factory, db_session
):
    instructor = await _seed_user(
        user_factory, email="instructor@example.edu", role=UserRole.INSTRUCTOR
    )
    student = await _seed_user(user_factory, email="student@example.edu")
    other = await _seed_user(user_factory, email="other@example.edu")
    exam, reference = await _seed_exam(
        db_session, instructor=instructor, student=student
    )
    headers = await _login(client, student.email)
    other_headers = await _login(client, other.email)
    ins_headers = await _login(client, instructor.email)
    session = await _bootstrap(client, exam.id, headers)
    fake = FakeEmbeddingCvClient()
    _override_cv(fake)

    # Waiting session is rejected before any cv call.
    waiting = await _reverify(client, session["id"], headers)
    assert waiting.status_code == 409
    assert "not in progress" in waiting.json()["detail"].lower()
    assert fake.calls == []

    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.PASSED,
    )
    assert (await _start(client, session["id"], headers)).status_code == 200

    unauth = await client.post(
        f"/api/v1/sessions/{session['id']}/reverification",
        files={"file": ("frame.png", make_png(), "image/png")},
    )
    assert unauth.status_code == 401
    assert (await _reverify(client, session["id"], other_headers)).status_code == 403
    assert (await _reverify(client, session["id"], ins_headers)).status_code == 403
    assert (await _reverify(client, uuid4(), headers)).status_code == 404
    malformed = await client.post(
        "/api/v1/sessions/not-a-uuid/reverification",
        files={"file": ("frame.png", make_png(), "image/png")},
        headers=headers,
    )
    assert malformed.status_code == 422

    for status in (SessionStatus.SUBMITTED, SessionStatus.TERMINATED):
        row = await db_session.get(ExamSession, session["id"])
        row.status = status
        await db_session.flush()
        response = await _reverify(client, session["id"], headers)
        assert response.status_code == 409
        assert fake.calls == []
        assert await _periodic_count(db_session, session["id"]) == 0


# --- M3-05 presence events -------------------------------------------------


async def _presence(client, session_id, headers, payload):
    return await client.post(
        f"/api/v1/sessions/{session_id}/presence-events",
        json=payload,
        headers=headers,
    )


def _presence_payload(
    event_type: str = "face_absent",
    occurred_at: datetime | None = None,
    key: str | None = None,
) -> dict:
    return {
        "event_type": event_type,
        "occurred_at": (occurred_at or utcnow()).isoformat(),
        "idempotency_key": key or f"presence-{uuid4().hex}",
    }


async def test_presence_event_create_dedupe_and_no_biometric_payload(
    client, user_factory, db_session
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]
    occurred = utcnow().replace(microsecond=0)
    payload = _presence_payload("face_absent", occurred, key="presence-key-1")

    created = await _presence(client, session_id, headers, payload)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["exam_session_id"] == session_id
    assert body["source"] == "client"
    assert body["event_type"] == "face_absent"
    assert body["confidence_score"] is None
    assert body["model_version"] is None
    assert body["idempotency_key"] == "presence-key-1"
    assert datetime.fromisoformat(body["occurred_at"]) == occurred
    assert datetime.fromisoformat(body["received_at"]).tzinfo is not None
    assert set(body) == {
        "id",
        "exam_session_id",
        "source",
        "event_type",
        "confidence_score",
        "model_version",
        "occurred_at",
        "received_at",
        "idempotency_key",
    }
    assert "image" not in created.text
    assert "embedding" not in created.text

    rows = (
        (await db_session.execute(select(AiEvent).where(AiEvent.id == body["id"])))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.source == AiEventSource.CLIENT
    assert row.event_type == AiEventType.FACE_ABSENT
    assert row.confidence_score is None
    assert row.model_version is None
    assert str(row.exam_session_id) == session_id

    # Same key + same payload returns existing row (200) without duplication.
    duplicate = await _presence(client, session_id, headers, payload)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["id"] == body["id"]
    total = await db_session.scalar(
        select(func.count())
        .select_from(AiEvent)
        .where(AiEvent.exam_session_id == session_id)
    )
    assert total == 1

    # Same key with a different payload -> 409.
    different_type = {**payload, "event_type": "multiple_faces"}
    assert (
        await _presence(client, session_id, headers, different_type)
    ).status_code == 409
    different_time = {
        **payload,
        "occurred_at": (occurred + timedelta(seconds=1)).isoformat(),
    }
    assert (
        await _presence(client, session_id, headers, different_time)
    ).status_code == 409

    # Another event type creates a second row.
    second_payload = _presence_payload("multiple_faces", occurred, key="presence-key-2")
    second = await _presence(client, session_id, headers, second_payload)
    assert second.status_code == 201, second.text
    assert second.json()["event_type"] == "multiple_faces"
    assert second.json()["id"] != body["id"]

    # A key already claimed by another session is rejected 409.
    other = await _seed_user(user_factory, email="other@example.edu")
    other_exam, other_ref = await _seed_exam(
        db_session, instructor=ctx["instructor"], student=other
    )
    other_headers = await _login(client, other.email)
    other_session = await _bootstrap(client, other_exam.id, other_headers)
    await _add_exam_entry(
        db_session,
        student=other,
        session_id=other_session["id"],
        reference=other_ref,
        status=VerificationStatus.PASSED,
    )
    assert (await _start(client, other_session["id"], other_headers)).status_code == 200
    cross_session = await _presence(client, other_session["id"], other_headers, payload)
    assert cross_session.status_code == 409
    assert "another exam session" in cross_session.json()["detail"].lower()


async def test_presence_event_validation_state_and_rbac_negatives(
    client, user_factory, db_session
):
    instructor = await _seed_user(
        user_factory, email="instructor@example.edu", role=UserRole.INSTRUCTOR
    )
    student = await _seed_user(user_factory, email="student@example.edu")
    other = await _seed_user(user_factory, email="other@example.edu")
    exam, reference = await _seed_exam(
        db_session, instructor=instructor, student=student
    )
    headers = await _login(client, student.email)
    other_headers = await _login(client, other.email)
    ins_headers = await _login(client, instructor.email)
    session = await _bootstrap(client, exam.id, headers)
    payload = _presence_payload()

    # Waiting session -> 409.
    waiting = await _presence(client, session["id"], headers, payload)
    assert waiting.status_code == 409
    assert "not in progress" in waiting.json()["detail"].lower()

    await _add_exam_entry(
        db_session,
        student=student,
        session_id=session["id"],
        reference=reference,
        status=VerificationStatus.PASSED,
    )
    assert (await _start(client, session["id"], headers)).status_code == 200

    assert (
        await client.post(
            f"/api/v1/sessions/{session['id']}/presence-events", json=payload
        )
    ).status_code == 401
    assert (
        await _presence(client, session["id"], other_headers, payload)
    ).status_code == 403
    assert (
        await _presence(client, session["id"], ins_headers, payload)
    ).status_code == 403
    assert (await _presence(client, uuid4(), headers, payload)).status_code == 404
    malformed_uuid = await client.post(
        "/api/v1/sessions/not-a-uuid/presence-events", json=payload, headers=headers
    )
    assert malformed_uuid.status_code == 422

    # Malformed payloads never insert rows.
    bad_payloads = [
        {**payload, "event_type": "face_present"},
        {**payload, "event_type": "phone_detected"},
        {**payload, "occurred_at": "2027-01-01T12:00:00"},
        {**payload, "idempotency_key": ""},
        {**payload, "idempotency_key": "   "},
        {**payload, "idempotency_key": "x" * 101},
        {**payload, "image_base64": "AAAA"},
        {**payload, "embedding": [0.1, 0.2]},
        {
            "event_type": "face_absent",
            "occurred_at": utcnow().isoformat(),
        },
    ]
    for bad in bad_payloads:
        response = await _presence(client, session["id"], headers, bad)
        assert response.status_code == 422, bad
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(AiEvent)
            .where(AiEvent.exam_session_id == session["id"])
        )
        == 0
    )

    for status in (SessionStatus.SUBMITTED, SessionStatus.TERMINATED):
        row = await db_session.get(ExamSession, session["id"])
        row.status = status
        await db_session.flush()
        response = await _presence(client, session["id"], headers, payload)
        assert response.status_code == 409
        assert response.json()["detail"] == "Exam session is not in progress"


async def test_presence_event_rate_limit_per_session(
    client, user_factory, db_session, monkeypatch
):
    ctx = await _ready_session(client, db_session, user_factory)
    session_id = ctx["session_id"]
    headers = ctx["headers"]
    monkeypatch.setattr(settings, "PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE", 2)

    first_payload = _presence_payload("face_absent", key="rate-1")
    first = await _presence(client, session_id, headers, first_payload)
    assert first.status_code == 201, first.text
    second = await _presence(
        client, session_id, headers, _presence_payload("multiple_faces", key="rate-2")
    )
    assert second.status_code == 201, second.text

    blocked = await _presence(
        client, session_id, headers, _presence_payload("face_absent", key="rate-3")
    )
    assert blocked.status_code == 429
    assert "rate limit" in blocked.json()["detail"].lower()
    count = await db_session.scalar(
        select(func.count())
        .select_from(AiEvent)
        .where(AiEvent.exam_session_id == session_id)
    )
    assert count == 2

    # Idempotent retry of an existing event still returns the stored row.
    replay = await _presence(client, session_id, headers, first_payload)
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]

    # Events older than the rolling 60 s window no longer count.
    rows = (
        (
            await db_session.execute(
                select(AiEvent).where(AiEvent.exam_session_id == session_id)
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.received_at = utcnow() - timedelta(seconds=61)
    await db_session.flush()
    after_window = await _presence(
        client, session_id, headers, _presence_payload("face_absent", key="rate-4")
    )
    assert after_window.status_code == 201, after_window.text

    # Limit is per session: a second active session is unaffected.
    other = await _seed_user(user_factory, email="other@example.edu")
    other_exam, other_ref = await _seed_exam(
        db_session, instructor=ctx["instructor"], student=other
    )
    other_headers = await _login(client, other.email)
    other_session = await _bootstrap(client, other_exam.id, other_headers)
    await _add_exam_entry(
        db_session,
        student=other,
        session_id=other_session["id"],
        reference=other_ref,
        status=VerificationStatus.PASSED,
    )
    assert (await _start(client, other_session["id"], other_headers)).status_code == 200
    other_event = await _presence(
        client,
        other_session["id"],
        other_headers,
        _presence_payload("face_absent", key="other-rate-1"),
    )
    assert other_event.status_code == 201, other_event.text


async def test_m3_migration_verification_type_enum_and_tables(db_session):
    head = await db_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert head == "b3e7c1a4d9f2"
    enum_values = (
        (
            await db_session.execute(
                text(
                    "SELECT e.enumlabel FROM pg_enum e "
                    "JOIN pg_type t ON t.oid = e.enumtypid "
                    "WHERE t.typname = 'verification_type' ORDER BY e.enumsortorder"
                )
            )
        )
        .scalars()
        .all()
    )
    assert enum_values == ["enrollment", "exam_entry", "periodic"]
    table_count = await db_session.scalar(
        text(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
        )
    )
    assert table_count == 25
