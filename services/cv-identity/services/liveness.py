"""Server-side liveness proof validation (M2-04).

Validates the compact proof emitted by the browser MediaPipe Face Landmarker
loop: exact action order, per-action duration bounds, FPS sanity, and that all
timestamps fall inside the issued challenge window with bounded gaps. It never
stores or logs frames, landmarks, or embeddings.

Thresholds mirror ``research/liveness/prototype.py`` / README.md.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from schemas import LivenessProof

# --- Thresholds (mirrored in research/liveness/ and the web client) ---------
MIN_FPS = 10.0
MAX_FPS = 120.0
CLOCK_SKEW = timedelta(seconds=2)
MAX_GAP_BETWEEN_ACTIONS = timedelta(seconds=15)
MAX_TOTAL_SPAN = timedelta(seconds=45)

ACTION_MIN_MS: dict[str, int] = {
    "blink_twice": 250,
    "turn_head_left": 400,
    "turn_head_right": 400,
}
ACTION_MAX_MS: dict[str, int] = {
    "blink_twice": 6000,
    "turn_head_left": 8000,
    "turn_head_right": 8000,
}


def _ms(delta: timedelta) -> float:
    return delta.total_seconds() * 1000.0


def validate_liveness_proof(
    proof: LivenessProof,
    *,
    expected_actions: list[str],
    challenge_id: UUID,
    issued_at: datetime,
    expires_at: datetime,
    now: datetime,
) -> tuple[bool, str | None]:
    """Return ``(passed, reason_code)`` for a parsed proof."""
    if proof.challenge_id != challenge_id:
        return False, "challenge_id_mismatch"
    if [event.action for event in proof.events] != expected_actions:
        return False, "action_sequence_mismatch"
    if not (MIN_FPS <= proof.fps <= MAX_FPS):
        return False, "fps_out_of_range"

    window_start = issued_at - CLOCK_SKEW
    window_end = expires_at + CLOCK_SKEW
    if proof.completed_at < window_start or proof.completed_at > window_end:
        return False, "proof_outside_challenge_window"
    if proof.completed_at > now + CLOCK_SKEW:
        return False, "proof_in_future"

    previous_completed: datetime | None = None
    first_started: datetime | None = None
    for event in proof.events:
        action = event.action
        if event.started_at < window_start or event.completed_at > window_end:
            return False, "event_outside_challenge_window"
        if event.completed_at > proof.completed_at:
            return False, "proof_completed_before_events"
        duration_ms = _ms(event.completed_at - event.started_at)
        if not (ACTION_MIN_MS[action] <= duration_ms <= ACTION_MAX_MS[action]):
            return False, "event_duration_out_of_range"
        if first_started is None:
            first_started = event.started_at
        if previous_completed is not None:
            gap = event.started_at - previous_completed
            if gap < timedelta(0):
                return False, "events_overlap"
            if gap > MAX_GAP_BETWEEN_ACTIONS:
                return False, "gap_between_actions_too_long"
        previous_completed = event.completed_at

    if first_started is not None:
        span = proof.completed_at - first_started
        if span > MAX_TOTAL_SPAN:
            return False, "total_action_span_too_long"
    return True, None
