from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from main import app
from services.face_embedding import (
    EmbedderUnavailableError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    StubFaceEmbedder,
)


def make_png(color: tuple[int, int, int] = (120, 140, 160)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def make_jpeg(color: tuple[int, int, int] = (90, 100, 110)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buffer, format="JPEG")
    return buffer.getvalue()


class FixedEmbedder:
    model_version = "test-embedder-v1"

    def __init__(self, vector: list[float]):
        self.vector = vector

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        return self.vector


class RaisingEmbedder:
    model_version = "raising-embedder-v1"

    def __init__(self, error: Exception):
        self.error = error

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        raise self.error


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def stub_client(client):
    from main import get_embedder_dependency

    app.dependency_overrides[get_embedder_dependency] = lambda: StubFaceEmbedder()
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def override_embedder():
    from main import get_embedder_dependency

    def _set(embedder):
        app.dependency_overrides[get_embedder_dependency] = lambda: embedder

    yield _set
    app.dependency_overrides.clear()


def raising_embedders():
    return {
        "no_face": (RaisingEmbedder(NoFaceDetectedError("No face detected")), 422),
        "multiple_faces": (
            RaisingEmbedder(
                MultipleFacesDetectedError(
                    "Multiple faces detected; capture exactly one person"
                )
            ),
            422,
        ),
        "unavailable": (
            RaisingEmbedder(EmbedderUnavailableError("InsightFace not installed")),
            503,
        ),
        "invalid_vector": (RaisingEmbedder(ValueError("bad vector")), 500),
    }
