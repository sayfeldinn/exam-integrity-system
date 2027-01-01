#!/usr/bin/env python3
"""Liveness research prototype (M2-01) — MediaPipe Face Landmarker blink/head-turn.

Computes eye-aspect-ratio (EAR) for blink detection and a normalized head-yaw
signal for left/right head turns from MediaPipe Face Landmarker landmarks.
This script is the reference implementation for the in-browser liveness loop
(``apps/web/client/src/liveness/``); thresholds are mirrored in
``research/liveness/README.md`` and ``services/cv-identity``.

Usage:
    # one image or a video file (or 0 for webcam); prints detected action events
    python prototype.py --model face_landmarker.task --source sample.jpg
    python prototype.py --model face_landmarker.task --source clip.mp4 --show

The model file (`face_landmarker.task`) is NOT committed under research/; the
web client vendors it under apps/web/client/public/models/. Download:
    https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
"""

from __future__ import annotations

import argparse
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

# --- Thresholds (mirrored in README.md, cv-identity, and the web client) ---
EAR_CLOSED = 0.20
EAR_OPEN = 0.28
BLINK_MIN_MS = 60
BLINK_PAIR_MIN_GAP_MS = 150
YAW_TURN_THRESHOLD = 0.25
TURN_HOLD_MIN_MS = 400
MIN_FPS_TARGET = 15.0

# MediaPipe Face Mesh (468) landmark indices.
LEFT_EYE = (33, 160, 158, 133, 153, 144)
RIGHT_EYE = (362, 385, 387, 263, 373, 380)
LEFT_EYE_OUTER, RIGHT_EYE_OUTER, NOSE_TIP = 33, 263, 1


@dataclass
class FrameMetrics:
    timestamp_ms: float
    ear: float | None
    yaw_signal: float | None
    face_count: int


def eye_aspect_ratio(landmarks: list[tuple[float, float]], idx: tuple[int, ...]) -> float:
    """6-point EAR: mean vertical eye distance / horizontal eye distance."""
    p1, p2, p3, p4, p5, p6 = (landmarks[i] for i in idx)
    vertical = abs(p2[1] - p6[1]) + abs(p3[1] - p5[1])
    horizontal = abs(p1[0] - p4[0])
    if horizontal <= 1e-6:
        return 0.0
    return vertical / (2.0 * horizontal)


def normalized_yaw(landmarks: list[tuple[float, float]]) -> float:
    """Geometric yaw proxy in [-~1, ~1]: nose offset from eye midpoint / IPD.

    Sign convention (non-mirrored camera frame): positive = user turns their
    head to their LEFT (image x increases), negative = head RIGHT.
    """
    left = landmarks[LEFT_EYE_OUTER]
    right = landmarks[RIGHT_EYE_OUTER]
    nose = landmarks[NOSE_TIP]
    ipd = abs(right[0] - left[0])
    if ipd <= 1e-6:
        return 0.0
    eye_mid_x = (left[0] + right[0]) / 2.0
    return (nose[0] - eye_mid_x) / ipd


def analyze_frame(landmarks: list[tuple[float, float]]) -> tuple[float, float]:
    return (
        (eye_aspect_ratio(landmarks, LEFT_EYE) + eye_aspect_ratio(landmarks, RIGHT_EYE))
        / 2.0,
        normalized_yaw(landmarks),
    )


def _offset_ms(timestamp_ms: float, frame_ts_ms: float) -> float:
    return timestamp_ms - frame_ts_ms


def detect_events(
    frames: list[FrameMetrics],
) -> list[tuple[str, float, float]]:
    """Detect blink_twice / turn_head_left / turn_head_right completion events.

    Returns ``(action, started_ms, completed_ms)`` tuples.
    """
    events: list[tuple[str, float, float]] = []
    blink_starts: list[float] = []
    blink_count = 0
    prev_closed = False

    turn_dir: str | None = None
    turn_start: float | None = None
    turn_hold_since: float | None = None

    for frame in frames:
        if frame.ear is None or frame.yaw_signal is None:
            prev_closed = False
            turn_dir = None
            continue

        closed = frame.ear < EAR_CLOSED
        if closed and not prev_closed:
            blink_count += 1
            blink_starts.append(frame.timestamp_ms)
            if blink_count >= 2:
                first, second = blink_starts[-2], blink_starts[-1]
                if second - first >= BLINK_PAIR_MIN_GAP_MS:
                    events.append(("blink_twice", first, frame.timestamp_ms))
                blink_count = 0
                blink_starts.clear()
        elif not closed and prev_closed and frame.ear > EAR_OPEN:
            # Eyes reopened; keep count so two closures complete the action.
            pass
        prev_closed = closed

        direction = (
            "turn_head_left"
            if frame.yaw_signal >= YAW_TURN_THRESHOLD
            else "turn_head_right"
            if frame.yaw_signal <= -YAW_TURN_THRESHOLD
            else None
        )
        if direction != turn_dir:
            turn_dir = direction
            turn_start = frame.timestamp_ms if direction else None
            turn_hold_since = None
        if direction and turn_start is not None:
            if turn_hold_since is None:
                turn_hold_since = frame.timestamp_ms
            if frame.timestamp_ms - turn_hold_since >= TURN_HOLD_MIN_MS:
                events.append((direction, turn_start, frame.timestamp_ms))
                turn_dir = None
                turn_start = None
                turn_hold_since = None
    return events


def _to_landmarks(result) -> list[tuple[float, float]]:
    return [(lm.x, lm.y) for lm in result.face_landmarks[0]]


def build_landmarker(model_path: str, num_faces: int = 2):
    options = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=num_faces,
        min_face_detection_confidence=0.5,
        min_face_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_face_blendshapes=False,
        output_facial_transformation_matrixes=False,
    )
    return vision.FaceLandmarker.create_from_options(options)


def process_image(path: str, model_path: str) -> FrameMetrics:
    image = cv2.imread(path)
    if image is None:
        raise SystemExit(f"Could not read image: {path}")
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    with build_landmarker(model_path) as landmarker:
        result = landmarker.detect(mp_image)
    count = len(result.face_landmarks or [])
    if count != 1:
        return FrameMetrics(0.0, None, None, count)
    ear, yaw = analyze_frame(_to_landmarks(result))
    return FrameMetrics(0.0, ear, yaw, count)


def process_video(source: str, model_path: str, show: bool = False) -> list[FrameMetrics]:
    capture = cv2.VideoCapture(int(source) if source.isdigit() else source)
    if not capture.isOpened():
        raise SystemExit(f"Could not open video source: {source}")
    frames: list[FrameMetrics] = []
    start = time.perf_counter()
    with build_landmarker(model_path) as landmarker:
        frame_index = 0
        while True:
            ok, image = capture.read()
            if not ok:
                break
            timestamp_ms = int(frame_index * 1000 / max(capture.get(cv2.CAP_PROP_FPS), 1.0))
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = landmarker.detect_for_video(mp_image, timestamp_ms)
            count = len(result.face_landmarks or [])
            ear = yaw = None
            if count == 1:
                ear, yaw = analyze_frame(_to_landmarks(result))
            frames.append(FrameMetrics(float(timestamp_ms), ear, yaw, count))
            frame_index += 1
            if show:
                cv2.imshow("liveness", image)
                if cv2.waitKey(1) & 0xFF == 27:
                    break
    capture.release()
    if show:
        cv2.destroyAllWindows()
    elapsed = time.perf_counter() - start
    if frames:
        fps = len(frames) / elapsed if elapsed > 0 else 0.0
        print(
            f"frames={len(frames)} elapsed={elapsed:.2f}s processing_fps={fps:.1f} "
            f"median_ear={statistics.median([f.ear for f in frames if f.ear is not None] or [0]):.3f}"
        )
    return frames


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Path to face_landmarker.task")
    parser.add_argument("--source", default="0", help="Image/video path or camera index")
    parser.add_argument("--show", action="store_true", help="Show video window")
    args = parser.parse_args()

    if not Path(args.model).is_file():
        raise SystemExit(
            f"Model not found at {args.model}. Download face_landmarker.task from "
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
            "face_landmarker/float16/1/face_landmarker.task"
        )
    if Path(args.source).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
        metrics = process_image(args.source, args.model)
        print(
            f"faces={metrics.face_count} ear={metrics.ear} yaw_signal={metrics.yaw_signal}"
        )
        return
    frames = process_video(args.source, args.model, show=args.show)
    for action, started, completed in detect_events(frames):
        print(f"{action}: {started:.0f}ms -> {completed:.0f}ms")


if __name__ == "__main__":
    main()
