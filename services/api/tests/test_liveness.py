from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from core.config import settings
from core.crypto import encrypt_embedding
from main import app
from models.audit_log import AuditLog
from models.course import Course
from models.enums import (
    ExamStatus,
    LivenessAction,
    SessionStatus,
    UserRole,
    VerificationType,
)
from models.exam import Exam
from models.exam_enrollment import ExamEnrollment
from models.exam_session import ExamSession
from models.face_reference import FaceReference
from models.identity_verification import IdentityVerification
from models.liveness_challenge import LivenessChallenge
from services.cv_identity import (
    LivenessVerificationResult,
    get_cv_identity_client,
)
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbeddingError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
)
from tests.conftest import auth_headers

VECTOR_A = [1.0] + [0.0] * 511
VECTOR_REVIEW = [0.5, 0.8660254037844386] + [0.0] * 510  # cos = 0.5
VECTOR_FAIL = [0.0, 0.0, 1.0] + [0.0] * 509  # cos = 0.0


def make_png(color=(120, 140, 160)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeCvClient:
    def __init__(
        self,
        result: LivenessVerificationResult | None = None,
        error: Exception | None = None,
    ):
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    async def verify_liveness(
        self,
        image_bytes: bytes,
        *,
        proof: dict,
        expected_actions: list[str],
        challenge_id,
        issued_at,
        expires_at,
        content_type="image/jpeg",
        filename="liveness.jpg",
    ) -> LivenessVerificationResult:
        self.calls.append(
            {
                "bytes": image_bytes,
                "proof": proof,
                "expected_actions": expected_actions,
                "challenge_id": challenge_id,
                "issued_at": issued_at,
                "expires_at": expires_at,
                "content_type": content_type,
                "filename": filename,
            }
        )
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def _override_cv(fake):
    app.dependency_overrides[get_cv_identity_client] = lambda: fake


@pytest.fixture(autouse=True)
def clear_cv_override():
    yield
    app.dependency_overrides.pop(get_cv_identity_client, None)


async def _login(client, identifier: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": "Password123!"},
    )
    assert response.status_code == 200, response.text
    return auth_headers(response.json()["access_token"])


async def _seed_exam(
    db_session,
    *,
    instructor,
    student,
    status: ExamStatus = ExamStatus.PUBLISHED,
    enrolled: bool = True,
    reference_vector: list[float] | None = None,
    model_version: str = "test-model-v1",
    corrupt_reference: bool = False,
):
    suffix = uuid4().hex[:8]
    now = datetime.now(UTC)
    course = Course(
        course_code=f"M2-{suffix}",
        name="Liveness Testing",
        department="CS",
    )
    db_session.add(course)
    await db_session.flush()
    exam = Exam(
        course_id=course.id,
        exam_code=f"EX-{suffix}",
        title="M2 Liveness Exam",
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
        if corrupt_reference:
            encrypted = b"not-a-valid-fernet-token"
        else:
            encrypted = encrypt_embedding(reference_vector)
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


async def _seed_people(user_factory, *, student_email="student@example.edu"):
    instructor = await user_factory(
        email="instructor@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    student = await user_factory(
        email=student_email,
        roles=(UserRole.STUDENT,),
        student_code="20264001",
        full_name="Liveness Student",
    )
    return instructor, student


async def _bootstrap(client, exam_id, headers):
    response = await client.post(f"/api/v1/exams/{exam_id}/sessions", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def _challenge(client, session_id, headers):
    response = await client.post(
        f"/api/v1/sessions/{session_id}/liveness-challenges", headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def _proof(
    challenge: dict,
    *,
    actions: list[str] | None = None,
    fps: float = 24.0,
    start_offset_seconds: float = 1.0,
    durations_ms: list[int] | None = None,
    completed_at: datetime | None = None,
    challenge_id: str | None = None,
) -> dict:
    issued = datetime.fromisoformat(challenge["issued_at"])
    actions = actions or list(challenge["actions"])
    durations = durations_ms or [600] * len(actions)
    cursor = issued + timedelta(seconds=start_offset_seconds)
    events = []
    for action, duration_ms in zip(actions, durations, strict=True):
        started = cursor
        completed = started + timedelta(milliseconds=duration_ms)
        events.append(
            {
                "action": action,
                "started_at": started.isoformat(),
                "completed_at": completed.isoformat(),
            }
        )
        cursor = completed + timedelta(milliseconds=500)
    last_completed = max(
        datetime.fromisoformat(event["completed_at"]) for event in events
    )
    return {
        "challenge_id": challenge_id or challenge["challenge_id"],
        "events": events,
        "fps": fps,
        "completed_at": (
            completed_at or (last_completed + timedelta(milliseconds=200))
        ).isoformat(),
    }


async def _submit(
    client,
    session_id,
    headers,
    *,
    challenge_id,
    proof,
    image: bytes | None = None,
    content_type: str = "image/png",
    filename: str = "frame.png",
):
    return await client.post(
        f"/api/v1/sessions/{session_id}/identity-verification",
        files={
            "file": (filename, image if image is not None else make_png(), content_type)
        },
        data={
            "challenge_id": str(challenge_id),
            "proof": proof if isinstance(proof, str) else json.dumps(proof),
        },
        headers=headers,
    )


async def test_bootstrap_session_create_reuse_and_rbac(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    other = await user_factory(
        email="other@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264002",
    )
    exam, _ = await _seed_exam(db_session, instructor=instructor, student=student)
    draft_exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        status=ExamStatus.DRAFT,
    )
    cancelled_exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        status=ExamStatus.CANCELLED,
    )
    headers = await _login(client, student.email)
    ins_headers = await _login(client, instructor.email)
    other_headers = await _login(client, other.email)

    anonymous = await client.post(f"/api/v1/exams/{exam.id}/sessions")
    assert anonymous.status_code == 401

    created = await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=headers)
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["exam_id"] == str(exam.id)
    assert body["student_user_id"] == str(student.id)
    assert body["status"] == "waiting"
    assert body["started_at"] is None
    assert body["ended_at"] is None
    assert body["created_at"] and body["updated_at"]

    reused = await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=headers)
    assert reused.status_code == 200
    assert reused.json()["id"] == body["id"]
    sessions = (
        (
            await db_session.execute(
                select(ExamSession).where(
                    ExamSession.exam_id == exam.id,
                    ExamSession.student_user_id == student.id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sessions) == 1
    assert sessions[0].status == SessionStatus.WAITING

    assert (
        await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=ins_headers)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=other_headers)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/exams/{uuid4()}/sessions", headers=headers)
    ).status_code == 404
    draft = await client.post(
        f"/api/v1/exams/{draft_exam.id}/sessions", headers=headers
    )
    assert draft.status_code == 409
    cancelled = await client.post(
        f"/api/v1/exams/{cancelled_exam.id}/sessions", headers=headers
    )
    assert cancelled.status_code == 409

    # A submitted/terminated session is closed and cannot be reused.
    sessions_row = sessions[0]
    sessions_row.status = SessionStatus.SUBMITTED
    await db_session.flush()
    closed = await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=headers)
    assert closed.status_code == 409


async def test_liveness_challenge_issuance_rotation_ttl_and_rbac(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    other = await user_factory(
        email="other@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264002",
    )
    exam, _ = await _seed_exam(db_session, instructor=instructor, student=student)
    headers = await _login(client, student.email)
    other_headers = await _login(client, other.email)
    ins_headers = await _login(client, instructor.email)
    session = await _bootstrap(client, exam.id, headers)

    challenged = await client.post(
        f"/api/v1/sessions/{session['id']}/liveness-challenges", headers=headers
    )
    assert challenged.status_code == 201, challenged.text
    first = challenged.json()
    assert first["exam_session_id"] == session["id"]
    assert len(first["actions"]) == 2
    assert len(set(first["actions"])) == 2
    assert set(first["actions"]) <= {action.value for action in LivenessAction}
    assert first["ttl_seconds"] == settings.LIVENESS_CHALLENGE_TTL_SECONDS
    issued = datetime.fromisoformat(first["issued_at"])
    expires = datetime.fromisoformat(first["expires_at"])
    assert (expires - issued).total_seconds() == settings.LIVENESS_CHALLENGE_TTL_SECONDS

    row = (
        await db_session.execute(
            select(LivenessChallenge).where(
                LivenessChallenge.id == first["challenge_id"]
            )
        )
    ).scalar_one()
    assert row.actions == first["actions"]
    assert row.student_user_id == student.id
    assert row.consumed_at is None
    assert row.invalidated_at is None

    # A new challenge supersedes the previous unconsumed one.
    second_response = await client.post(
        f"/api/v1/sessions/{session['id']}/liveness-challenges", headers=headers
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()
    assert second["challenge_id"] != first["challenge_id"]
    await db_session.refresh(row)
    assert row.invalidated_at is not None

    # RBAC / scoping negatives.
    assert (
        await client.post(f"/api/v1/sessions/{session['id']}/liveness-challenges")
    ).status_code == 401
    assert (
        await client.post(
            f"/api/v1/sessions/{session['id']}/liveness-challenges",
            headers=other_headers,
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/sessions/{session['id']}/liveness-challenges",
            headers=ins_headers,
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/sessions/{uuid4()}/liveness-challenges", headers=headers
        )
    ).status_code == 404

    # Closed session cannot issue challenges.
    session_row = await db_session.get(ExamSession, session["id"])
    session_row.status = SessionStatus.TERMINATED
    await db_session.flush()
    closed = await client.post(
        f"/api/v1/sessions/{session['id']}/liveness-challenges", headers=headers
    )
    assert closed.status_code == 409


@pytest.mark.parametrize(
    ("embedding", "expected_status", "expected_confidence", "cv_passed"),
    [
        (VECTOR_A, "passed", 1.0, True),
        (VECTOR_REVIEW, "needs_review", 0.5, True),
        (VECTOR_FAIL, "failed", 0.0, True),
        (None, "failed", None, False),
    ],
)
async def test_identity_verification_status_mapping_and_persistence(
    client,
    user_factory,
    db_session,
    embedding,
    expected_status,
    expected_confidence,
    cv_passed,
):
    instructor, student = await _seed_people(user_factory)
    exam, reference = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
        model_version="test-model-v1",
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)
    challenge = await _challenge(client, session["id"], headers)
    fake = FakeCvClient(
        result=LivenessVerificationResult(
            liveness_passed=cv_passed,
            reason=None if cv_passed else "action_sequence_mismatch",
            embedding=embedding,
            model_version="test-model-v1",
        )
    )
    _override_cv(fake)
    proof = _proof(challenge)

    response = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=proof,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verification_type"] == "exam_entry"
    assert body["student_user_id"] == str(student.id)
    assert body["exam_session_id"] == session["id"]
    assert body["face_reference_id"] == str(reference.id)
    assert body["status"] == expected_status
    assert body["model_version"] == "test-model-v1"
    assert body["reviewed_by"] is None
    assert body["reviewed_at"] is None
    if expected_confidence is None:
        assert body["confidence_score"] is None
    else:
        assert body["confidence_score"] == pytest.approx(expected_confidence)
    assert "embedding" not in response.text
    assert "frame" not in response.text

    # cv-identity received the validated proof, expected sequence and window.
    call = fake.calls[0]
    assert call["expected_actions"] == challenge["actions"]
    assert str(call["challenge_id"]) == challenge["challenge_id"]
    assert call["proof"]["challenge_id"] == challenge["challenge_id"]
    assert call["content_type"] == "image/png"

    # Challenge consumed; persistence + audit row contain no biometric payload.
    challenge_row = await db_session.get(LivenessChallenge, challenge["challenge_id"])
    assert challenge_row.consumed_at is not None
    row = (
        await db_session.execute(
            select(IdentityVerification).where(IdentityVerification.id == body["id"])
        )
    ).scalar_one()
    assert row.verification_type == VerificationType.EXAM_ENTRY
    assert row.status.value == expected_status
    assert row.exam_session_id == challenge_row.exam_session_id
    if expected_confidence is None:
        assert row.confidence_score is None
    else:
        assert row.confidence_score == Decimal(str(expected_confidence))

    audits = (
        (await db_session.execute(select(AuditLog).where(AuditLog.entity_id == row.id)))
        .scalars()
        .all()
    )
    assert len(audits) == 1
    assert audits[0].action == f"identity_verification_{expected_status}"
    assert audits[0].details["challenge_id"] == challenge["challenge_id"]
    assert "embedding" not in json.dumps(audits[0].details)
    assert "image" not in json.dumps(audits[0].details)

    # GET latest returns the persisted exam_entry verification row.
    latest = await client.get(
        f"/api/v1/sessions/{session['id']}/identity-verification", headers=headers
    )
    assert latest.status_code == 200, latest.text
    assert latest.json()["id"] == body["id"]
    assert latest.json()["status"] == expected_status


async def test_identity_verification_proof_validation_and_consumed_challenge(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)
    challenge = await _challenge(client, session["id"], headers)
    fake = FakeCvClient(
        result=LivenessVerificationResult(
            liveness_passed=True,
            reason=None,
            embedding=VECTOR_A,
            model_version="test-model-v1",
        )
    )
    _override_cv(fake)

    malformed = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof="{not json",
    )
    assert malformed.status_code == 422

    mismatched = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=_proof(challenge, challenge_id=str(uuid4())),
    )
    assert mismatched.status_code == 422

    naive = _proof(challenge)
    naive["events"][0]["started_at"] = "2026-12-31T12:00:00"
    invalid_schema = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=naive,
    )
    assert invalid_schema.status_code == 422

    # Validation failures never consume the challenge or call cv-identity.
    row = await db_session.get(LivenessChallenge, challenge["challenge_id"])
    await db_session.refresh(row)
    assert row.consumed_at is None
    assert fake.calls == []

    # A passing submission consumes the challenge; replay is rejected 409.
    ok = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=_proof(challenge),
    )
    assert ok.status_code == 201, ok.text
    replay = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=_proof(challenge),
    )
    assert replay.status_code == 409
    assert "consumed" in replay.json()["detail"].lower()

    # Superseded challenge is rejected 409.
    second = await _challenge(client, session["id"], headers)
    third = await _challenge(client, session["id"], headers)
    superseded = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=second["challenge_id"],
        proof=_proof(second),
    )
    assert superseded.status_code == 409
    assert "superseded" in superseded.json()["detail"].lower()

    # Foreign/unknown challenge is 404.
    unknown_id = str(uuid4())
    unknown = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=unknown_id,
        proof=_proof(third, challenge_id=unknown_id),
    )
    assert unknown.status_code == 404


async def test_identity_verification_expiry_and_cross_session_challenge(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    exam_one, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
    )
    exam_two, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=None,
    )
    headers = await _login(client, student.email)
    session_one = await _bootstrap(client, exam_one.id, headers)
    session_two = await _bootstrap(client, exam_two.id, headers)
    challenge_one = await _challenge(client, session_one["id"], headers)
    challenge_two = await _challenge(client, session_two["id"], headers)
    fake = FakeCvClient(
        result=LivenessVerificationResult(
            liveness_passed=True,
            reason=None,
            embedding=VECTOR_A,
            model_version="test-model-v1",
        )
    )
    _override_cv(fake)

    # Challenge bound to another session of the same student -> 404.
    cross = await _submit(
        client,
        session_one["id"],
        headers,
        challenge_id=challenge_two["challenge_id"],
        proof=_proof(challenge_two),
    )
    assert cross.status_code == 404
    row_two = await db_session.get(LivenessChallenge, challenge_two["challenge_id"])
    await db_session.refresh(row_two)
    assert row_two.consumed_at is None

    # Session two has no active reference -> 409, challenge stays unconsumed.
    active_reference = (
        await db_session.execute(
            select(FaceReference).where(
                FaceReference.student_user_id == student.id,
                FaceReference.is_active.is_(True),
            )
        )
    ).scalar_one()
    active_reference.is_active = False
    await db_session.flush()
    no_reference = await _submit(
        client,
        session_two["id"],
        headers,
        challenge_id=challenge_two["challenge_id"],
        proof=_proof(challenge_two),
    )
    assert no_reference.status_code == 409
    await db_session.refresh(row_two)
    assert row_two.consumed_at is None
    assert fake.calls == []
    active_reference.is_active = True
    await db_session.flush()

    # Expired challenge -> 410.
    row_one = await db_session.get(LivenessChallenge, challenge_one["challenge_id"])
    row_one.issued_at = datetime.now(UTC) - timedelta(seconds=130)
    row_one.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    await db_session.flush()
    expired = await _submit(
        client,
        session_one["id"],
        headers,
        challenge_id=challenge_one["challenge_id"],
        proof=_proof(challenge_one),
    )
    assert expired.status_code == 410
    assert expired.json()["detail"] == (
        "Liveness challenge expired; request a new challenge"
    )


async def test_identity_verification_image_validation_and_cv_errors_leave_challenge_usable(
    client, user_factory, db_session, monkeypatch
):
    instructor, student = await _seed_people(user_factory)
    exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)
    challenge = await _challenge(client, session["id"], headers)
    fake = FakeCvClient(
        result=LivenessVerificationResult(
            liveness_passed=True,
            reason=None,
            embedding=VECTOR_A,
            model_version="test-model-v1",
        )
    )
    _override_cv(fake)
    proof = _proof(challenge)

    wrong_type = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=proof,
        image=b"hello",
        content_type="text/plain",
        filename="notes.txt",
    )
    assert wrong_type.status_code == 415

    corrupt = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=proof,
        image=b"not an image",
    )
    assert corrupt.status_code == 400

    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 100)
    oversized = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=proof,
        image=make_png(),
    )
    assert oversized.status_code == 413
    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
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
        (ValueError("bad vector"), 500),
    ]
    for error, expected_status in error_cases:
        fake.error = error
        response = await _submit(
            client,
            session["id"],
            headers,
            challenge_id=challenge["challenge_id"],
            proof=proof,
        )
        assert response.status_code == expected_status, error
        if expected_status == 500:
            assert "bad vector" not in response.text
        row = await db_session.get(LivenessChallenge, challenge["challenge_id"])
        await db_session.refresh(row)
        assert row.consumed_at is None
        assert (
            await db_session.scalar(
                select(func.count()).select_from(IdentityVerification)
            )
            == 0
        )

    # Once cv-identity recovers, the same unconsumed challenge succeeds.
    fake.error = None
    recovered = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=proof,
    )
    assert recovered.status_code == 201, recovered.text
    assert recovered.json()["status"] == "passed"


async def test_identity_verification_model_mismatch_and_corrupt_reference(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
        model_version="model-a",
    )
    headers = await _login(client, student.email)
    session = await _bootstrap(client, exam.id, headers)

    # Reference version differs from cv-identity's returned model_version.
    challenge = await _challenge(client, session["id"], headers)
    _override_cv(
        FakeCvClient(
            result=LivenessVerificationResult(
                liveness_passed=True,
                reason=None,
                embedding=VECTOR_A,
                model_version="model-b",
            )
        )
    )
    mismatch = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge["challenge_id"],
        proof=_proof(challenge),
    )
    assert mismatch.status_code == 201, mismatch.text
    assert mismatch.json()["status"] == "needs_review"
    assert mismatch.json()["confidence_score"] is None
    assert mismatch.json()["model_version"] == "model-b"

    # Corrupt encrypted reference routes to needs_review with null confidence.
    reference = (
        await db_session.execute(
            select(FaceReference).where(
                FaceReference.student_user_id == student.id,
                FaceReference.is_active.is_(True),
            )
        )
    ).scalar_one()
    reference.embedding_encrypted = b"not-a-valid-fernet-token"
    await db_session.flush()
    challenge_two = await _challenge(client, session["id"], headers)
    _override_cv(
        FakeCvClient(
            result=LivenessVerificationResult(
                liveness_passed=True,
                reason=None,
                embedding=VECTOR_A,
                model_version=reference.model_version,
            )
        )
    )
    corrupt = await _submit(
        client,
        session["id"],
        headers,
        challenge_id=challenge_two["challenge_id"],
        proof=_proof(challenge_two),
    )
    assert corrupt.status_code == 201, corrupt.text
    assert corrupt.json()["status"] == "needs_review"
    assert corrupt.json()["confidence_score"] is None


async def test_identity_verification_get_scoping_and_rbac(
    client, user_factory, db_session
):
    instructor, student = await _seed_people(user_factory)
    other = await user_factory(
        email="other@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264002",
    )
    exam, _ = await _seed_exam(
        db_session,
        instructor=instructor,
        student=student,
        reference_vector=VECTOR_A,
    )
    headers = await _login(client, student.email)
    other_headers = await _login(client, other.email)
    ins_headers = await _login(client, instructor.email)
    session = await _bootstrap(client, exam.id, headers)

    assert (
        await client.get(f"/api/v1/sessions/{session['id']}/identity-verification")
    ).status_code == 401
    assert (
        await client.get(
            f"/api/v1/sessions/{session['id']}/identity-verification",
            headers=ins_headers,
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/sessions/{session['id']}/identity-verification",
            headers=other_headers,
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/sessions/{uuid4()}/identity-verification", headers=headers
        )
    ).status_code == 404
    none_yet = await client.get(
        f"/api/v1/sessions/{session['id']}/identity-verification", headers=headers
    )
    assert none_yet.status_code == 404

    # Unauthenticated POST identity-verification / challenge endpoints: 401 even
    # without multipart body (contract deny-by-default check).
    assert (
        await client.post(f"/api/v1/sessions/{session['id']}/identity-verification")
    ).status_code == 401


async def test_must_change_password_blocks_m2_endpoints(
    client, user_factory, db_session
):
    instructor = await user_factory(
        email="instructor@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    student = await user_factory(
        email="locked@example.edu",
        roles=(UserRole.STUDENT,),
        student_code="20264009",
        must_change_password=True,
    )
    exam, _ = await _seed_exam(db_session, instructor=instructor, student=student)
    headers = await _login(client, student.email)
    bootstrap = await client.post(f"/api/v1/exams/{exam.id}/sessions", headers=headers)
    assert bootstrap.status_code == 403
    assert "Password change required" in bootstrap.json()["detail"]
