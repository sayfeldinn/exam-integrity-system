"""Face embedding extraction boundary (graduated from services/api, M2-04).

The heavy InsightFace/ONNX dependencies are optional (``[project.optional-dependencies].ml``)
and imported lazily only when ``FACE_EMBEDDER=insightface`` is selected. CI and
local development use the deterministic ``stub`` implementation (512-d,
``stub-deterministic-v1``), which intentionally does NOT detect faces.

The API never imports InsightFace/MediaPipe; this service is the single model
and ``model_version`` boundary for enrollment and exam-entry verification.
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import struct
from functools import lru_cache
from typing import Protocol, runtime_checkable

from PIL import Image, UnidentifiedImageError

from core.config import settings

INSIGHTFACE_MODEL_VERSION = "insightface-buffalo_l-v1"
STUB_MODEL_VERSION = "stub-deterministic-v1"
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class FaceEmbeddingError(Exception):
    """Base error for face embedding extraction."""


class InvalidImageError(FaceEmbeddingError):
    """Uploaded bytes are not a supported, decodable image."""


class NoFaceDetectedError(FaceEmbeddingError):
    """No face was found in the image."""


class MultipleFacesDetectedError(FaceEmbeddingError):
    """More than one face was found; exactly one is required."""


class EmbedderUnavailableError(FaceEmbeddingError):
    """Embedder implementation or its optional dependencies are unavailable."""


@runtime_checkable
class FaceEmbedder(Protocol):
    """Deterministic interface implemented by production and stub embedders."""

    model_version: str

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        """Return a finite float embedding for exactly one face."""
        ...


def validate_image_bytes(image_bytes: bytes) -> None:
    """Reject empty/corrupt/unsupported images before calling the embedder."""
    if not image_bytes:
        raise InvalidImageError("Uploaded image is empty")
    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            if image.format not in ALLOWED_IMAGE_FORMATS:
                raise InvalidImageError(
                    "Unsupported image format; use JPEG, PNG, or WEBP"
                )
            image.verify()
    except InvalidImageError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise InvalidImageError("Uploaded file is not a valid image") from exc


def validate_embedding_vector(embedding: list[float]) -> list[float]:
    if not embedding:
        raise ValueError("Embedding vector is empty")
    values = [float(value) for value in embedding]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Embedding vector contains non-finite values")
    return values


class InsightFaceEmbedder:
    """Production embedder (InsightFace buffalo_l ArcFace, 512-d).

    Optional packages are imported lazily so importing this module (or starting
    the service in stub mode) never requires insightface/onnxruntime or model
    weights. The model is loaded once per process on the first request.
    """

    model_version = INSIGHTFACE_MODEL_VERSION

    def __init__(self) -> None:
        self._app = None
        self._np = None

    def _get_app(self):
        if self._app is not None:
            return self._app
        try:
            import numpy as np
            from insightface.app import FaceAnalysis
        except ImportError as exc:  # pragma: no cover - optional dependency path
            raise EmbedderUnavailableError(
                "InsightFace embedder is not installed in this service image. "
                "Install the optional ML extra (`uv sync --extra ml`) or set "
                "FACE_EMBEDDER=stub for local development."
            ) from exc

        app = FaceAnalysis(name="buffalo_l")
        ctx_id = int(os.environ.get("INSIGHTFACE_CTX_ID", "-1"))
        app.prepare(ctx_id=ctx_id, det_size=(640, 640))
        self._np = np
        self._app = app
        return app

    def extract_embedding(self, image_bytes: bytes) -> list[float]:  # pragma: no cover
        validate_image_bytes(image_bytes)
        app = self._get_app()
        try:
            with Image.open(io.BytesIO(image_bytes)) as image:
                rgb = image.convert("RGB")
                frame = self._np.asarray(rgb)[:, :, ::-1].copy()
        except Exception as exc:
            raise InvalidImageError("Uploaded file could not be decoded") from exc
        faces = app.get(frame)
        if len(faces) == 0:
            raise NoFaceDetectedError("No face detected in the image")
        if len(faces) > 1:
            raise MultipleFacesDetectedError(
                "Multiple faces detected; capture exactly one person"
            )
        return validate_embedding_vector(faces[0].embedding.tolist())


class StubFaceEmbedder:
    """Deterministic local-dev embedder (no face detection, never for production).

    The algorithm is kept byte-for-byte compatible with the M1 API stub so local
    M1 face references remain comparable after the cv-identity graduation.
    """

    model_version = STUB_MODEL_VERSION
    dimension = 512

    def extract_embedding(self, image_bytes: bytes) -> list[float]:
        validate_image_bytes(image_bytes)
        blocks: list[bytes] = []
        counter = 0
        while len(blocks) * 32 < self.dimension * 4:
            digest = hashlib.sha256(
                b"exam-integrity-stub-embedder-v1:"
                + counter.to_bytes(4, "big")
                + image_bytes
            ).digest()
            blocks.append(digest)
            counter += 1
        raw = b"".join(blocks)
        values = [
            (struct.unpack(">I", raw[i : i + 4])[0] / 0xFFFFFFFF) * 2.0 - 1.0
            for i in range(0, self.dimension * 4, 4)
        ]
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]


@lru_cache(maxsize=2)
def _build_embedder(mode: str) -> FaceEmbedder:
    if mode == "stub":
        return StubFaceEmbedder()
    return InsightFaceEmbedder()


def get_embedder(mode: str | None = None) -> FaceEmbedder:
    """Return the configured embedder (lazy, cached per mode)."""
    selected = (mode or settings.FACE_EMBEDDER).strip().lower()
    if selected not in {"insightface", "stub"}:
        raise ValueError("FACE_EMBEDDER must be 'insightface' or 'stub'")
    return _build_embedder(selected)
