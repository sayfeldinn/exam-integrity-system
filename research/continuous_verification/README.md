# continuous_verification — research spike (M3-01)

Design validation for continuous identity re-verification and face-presence
monitoring during an active exam session (FR-1.4, FR-2.1, NFR-1, NFR-2,
NFR-7, NFR-10).

**Status:** graduated into M3 — thresholds and state machines are mirrored in
`apps/web/client/src/presence/` (presence monitor + re-check scheduling) and
`services/api` (`periodic` verification rows, presence-event ingestion,
server cooldown). This folder keeps the reference simulation, policy, and
measurement method.

## Policy summary

### Periodic re-verification cadence (FR-1.4)

| Parameter | Value | Rationale |
|---|---|---|
| Interval | `180 s` (3 min) — `REVERIFICATION_INTERVAL_SECONDS` | Frequent enough to catch substitution, sparse enough not to interrupt a 90-minute exam (≈ 25–30 checks). |
| Jitter | `+0…30 s` — `REVERIFICATION_JITTER_SECONDS` | Client adds uniform random jitter per check so multiple students are not probed in lockstep and a recorded replay cannot rely on a fixed cadence. |
| Pre-check notice | `10 s` before due | Countdown notice gives the student time to return to the camera before the frame is captured. |
| Server cooldown | `15 s` — `REVERIFICATION_COOLDOWN_SECONDS` | Server-enforced floor between persisted `periodic` rows; rejects flooding even with a modified client (`409`, detail includes `retry after N seconds`). |
| Capture | Single JPEG frame from the active monitor stream (≤ 5 MB) | No video stream leaves the browser; only one frame is uploaded to the API → `cv-identity /api/v1/embedding`. |
| Match thresholds | cosine `≥ 0.60` pass, `≥ 0.45` needs_review, `< 0.45` failed | Identical to M1/M2 enrollment and exam-entry thresholds. Different `model_version` or unreadable reference → `needs_review` with `confidence_score: null`. |
| Persistence | `identity_verifications` row with `verification_type = periodic` + paired `audit_logs` row | Result/confidence/model/timestamps only; never frames or embeddings (NFR-7). |

### Face presence & dropout rules (FR-2.1)

| Parameter | Value | Rationale |
|---|---|---|
| `T_loss` | `5000 ms` | Face absence must persist for ~5 s before a warning banner and a `face_absent` event are emitted. Short look-aways/head turns do not alert. |
| Multiple-face hold | `1000 ms` | One extra face must persist ~1 s before a `multiple_faces` warning/event — avoids flicker from reflections/background passers-by. |
| Recovery hysteresis | `500 ms` | Warning clears only after exactly one face is stable for 0.5 s, avoiding warning flapping at the detection boundary. |
| Event granularity | One event per episode | Each absent/multiple episode emits one idempotent `face_absent` / `multiple_faces` `ai_events` row; retries reuse the same `idempotency_key`. |
| Detection loop | MediaPipe Face Landmarker `VIDEO` mode, `numFaces: 2`, throttled to a `20 FPS` cap (`50 ms` min interval, ~15–20 FPS after 60 Hz rAF quantization), deduped on `video.currentTime` | Meets NFR-2 ≥ 15 FPS with margin (a 66.7 ms throttle quantizes to 12 FPS on 60 Hz rAF) while keeping CPU low alongside exam UI; reuses the lazy local-assets loader/instance from M2. |
| Presence event rate limit | `30 events / 60 s / session` — `PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE` | Server rejects abuse with `429`; normal episodes are far below the limit. |
| Heartbeat | Not persisted in M3 | Only `face_absent` and `multiple_faces` exist in `ai_event_type`; recovery is client-side UI state. Avoids an extra enum migration and low-value event writes. |

`T_loss` is enforced client-side in M3 (warning + `face_absent` event). The API
only accepts `face_absent` / `multiple_faces` for `in_progress` sessions of the
owning student, dedupes on `idempotency_key` (unique `ai_events` column), and
persists metadata into the existing `ai_events` table (`source = client`,
`confidence_score = null`, `model_version = null`). Risk/violation fusion stays
in M4.

### Failure / retry UX policy (without terminating the exam)

| Situation | Server response | Client behavior |
|---|---|---|
| Match passes | `201`, `status = passed` | Brief success notice, close dialog, schedule next interval from `verified_at`. |
| Match needs review | `201`, `status = needs_review` | Non-blocking warning; student continues exam; next regular check scheduled from `verified_at`. |
| Match failed | `201`, `status = failed` | Non-blocking warning with **Retry now** and **Continue exam**; repeated failures increment a visible counter and tell the student to contact the proctor. The exam is never auto-terminated. |
| No / multiple faces | `422`, no row persisted | Prompt to keep exactly one face in a well-lit frame; retry immediately (no cooldown consumed). |
| Oversized / bad image | `413` / `400` / `415` | Prompt to retry; no row persisted. |
| Cooldown active | `409` with `retry after N seconds` | Countdown shown; retry enabled after the server window. |
| `cv-identity` unavailable / timeout | `503` | Non-blocking notice; automatic retry with backoff (15 s, 30 s, max 60 s) while the exam continues; manual retry available. |
| Network loss | `ApiUnreachableError` | Same backoff retry as `503`; exam answers stay local; re-check resumes when online (NFR-10). |
| Session no longer active | `409` non-active state / `403` / `404` | Refresh server session state and stop the monitor/checks; if the server reports `submitted` show the submitted screen, otherwise show a blocked notice. |
| Out-of-order presence events | duplicate `idempotency_key` | Server returns existing row (`200`) instead of inserting a duplicate; client retries with the same key. |

### Failure/retry UX for presence events

- Presence events are telemetry and **never block the exam UI**.
- Network/API failures are retried with the same `idempotency_key` (bounded
  in-memory queue; one retry timer, exponential delay); failures are silent in
  the console.
- A `401` triggers the existing auth logout path; the monitor unmounts and
  stops all camera tracks.

## Privacy posture (NFR-7)

- Frames are captured in memory, uploaded once over HTTP to the API, forwarded
  to `cv-identity` for the embedding call, and discarded; the browser never
  records or uploads video.
- Embeddings live only in process memory for the duration of the request. The
  API stores only `status`, `confidence_score`, `model_version`, timestamps,
  and IDs in `identity_verifications`; the audit row contains metadata
  (`verification_type`, session ID, reason) only.
- `ai_events` presence rows contain only `source`, `event_type`,
  `occurred_at`, `received_at`, `idempotency_key`; `confidence_score` and
  `model_version` are `null`.
- No request/response logging of multipart bodies or embedding vectors; tests
  and the M3 validation scan DB rows, audit metadata, and container logs for
  frame/embedding markers.
- Reference embeddings remain Fernet-encrypted (`face_references`).

## Residual limitations

- **Client trust:** a modified client can skip the monitor, forge presence
  timestamps, or send a replayed photo instead of the live camera frame. M3
  mitigates substitution with server-side embedding comparison against the
  encrypted active reference, single-face validation, randomized jitter, and
  server cooldown; it does not make the client trusted. Passive/deepfake
  liveness and server-initiated frame sampling remain future hardening.
- **False face-loss alerts:** backlighting, occlusions, or faces leaving the
  frame trigger warnings after `T_loss`; M3 treats them as warnings/telemetry,
  not automatic termination, and thresholds are tunable in research.
- **Clock skew:** occurrence timestamps come from the browser clock; the server
  records `received_at` independently and accepts timezone-aware timestamps.

## FPS / CPU + round-trip measurement method

- **NFR-1 (periodic re-check round trip, target p95 ≤ 2 s):** after one warm-up
  call, `POST /api/v1/sessions/{id}/reverification` with a 640×480 JPEG frame
  is timed client-side (`httpx`) for 30 iterations spaced past the configured
  cooldown (or with cooldown disabled for the benchmark), measuring
  API → cv-identity `/api/v1/embedding` → cosine match → DB commit → response.
  Report min/median/p95/max in milliseconds. Environment: local Linux host,
  Docker Compose, `FACE_EMBEDDER=stub` (`stub-deterministic-v1`).
- **NFR-2 (presence monitor, target ≥ 15 FPS, ≤ 40% CPU on a typical dual-core
  laptop):** count `detectForVideo` calls over a 15 s steady-state window after
  a 2.5 s warm-up, with a 640×480 fake Y4M camera stream in headless Chromium,
  15 FPS throttle, reading renderer CPU deltas via CDP
  (`SystemInfo.getProcessInfo` / `Performance.getMetrics`) and normalizing to
  one core. Run 3× and report median; state desktop-vs-headless, delegate
  (GPU/CPU), hardware (`lscpu`, RAM), browser version, and whether the actual
  exam UI (presence monitor + periodic dialog) was running.
- **Baseline references:** M2 measured pre-exam liveness at 19.98 detect FPS
  with ~0.47 incremental renderer core under headless software GL; M3
  re-measures the throttled 15 FPS presence loop and periodic capture. Stated
  gaps: real webcam/human subject, real InsightFace model latency, physical
  dual-core laptop with hardware GPU, Windows/macOS.

## Prototype simulation

`simulate.py` is a pure-stdlib reference implementation of the presence state
machine and jittered schedule. It asserts the policy invariants above and
prints a JSON summary (thresholds, simulated event timeline, schedule samples).

```bash
cd research/continuous_verification
python3 simulate.py
```

`requirements.txt` records that no third-party packages are required (the
spike deliberately avoids adding ML dependencies to `services/api` or
committing model weights).

## Graduation decision

**Accepted** for M3:
- Server-side periodic embedding re-check (`verification_type = periodic`,
  cooldown + audit) reuses the existing `cv-identity /api/v1/embedding` path
  and M1/M2 thresholds — no new model dependency.
- Face-presence events reuse `ai_events` with `face_absent` / `multiple_faces`
  and existing unique `idempotency_key`; no new table/column needed.
- `T_loss = 5 s`, holds, jitter, and failure policy are simple, explainable,
  and mirrored in `apps/web/client/src/presence/` with Node unit checks.
