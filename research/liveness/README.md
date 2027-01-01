# liveness — research spike (M2-01)

Active-liveness challenge for pre-exam identity verification. The browser runs
MediaPipe Face Landmarker locally to detect **blink twice** (eye-aspect-ratio)
and **head turn left/right** (normalized yaw); the API issues a randomized,
one-time challenge sequence, and `services/cv-identity` validates the submitted
proof + final frame and extracts the face embedding.

**Status:** graduated into `services/cv-identity` (M2-04) and
`apps/web/client/src/liveness/` (M2-08). This folder keeps the reference
prototype, thresholds, and measurement method.

## Prototype

- `prototype.py` — MediaPipe Face Landmarker blink (6-point EAR) + head-yaw
  signal on an image, video file, or webcam; prints detected action events.
- `requirements.txt` — pinned research-only deps (`mediapipe==0.10.21`,
  `numpy==1.26.4`, `opencv-python-headless==4.10.0.84`). **Never installed in
  `services/api` or the production `cv-identity` image**; the web client uses
  the WASM build from `@mediapipe/tasks-vision` with vendored local assets.
- Model: MediaPipe `face_landmarker.task` (float16, Face Landmarker bundle,
  478 landmarks incl. 468 mesh + iris). The web client vendors it at
  `apps/web/client/public/models/face_landmarker.task`; checksum is recorded
  in the web README/asset provenance.

```bash
cd research/liveness
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# download face_landmarker.task (see prototype.py header) then:
python prototype.py --model face_landmarker.task --source sample.jpg
python prototype.py --model face_landmarker.task --source clip.mp4
```

Landmark geometry:

- Left eye EAR: indices `33,160,158,133,153,144`; right eye:
  `362,385,387,263,373,380`; frame EAR = mean of both eyes.
- `yaw_signal = (nose_tip.x - eye_midpoint.x) / |right_outer.x - left_outer.x|`
  on the **non-mirrored** camera frame (positive = user turns their head to
  their left → `turn_head_left`; negative = `turn_head_right`). The preview is
  mirrored only with CSS; detection runs on raw video pixels so the sign stays
  consistent.

## Thresholds & timing proposal

| Parameter | Value | Rationale |
|---|---|---|
| Challenge actions | 2 actions, random order, drawn **without replacement** from `{blink_twice, turn_head_left, turn_head_right}` | 6 possible sequences per attempt; not guessable in advance, still quick (< 10 s typical) |
| Challenge TTL | `120 s` (`LIVENESS_CHALLENGE_TTL_SECONDS`) | Enough for camera/permission/troubleshooting; short replay window |
| Proof order | `events[].action` must equal the issued sequence exactly | Prevents skipping/reordering or substituting actions |
| `blink_twice` min / max | `250 ms` / `6000 ms` | Two blinks (closed EAR < 0.20 for ≥ 60 ms each, open EAR > 0.28 between, ≥ 150 ms apart) take ~0.4–2 s; 250 ms lower bound rejects instantaneous forged proofs |
| `turn_head_left` / `turn_head_right` min / max | `400 ms` / `8000 ms` | Yaw signal magnitude ≥ `0.25` held ≥ `400 ms`; return-to-center not required before completion |
| Blink closed / open EAR | `< 0.20` / `> 0.28` | Hysteresis avoids flicker near the boundary; typical open EAR ~0.30–0.38, closed ~0.08–0.15 |
| Head-turn yaw signal | `±0.25` normalized IPD units | Robust across face sizes/distances; ~22–28° head turn |
| Max gap between actions | `15 s` | Prompt pacing; prevents stale pre-recorded action sets |
| Max total action span | `45 s` (first action start → proof completed) | Bounds proof replay window within the 120 s TTL |
| Clock skew tolerance | `2 s` around `[issued_at, expires_at]` | Browser timestamps are adjusted to server clock using `challenge.issued_at` at receipt |
| FPS sanity (server) | `10 ≤ fps ≤ 120` | Client targets ≥ 15 FPS (NFR-2); accepts degraded low-end devices down to 10 FPS, rejects impossible values |
| Image limits | JPEG/PNG/WEBP, ≤ 5 MB, exactly one face | Reuses M1 enrollment limits; multiple/no face → 422 |

Semantic validation lives in `services/cv-identity/services/liveness.py`; the API
checks one-time challenge ownership, replay, and expiry before calling it.
Malformed proofs (bad JSON/shape) are rejected with HTTP `422`; semantically
invalid proofs (wrong order, too fast, expired window, FPS out of range) return
`liveness_passed: false` with a machine-readable reason and are recorded as a
`failed` `exam_entry` verification (challenge consumed).

## Failure cases & mitigations

| Case | Detection | Mitigation / UX |
|---|---|---|
| Camera permission denied / no camera | `getUserMedia` rejects (`NotAllowedError`, `NotFoundError`) | Clear error + retry; link to browser permission instructions; no challenge consumed |
| No face in frame | MediaPipe returns 0 faces | Live "Center your face" hint; submission without a completed challenge is blocked client-side; server returns 422 for no face |
| Multiple faces | MediaPipe returns > 1 face | Prompt "Only one person in frame"; server rejects (`422`, exactly one face) |
| Poor lighting / backlight | Low landmark confidence or no detection; client can warn when no face persists | User guidance: front lighting, avoid bright background; retry; no quality score is trusted from the client |
| Glasses / tinted lenses | EAR may be slightly noisy; iris/landmark confidence drops | Tolerate regular glasses via EAR hysteresis; prompt to remove dark/tinted glasses if blink not detected within 8 s |
| Head covering / face mask | Landmarker fails to find enough landmarks | Prompt to remove hats/masks/face coverings; no face → 422 / retry |
| User turns wrong way | Detector does not complete action | Live direction arrow/hint; per-action timeout 10 s restarts the same prompt (sequence unchanged); total TTL still enforced |
| Challenge expired mid-flow | API returns `410 Gone` on submit or timer reaches `expires_at` | Client requests a fresh challenge and restarts; expired attempts audited |
| Slow device / low FPS | Measured processing FPS < 15 | Reduce detection resolution, throttle loop; proof reports actual FPS; server accepts down to 10 FPS |
| Network / `cv-identity` unavailable | API `503` / fetch failure | Retry path; challenge stays unconsumed on `503` so retry is possible until expiry |
| Client-side proof spoofing | Modified client fabricates proof timestamps | **Known limitation:** client landmarks/proofs can be forged. Mitigated by randomized one-time challenge + expiry + server-side single-face check + embedding match against encrypted reference; passive/deepfake liveness is future hardening (documented in `services/cv-identity/README.md`) |

## FPS / CPU measurement method (NFR-2)

- **Target:** client landmark loop ≥ 15 FPS (processing rate, not display
  refresh) and ≤ 40% CPU on a typical dual-core laptop.
- **Method:** in the browser liveness page, count `detectForVideo` calls over a
  10 s steady-state window after MediaPipe is loaded (report `frames / elapsed`
  and p95 frame interval via `performance.now()`); CPU is measured on the
  browser process (`pidstat -p <pid> 1 10` or `/proc/<pid>/stat` delta) and
  averaged across the same window, normalized to 100% of one core, plus core
  count noted. Record hardware (`lscpu`, RAM), browser version, viewport size,
  and whether the GPU delegate was used. Run 3× and report median.
- **Baseline on available hardware (2027-01-01):** Intel Core i7-10750H
  (6C/12T, 2.6 GHz), Linux (Arch), headless Chromium 155 with software
  rendering (no real webcam face in headless CI), vendored MediaPipe 1.5.0
  Face Landmarker `VIDEO` mode, 640×480 fake Y4M stream @ 25 fps, 25 FPS
  throttle. 15 s steady-state window: **19.98 detect FPS** (mean 28.14 ms,
  max 76.5 ms, face in 300/300 frames); incremental renderer CPU ≈ **0.47
  core** (~23% of a dual-core budget) excluding SwiftShader GPU-process
  overhead. Headed X11 software GL only reached 9.81 FPS. Full methodology,
  baseline run, and gaps (physical dual-core laptop + hardware GPU + real
  webcam not executed) are in
  [`docs/milestones/M2_VALIDATION.md`](../../docs/milestones/M2_VALIDATION.md#3-nfr-2--client-side-landmarking-fps--cpu-target--15-fps--40-cpu-on-a-typical-dual-core-laptop).
- **Research prototype baseline:** `prototype.py` prints `processing_fps` and
  median EAR when run on a video file (`--source clip.mp4`); run on the same
  host for a Python-side reference (no GPU).

## Graduation decision

MediaPipe Face Landmarker (blink + yaw) is **accepted** for M2:
- Runs fully client-side with locally vendored WASM + model assets (no CDN);
- Blink EAR and yaw geometry are simple, explainable, and threshold-tunable;
- No heavy ML dependency enters `services/api`; `services/cv-identity` owns
  server-side proof validation + InsightFace embedding extraction.

**Residual risk:** the liveness proof is generated client-side, so a modified
client can forge it. M2 mitigates with randomized one-time challenges, expiry,
single-face server validation, and face-embedding match; server-side passive
liveness / deepfake detection remains future research.
