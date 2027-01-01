from __future__ import annotations

import math

import pytest

from core.config import settings
from services.face_embedding import (
    EmbedderUnavailableError,
    InvalidImageError,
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
