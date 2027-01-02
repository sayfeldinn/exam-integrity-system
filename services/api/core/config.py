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
    API_VERSION: str = "0.5.0"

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
    # Cosine similarity thresholds for comparing a new capture with the active reference.
    FACE_MATCH_PASS_THRESHOLD: float = 0.60
    FACE_MATCH_REVIEW_THRESHOLD: float = 0.45

    # --- Decoupled cv-identity service (M2) ------------------------------
    # Internal HTTP base URL; the API never imports InsightFace/MediaPipe and
    # does not call cv-identity during startup. Local compose overrides to
    # http://cv-identity:8001 via infra/.env.
    CV_IDENTITY_URL: str = "http://localhost:8001"
    CV_IDENTITY_TIMEOUT_SECONDS: float = 10.0

    # --- Liveness challenges (M2) ----------------------------------------
    LIVENESS_CHALLENGE_TTL_SECONDS: int = 120
    # Number of randomized actions drawn without replacement per challenge.
    LIVENESS_ACTION_COUNT: int = 2

    # --- Continuous re-verification & presence events (M3) ---------------
    # Client polling interval + jitter (seconds) mirrored by the web client;
    # the API exposes no policy endpoint, these document the contract policy.
    REVERIFICATION_INTERVAL_SECONDS: int = 180
    REVERIFICATION_JITTER_SECONDS: int = 30
    # Server-enforced floor between persisted periodic verification rows.
    REVERIFICATION_COOLDOWN_SECONDS: int = 15
    # Per-session presence-event rate limit (rolling 60 s window).
    PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE: int = 30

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

    @field_validator("LIVENESS_CHALLENGE_TTL_SECONDS")
    @classmethod
    def validate_liveness_ttl(cls, value: int) -> int:
        if value < 10 or value > 900:
            raise ValueError(
                "LIVENESS_CHALLENGE_TTL_SECONDS must be between 10 and 900 seconds"
            )
        return value

    @field_validator("LIVENESS_ACTION_COUNT")
    @classmethod
    def validate_liveness_action_count(cls, value: int) -> int:
        if value < 1 or value > 3:
            raise ValueError("LIVENESS_ACTION_COUNT must be between 1 and 3")
        return value

    @field_validator("CV_IDENTITY_TIMEOUT_SECONDS")
    @classmethod
    def validate_cv_timeout(cls, value: float) -> float:
        if value <= 0 or value > 120:
            raise ValueError("CV_IDENTITY_TIMEOUT_SECONDS must be between 0 and 120")
        return value

    @field_validator("REVERIFICATION_INTERVAL_SECONDS")
    @classmethod
    def validate_reverification_interval(cls, value: int) -> int:
        if value < 30 or value > 3600:
            raise ValueError(
                "REVERIFICATION_INTERVAL_SECONDS must be between 30 and 3600 seconds"
            )
        return value

    @field_validator("REVERIFICATION_JITTER_SECONDS")
    @classmethod
    def validate_reverification_jitter(cls, value: int) -> int:
        if value < 0 or value > 300:
            raise ValueError(
                "REVERIFICATION_JITTER_SECONDS must be between 0 and 300 seconds"
            )
        return value

    @field_validator("REVERIFICATION_COOLDOWN_SECONDS")
    @classmethod
    def validate_reverification_cooldown(cls, value: int) -> int:
        if value < 0 or value > 600:
            raise ValueError(
                "REVERIFICATION_COOLDOWN_SECONDS must be between 0 and 600 seconds"
            )
        return value

    @field_validator("PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE")
    @classmethod
    def validate_presence_rate_limit(cls, value: int) -> int:
        if value < 1 or value > 300:
            raise ValueError(
                "PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE must be between 1 and 300"
            )
        return value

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
