from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """CV Identity service settings.

    No required variables: the service can start in stub mode without a
    database or secrets. ``infra/.env`` is shared with the API/compose stack
    for local development (``FACE_EMBEDDER=stub``).
    """

    PROJECT_NAME: str = "Exam Integrity CV Identity Service"
    API_VERSION: str = "0.1.0"

    CV_IDENTITY_PORT: int = 8001

    # "insightface" (production, lazy optional deps) or "stub" (deterministic,
    # local/CI only — does not detect faces and must not be used in production).
    FACE_EMBEDDER: str = "insightface"
    FACE_MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024

    @field_validator("FACE_EMBEDDER")
    @classmethod
    def validate_face_embedder(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"insightface", "stub"}:
            raise ValueError("FACE_EMBEDDER must be 'insightface' or 'stub'")
        return normalized

    @field_validator("FACE_MAX_UPLOAD_BYTES")
    @classmethod
    def validate_max_upload(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("FACE_MAX_UPLOAD_BYTES must be positive")
        return value

    model_config = SettingsConfigDict(
        env_file=("../infra/.env", "../../infra/.env", "infra/.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
