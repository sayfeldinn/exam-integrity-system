from __future__ import annotations

import io
import math

import pytest
from PIL import Image
from sqlalchemy import func, select

from core.config import settings
from core.crypto import decrypt_embedding
from main import app
from models.enums import UserRole, VerificationStatus, VerificationType
from models.face_reference import FaceReference
from models.identity_verification import IdentityVerification
from models.student import Student
from services.face_embedding import (
    EmbedderUnavailableError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    StubFaceEmbedder,
    cosine_similarity,
    get_face_embedder,
    validate_embedding_vector,
)
from tests.conftest import auth_headers


def make_png(color: tuple[int, int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (48, 48), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def make_jpeg(color: tuple[int, int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (48, 48), color=color).save(buffer, format="JPEG")
    return buffer.getvalue()


class MappingEmbedder:
    """Deterministic test embedder keyed by raw image bytes."""

    model_version = "test-embedder-v1"

    def __init__(self, mapping: dict[bytes, list[float]]):
        self.mapping = mapping

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        return self.mapping[image_bytes]


class RaisingEmbedder:
    model_version = "raising-embedder-v1"

    def __init__(self, error: Exception):
        self.error = error

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        raise self.error


async def _student_headers(client, user_factory, email="face@example.edu"):
    student = await user_factory(
        email=email,
        full_name="Face Student",
        roles=(UserRole.STUDENT,),
        student_code="20263001",
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    return student, auth_headers(login.json()["access_token"])


def _override_embedder(embedder):
    app.dependency_overrides[get_face_embedder] = lambda: embedder


@pytest.fixture(autouse=True)
def clear_embedder_override():
    yield
    app.dependency_overrides.pop(get_face_embedder, None)


async def test_face_enrollment_sequence_thresholds_and_encryption_at_rest(
    client, user_factory, db_session
):
    student, headers = await _student_headers(client, user_factory)
    image_a = make_png((10, 20, 30))
    image_b = make_png((40, 50, 60))
    image_c = make_png((70, 80, 90))
    image_d = make_png((100, 110, 120))

    vector_a = [1.0, 0.0, 0.0] + [0.0] * 509
    vector_b = [0.5, math.sqrt(3) / 2, 0.0] + [0.0] * 509  # cos(A,B) = 0.5
    vector_c = [0.0, 0.0, 1.0] + [0.0] * 509  # cos(B,C) = 0.0
    vector_d = [0.0, 0.0, 0.8, 0.6] + [0.0] * 508  # cos(C,D) = 0.8
    embedder = MappingEmbedder(
        {
            image_a: vector_a,
            image_b: vector_b,
            image_c: vector_c,
            image_d: vector_d,
        }
    )
    _override_embedder(embedder)

    # First enrollment: active reference, passed, confidence is null (no baseline).
    first = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("a.png", image_a, "image/png")},
        headers=headers,
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["student_user_id"] == str(student.id)
    assert first_body["model_version"] == "test-embedder-v1"
    assert first_body["is_active"] is True
    verification = first_body["verification"]
    assert verification["verification_type"] == "enrollment"
    assert verification["status"] == "passed"
    assert verification["confidence_score"] is None
    assert verification["face_reference_id"] == first_body["id"]
    assert verification["model_version"] == "test-embedder-v1"
    assert verification["verified_at"] is not None
    assert verification["reviewed_by"] is None
    # Raw image bytes, embeddings, and base64 image payloads never appear in response.
    raw_response = first.text
    assert "embedding" not in raw_response
    assert "image" not in raw_response
    assert str(vector_a) not in raw_response

    references = (
        (
            await db_session.execute(
                select(FaceReference)
                .where(FaceReference.student_user_id == student.id)
                .order_by(FaceReference.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    assert len(references) == 1
    stored = references[0]
    assert stored.is_active is True
    assert stored.embedding_encrypted != image_a
    # The stored blob is Fernet-encrypted; decryption recovers the live embedding.
    assert image_a not in stored.embedding_encrypted
    decrypted = decrypt_embedding(stored.embedding_encrypted)
    assert len(decrypted) == 512
    assert decrypted[0] == pytest.approx(1.0)
    assert decrypted[1] == pytest.approx(0.0)
    assert b'"embedding"' not in stored.embedding_encrypted
    assert decrypt_embedding(stored.embedding_encrypted) == decrypt_embedding(
        stored.embedding_encrypted
    )

    # Enrollments database stores no raw image table/column; audit metadata only.
    verifications = (
        (await db_session.execute(select(IdentityVerification))).scalars().all()
    )
    assert len(verifications) == 1
    assert verifications[0].student_user_id == student.id
    assert verifications[0].verification_type == VerificationType.ENROLLMENT
    assert verifications[0].status == VerificationStatus.PASSED

    # Second capture: similarity 0.5 -> needs_review, previous reference deactivated.
    second = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("b.png", image_b, "image/png")},
        headers=headers,
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    second_verification = second_body["verification"]
    assert second_verification["status"] == "needs_review"
    assert second_verification["confidence_score"] == pytest.approx(0.5)
    assert second_body["id"] != first_body["id"]
    await db_session.refresh(stored)
    assert stored.is_active is False

    # Third capture: cosine 0.0 -> failed.
    third = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("c.png", image_c, "image/png")},
        headers=headers,
    )
    assert third.status_code == 201, third.text
    third_verification = third.json()["verification"]
    assert third_verification["status"] == "failed"
    assert third_verification["confidence_score"] == pytest.approx(0.0)

    # Fourth capture: cosine 0.8 -> passed, >= pass threshold 0.60.
    fourth = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("d.png", image_d, "image/png")},
        headers=headers,
    )
    assert fourth.status_code == 201, fourth.text
    fourth_verification = fourth.json()["verification"]
    assert fourth_verification["status"] == "passed"
    assert fourth_verification["confidence_score"] == pytest.approx(0.8)

    refs = (
        (
            await db_session.execute(
                select(FaceReference)
                .where(FaceReference.student_user_id == student.id)
                .order_by(FaceReference.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    assert len(refs) == 4
    assert [ref.is_active for ref in refs] == [False, False, False, True]
    active_count = await db_session.scalar(
        select(func.count())
        .select_from(FaceReference)
        .where(
            FaceReference.student_user_id == student.id,
            FaceReference.is_active.is_(True),
        )
    )
    assert active_count == 1
    verification_rows = (
        (
            await db_session.execute(
                select(IdentityVerification).order_by(
                    IdentityVerification.created_at.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(verification_rows) == 4
    assert [row.status.value for row in verification_rows] == [
        "passed",
        "needs_review",
        "failed",
        "passed",
    ]
    assert all(row.face_reference_id is not None for row in verification_rows)


async def test_face_enrollment_accepts_jpeg_and_stub_embedder(
    client, user_factory, monkeypatch
):
    _, headers = await _student_headers(client, user_factory)
    monkeypatch.setattr(settings, "FACE_EMBEDDER", "stub")
    png = make_png((5, 5, 5))
    jpeg = make_jpeg((6, 6, 6))

    first = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("face.png", png, "image/png")},
        headers=headers,
    )
    assert first.status_code == 201, first.text
    assert first.json()["model_version"] == "stub-deterministic-v1"

    # Stub is deterministic; the same image as the active reference passes with 1.0.
    repeat = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("face.png", png, "image/png")},
        headers=headers,
    )
    assert repeat.status_code == 201, repeat.text
    assert repeat.json()["verification"]["status"] == "passed"
    assert repeat.json()["verification"]["confidence_score"] == pytest.approx(1.0)

    jpeg_response = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("face.jpg", jpeg, "image/jpeg")},
        headers=headers,
    )
    assert jpeg_response.status_code == 201, jpeg_response.text
    assert StubFaceEmbedder().extract_embedding(jpeg) is not None


async def test_face_enrollment_rejects_unauthorized_wrong_role_and_missing_profile(
    client, user_factory
):
    instructor = await user_factory(
        email="instructor@example.edu", roles=(UserRole.INSTRUCTOR,)
    )
    ins_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "instructor@example.edu", "password": "Password123!"},
    )
    ins_headers = auth_headers(ins_login.json()["access_token"])
    no_profile = await user_factory(
        email="noprofile@example.edu", roles=(UserRole.STUDENT,)
    )
    np_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "noprofile@example.edu", "password": "Password123!"},
    )
    np_headers = auth_headers(np_login.json()["access_token"])
    _override_embedder(StubFaceEmbedder())
    png = make_png((1, 2, 3))

    assert (
        await client.post(
            "/api/v1/enrollment/face-reference",
            files={"file": ("f.png", png, "image/png")},
        )
    ).status_code == 401

    assert (
        await client.post(
            "/api/v1/enrollment/face-reference",
            files={"file": ("f.png", png, "image/png")},
            headers=ins_headers,
        )
    ).status_code == 403

    missing_profile = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("f.png", png, "image/png")},
        headers=np_headers,
    )
    assert missing_profile.status_code == 404
    assert instructor is not None
    assert no_profile is not None


async def test_face_enrollment_validates_content_type_size_and_image_bytes(
    client, user_factory, monkeypatch
):
    _, headers = await _student_headers(client, user_factory)
    _override_embedder(StubFaceEmbedder())

    wrong_type = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=headers,
    )
    assert wrong_type.status_code == 415

    corrupt = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("corrupt.png", b"not really a png", "image/png")},
        headers=headers,
    )
    assert corrupt.status_code == 400

    empty = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("empty.png", b"", "image/png")},
        headers=headers,
    )
    assert empty.status_code == 400

    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 1024)
    oversized = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("big.png", b"\x89PNG" + b"0" * 1025, "image/png")},
        headers=headers,
    )
    assert oversized.status_code == 413
    assert "maximum upload size" in oversized.json()["detail"]


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (NoFaceDetectedError("No face detected in the image"), 422),
        (
            MultipleFacesDetectedError(
                "Multiple faces detected; capture exactly one person"
            ),
            422,
        ),
        (EmbedderUnavailableError("Embedder not installed"), 503),
        (ValueError("bad vector"), 500),
    ],
)
async def test_face_enrollment_maps_embedder_errors(
    client, user_factory, error, expected_status
):
    _, headers = await _student_headers(client, user_factory)
    _override_embedder(RaisingEmbedder(error))
    response = await client.post(
        "/api/v1/enrollment/face-reference",
        files={"file": ("face.png", make_png((9, 9, 9)), "image/png")},
        headers=headers,
    )
    assert response.status_code == expected_status
    if expected_status == 500:
        # Internal vector details are never echoed to the client.
        assert "bad vector" not in response.text


def test_embedding_vector_and_similarity_helpers():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        cosine_similarity([1.0], [1.0, 0.0])
    with pytest.raises(ValueError):
        cosine_similarity([0.0, 0.0], [1.0, 0.0])
    with pytest.raises(ValueError):
        validate_embedding_vector([])
    with pytest.raises(ValueError):
        validate_embedding_vector([1.0, float("nan")])
    with pytest.raises(ValueError):
        validate_embedding_vector([1.0, float("inf")])
    assert validate_embedding_vector([1, 2]) == [1.0, 2.0]
    assert Student is not None
