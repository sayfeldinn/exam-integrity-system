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