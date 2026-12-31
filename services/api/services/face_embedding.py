"""Face embedding extraction boundary for enrollment (M1-10).

The heavy InsightFace/ONNX dependencies are intentionally NOT installed in
the default ``services/api`` image. ``InsightFaceEmbedder`` lazy-imports them
only when selected, keeping the API image lean and CI free of model downloads.
Use ``FACE_EMBEDDER=stub`` for local UI smoke tests without model weights.
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import struct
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
    """More than one face was found; enrollment requires exactly one."""


class EmbedderUnavailableError(FaceEmbeddingError):
    """Embedder implementation or its optional dependencies are unavailable."""


@runtime_checkable
class FaceEmbedder(Protocol):
    """Deterministic interface implemented by production and test embedders."""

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


def cosine_similarity(left: list[float], right: list[float]) -> float:
    """Cosine similarity in [-1, 1]; vectors of different lengths are invalid."""
    if len(left) != len(right):
        raise ValueError("Embeddings have different dimensions and are not comparable")
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        raise ValueError("Embedding vector has zero norm")
    return dot / (left_norm * right_norm)


class InsightFaceEmbedder:
    """Production embedder (InsightFace buffalo_l ArcFace, 512-d).

    The optional packages are imported lazily so importing the API or running
    tests never downloads models or requires insightface/onnxruntime.
    """

    model_version = INSIGHTFACE_MODEL_VERSION

    def __init__(self) -> None:
        self._app = None

    def _get_app(self):
        if self._app is not None:
            return self._app
        try:
            import numpy as np
            from insightface.app import FaceAnalysis
        except ImportError as exc:  # pragma: no cover - optional dependency path
            raise EmbedderUnavailableError(
                "InsightFace embedder is not installed in this API image. "
                "Install the documented optional face dependencies or set "
                "FACE_EMBEDDER=stub for local UI development."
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
    """Deterministic local-dev embedder (no face detection, never for production)."""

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
        # Map unsigned 32-bit integers to [-1, 1] so values are always finite
        # (interpreting arbitrary bytes as float32 can yield NaN/Inf).
        values = [
            (struct.unpack(">I", raw[i : i + 4])[0] / 0xFFFFFFFF) * 2.0 - 1.0
            for i in range(0, self.dimension * 4, 4)
        ]
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]


def get_face_embedder() -> FaceEmbedder:
    """FastAPI dependency returning the configured embedder implementation."""
    if settings.FACE_EMBEDDER == "stub":
        return StubFaceEmbedder()
    return InsightFaceEmbedder()
