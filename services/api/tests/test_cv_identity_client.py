from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from services.cv_identity import (
    CvIdentityClient,
    close_cv_identity_client,
    get_cv_identity_client,
)
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbeddingError,
    InvalidImageError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
)


def make_client(handler) -> CvIdentityClient:
    return CvIdentityClient(
        base_url="http://cv-identity.test",
        timeout=2.0,
        transport=httpx.MockTransport(handler),
    )


async def test_extract_embedding_success_and_multipart_forwarding():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["content_type"] = request.headers["content-type"]
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "embedding": [1.0, 0.0],
                "model_version": "insightface-buffalo_l-v1",
                "dimension": 2,
            },
        )

    client = make_client(handler)
    result = await client.extract_embedding(
        b"fake-jpeg-bytes", content_type="image/jpeg", filename="face.jpg"
    )
    assert result.embedding == [1.0, 0.0]
    assert result.model_version == "insightface-buffalo_l-v1"
    assert seen["path"] == "/api/v1/embedding"
    assert seen["content_type"].startswith("multipart/form-data; boundary=")
    assert b'filename="face.jpg"' in seen["body"]
    assert b"Content-Type: image/jpeg" in seen["body"]
    assert b"fake-jpeg-bytes" in seen["body"]
    await client.aclose()


async def test_verify_liveness_success_and_failure_payloads():
    cid = uuid4()
    issued = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
    expires = issued + timedelta(seconds=120)
    proof = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": "blink_twice",
                "started_at": issued.isoformat(),
                "completed_at": (issued + timedelta(seconds=1)).isoformat(),
            }
        ],
        "fps": 24.0,
        "completed_at": (issued + timedelta(seconds=2)).isoformat(),
    }
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "liveness_passed": True,
                "reason": None,
                "embedding": [0.0, 1.0],
                "model_version": "stub-deterministic-v1",
            },
        )

    client = make_client(handler)
    result = await client.verify_liveness(
        b"frame-bytes",
        proof=proof,
        expected_actions=["blink_twice"],
        challenge_id=cid,
        issued_at=issued,
        expires_at=expires,
    )
    assert result.liveness_passed is True
    assert result.reason is None
    assert result.embedding == [0.0, 1.0]
    assert result.model_version == "stub-deterministic-v1"
    assert seen["path"] == "/api/v1/liveness/verify"
    assert b'name="expected_actions"' in seen["body"]
    assert b'["blink_twice"]' in seen["body"]
    assert b'name="challenge_id"' in seen["body"]
    assert str(cid).encode() in seen["body"]
    assert b'name="proof"' in seen["body"]
    await client.aclose()

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "liveness_passed": False,
                "reason": "action_sequence_mismatch",
                "embedding": None,
                "model_version": "stub-deterministic-v1",
            },
        )

    client = make_client(fail_handler)
    failed = await client.verify_liveness(
        b"frame-bytes",
        proof=proof,
        expected_actions=["blink_twice"],
        challenge_id=cid,
        issued_at=issued,
        expires_at=expires,
    )
    assert failed.liveness_passed is False
    assert failed.reason == "action_sequence_mismatch"
    assert failed.embedding is None
    await client.aclose()


@pytest.mark.parametrize(
    ("status_code", "payload", "exception"),
    [
        (400, {"detail": "Uploaded file is not a valid image"}, InvalidImageError),
        (413, {"detail": "Image exceeds max"}, InvalidImageError),
        (415, {"detail": "Unsupported image content type"}, InvalidImageError),
        (
            422,
            {"detail": "No face detected in the image"},
            NoFaceDetectedError,
        ),
        (
            422,
            {"detail": "Multiple faces detected; capture exactly one person"},
            MultipleFacesDetectedError,
        ),
        (422, {"detail": "Invalid proof (fps)"}, FaceEmbeddingError),
        (
            503,
            {"detail": "InsightFace embedder is not installed"},
            EmbedderUnavailableError,
        ),
        (500, {"detail": "internal"}, EmbedderUnavailableError),
        (418, {"detail": "teapot"}, FaceEmbeddingError),
    ],
)
async def test_client_error_mapping(status_code, payload, exception):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    client = make_client(handler)
    with pytest.raises(exception):
        await client.extract_embedding(b"bytes")
    await client.aclose()


async def test_client_maps_timeout_network_and_bad_payloads():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = make_client(timeout_handler)
    with pytest.raises(EmbedderUnavailableError, match="timed out"):
        await client.extract_embedding(b"bytes")
    await client.aclose()

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = make_client(connect_handler)
    with pytest.raises(EmbedderUnavailableError, match="unavailable"):
        await client.extract_embedding(b"bytes")
    await client.aclose()

    for response in (
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json=["not", "a", "dict"]),
        httpx.Response(200, json={"embedding": [1.0]}),
        httpx.Response(200, json={"embedding": [1.0], "model_version": "x" * 51}),
        httpx.Response(
            200,
            json={
                "liveness_passed": "yes",
                "model_version": "stub-deterministic-v1",
            },
        ),
    ):

        def handler(request: httpx.Request, response=response) -> httpx.Response:
            return response

        client = make_client(handler)
        cid = uuid4()
        issued = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
        with pytest.raises((EmbedderUnavailableError, ValueError)):
            await client.verify_liveness(
                b"bytes",
                proof={},
                expected_actions=["blink_twice"],
                challenge_id=cid,
                issued_at=issued,
                expires_at=issued + timedelta(seconds=120),
            )
        await client.aclose()


async def test_client_rejects_invalid_embedding_vector_and_missing_fields():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "liveness_passed": True,
                "reason": None,
                "embedding": [],
                "model_version": "stub-deterministic-v1",
            },
        )

    client = make_client(handler)
    cid = uuid4()
    issued = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        await client.verify_liveness(
            b"bytes",
            proof={},
            expected_actions=["blink_twice"],
            challenge_id=cid,
            issued_at=issued,
            expires_at=issued + timedelta(seconds=120),
        )
    await client.aclose()

    def missing_model_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"liveness_passed": True, "embedding": [1.0]})

    client = make_client(missing_model_handler)
    with pytest.raises(EmbedderUnavailableError):
        await client.verify_liveness(
            b"bytes",
            proof={},
            expected_actions=["blink_twice"],
            challenge_id=cid,
            issued_at=issued,
            expires_at=issued + timedelta(seconds=120),
        )
    await client.aclose()


async def test_client_sends_valid_json_in_multipart_fields():
    cid = uuid4()
    issued = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
    expires = issued + timedelta(seconds=120)
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "liveness_passed": False,
                "reason": "fps_out_of_range",
                "embedding": None,
                "model_version": "stub-deterministic-v1",
            },
        )

    client = make_client(handler)
    result = await client.verify_liveness(
        b"bytes",
        proof={"challenge_id": str(cid), "events": []},
        expected_actions=["blink_twice", "turn_head_right"],
        challenge_id=cid,
        issued_at=issued,
        expires_at=expires,
    )
    assert result.liveness_passed is False
    body = seen["body"].decode("utf-8", errors="replace")
    assert "turn_head_right" in body
    assert json.dumps(issued.isoformat()) in body or issued.isoformat() in body
    await client.aclose()


async def test_default_client_singleton_and_close(monkeypatch):
    first = get_cv_identity_client()
    second = get_cv_identity_client()
    assert first is second
    assert first.base_url.startswith("http://")
    await close_cv_identity_client()
    third = get_cv_identity_client()
    assert third is not first
    await close_cv_identity_client()
