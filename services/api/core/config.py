from __future__ import annotations

from cryptography.fernet import Fernet
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralised application settings loaded from infra/.env (M0-15).

    Required fields (no default) cause a ValidationError at startup
    if the variable is absent from the environment — fail fast per M0:132.
    """

    # --- Identity ---
    PROJECT_NAME: str = "Exam Integrity System API"
    API_VERSION: str = "0.3.0"

    # --- Postgres -------------------------------------------------------
    # Individual vars (used by docker-compose / Alembic in M0-18).
    POSTGRES_USER: str = "exam_user"
    POSTGRES_PASSWORD: str = "change-me-local-only"
    POSTGRES_DB: str = "exam_integrity"
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432

    # Unified asyncpg URL — REQUIRED, no default → fail fast if missing.
    DATABASE_URL: str

    # --- API ------------------------------------------------------------
    API_PORT: int = 8000

    # JWT signing secret — REQUIRED, no default → fail fast if missing.
    # Generate a safe value with: openssl rand -hex 32
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    # D45: access token 15 minutes, refresh token 1 day, rotated on every use.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1

    # Password policy (D45 — temporary password must be changed on first login).
    PASSWORD_MIN_LENGTH: int = 8
    PASSWORD_MAX_BYTES: int = 72  # bcrypt input limit

    # --- Face enrollment (M1-10) ---------------------------------------
    # Fernet key used to encrypt reference embeddings at rest.
    # Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    FACE_EMBEDDING_KEY: str
    FACE_MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024
    # Embedder implementation: "insightface" (production/lazy optional deps) or
    # "stub" (deterministic, local UI/dev only — does not detect faces).
    FACE_EMBEDDER: str = "insightface"
    # Cosine similarity thresholds for comparing a new capture with the active reference.
    FACE_MATCH_PASS_THRESHOLD: float = 0.60
    FACE_MATCH_REVIEW_THRESHOLD: float = 0.45

    # --- CORS -----------------------------------------------------------
    # Comma-separated origins, e.g. "http://localhost:5173,https://staging.example.com"
    # Use cors_origins_list property for CORSMiddleware (M0-16).
    # 5173 = Vite dev server (apps/web/client); 3000 kept for the legacy port.
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @field_validator("FACE_EMBEDDING_KEY")
    @classmethod
    def validate_face_embedding_key(cls, value: str) -> str:
        """Fail fast when the embedding encryption key is not a valid Fernet key."""
        try:
            Fernet(value.encode())
        except Exception as exc:
            raise ValueError(
                "FACE_EMBEDDING_KEY must be a valid Fernet key. Generate one with: "
                'python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from exc
        return value

    @field_validator("FACE_EMBEDDER")
    @classmethod
    def validate_face_embedder(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"insightface", "stub"}:
            raise ValueError("FACE_EMBEDDER must be 'insightface' or 'stub'")
        return normalized

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse CORS_ORIGINS string into a list for FastAPI CORSMiddleware."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # --- pydantic-settings config ---------------------------------------
    model_config = SettingsConfigDict(
        # Try multiple relative paths so the import works whether you run
        # from services/api/ or from the repo root (e.g. in CI / Docker).
        env_file=("../infra/.env", "../../infra/.env", "infra/.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",  # silently ignore unrelated vars in .env (e.g. WEB_PORT)
    )


# Singleton — import this anywhere: `from core.config import settings`
settings = Settings()
