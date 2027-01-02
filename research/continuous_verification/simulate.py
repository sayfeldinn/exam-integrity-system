#!/usr/bin/env python3
"""Reference simulation for M3 continuous re-verification policy (M3-01).

Pure-stdlib mirror of the client presence state machine and re-check schedule
in ``apps/web/client/src/presence/``. Prints a JSON summary and asserts the
documented invariants so threshold changes are deliberate and reviewable.

Run:
    python3 simulate.py
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass

# --- Thresholds mirrored in apps/web/client/src/presence/ and README.md ---
T_LOSS_MS = 5000
MULTIPLE_FACE_HOLD_MS = 1000
RECOVERY_HOLD_MS = 500
REVERIFICATION_INTERVAL_SECONDS = 180
REVERIFICATION_JITTER_SECONDS = 30
PRECHECK_NOTICE_SECONDS = 10
SERVER_COOLDOWN_SECONDS = 15
PRESENCE_RATE_LIMIT_PER_MINUTE = 30

FACE_ABSENT = "face_absent"
MULTIPLE_FACES = "multiple_faces"


@dataclass
class PresenceSnapshot:
    status: str
    face_count: int
    pending_absent_ms: int
    pending_multiple_ms: int
    recovery_ms: int


class PresenceStateMachine:
    """Client-side face presence/dropout state machine (research reference)."""

    def __init__(
        self,
        *,
        loss_ms: int = T_LOSS_MS,
        multiple_hold_ms: int = MULTIPLE_FACE_HOLD_MS,
        recovery_hold_ms: int = RECOVERY_HOLD_MS,
    ) -> None:
        self.loss_ms = loss_ms
        self.multiple_hold_ms = multiple_hold_ms
        self.recovery_hold_ms = recovery_hold_ms
        self.status = "ok"
        self.face_count = 0
        self.absent_since: int | None = None
        self.multiple_since: int | None = None
        self.recovery_since: int | None = None
        self._episode = 0

    def process_frame(self, face_count: int, timestamp_ms: int) -> tuple[dict, list[dict]]:
        events: list[dict] = []
        changed = False
        if face_count == 1:
            self.absent_since = None
            self.multiple_since = None
            if self.status != "ok":
                if self.recovery_since is None:
                    self.recovery_since = timestamp_ms
                if timestamp_ms - self.recovery_since >= self.recovery_hold_ms:
                    self.status = "ok"
                    self.recovery_since = None
                    changed = True
            else:
                self.recovery_since = None
        elif face_count == 0:
            self.recovery_since = None
            self.multiple_since = None
            if self.absent_since is None:
                self.absent_since = timestamp_ms
            if (
                timestamp_ms - self.absent_since >= self.loss_ms
                and self.status != FACE_ABSENT
            ):
                self.status = FACE_ABSENT
                self._episode += 1
                events.append(
                    {
                        "event_type": FACE_ABSENT,
                        "occurred_at_ms": timestamp_ms,
                        "idempotency_key": f"{FACE_ABSENT}-{timestamp_ms}-{self._episode}",
                    }
                )
                changed = True
        else:
            self.recovery_since = None
            self.absent_since = None
            if self.multiple_since is None:
                self.multiple_since = timestamp_ms
            if (
                timestamp_ms - self.multiple_since >= self.multiple_hold_ms
                and self.status != MULTIPLE_FACES
            ):
                self.status = MULTIPLE_FACES
                self._episode += 1
                events.append(
                    {
                        "event_type": MULTIPLE_FACES,
                        "occurred_at_ms": timestamp_ms,
                        "idempotency_key": f"{MULTIPLE_FACES}-{timestamp_ms}-{self._episode}",
                    }
                )
                changed = True
        self.face_count = face_count
        snapshot = {
            "status": self.status,
            "face_count": self.face_count,
            "pending_absent_ms": (
                0
                if self.absent_since is None
                else max(0, timestamp_ms - self.absent_since)
            ),
            "pending_multiple_ms": (
                0
                if self.multiple_since is None
                else max(0, timestamp_ms - self.multiple_since)
            ),
            "recovery_ms": (
                0
                if self.recovery_since is None
                else max(0, timestamp_ms - self.recovery_since)
            ),
            "changed": changed,
        }
        return snapshot, events


def next_check_delay_ms(
    *,
    interval_seconds: int = REVERIFICATION_INTERVAL_SECONDS,
    jitter_seconds: int = REVERIFICATION_JITTER_SECONDS,
    rng: random.Random | None = None,
) -> int:
    rng = rng or random.Random()
    jitter = rng.randrange(0, jitter_seconds + 1)
    return (interval_seconds + jitter) * 1000


def simulate_presence() -> dict:
    machine = PresenceStateMachine()
    events: list[dict] = []
    snapshots: list[dict] = []

    def feed(face_count: int, start: int, end: int, step: int = 500) -> None:
        for t in range(start, end, step):
            snap, new_events = machine.process_frame(face_count, t)
            for event in new_events:
                events.append(event)
            snapshots.append({"t_ms": t, **snap})

    # Face present for 2 s, then absent for 7 s, then present for 3 s.
    feed(1, 0, 2000)
    feed(0, 2000, 9000)
    feed(1, 9000, 12000)
    # Multiple faces for 2 s, then back to one face.
    feed(2, 12000, 14000)
    feed(1, 14000, 16000)

    assert [e["event_type"] for e in events] == [FACE_ABSENT, MULTIPLE_FACES]
    face_absent = events[0]
    multiple_faces = events[1]
    # T_loss: no event before 2000 + 5000 = 7000 ms; event at first frame >= 7 s.
    assert face_absent["occurred_at_ms"] == 7000
    assert multiple_faces["occurred_at_ms"] == 13000
    # Recovery clears the warning after the 500 ms hysteresis window.
    after_recovery = machine.status
    assert after_recovery == "ok"
    # Every frame while warning persists keeps the same episode (one event only).

    return {
        "events": events,
        "final_state": {"status": machine.status, "face_count": machine.face_count},
        "total_frames": len(snapshots),
    }


def simulate_schedule() -> dict:
    rng = random.Random(42)
    samples = [
        next_check_delay_ms(rng=rng) / 1000
        for _ in range(10)
    ]
    assert all(
        REVERIFICATION_INTERVAL_SECONDS
        <= sample
        <= REVERIFICATION_INTERVAL_SECONDS + REVERIFICATION_JITTER_SECONDS
        for sample in samples
    )
    return {"delays_seconds": samples}


def main() -> None:
    presence = simulate_presence()
    schedule = simulate_schedule()
    summary = {
        "thresholds": {
            "t_loss_ms": T_LOSS_MS,
            "multiple_face_hold_ms": MULTIPLE_FACE_HOLD_MS,
            "recovery_hold_ms": RECOVERY_HOLD_MS,
            "reverification_interval_seconds": REVERIFICATION_INTERVAL_SECONDS,
            "reverification_jitter_seconds": REVERIFICATION_JITTER_SECONDS,
            "precheck_notice_seconds": PRECHECK_NOTICE_SECONDS,
            "server_cooldown_seconds": SERVER_COOLDOWN_SECONDS,
            "presence_rate_limit_per_minute": PRESENCE_RATE_LIMIT_PER_MINUTE,
        },
        "presence_simulation": presence,
        "schedule_simulation": schedule,
        "result": "PASS",
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
