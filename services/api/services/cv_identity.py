"""HTTP client for the decoupled ``services/cv-identity`` service (M2-06/M2-07).

The API owns database/orchestration only; it never imports InsightFace or
MediaPipe. Every model call goes through this client with explicit timeouts
and maps transport/5xx failures to ``EmbedderUnavailableError`` (HTTP 503).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import httpx

from core.config import settings
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbeddingError,
    InvalidImageError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    validate_embedding_vector,
)


@dataclass(frozen=True)
class EmbeddingResult:
    embedding: list[float]
    model_version: str


@dataclass(frozen=True)
class LivenessVerificationResult:
    liveness_passed: bool
    reason: str | None
    embedding: list[float] | None
    model_version: str


class CvIdentityClient:
    """Async HTTP client for cv-identity with shared keep-alive connection."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or settings.CV_IDENTITY_URL).rstrip("/")
        self.timeout = (
            timeout if timeout is not None else settings.CV_IDENTITY_TIMEOUT_SECONDS
        )
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout),
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _detail(response: httpx.Response) -> str:
        try:
            payload = response.json()
            detail = payload.get("detail") if isinstance(payload, dict) else None
            if isinstance(detail, str) and detail:
                return detail
        except ValueError:
            pass
        return f"cv-identity returned HTTP {response.status_code}"

    def _raise_for_response(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail = self._detail(response)
        status = response.status_code
        if status == 400:
            raise InvalidImageError(detail)
        if status == 413:
            raise InvalidImageError(detail)
        if status == 415:
            raise InvalidImageError(detail)
        if status == 422:
            if "multiple faces" in detail.lower():
                raise MultipleFacesDetectedError(detail)
            if "no face" in detail.lower():
                raise NoFaceDetectedError(detail)
            raise FaceEmbeddingError(detail)
        if status == 503:
            raise EmbedderUnavailableError(detail)
        if status >= 500:
            raise EmbedderUnavailableError(
                "Face verification service is temporarily unavailable; try again later"
            )
        raise FaceEmbeddingError(detail)

    async def _post_multipart(
        self,
        path: str,
        *,
        image_bytes: bytes,
        content_type: str,
        filename: str,
        data: dict[str, str] | None = None,
    ) -> dict:
        files = {"file": (filename, image_bytes, content_type)}
        try:
            response = await self._get_client().post(path, files=files, data=data)
        except httpx.TimeoutException as exc:
            raise EmbedderUnavailableError(
                "Face verification service timed out; try again later"
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbedderUnavailableError(
                "Face verification service is temporarily unavailable; try again later"
            ) from exc
        self._raise_for_response(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid response"
            ) from exc
        if not isinstance(payload, dict):
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid response"
            )
        return payload

    @staticmethod
    def _model_version(payload: dict) -> str:
        model_version = payload.get("model_version")
        if not isinstance(model_version, str) or not model_version:
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid model_version"
            )
        if len(model_version) > 50:
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid model_version"
            )
        return model_version

    async def extract_embedding(
        self,
        image_bytes: bytes,
        *,
        content_type: str = "image/jpeg",
        filename: str = "face.jpg",
    ) -> EmbeddingResult:
        payload = await self._post_multipart(
            "/api/v1/embedding",
            image_bytes=image_bytes,
            content_type=content_type,
            filename=filename,
        )
        model_version = self._model_version(payload)
        raw_embedding = payload.get("embedding")
        if not isinstance(raw_embedding, list):
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid embedding"
            )
        embedding = validate_embedding_vector(raw_embedding)
        return EmbeddingResult(embedding=embedding, model_version=model_version)

    async def verify_liveness(
        self,
        image_bytes: bytes,
        *,
        proof: dict,
        expected_actions: list[str],
        challenge_id: UUID,
        issued_at: datetime,
        expires_at: datetime,
        content_type: str = "image/jpeg",
        filename: str = "liveness.jpg",
    ) -> LivenessVerificationResult:
        data = {
            "proof": json.dumps(proof),
            "expected_actions": json.dumps(expected_actions),
            "challenge_id": str(challenge_id),
            "issued_at": issued_at.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
        payload = await self._post_multipart(
            "/api/v1/liveness/verify",
            image_bytes=image_bytes,
            content_type=content_type,
            filename=filename,
            data=data,
        )
        model_version = self._model_version(payload)
        liveness_passed = payload.get("liveness_passed")
        if not isinstance(liveness_passed, bool):
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid liveness response"
            )
        reason = payload.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid liveness response"
            )
        if not liveness_passed:
            return LivenessVerificationResult(
                liveness_passed=False,
                reason=reason,
                embedding=None,
                model_version=model_version,
            )
        raw_embedding = payload.get("embedding")
        if not isinstance(raw_embedding, list):
            raise EmbedderUnavailableError(
                "Face verification service returned an invalid embedding"
            )
        embedding = validate_embedding_vector(raw_embedding)
        return LivenessVerificationResult(
            liveness_passed=True,
            reason=None,
            embedding=embedding,
            model_version=model_version,
        )


_default_client: CvIdentityClient | None = None


def get_cv_identity_client() -> CvIdentityClient:
    """FastAPI dependency returning the shared cv-identity client."""
    global _default_client
    if _default_client is None:
        _default_client = CvIdentityClient()
    return _default_client


async def close_cv_identity_client() -> None:
    global _default_client
    if _default_client is not None:
        await _default_client.aclose()
        _default_client = None
