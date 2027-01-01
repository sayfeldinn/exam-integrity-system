from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from schemas import LivenessProof
from services.liveness import validate_liveness_proof
from tests.conftest import make_png, raising_embedders

ISSUED = datetime(2026, 12, 31, 12, 0, 0, tzinfo=UTC)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _valid_proof(challenge_id, *, actions=None, fps=24.0):
    actions = actions or ["blink_twice", "turn_head_left"]
    base = ISSUED + timedelta(seconds=2)
    if actions == ["blink_twice", "turn_head_left"]:
        events = [
            {
                "action": "blink_twice",
                "started_at": _iso(base),
                "completed_at": _iso(base + timedelta(milliseconds=600)),
            },
            {
                "action": "turn_head_left",
                "started_at": _iso(base + timedelta(seconds=1)),
                "completed_at": _iso(base + timedelta(seconds=1, milliseconds=600)),
            },
        ]
    else:
        events = actions
    return {
        "challenge_id": str(challenge_id),
        "events": events,
        "fps": fps,
        "completed_at": _iso(base + timedelta(seconds=2)),
    }


def _parse(payload) -> LivenessProof:
    return LivenessProof.model_validate(payload)


def _validate(payload, *, actions=None, challenge_id=None, now=None):
    proof = _parse(payload)
    cid = challenge_id or proof.challenge_id
    expected = actions or [event.action for event in proof.events]
    return validate_liveness_proof(
        proof,
        expected_actions=expected,
        challenge_id=cid,
        issued_at=ISSUED,
        expires_at=ISSUED + timedelta(seconds=120),
        now=now or ISSUED + timedelta(seconds=30),
    )


def test_valid_proof_passes_within_window_and_clock_skew():
    cid = uuid4()
    payload = _valid_proof(cid)
    assert _validate(payload) == (True, None)

    # Starts up to 2 s before issued_at are tolerated (browser/server skew).
    skewed = _valid_proof(cid)
    shifted = ISSUED - timedelta(seconds=1)
    skewed["events"][0]["started_at"] = _iso(shifted)
    skewed["events"][0]["completed_at"] = _iso(shifted + timedelta(milliseconds=600))
    skewed["events"][1]["started_at"] = _iso(shifted + timedelta(seconds=1))
    skewed["events"][1]["completed_at"] = _iso(
        shifted + timedelta(seconds=1, milliseconds=600)
    )
    skewed["completed_at"] = _iso(shifted + timedelta(seconds=2))
    assert _validate(skewed) == (True, None)


def test_challenge_id_and_action_sequence_mismatch():
    cid = uuid4()
    assert _validate(_valid_proof(cid), challenge_id=uuid4()) == (
        False,
        "challenge_id_mismatch",
    )
    assert _validate(_valid_proof(cid), actions=["turn_head_left", "blink_twice"]) == (
        False,
        "action_sequence_mismatch",
    )
    # Missing expected action / extra action also fails.
    assert _validate(_valid_proof(cid), actions=["blink_twice"]) == (
        False,
        "action_sequence_mismatch",
    )


@pytest.mark.parametrize("fps", [0.1, 9.9, 120.1, 240.0])
def test_fps_out_of_range(fps):
    payload = _valid_proof(uuid4(), fps=fps)
    assert _validate(payload) == (False, "fps_out_of_range")


@pytest.mark.parametrize(
    ("action", "duration_ms", "expected"),
    [
        ("blink_twice", 200, False),
        ("blink_twice", 250, True),
        ("blink_twice", 6000, True),
        ("blink_twice", 6001, False),
        ("turn_head_left", 300, False),
        ("turn_head_left", 400, True),
        ("turn_head_left", 8000, True),
        ("turn_head_right", 400, True),
        ("turn_head_right", 8001, False),
    ],
)
def test_event_duration_bounds(action, duration_ms, expected):
    cid = uuid4()
    start = ISSUED + timedelta(seconds=2)
    payload = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": action,
                "started_at": _iso(start),
                "completed_at": _iso(start + timedelta(milliseconds=duration_ms)),
            }
        ],
        "fps": 24.0,
        "completed_at": _iso(start + timedelta(milliseconds=duration_ms)),
    }
    passed, reason = _validate(payload)
    assert passed is expected
    if not expected:
        assert reason == "event_duration_out_of_range"


def test_overlap_gap_and_total_span_limits():
    cid = uuid4()
    base = ISSUED + timedelta(seconds=2)
    overlap = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": "blink_twice",
                "started_at": _iso(base),
                "completed_at": _iso(base + timedelta(milliseconds=600)),
            },
            {
                "action": "turn_head_left",
                "started_at": _iso(base + timedelta(milliseconds=500)),
                "completed_at": _iso(base + timedelta(milliseconds=1100)),
            },
        ],
        "fps": 24.0,
        "completed_at": _iso(base + timedelta(seconds=2)),
    }
    assert _validate(overlap) == (False, "events_overlap")

    gap = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": "blink_twice",
                "started_at": _iso(base),
                "completed_at": _iso(base + timedelta(milliseconds=600)),
            },
            {
                "action": "turn_head_left",
                "started_at": _iso(base + timedelta(seconds=16)),
                "completed_at": _iso(base + timedelta(seconds=16, milliseconds=600)),
            },
        ],
        "fps": 24.0,
        "completed_at": _iso(base + timedelta(seconds=17)),
    }
    assert _validate(gap) == (False, "gap_between_actions_too_long")

    # Three events within duration bounds with max allowed gaps (15 s), whose
    # total span exceeds 45 s: 0-6 s, 21-29 s, 44-52 s (span 52 s).
    span = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": "blink_twice",
                "started_at": _iso(base),
                "completed_at": _iso(base + timedelta(seconds=6)),
            },
            {
                "action": "turn_head_left",
                "started_at": _iso(base + timedelta(seconds=21)),
                "completed_at": _iso(base + timedelta(seconds=29)),
            },
            {
                "action": "turn_head_right",
                "started_at": _iso(base + timedelta(seconds=44)),
                "completed_at": _iso(base + timedelta(seconds=52)),
            },
        ],
        "fps": 24.0,
        "completed_at": _iso(base + timedelta(seconds=52)),
    }
    assert _validate(span, now=ISSUED + timedelta(seconds=70)) == (
        False,
        "total_action_span_too_long",
    )

    # Same shape but completed at exactly the 45 s span boundary is allowed.
    allowed = {
        "challenge_id": str(cid),
        "events": [
            {
                "action": "blink_twice",
                "started_at": _iso(base),
                "completed_at": _iso(base + timedelta(seconds=6)),
            },
            {
                "action": "turn_head_left",
                "started_at": _iso(base + timedelta(seconds=21)),
                "completed_at": _iso(base + timedelta(seconds=29)),
            },
            {
                "action": "turn_head_right",
                "started_at": _iso(base + timedelta(seconds=37)),
                "completed_at": _iso(base + timedelta(seconds=45)),
            },
        ],
        "fps": 24.0,
        "completed_at": _iso(base + timedelta(seconds=45)),
    }
    assert _validate(allowed, now=ISSUED + timedelta(seconds=70)) == (True, None)


def test_outside_window_and_future_proof():
    cid = uuid4()
    payload = _valid_proof(cid)
    # Completed after expires_at + 2s skew.
    late = _valid_proof(cid)
    late["completed_at"] = _iso(ISSUED + timedelta(seconds=123))
    assert _validate(late, now=ISSUED + timedelta(seconds=200)) == (
        False,
        "proof_outside_challenge_window",
    )
    # Completed inside window but in the server's future (+ >2s).
    assert _validate(payload, now=ISSUED + timedelta(seconds=1)) == (
        False,
        "proof_in_future",
    )
    # Event outside the challenge window.
    early = _valid_proof(cid)
    old = ISSUED - timedelta(seconds=10)
    early["events"][0]["started_at"] = _iso(old)
    early["events"][0]["completed_at"] = _iso(old + timedelta(milliseconds=600))
    assert _validate(early) == (False, "event_outside_challenge_window")


def test_proof_schema_rejects_naive_timestamps_and_bad_order():
    cid = uuid4()
    naive = _valid_proof(cid)
    naive["events"][0]["started_at"] = "2026-12-31T12:00:02"
    with pytest.raises(ValidationError):
        _parse(naive)

    reversed_event = _valid_proof(cid)
    reversed_event["events"][0]["completed_at"] = reversed_event["events"][0][
        "started_at"
    ]
    with pytest.raises(ValidationError):
        _parse(reversed_event)

    bad_completed = _valid_proof(cid)
    bad_completed["completed_at"] = _iso(ISSUED)
    with pytest.raises(ValidationError):
        _parse(bad_completed)


def _post_verify(client, payload, *, proof_override=None, actions=None, cid=None):
    cid = cid or payload["challenge_id"]
    proof = proof_override if proof_override is not None else json.dumps(payload)
    expected = (
        actions
        if actions is not None
        else [event["action"] for event in payload["events"]]
    )
    return client.post(
        "/api/v1/liveness/verify",
        files={"file": ("frame.png", make_png(), "image/png")},
        data={
            "proof": proof,
            "expected_actions": json.dumps(expected),
            "challenge_id": str(cid),
            "issued_at": _iso(ISSUED),
            "expires_at": _iso(ISSUED + timedelta(seconds=120)),
        },
    )


def test_verify_endpoint_passes_and_returns_embedding(stub_client):
    cid = uuid4()
    payload = _valid_proof(cid)
    response = _post_verify(stub_client, payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["liveness_passed"] is True
    assert body["reason"] is None
    assert body["model_version"] == "stub-deterministic-v1"
    assert len(body["embedding"]) == 512
    assert "image" not in response.text


def test_verify_endpoint_returns_liveness_failed_for_bad_order(stub_client):
    cid = uuid4()
    payload = _valid_proof(cid)
    response = _post_verify(
        stub_client,
        payload,
        actions=["turn_head_left", "blink_twice"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "liveness_passed": False,
        "reason": "action_sequence_mismatch",
        "embedding": None,
        "model_version": "stub-deterministic-v1",
    }


def test_verify_endpoint_rejects_malformed_fields(stub_client):
    cid = uuid4()
    payload = _valid_proof(cid)
    assert (
        _post_verify(stub_client, payload, proof_override="{not json").status_code
        == 422
    )
    assert _post_verify(stub_client, payload, cid="not-a-uuid").status_code == 422

    bad_actions = stub_client.post(
        "/api/v1/liveness/verify",
        files={"file": ("frame.png", make_png(), "image/png")},
        data={
            "proof": json.dumps(payload),
            "expected_actions": "not-json",
            "challenge_id": str(cid),
            "issued_at": _iso(ISSUED),
            "expires_at": _iso(ISSUED + timedelta(seconds=120)),
        },
    )
    assert bad_actions.status_code == 422

    naive_issued = stub_client.post(
        "/api/v1/liveness/verify",
        files={"file": ("frame.png", make_png(), "image/png")},
        data={
            "proof": json.dumps(payload),
            "expected_actions": json.dumps(["blink_twice", "turn_head_left"]),
            "challenge_id": str(cid),
            "issued_at": "2026-12-31T12:00:00",
            "expires_at": _iso(ISSUED + timedelta(seconds=120)),
        },
    )
    assert naive_issued.status_code == 422

    bad_window = stub_client.post(
        "/api/v1/liveness/verify",
        files={"file": ("frame.png", make_png(), "image/png")},
        data={
            "proof": json.dumps(payload),
            "expected_actions": json.dumps(["blink_twice", "turn_head_left"]),
            "challenge_id": str(cid),
            "issued_at": _iso(ISSUED),
            "expires_at": _iso(ISSUED),
        },
    )
    assert bad_window.status_code == 422


def test_verify_endpoint_rejects_bad_image_and_maps_embedder_errors(
    client, override_embedder
):
    cid = uuid4()
    payload = _valid_proof(cid)
    wrong_type = client.post(
        "/api/v1/liveness/verify",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={
            "proof": json.dumps(payload),
            "expected_actions": json.dumps(["blink_twice", "turn_head_left"]),
            "challenge_id": str(cid),
            "issued_at": _iso(ISSUED),
            "expires_at": _iso(ISSUED + timedelta(seconds=120)),
        },
    )
    assert wrong_type.status_code == 415

    for name, (embedder, expected_status) in raising_embedders().items():
        override_embedder(embedder)
        response = _post_verify(client, payload)
        assert response.status_code == expected_status, name
        if expected_status == 500:
            assert "bad vector" not in response.text
