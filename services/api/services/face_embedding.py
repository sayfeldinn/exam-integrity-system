"""Image/embedding validation helpers shared by enrollment and liveness (M2).

The face-embedding model itself lives in the decoupled ``services/cv-identity``
service; the API never imports InsightFace/MediaPipe. This module keeps only
pure validation/similarity helpers and error types mapped from cv-identity
HTTP responses by ``services/cv_identity.py``.
"""

from __future__ import annotations

import io
import math

from PIL import Image, UnidentifiedImageError

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class FaceEmbeddingError(Exception):
    """Base error for face embedding/verification operations."""


class InvalidImageError(FaceEmbeddingError):
    """Uploaded bytes are not a supported, decodable image."""


class NoFaceDetectedError(FaceEmbeddingError):
    """No face was found in the image."""


class MultipleFacesDetectedError(FaceEmbeddingError):
    """More than one face was found; exactly one is required."""


class EmbedderUnavailableError(FaceEmbeddingError):
    """cv-identity or its optional InsightFace dependencies are unavailable."""


def validate_image_bytes(image_bytes: bytes) -> None:
    """Reject empty/corrupt/unsupported images before calling cv-identity."""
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
