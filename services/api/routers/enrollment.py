"""Face enrollment endpoint (M1-10; embedding delegated to cv-identity in M2-07)."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import not_found
from core.config import settings
from core.crypto import EmbeddingDecryptionError, decrypt_embedding, encrypt_embedding
from core.database import get_db
from core.deps import AuthenticatedUser, require_roles
from core.security import utcnow
from models.enums import UserRole, VerificationStatus, VerificationType
from models.face_reference import FaceReference
from models.identity_verification import IdentityVerification
from models.student import Student
from schemas.identity import FaceReferenceResponse, IdentityVerificationResponse
from services.cv_identity import CvIdentityClient, get_cv_identity_client
from services.face_embedding import (
    EmbedderUnavailableError,
    FaceEmbeddingError,
    InvalidImageError,
    MultipleFacesDetectedError,
    NoFaceDetectedError,
    cosine_similarity,
    validate_image_bytes,
)

router = APIRouter(prefix="/enrollment", tags=["enrollment"])

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}


@router.post(
    "/face-reference",
    response_model=FaceReferenceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def enroll_face_reference(
    file: Annotated[
        UploadFile, File(description="Baseline face capture (JPEG/PNG/WEBP)")
    ],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    cv_client: Annotated[CvIdentityClient, Depends(get_cv_identity_client)],
):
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

    student = await db.get(Student, current_user.id)
    if student is None:
        raise not_found("Student profile not found")

    try:
        result = await cv_client.extract_embedding(
            image_bytes,
            content_type=file.content_type or "image/jpeg",
            filename=file.filename or "face.jpg",
        )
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

    embedding = result.embedding
    model_version = result.model_version
    if not model_version or len(model_version) > 50:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedder model_version is missing or too long",
        )

    previous_result = await db.execute(
        select(FaceReference)
        .where(
            FaceReference.student_user_id == student.user_id,
            FaceReference.is_active.is_(True),
        )
        .with_for_update()
    )
    previous = previous_result.scalars().first()

    status_value = VerificationStatus.PASSED
    confidence: Decimal | None = None
    if previous is not None:
        try:
            previous_embedding = decrypt_embedding(previous.embedding_encrypted)
            similarity = cosine_similarity(embedding, previous_embedding)
            similarity = max(0.0, min(1.0, similarity))
            confidence = Decimal(str(round(similarity, 4)))
            if similarity >= settings.FACE_MATCH_PASS_THRESHOLD:
                status_value = VerificationStatus.PASSED
            elif similarity >= settings.FACE_MATCH_REVIEW_THRESHOLD:
                status_value = VerificationStatus.NEEDS_REVIEW
            else:
                status_value = VerificationStatus.FAILED
        except (EmbeddingDecryptionError, ValueError):
            # Corrupt/incomparable prior reference: route to review, never crash.
            status_value = VerificationStatus.NEEDS_REVIEW
            confidence = None

    now = utcnow()
    if previous is not None:
        previous.is_active = False
        # Free the partial unique index (BR-14) before inserting the new active row.
        await db.flush()

    new_reference = FaceReference(
        student_user_id=student.user_id,
        embedding_encrypted=encrypt_embedding(embedding),
        model_version=model_version,
        is_active=True,
        created_at=now,
    )
    db.add(new_reference)
    await db.flush()

    verification = IdentityVerification(
        student_user_id=student.user_id,
        face_reference_id=new_reference.id,
        exam_session_id=None,
        verification_type=VerificationType.ENROLLMENT,
        status=status_value,
        confidence_score=confidence,
        model_version=model_version,
        verified_at=now,
    )
    db.add(verification)
    await db.commit()
    await db.refresh(new_reference)
    await db.refresh(verification)

    return FaceReferenceResponse(
        id=new_reference.id,
        student_user_id=new_reference.student_user_id,
        model_version=new_reference.model_version,
        is_active=new_reference.is_active,
        created_at=new_reference.created_at,
        verification=IdentityVerificationResponse.model_validate(verification),
    )
