"""Exam session lifecycle, liveness challenges, exam-entry verification and
M3 continuous re-verification / presence-event orchestration.
"""

from __future__ import annotations

import json
import math
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import conflict, forbidden, not_found
from core.config import settings
from core.crypto import EmbeddingDecryptionError, decrypt_embedding
from core.database import get_db
from core.deps import AuthenticatedUser, require_roles
from core.security import utcnow
from models.ai_event import AiEvent
from models.audit_log import AuditLog
from models.enums import (
    AiEventSource,
    AiEventType,
    ExamStatus,
    LivenessAction,
    PresenceEventType,
    SessionStatus,
    UserRole,
    VerificationStatus,
    VerificationType,
)
from models.exam import Exam
from models.exam_enrollment import ExamEnrollment
from models.exam_session import ExamSession
from models.face_reference import FaceReference
from models.identity_verification import IdentityVerification
from models.liveness_challenge import LivenessChallenge
from schemas.identity import IdentityVerificationResponse
from schemas.liveness import (
    ExamSessionResponse,
    LivenessChallengeResponse,
    LivenessProof,
    PresenceEventRequest,
    PresenceEventResponse,
)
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

router = APIRouter(tags=["liveness"])

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
CLOSED_SESSION_STATUSES = {SessionStatus.SUBMITTED, SessionStatus.TERMINATED}
COOLDOWN_WINDOW = timedelta(minutes=1)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail
    )


def _gone(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_410_GONE, detail=detail)


async def _load_owned_session(
    db: AsyncSession,
    session_id: UUID,
    current_user: AuthenticatedUser,
    *,
    lock: bool = False,
) -> ExamSession:
    stmt = select(ExamSession).where(ExamSession.id == session_id)
    if lock:
        stmt = stmt.with_for_update()
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        raise not_found("Exam session not found")
    if session.student_user_id != current_user.id:
        raise forbidden("Not authorized to access this exam session")
    return session


def _ensure_session_open(session: ExamSession) -> None:
    if session.status in CLOSED_SESSION_STATUSES:
        raise conflict("Exam session is closed")


@router.post(
    "/exams/{exam_id}/sessions",
    response_model=ExamSessionResponse,
    status_code=status.HTTP_200_OK,
)
async def bootstrap_exam_session(
    exam_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    exam = await db.get(Exam, exam_id)
    if exam is None:
        raise not_found("Exam not found")
    enrolled_in_exam = await db.scalar(
        select(ExamEnrollment.exam_id).where(
            ExamEnrollment.exam_id == exam_id,
            ExamEnrollment.student_user_id == current_user.id,
        )
    )
    if enrolled_in_exam is None:
        raise forbidden("Student is not enrolled in this exam")
    if exam.status != ExamStatus.PUBLISHED:
        raise conflict("Exam is not published")

    existing = (
        await db.execute(
            select(ExamSession).where(
                ExamSession.exam_id == exam_id,
                ExamSession.student_user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        _ensure_session_open(existing)
        return existing

    # Race-safe create: the unique constraint (exam_id, student_user_id)
    # guarantees one session per student per exam (BR-7).
    await db.execute(
        pg_insert(ExamSession)
        .values(
            id=uuid4(),
            exam_id=exam_id,
            student_user_id=current_user.id,
            status=SessionStatus.WAITING,
        )
        .on_conflict_do_nothing(index_elements=["exam_id", "student_user_id"])
    )
    await db.commit()
    session = (
        await db.execute(
            select(ExamSession).where(
                ExamSession.exam_id == exam_id,
                ExamSession.student_user_id == current_user.id,
            )
        )
    ).scalar_one()
    _ensure_session_open(session)
    return session


@router.post(
    "/sessions/{session_id}/liveness-challenges",
    response_model=LivenessChallengeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_liveness_challenge(
    session_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    _ensure_session_open(session)

    now = utcnow()
    # Any previous unconsumed challenge for the session is superseded (BR-17).
    await db.execute(
        update(LivenessChallenge)
        .where(
            LivenessChallenge.exam_session_id == session.id,
            LivenessChallenge.consumed_at.is_(None),
            LivenessChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )
    action_pool = [action.value for action in LivenessAction]
    actions = secrets.SystemRandom().sample(
        action_pool, k=min(settings.LIVENESS_ACTION_COUNT, len(action_pool))
    )
    expires_at = now + timedelta(seconds=settings.LIVENESS_CHALLENGE_TTL_SECONDS)
    challenge = LivenessChallenge(
        exam_session_id=session.id,
        student_user_id=current_user.id,
        actions=actions,
        issued_at=now,
        expires_at=expires_at,
    )
    db.add(challenge)
    await db.commit()
    await db.refresh(challenge)
    return LivenessChallengeResponse(
        challenge_id=challenge.id,
        exam_session_id=challenge.exam_session_id,
        actions=[LivenessAction(action) for action in challenge.actions],
        issued_at=challenge.issued_at,
        expires_at=challenge.expires_at,
        ttl_seconds=settings.LIVENESS_CHALLENGE_TTL_SECONDS,
    )


def _parse_liveness_proof(proof_raw: str, challenge_id: UUID) -> LivenessProof:
    try:
        payload = json.loads(proof_raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise _unprocessable("Malformed liveness proof JSON") from exc
    try:
        proof = LivenessProof.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first.get("loc", ()))
        raise _unprocessable(
            f"Invalid liveness proof ({location}): {first.get('msg', 'validation error')}"
        ) from exc
    if proof.challenge_id != challenge_id:
        raise _unprocessable("Proof challenge_id does not match challenge_id")
    return proof


def _add_audit(
    db: AsyncSession,
    *,
    actor_user_id: UUID,
    action: str,
    verification: IdentityVerification,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type="identity_verification",
            entity_id=verification.id,
            details=details,
        )
    )


@router.post(
    "/sessions/{session_id}/identity-verification",
    response_model=IdentityVerificationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_identity_verification(
    session_id: UUID,
    file: Annotated[
        UploadFile, File(description="Final liveness frame (JPEG/PNG/WEBP)")
    ],
    challenge_id: Annotated[UUID, Form(description="Challenge UUID")],
    proof: Annotated[str, Form(description="LivenessProof JSON")],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    cv_client: Annotated[CvIdentityClient, Depends(get_cv_identity_client)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    _ensure_session_open(session)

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

    parsed_proof = _parse_liveness_proof(proof, challenge_id)

    challenge = (
        await db.execute(
            select(LivenessChallenge)
            .where(LivenessChallenge.id == challenge_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if challenge is None or challenge.exam_session_id != session.id:
        raise not_found("Liveness challenge not found for this session")
    if challenge.consumed_at is not None:
        raise conflict("Liveness challenge has already been consumed")
    if challenge.invalidated_at is not None:
        raise conflict(
            "Liveness challenge has been superseded; request a new challenge"
        )
    attempt_at = utcnow()
    if attempt_at >= challenge.expires_at:
        raise _gone("Liveness challenge expired; request a new challenge")

    reference = (
        await db.execute(
            select(FaceReference).where(
                FaceReference.student_user_id == current_user.id,
                FaceReference.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if reference is None:
        raise conflict("No active face reference; enroll your face first")

    try:
        verification_result = await cv_client.verify_liveness(
            image_bytes,
            proof=parsed_proof.model_dump(mode="json"),
            expected_actions=[str(action) for action in challenge.actions],
            challenge_id=challenge.id,
            issued_at=challenge.issued_at,
            expires_at=challenge.expires_at,
            content_type=file.content_type or "image/jpeg",
            filename=file.filename or "liveness.jpg",
        )
    except (NoFaceDetectedError, MultipleFacesDetectedError) as exc:
        raise _unprocessable(str(exc)) from exc
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except EmbedderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except FaceEmbeddingError as exc:
        raise _unprocessable(str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Face verification returned an invalid embedding",
        ) from exc

    now = utcnow()
    model_version = verification_result.model_version
    if not model_version or len(model_version) > 50:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Face verification model_version is missing or too long",
        )

    challenge.consumed_at = now
    confidence: Decimal | None = None
    reason: str | None = None
    if not verification_result.liveness_passed:
        status_value = VerificationStatus.FAILED
        reason = verification_result.reason or "liveness_failed"
    else:
        if verification_result.embedding is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Face verification returned no embedding",
            )
        if reference.model_version != model_version:
            # Embeddings from different model versions are not comparable (D9).
            status_value = VerificationStatus.NEEDS_REVIEW
            confidence = None
        else:
            try:
                reference_embedding = decrypt_embedding(reference.embedding_encrypted)
                similarity = cosine_similarity(
                    verification_result.embedding, reference_embedding
                )
                similarity = max(0.0, min(1.0, similarity))
                confidence = Decimal(str(round(similarity, 4)))
                if similarity >= settings.FACE_MATCH_PASS_THRESHOLD:
                    status_value = VerificationStatus.PASSED
                elif similarity >= settings.FACE_MATCH_REVIEW_THRESHOLD:
                    status_value = VerificationStatus.NEEDS_REVIEW
                else:
                    status_value = VerificationStatus.FAILED
                reason = None
            except (EmbeddingDecryptionError, ValueError):
                status_value = VerificationStatus.NEEDS_REVIEW
                confidence = None
                reason = "reference_incomparable"

    verification = IdentityVerification(
        id=uuid4(),
        student_user_id=current_user.id,
        face_reference_id=reference.id,
        exam_session_id=session.id,
        verification_type=VerificationType.EXAM_ENTRY,
        status=status_value,
        confidence_score=confidence,
        model_version=model_version,
        verified_at=now,
    )
    db.add(verification)
    await db.flush()
    _add_audit(
        db,
        actor_user_id=current_user.id,
        action=f"identity_verification_{status_value.value}",
        verification=verification,
        details={
            "verification_type": VerificationType.EXAM_ENTRY.value,
            "exam_session_id": str(session.id),
            "challenge_id": str(challenge.id),
            "reason": reason,
        },
    )
    await db.commit()
    await db.refresh(verification)
    return verification


@router.get(
    "/sessions/{session_id}/identity-verification",
    response_model=IdentityVerificationResponse,
    status_code=status.HTTP_200_OK,
)
async def get_latest_identity_verification(
    session_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    verification_type: Annotated[
        VerificationType,
        Query(
            description=(
                "Verification type to fetch (default exam_entry; periodic for M3)"
            )
        ),
    ] = VerificationType.EXAM_ENTRY,
):
    session = await _load_owned_session(db, session_id, current_user)
    verification = (
        await db.execute(
            select(IdentityVerification)
            .where(
                IdentityVerification.exam_session_id == session.id,
                IdentityVerification.student_user_id == current_user.id,
                IdentityVerification.verification_type == verification_type,
            )
            .order_by(
                IdentityVerification.verified_at.desc(),
                IdentityVerification.created_at.desc(),
                IdentityVerification.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if verification is None:
        raise not_found("No identity verification recorded for this session")
    return verification


# --- M3 session lifecycle --------------------------------------------------


def _add_session_audit(
    db: AsyncSession,
    *,
    actor_user_id: UUID,
    action: str,
    session: ExamSession,
    previous_status: SessionStatus,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type="exam_session",
            entity_id=session.id,
            details={
                "previous_status": previous_status.value,
                "status": session.status.value,
            },
        )
    )


async def _latest_exam_entry_verification(
    db: AsyncSession, session_id: UUID, student_user_id: UUID
) -> IdentityVerification | None:
    return (
        await db.execute(
            select(IdentityVerification)
            .where(
                IdentityVerification.exam_session_id == session_id,
                IdentityVerification.student_user_id == student_user_id,
                IdentityVerification.verification_type == VerificationType.EXAM_ENTRY,
            )
            .order_by(
                IdentityVerification.verified_at.desc(),
                IdentityVerification.created_at.desc(),
                IdentityVerification.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()


@router.post(
    "/sessions/{session_id}/start",
    response_model=ExamSessionResponse,
    status_code=status.HTTP_200_OK,
)
async def start_exam_session(
    session_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    if session.status != SessionStatus.WAITING:
        raise conflict("Exam session cannot be started from its current state")
    exam = await db.get(Exam, session.exam_id)
    if exam is None:
        raise not_found("Exam not found")
    if exam.status != ExamStatus.PUBLISHED:
        raise conflict("Exam is not published")
    latest = await _latest_exam_entry_verification(db, session.id, current_user.id)
    if latest is None or latest.status != VerificationStatus.PASSED:
        raise conflict(
            "A passed exam-entry identity verification is required before starting"
        )

    now = utcnow()
    previous_status = session.status
    session.status = SessionStatus.IN_PROGRESS
    session.started_at = now
    _add_session_audit(
        db,
        actor_user_id=current_user.id,
        action="exam_session_started",
        session=session,
        previous_status=previous_status,
    )
    await db.commit()
    await db.refresh(session)
    return session


@router.post(
    "/sessions/{session_id}/submit",
    response_model=ExamSessionResponse,
    status_code=status.HTTP_200_OK,
)
async def submit_exam_session(
    session_id: UUID,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    if session.status != SessionStatus.IN_PROGRESS:
        raise conflict("Exam session cannot be submitted from its current state")

    now = utcnow()
    previous_status = session.status
    session.status = SessionStatus.SUBMITTED
    session.ended_at = now
    _add_session_audit(
        db,
        actor_user_id=current_user.id,
        action="exam_session_submitted",
        session=session,
        previous_status=previous_status,
    )
    await db.commit()
    await db.refresh(session)
    return session


# --- M3 periodic identity re-verification ----------------------------------


@router.post(
    "/sessions/{session_id}/reverification",
    response_model=IdentityVerificationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_periodic_reverification(
    session_id: UUID,
    file: Annotated[
        UploadFile, File(description="Re-verification frame (JPEG/PNG/WEBP)")
    ],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    cv_client: Annotated[CvIdentityClient, Depends(get_cv_identity_client)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    if session.status != SessionStatus.IN_PROGRESS:
        raise conflict("Exam session is not in progress")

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

    now = utcnow()
    if settings.REVERIFICATION_COOLDOWN_SECONDS > 0:
        latest_periodic = (
            await db.execute(
                select(IdentityVerification)
                .where(
                    IdentityVerification.exam_session_id == session.id,
                    IdentityVerification.student_user_id == current_user.id,
                    IdentityVerification.verification_type == VerificationType.PERIODIC,
                )
                .order_by(
                    IdentityVerification.verified_at.desc(),
                    IdentityVerification.created_at.desc(),
                    IdentityVerification.id.desc(),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest_periodic is not None:
            allowed_at = latest_periodic.verified_at + timedelta(
                seconds=settings.REVERIFICATION_COOLDOWN_SECONDS
            )
            if now < allowed_at:
                retry_after = max(1, math.ceil((allowed_at - now).total_seconds()))
                raise conflict(
                    "Re-verification cooldown active; "
                    f"retry after {retry_after} seconds"
                )

    reference = (
        await db.execute(
            select(FaceReference).where(
                FaceReference.student_user_id == current_user.id,
                FaceReference.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if reference is None:
        raise conflict("No active face reference; enroll your face first")

    try:
        embedding_result = await cv_client.extract_embedding(
            image_bytes,
            content_type=file.content_type or "image/jpeg",
            filename=file.filename or "reverification.jpg",
        )
    except (NoFaceDetectedError, MultipleFacesDetectedError) as exc:
        raise _unprocessable(str(exc)) from exc
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except EmbedderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except FaceEmbeddingError as exc:
        raise _unprocessable(str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Face verification service returned an invalid embedding",
        ) from exc

    model_version = embedding_result.model_version
    if not model_version or len(model_version) > 50:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Face verification service returned an invalid model_version",
        )

    confidence: Decimal | None = None
    reason: str | None = None
    if reference.model_version != model_version:
        status_value = VerificationStatus.NEEDS_REVIEW
        reason = "model_version_mismatch"
    else:
        try:
            reference_embedding = decrypt_embedding(reference.embedding_encrypted)
            similarity = cosine_similarity(
                embedding_result.embedding, reference_embedding
            )
            similarity = max(0.0, min(1.0, similarity))
            confidence = Decimal(str(round(similarity, 4)))
            if similarity >= settings.FACE_MATCH_PASS_THRESHOLD:
                status_value = VerificationStatus.PASSED
            elif similarity >= settings.FACE_MATCH_REVIEW_THRESHOLD:
                status_value = VerificationStatus.NEEDS_REVIEW
                reason = "below_pass_threshold"
            else:
                status_value = VerificationStatus.FAILED
                reason = "below_review_threshold"
        except (EmbeddingDecryptionError, ValueError):
            status_value = VerificationStatus.NEEDS_REVIEW
            confidence = None
            reason = "reference_incomparable"

    verification = IdentityVerification(
        id=uuid4(),
        student_user_id=current_user.id,
        face_reference_id=reference.id,
        exam_session_id=session.id,
        verification_type=VerificationType.PERIODIC,
        status=status_value,
        confidence_score=confidence,
        model_version=model_version,
        verified_at=now,
    )
    db.add(verification)
    await db.flush()
    _add_audit(
        db,
        actor_user_id=current_user.id,
        action=f"identity_verification_{status_value.value}",
        verification=verification,
        details={
            "verification_type": VerificationType.PERIODIC.value,
            "exam_session_id": str(session.id),
            "reason": reason,
        },
    )
    await db.commit()
    await db.refresh(verification)
    return verification


# --- M3 face-presence / dropout event ingestion ----------------------------


def _presence_response(event: AiEvent) -> PresenceEventResponse:
    return PresenceEventResponse.model_validate(
        {
            "id": event.id,
            "exam_session_id": event.exam_session_id,
            "source": event.source,
            "event_type": PresenceEventType(event.event_type.value),
            "confidence_score": event.confidence_score,
            "model_version": event.model_version,
            "occurred_at": event.occurred_at,
            "received_at": event.received_at,
            "idempotency_key": event.idempotency_key,
        }
    )


@router.post(
    "/sessions/{session_id}/presence-events",
    response_model=PresenceEventResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_presence_event(
    session_id: UUID,
    payload: PresenceEventRequest,
    response: Response,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles(UserRole.STUDENT))
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    session = await _load_owned_session(db, session_id, current_user, lock=True)
    if session.status != SessionStatus.IN_PROGRESS:
        raise conflict("Exam session is not in progress")

    requested_type = AiEventType(payload.event_type.value)
    existing = (
        await db.execute(
            select(AiEvent).where(AiEvent.idempotency_key == payload.idempotency_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.exam_session_id != session.id:
            raise conflict("Idempotency key was already used for another exam session")
        if (
            existing.event_type != requested_type
            or existing.occurred_at != payload.occurred_at
        ):
            raise conflict("Idempotency key was already used with a different payload")
        response.status_code = status.HTTP_200_OK
        return _presence_response(existing)

    now = utcnow()
    recent_count = await db.scalar(
        select(func.count())
        .select_from(AiEvent)
        .where(
            AiEvent.exam_session_id == session.id,
            AiEvent.source == AiEventSource.CLIENT,
            AiEvent.received_at >= now - COOLDOWN_WINDOW,
        )
    )
    if (recent_count or 0) >= settings.PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Presence event rate limit exceeded: "
                f"{settings.PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE} events per minute"
            ),
        )

    event = AiEvent(
        id=uuid4(),
        exam_session_id=session.id,
        source=AiEventSource.CLIENT,
        event_type=requested_type,
        confidence_score=None,
        model_version=None,
        occurred_at=payload.occurred_at,
        received_at=now,
        idempotency_key=payload.idempotency_key,
    )
    db.add(event)
    try:
        await db.commit()
    except Exception:
        # A concurrent request on another session may have claimed the same
        # globally unique idempotency key.
        await db.rollback()
        existing = (
            await db.execute(
                select(AiEvent).where(
                    AiEvent.idempotency_key == payload.idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.exam_session_id != session.id:
                raise conflict(
                    "Idempotency key was already used for another exam session"
                )
            if (
                existing.event_type != requested_type
                or existing.occurred_at != payload.occurred_at
            ):
                raise conflict(
                    "Idempotency key was already used with a different payload"
                )
            response.status_code = status.HTTP_200_OK
            return _presence_response(existing)
        raise
    await db.refresh(event)
    return _presence_response(event)
