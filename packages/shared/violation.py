"""Shared enums mirroring services/api/models/enums.py.

Canonical Python-side contract definitions. API schemas and frontend TypeScript
types (packages/shared/types/*.ts) should stay in sync with these values.
"""

from enum import Enum


class UserRole(str, Enum):
    STUDENT = "student"
    INSTRUCTOR = "instructor"
    PROCTOR = "proctor"


class SessionStatus(str, Enum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    TERMINATED = "terminated"


class ConnectionEventType(str, Enum):
    NETWORK_LOSS = "network_loss"
    CLIENT_CLOSED = "client_closed"


class ViolationType(str, Enum):
    """Violation classification values from the legacy v0 enum, kept for API labels."""

    PHONE = "phone"
    PERSON = "person"
    FACE_LOSS = "face_loss"
    HEAD_TURN = "head_turn"
    VOICE = "voice"
    NOISE = "noise"
    SCREEN_LEAVE = "screen_leave"


class ExamStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CANCELLED = "cancelled"


class AiEventSource(str, Enum):
    VISION = "vision"
    AUDIO = "audio"
    CLIENT = "client"


class AiEventType(str, Enum):
    PHONE_DETECTED = "phone_detected"
    MULTIPLE_FACES = "multiple_faces"
    FACE_ABSENT = "face_absent"
    HEAD_TURN = "head_turn"
    VOICE_DETECTED = "voice_detected"
    TAB_SWITCH = "tab_switch"


class ViolationStatus(str, Enum):
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"


class NotificationType(str, Enum):
    EXAM_UPCOMING = "exam_upcoming"
    VIOLATION_DETECTED = "violation_detected"
    EXAM_PUBLISHED = "exam_published"
    GENERAL = "general"


class RiskBand(str, Enum):
    NORMAL = "normal"
    REVIEW = "review"
    HIGH = "high"


class PresenceEventType(str, Enum):
    FACE_ABSENT = "face_absent"
    MULTIPLE_FACES = "multiple_faces"


class VerificationType(str, Enum):
    ENROLLMENT = "enrollment"
    EXAM_ENTRY = "exam_entry"
    PERIODIC = "periodic"


class VerificationStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


class LivenessAction(str, Enum):
    BLINK_TWICE = "blink_twice"
    TURN_HEAD_LEFT = "turn_head_left"
    TURN_HEAD_RIGHT = "turn_head_right"


VIOLATION_TYPE_LABELS: dict[ViolationType, str] = {
    ViolationType.PHONE: "Phone detected",
    ViolationType.PERSON: "Unauthorized person",
    ViolationType.FACE_LOSS: "Face not visible",
    ViolationType.HEAD_TURN: "Head turned away",
    ViolationType.VOICE: "Voice detected",
    ViolationType.NOISE: "Background noise",
    ViolationType.SCREEN_LEAVE: "Screen focus lost",
}
