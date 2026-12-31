"""Application-level encryption for reference face embeddings (M1-10)."""

from __future__ import annotations

import json

from cryptography.fernet import Fernet, InvalidToken

from core.config import settings


class EmbeddingDecryptionError(Exception):
    """Raised when a stored embedding cannot be decrypted."""


def encrypt_embedding(embedding: list[float]) -> bytes:
    """Encrypt an embedding vector as JSON using FACE_EMBEDDING_KEY."""
    payload = json.dumps(embedding, separators=(",", ":")).encode("utf-8")
    return Fernet(settings.FACE_EMBEDDING_KEY.encode()).encrypt(payload)


def decrypt_embedding(token: bytes) -> list[float]:
    """Decrypt a stored embedding back into a float list."""
    try:
        raw = Fernet(settings.FACE_EMBEDDING_KEY.encode()).decrypt(token)
        values = json.loads(raw.decode("utf-8"))
    except (InvalidToken, ValueError, TypeError) as exc:
        raise EmbeddingDecryptionError("Could not decrypt stored embedding") from exc
    if not isinstance(values, list) or not values:
        raise EmbeddingDecryptionError("Stored embedding is not a valid vector")
    return [float(v) for v in values]
