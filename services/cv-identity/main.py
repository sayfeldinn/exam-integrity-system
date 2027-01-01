"""CV Identity service — face embeddings + liveness proof validation (M2-03/M2-04).

Decoupled from ``services/api``: the API owns database/orchestration and never
imports InsightFace/MediaPipe. This service validates uploaded final frames in
memory, validates compact liveness proofs, and returns embeddings. It never
persists or logs images, embeddings, or landmark data.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from core.config import settings
from schemas import (
    EmbeddingResponse,
    HealthResponse,
    LivenessProof,
    LivenessVerifyResponse,
)
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbedder,
    FaceEmbeddingError,
    InvalidImageError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    get_embedder,
    validate_embedding_vector,
    validate_image_bytes,
)
from services.liveness import validate_liveness_proof

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

app = FastAPI(title=settings.PROJECT_NAME, version=settings.API_VERSION)


def get_embedder_dependency() -> FaceEmbedder:
    """FastAPI dependency returning the configured (cached) embedder."""
    return get_embedder(settings.FACE_EMBEDDER)


def _validated_model_version(embedder: FaceEmbedder) -> str:
    model_version = str(embedder.model_version)
    if not model_version or len(model_version) > 50:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedder model_version is missing or too long",
        )
    return model_version


async def _read_validated_image(file: UploadFile) -> bytes:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image content type; use JPEG, PNG, or WEBP",
        )
    image_bytes = await file.read(settings.FACE_MAX_UPLOAD_BYTES + 1)
    if len(image_bytes) > settings.FACE_MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                "Image exceeds the maximum upload size of "
                f"{settings.FACE_MAX_UPLOAD_BYTES} bytes"
            ),
        )
    try:
        validate_image_bytes(image_bytes)
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return image_bytes


async def _extract_embedding(embedder: FaceEmbedder, image_bytes: bytes) -> list[float]:
    try:
        raw_embedding = await run_in_threadpool(embedder.extract_embedding, image_bytes)
        return validate_embedding_vector(raw_embedding)
    except (NoFaceDetectedError, MultipleFacesDetectedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except EmbedderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except FaceEmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except ValueError as exc:
        # Never echo the vector itself in logs or responses.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedder returned an invalid embedding",
        ) from exc


def _parse_json(raw: str, field_name: str) -> Any:
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} must be valid JSON",
        ) from exc


def _parse_datetime(raw: str, field_name: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} must be an ISO-8601 datetime",
        ) from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} must include a timezone offset",
        )
    return value


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    embedder = get_embedder(settings.FACE_EMBEDDER)
    return HealthResponse(
        embedder=settings.FACE_EMBEDDER,
        model_version=str(embedder.model_version),
    )


@app.post(
    "/api/v1/embedding",
    response_model=EmbeddingResponse,
    status_code=status.HTTP_200_OK,
)
async def extract_embedding(
    file: Annotated[UploadFile, File(description="Face image (JPEG/PNG/WEBP)")],
    embedder: Annotated[FaceEmbedder, Depends(get_embedder_dependency)],
) -> EmbeddingResponse:
    image_bytes = await _read_validated_image(file)
    vector = await _extract_embedding(embedder, image_bytes)
    model_version = _validated_model_version(embedder)
    return EmbeddingResponse(
        embedding=vector, model_version=model_version, dimension=len(vector)
    )


@app.post(
    "/api/v1/liveness/verify",
    response_model=LivenessVerifyResponse,
    status_code=status.HTTP_200_OK,
)
async def verify_liveness(
    file: Annotated[UploadFile, File(description="Final frame (JPEG/PNG/WEBP)")],
    proof: Annotated[str, Form(description="LivenessProof JSON")],
    expected_actions: Annotated[str, Form(description="Issued action sequence JSON")],
    challenge_id: Annotated[str, Form(description="Challenge UUID")],
    issued_at: Annotated[str, Form(description="Challenge issued_at ISO-8601")],
    expires_at: Annotated[str, Form(description="Challenge expires_at ISO-8601")],
    embedder: Annotated[FaceEmbedder, Depends(get_embedder_dependency)],
) -> LivenessVerifyResponse:
    image_bytes = await _read_validated_image(file)
    model_version = _validated_model_version(embedder)

    try:
        parsed_challenge_id = UUID(challenge_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="challenge_id must be a valid UUID",
        ) from exc
    parsed_issued_at = _parse_datetime(issued_at, "issued_at")
    parsed_expires_at = _parse_datetime(expires_at, "expires_at")
    if parsed_expires_at <= parsed_issued_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expires_at must be after issued_at",
        )

    actions_raw = _parse_json(expected_actions, "expected_actions")
    if not isinstance(actions_raw, list) or not actions_raw:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_actions must be a non-empty JSON array",
        )
    proof_raw = _parse_json(proof, "proof")
    try:
        parsed_proof = LivenessProof.model_validate(proof_raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first.get("loc", ()))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid proof ({location}): {first.get('msg', 'validation error')}",
        ) from exc

    passed, reason = validate_liveness_proof(
        parsed_proof,
        expected_actions=[str(action) for action in actions_raw],
        challenge_id=parsed_challenge_id,
        issued_at=parsed_issued_at,
        expires_at=parsed_expires_at,
        now=datetime.now(UTC),
    )
    if not passed:
        return LivenessVerifyResponse(
            liveness_passed=False,
            reason=reason,
            embedding=None,
            model_version=model_version,
        )

    vector = await _extract_embedding(embedder, image_bytes)
    return LivenessVerifyResponse(
        liveness_passed=True,
        reason=None,
        embedding=vector,
        model_version=model_version,
    )
