from __future__ import annotations

import math

import pytest

from core.config import settings
from services.face_embedding import (
    EmbedderUnavailableError,
    InvalidImageError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    StubFaceEmbedder,
    get_embedder,
)
from tests.conftest import (
    FixedEmbedder,
    RaisingEmbedder,
    make_jpeg,
    make_png,
    raising_embedders,
)


def test_health_reports_stub_embedder_without_loading_model(client, monkeypatch):
    monkeypatch.setattr(settings, "FACE_EMBEDDER", "stub")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "embedder": "stub",
        "model_version": "stub-deterministic-v1",
    }


def test_stub_embedding_is_deterministic_512d_and_normalized(stub_client):
    png = make_png()
    first = stub_client.post(
        "/api/v1/embedding", files={"file": ("face.png", png, "image/png")}
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["model_version"] == "stub-deterministic-v1"
    assert body["dimension"] == 512
    embedding = body["embedding"]
    assert len(embedding) == 512
    assert all(math.isfinite(value) for value in embedding)
    assert math.sqrt(sum(v * v for v in embedding)) == pytest.approx(1.0, abs=1e-6)

    repeat = stub_client.post(
        "/api/v1/embedding", files={"file": ("again.png", png, "image/png")}
    )
    assert repeat.json()["embedding"] == embedding

    other = stub_client.post(
        "/api/v1/embedding",
        files={"file": ("other.jpg", make_jpeg(), "image/jpeg")},
    )
    assert other.status_code == 200
    assert other.json()["embedding"] != embedding


def test_embedding_uses_injected_embedder_and_hides_vector_details(
    client, override_embedder
):
    vector = [1.0] + [0.0] * 511
    override_embedder(FixedEmbedder(vector))
    response = client.post(
        "/api/v1/embedding",
        files={"file": ("face.png", make_png(), "image/png")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "embedding": vector,
        "model_version": "test-embedder-v1",
        "dimension": 512,
    }


def test_embedding_rejects_bad_content_type_corrupt_and_oversized(
    stub_client, monkeypatch
):
    wrong_type = stub_client.post(
        "/api/v1/embedding", files={"file": ("notes.txt", b"hello", "text/plain")}
    )
    assert wrong_type.status_code == 415

    corrupt = stub_client.post(
        "/api/v1/embedding",
        files={"file": ("bad.png", b"not really a png", "image/png")},
    )
    assert corrupt.status_code == 400

    empty = stub_client.post(
        "/api/v1/embedding", files={"file": ("empty.png", b"", "image/png")}
    )
    assert empty.status_code == 400

    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 100)
    oversized = stub_client.post(
        "/api/v1/embedding",
        files={"file": ("big.png", make_png(), "image/png")},
    )
    assert oversized.status_code == 413
    assert "maximum upload size" in oversized.json()["detail"]


def test_embedding_maps_embedder_errors(client, override_embedder):
    for name, (embedder, expected_status) in raising_embedders().items():
        override_embedder(embedder)
        response = client.post(
            "/api/v1/embedding",
            files={"file": ("face.png", make_png(), "image/png")},
        )
        assert response.status_code == expected_status, name
        if expected_status == 500:
            assert "bad vector" not in response.text


def test_embedding_rejects_invalid_embedding_vector(client, override_embedder):
    for vector in ([], [1.0, float("nan")], [1.0, float("inf")]):
        override_embedder(FixedEmbedder(vector))
        response = client.post(
            "/api/v1/embedding",
            files={"file": ("face.png", make_png(), "image/png")},
        )
        assert response.status_code == 500
        assert response.json()["detail"] == "Embedder returned an invalid embedding"


def test_insightface_embedder_is_lazy_and_unavailable_without_optional_deps(
    monkeypatch,
):
    monkeypatch.setattr(settings, "FACE_EMBEDDER", "insightface")
    embedder = get_embedder("insightface")
    assert embedder.model_version == "insightface-buffalo_l-v1"
    # No optional ML packages are installed in the default/test environment;
    # the error is raised lazily on first use, not at import/startup.
    with pytest.raises(EmbedderUnavailableError):
        embedder.extract_embedding(make_png())
    # The FastAPI layer maps that to 503.
    from fastapi.testclient import TestClient

    from main import app, get_embedder_dependency

    app.dependency_overrides[get_embedder_dependency] = lambda: RaisingEmbedder(
        EmbedderUnavailableError("InsightFace not installed")
    )
    with TestClient(app) as test_client:
        response = test_client.post(
            "/api/v1/embedding",
            files={"file": ("face.png", make_png(), "image/png")},
        )
    app.dependency_overrides.clear()
    assert response.status_code == 503


def test_stub_embedder_directly_rejects_invalid_image_and_no_face_helper():
    embedder = StubFaceEmbedder()
    with pytest.raises(InvalidImageError):
        embedder.extract_embedding(b"not an image")
    assert NoFaceDetectedError is not None


def test_embedding_repeated_and_rapid_calls_are_stateless_and_version_consistent(
    stub_client,
):
    png = make_png((120, 140, 160))
    jpeg = make_jpeg((90, 100, 110))
    health = stub_client.get("/health").json()

    first_png = stub_client.post(
        "/api/v1/embedding", files={"file": ("a.png", png, "image/png")}
    )
    assert first_png.status_code == 200
    png_vector = first_png.json()["embedding"]
    jpeg_vector = stub_client.post(
        "/api/v1/embedding", files={"file": ("b.jpg", jpeg, "image/jpeg")}
    ).json()["embedding"]
    assert png_vector != jpeg_vector

    # Rapid repeated calls alternate images; each response is computed only from
    # its own request image and reports the same model_version (no cross-request
    # state or version drift).
    for index in range(20):
        if index % 2 == 0:
            response = stub_client.post(
                "/api/v1/embedding",
                files={"file": ("again.png", png, "image/png")},
            )
            expected = png_vector
        else:
            response = stub_client.post(
                "/api/v1/embedding",
                files={"file": ("again.jpg", jpeg, "image/jpeg")},
            )
            expected = jpeg_vector
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["embedding"] == expected
        assert body["model_version"] == "stub-deterministic-v1"
        assert body["model_version"] == health["model_version"]
        assert body["dimension"] == 512


def test_embedding_error_contract_matches_api_client_substring_mapping(
    client, override_embedder
):
    # services/api/services/cv_identity.py maps 422 details by substring; keep
    # the service's no-face/multiple-face/InsightFace-unavailable messages stable.
    cases = [
        (
            RaisingEmbedder(NoFaceDetectedError("No face detected in the image")),
            422,
            "no face",
        ),
        (
            RaisingEmbedder(
                MultipleFacesDetectedError(
                    "Multiple faces detected; capture exactly one person"
                )
            ),
            422,
            "multiple faces",
        ),
        (
            RaisingEmbedder(
                EmbedderUnavailableError("InsightFace embedder is not installed")
            ),
            503,
            "insightface",
        ),
    ]
    for embedder, expected_status, expected_phrase in cases:
        override_embedder(embedder)
        response = client.post(
            "/api/v1/embedding",
            files={"file": ("face.png", make_png(), "image/png")},
        )
        assert response.status_code == expected_status
        assert expected_phrase in response.json()["detail"].lower()


def test_insightface_embedder_is_cached_and_does_not_load_model_at_startup(
    monkeypatch,
):
    from services import face_embedding

    face_embedding._build_embedder.cache_clear()
    monkeypatch.setattr(settings, "FACE_EMBEDDER", "insightface")
    first = get_embedder("insightface")
    second = get_embedder("insightface")
    assert first is second
    # Optional model/app is still unloaded until first extraction.
    assert first._app is None
    assert first._np is None
    stub_first = get_embedder("stub")
    assert stub_first is get_embedder("stub")
    face_embedding._build_embedder.cache_clear()


def test_embedding_does_not_log_image_or_embedding_vector(
    stub_client, caplog, monkeypatch
):
    import logging

    from core.config import settings

    # Lower the size cap boundary check uses settings; normal image works.
    monkeypatch.setattr(settings, "FACE_MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
    png = make_png((11, 22, 33))
    with caplog.at_level(logging.DEBUG):
        response = stub_client.post(
            "/api/v1/embedding",
            files={"file": ("private-face.png", png, "image/png")},
        )
    assert response.status_code == 200
    vector = response.json()["embedding"]
    logged = caplog.text
    assert "private-face.png" not in logged
    assert str(vector[0]) not in logged
    assert str(vector[:3]) not in logged
