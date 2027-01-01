# M2 Validation & Evidence — Liveness Detection

> M2-11 deliverable. Validation executed **2027-01-01** on the local Linux
> (Arch) development host against the rebuilt Docker Compose stack
> (`postgres:16-alpine`, `api`, `cv-identity`, `web`). Raw machine-readable
> inputs are committed under [`docs/evidence/m2/`](../evidence/m2/).
>
> **Scope limitations (stated up front):** the local stack ran with
> `FACE_EMBEDDER=stub` (`stub-deterministic-v1`, no face detection/model
> weights), the browser ran headless Chromium with a synthetic Y4M camera feed
> (software GL / SwiftShader), and no real webcam / real InsightFace model /
> Windows / macOS run was executed. See [Known gaps](#known-gaps--not-executed).

---

## 1. Environment

| Item | Value |
|---|---|
| Host | Linux (Arch), Intel Core i7-10750H (6C/12T, 2.6 GHz), 12 logical CPUs |
| Compose stack | `postgres:16-alpine` + `services/api` + `services/cv-identity` + `apps/web/client` (nginx) |
| Schema | Alembic head `a7c4e9b1d2f3` — 25 domain tables (+ `alembic_version` = 26) |
| Embedder | `FACE_EMBEDDER=stub`, `model_version=stub-deterministic-v1` (byte-compatible with M1 stub) |
| Browser | Chromium 155.0.8059.84, Playwright 1.66.1, `--use-fake-device-for-media-stream --use-file-for-fake-video-capture=fake.y4m` (640×480, 25 fps, static single-face image) |
| Web assets | vendored `/mediapipe/wasm/*` + `/models/face_landmarker.task` served from nginx (no external CDN) |
| Accounts | `m2.final@example.edu` (passed session `b5229e44-…`), `m2.other@example.edu` (session without verification), `m2.browser@example.edu` (fresh session `ee5ff335-…`) |
| Exam | `CS401 Midterm` (`a9c845d1-b9ce-41fa-94a0-619e095cb52d`) |

---

## 2. NFR-1 — Verification round-trip latency (target p95 ≤ 2 s)

The NFR-1 detection-to-alert budget is applied to the pre-exam verification
round trip: `POST /api/v1/sessions/{id}/liveness-challenges` and
`POST /api/v1/sessions/{id}/identity-verification` (API → cv-identity validate
proof/frame → cosine match → DB persist → response), measured client-side with
`httpx` on the host against `http://localhost:8000`. 30 iterations after one
warm-up verification, all `201 passed`.

| Metric | Min | Median | p95 | Max |
|---|---|---|---|---|
| `POST …/identity-verification` (30 iters) | 108.18 ms | 120.83 ms | **140.61 ms** | 141.86 ms |
| `POST …/liveness-challenges` (30 iters) | — | 8.93 ms | 12.27 ms | — |

- **Result: PASS** — p95 **140.61 ms** vs 2,000 ms budget (an earlier run in the
  same session measured p95 193.93 ms; both are well inside budget).
- Raw evidence: [`docs/evidence/m2/nfr1_results.json`](../evidence/m2/nfr1_results.json).
- **Caveat:** measurement uses the deterministic stub embedder. Real
  InsightFace `buffalo_l` inference adds server time and has not been measured
  (see gaps).

---

## 3. NFR-2 — Client-side landmarking FPS / CPU (target ≥ 15 FPS, ≤ 40% CPU on a typical dual-core laptop)

**Method.** Standalone measurement page replicating the production loop in
`apps/web/client/src/pages/student/Liveness.jsx` / `src/liveness/mediapipe.js`:
640×480 `getUserMedia` capture, MediaPipe Face Landmarker `VIDEO` mode,
`numFaces: 2`, detection throttled to 25 FPS, deduped on `video.currentTime`,
with a vendored wasm/model copy. 2.5 s warm-up, then a 15 s steady-state
window counting `detectForVideo` calls / wall time and CPU deltas via CDP
`SystemInfo.getProcessInfo` (per-process CPU time) and `Performance.getMetrics`.
Two runs were captured: headless Chromium with CPU delegate (the mode that works
under software GL), and headed Chromium on X11 with background-throttling
disabled; a no-MediaPipe baseline isolates video/rAF overhead.

| Run | Delegate | Detect FPS | Mean / max detect | Face frames | Renderer CPU | GPU-process CPU (SwiftShader) | Total browser CPU |
|---|---|---|---|---|---|---|---|
| Headless, detect | CPU | **19.98** (300 frames / 15.02 s) | 28.14 ms / 76.5 ms | 300/300 | 7.86 s (0.52 core) | 32.36 s | 40.46 s = 269.6% of 1 core = 22.5% of 12 logical CPUs |
| Headless, baseline (no MediaPipe) | — | 19.92 rAF ticks/s | — | — | 0.83 s | 21.47 s | 22.64 s = 151.2% of 1 core |
| Headed X11, detect | CPU | **9.81** (166 frames / 16.92 s) | 54.94 ms / 1036 ms | 166/166 | 4.38 s (0.26 core) | 0.70 s | 5.40 s = 31.9% of 1 core |
| Headless, detect | GPU | 0.07 (pathological under SwiftShader) | 204 ms | — | — | — | — |

- **FPS:** **PASS** in the headless CPU-delegate run (**19.98 FPS ≥ 15**) with
  the source stream at 24.9 fps and face detected in 100% of processed frames.
  Headed X11 under software GL only reached 9.81 FPS (source frame delivery was
  itself ~10.5 fps, no hardware GPU access in this session) — not representative
  of a hardware-GPU laptop, and **not verified on real hardware**.
- **CPU:** incremental renderer CPU for MediaPipe = 7.86 − 0.83 = 7.03 s over
  15.0 s = **0.47 core**, i.e. ≈ **23% of a dual-core budget** (within the 40%
  target) *excluding* the GPU process. The GPU-process delta is dominated by
  SwiftShader software rasterization in headless mode (baseline is already
  21.47 s), which a real hardware GPU offloads. The ≤ 40% target is therefore
  **supported only for renderer-side inference**, not conclusively validated on
  a physical dual-core laptop with a hardware GPU.
- **Mitigations shipped:** 25 FPS throttle, 640×480 capture, `VIDEO` running
  mode + `video.currentTime` dedupe, lazy-loaded MediaPipe module, GPU→CPU
  creation fallback, single final JPEG upload (no stream), 10 s per-action
  timeout, camera tracks stopped on cancel/unmount.
- Raw evidence: [`nfr2_results.json`](../evidence/m2/nfr2_results.json),
  [`nfr2_baseline.json`](../evidence/m2/nfr2_baseline.json),
  [`nfr2_headed_detect.json`](../evidence/m2/nfr2_headed_detect.json).
- **Gap:** real hardware GPU + real webcam + typical dual-core laptop
  confirmation was not executed (no physical webcam/GPU passed through in
  headless automation).

---

## 4. Security, replay & error-path negatives

Executed against the live compose stack via API script (each case asserted
status/persisted state):

| Case | Expected | Result |
|---|---|---|
| Session bootstrap for enrolled student | `200`, idempotent reuse of same session | PASS |
| Verification before any attempt | `404` | PASS |
| Replay consumed challenge | `409` | PASS |
| Superseded challenge (new challenge issued) | `409` | PASS |
| Expired challenge | `410` | PASS |
| Malformed proof JSON | `422` | PASS |
| `proof.challenge_id` ≠ multipart `challenge_id` | `422` | PASS |
| Semantic liveness failure (stub/fake proof) | `201` failed row, challenge consumed, `confidence_score: null`, `model_version` set; replay → `409` | PASS |
| Invalid image bytes | `400` | PASS |
| Unsupported media type | `415` | PASS |
| Foreign student GET / challenge | `403` | PASS |
| No active face reference | `409`, no verification row persisted | PASS |
| Foreign challenge bound to another session | `404` | PASS |
| Unknown session | `404` | PASS |
| `cv-identity` stopped / unreachable | `503`, challenge **unconsumed**; retry after container restart with same challenge → `201 passed` | PASS |
| Latest verification GET after pass | `200` `exam_entry` `passed` | PASS |
| No face / multiple faces | `422` from cv-identity | Covered by automated tests (`services/cv-identity/tests`, mocked API tests) |
| Oversized upload | `413` | Covered by automated tests (`test_liveness.py`) |

*(The full scripted sweep from the earlier validation run also verified the
same statuses; this table reflects the recorded live run plus the automated
suite.)*

---

## 5. Privacy verification (NFR-7 / no raw biometrics)

- **Schema:** inspected 25 domain tables — no image/frame/video/embedding
  columns in `liveness_challenges`, `identity_verifications`, `audit_logs`, or
  elsewhere; `liveness_challenges` holds only action sequence + lifecycle
  timestamps; `face_references` holds Fernet ciphertext only.
- **Audit pairing:** every persisted verification row had a corresponding
  `audit_logs` row (33 verifications = 33 audits at scan time), including
  failed-liveness attempts; audit metadata contains no frames/base64/embeddings
  and failure audits carry the reason.
- **Logs:** scanned API and cv-identity container logs for raw-frame / base64 /
  embedding markers — none found.
- **Enrollment delegation:** `POST /api/v1/enrollment/face-reference` returned
  `model_version: stub-deterministic-v1` with no image/embedding payload; API
  delegates over HTTP to `cv-identity` (`CV_IDENTITY_URL`), and heavy ML deps
  stay out of `services/api`.

---

## 6. Browser E2E (Playwright, headless Chromium, fake camera)

All 11 checks passed — raw output in
[`browser_results.json`](../evidence/m2/browser_results.json) /
[`browser_run.log`](../evidence/m2/browser_run.log):

1. `/student/liveness` restores a passed server verification state (screenshot `01_liveness_passed.png`).
2. `/student/exam` gate allows a session with passed `exam_entry` verification (screenshot `02_exam_gate_allowed.png`).
3. Reload re-fetches latest verification and keeps exam access.
4. Gate blocks a session without passed `exam_entry` verification (screenshot `03_exam_gate_blocked.png`).
5. Blocked gate links to `/student/liveness` ready state for that session.
6. Liveness exam picker bootstraps the exam session via API and reaches ready state (screenshot `05_liveness_select_ready.png`).
7. MediaPipe Face Landmarker loads the **vendored** wasm/model (local requests 200) and detects a face in the fake camera stream in ~3.0 s.
8. Capture HUD shows `Face detected`, `ACTION 1 OF N` prompt (screenshot `06_liveness_capture.png`).
9. Camera preview live at 640×480 (fake Y4M: `readyState: 4`, playing).
10. Cancel returns to ready state and stops preview tracks.
11. Zero browser console/page errors (excluding expected 404 for no-verification lookup).

Screenshots and raw run output were captured locally under
`/home/sayfeldin/m2_evidence/` (not committed due to binary size). The browser
test also verified the earlier fix for liveness URL state updates (address-bar
sync now uses `history.replaceState` so the page's state machine is not reset by
router navigation).

**Not exercised in browser:** full blink-twice/head-turn completion and submit
through the UI with a live person. The static fake Y4M face cannot blink/turn;
the client engine state machine is covered by Node unit checks (blink pair,
yaw threshold/hold, multi-face reset) and the complete submit/verification flow
was exercised at the API layer (§4).

---

## 7. Automated checks (local run)

| Check | Result |
|---|---|
| API pytest (`services/api/tests`, ephemeral Postgres + migrations) | **67 passed** |
| API ruff / black / compileall | clean |
| cv-identity pytest (`FACE_EMBEDDER=stub`) | **30 passed** |
| cv-identity ruff / black / compileall | clean |
| Shared enum parity | 13 enums matched |
| OpenAPI export | valid, 30 paths |
| Web `npm run lint` | 0 errors (1 pre-existing `Pill.jsx` fast-refresh warning) |
| Web `npx prettier --check .` | pass |
| Web `npm run build` | pass |
| `docker compose … config --quiet` | pass |

---

## Known gaps & not executed

1. **Real webcam face run:** MediaPipe load/detection and capture start were
   verified with a fake camera fixture; a full live-person blink/head-turn
   completion + submission through the browser UI was not executed in this
   headless environment.
2. **Real InsightFace model path:** all tests/local compose runs used
   `FACE_EMBEDDER=stub`. The optional `ml` extra (`insightface`, `onnxruntime`)
   and real model weights were not installed/exercised; validate before
   production deployment.
3. **NFR-2 on real hardware:** measured on this host under headless software GL;
   no physical dual-core laptop / hardware GPU / real webcam benchmark. FPS
   target met in CPU-delegate headless run (19.98 FPS); CPU target supported for
   renderer inference (~0.47 core) but not confirmed on a physical dual-core
   laptop with hardware GPU.
4. **NFR-1 with real embedder:** p95 140.61 ms measured with stub; real model
   inference latency not measured.
5. **Platform confirmations:** Windows/WSL2 and macOS cold compose, 8-member
   clone round, and non-admin ruleset enforcement were not executed on this
   single Linux host (carried since M0/M1).
6. **Client-side proof spoofing (by design):** a modified client can forge
   landmark event timestamps; mitigated by randomized one-time challenges,
   expiry, server-side single-face validation, and face-embedding match; passive
   liveness/deepfake detection remains future hardening. Documented in
   `services/cv-identity/README.md`.
