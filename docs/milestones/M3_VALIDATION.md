# M3 Validation & Evidence — Continuous Re-verification

> M3-11 deliverable. Validation executed **2027-01-01** on the local Linux
> (Arch) development host against the rebuilt Docker Compose stack
> (`postgres:16-alpine`, `api`, `cv-identity`, `web`). Raw machine-readable
> inputs are committed under [`docs/evidence/m3/`](../evidence/m3/).
>
> **Scope limitations (stated up front):** the local stack ran with
> `FACE_EMBEDDER=stub` (`stub-deterministic-v1`, no face detection/model
> weights), the browser ran headless Chromium with synthetic Y4M camera feeds
> (software GL / SwiftShader), and no real webcam / real InsightFace model /
> physical dual-core laptop with hardware GPU / Windows / macOS run was
> executed. See [Known gaps](#known-gaps--not-executed).

---

## 1. Environment

| Item | Value |
|---|---|
| Host | Linux (Arch), Intel Core i7-10750H (6C/12T, 2.6 GHz), 12 logical CPUs |
| Compose stack | `postgres:16-alpine` + `services/api` + `services/cv-identity` + `apps/web/client` (nginx) |
| Schema | Alembic head `b3e7c1a4d9f2` — 25 domain tables (+ `alembic_version` = 26), 14 migrations |
| Contract | `docs/API_CONTRACT.md` v0.5.0 — 34 OpenAPI paths, 14 shared enums |
| Embedder | `FACE_EMBEDDER=stub`, `model_version=stub-deterministic-v1` (hashes raw image bytes; **does not detect faces**) |
| Browser | Chromium 155.0.8059.84, Playwright 1.66.1, headless, `--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --use-file-for-fake-video-capture=<y4m>` |
| Web assets | vendored `/mediapipe/wasm/*` + `/models/face_landmarker.task` served from nginx (no external CDN) |
| Accounts | `m2.fresh@example.edu` (blank-camera presence negative), `m2.browser@example.edu` (browser E2E session `ee5ff335-…`), `m2.final@example.edu` / `m2.student@example.edu` (API sweep) |
| Exam | `CS401 Midterm` (`a9c845d1-b9ce-41fa-94a0-619e095cb52d`) |
| M3 config | `REVERIFICATION_INTERVAL_SECONDS=180`, `REVERIFICATION_JITTER_SECONDS=30`, `REVERIFICATION_COOLDOWN_SECONDS=15`, `PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE=30` (defaults from `infra/.env.example`) |

Validation runs used a temporary `REVERIFICATION_COOLDOWN_SECONDS=0` override
for the NFR-1 latency loop only; `infra/.env` was then restored to the
committed defaults (no override in the repo) and the API container recreated.
All other runs used the default `15 s` server cooldown.

---

## 2. NFR-1 — Periodic re-verification round trip (target p95 ≤ 2 s)

The NFR-1 detection-to-alert budget is applied to the in-exam periodic
re-verification round trip:
`POST /api/v1/sessions/{id}/reverification` (API validates session/media/
cooldown → `cv-identity` `POST /api/v1/embedding` → cosine comparison against
the decrypted active reference → `identity_verifications` + `audit_logs`
commit → response), measured client-side with `httpx` on the host against
`http://localhost:8000`. 30 iterations after one warm-up call, all
`201 passed` with `verification_type=periodic`, `confidence_score=1.0`.

| Metric | Min | Median | p95 | Max |
|---|---|---|---|---|
| `POST /api/v1/sessions/{id}/reverification` (30 iters) | 22.48 ms | 25.17 ms | **27.26 ms** | 28.01 ms |
| Warm-up call | — | — | — | 137.04 ms |

- **Result: PASS** — p95 **27.26 ms** vs 2,000 ms budget.
- Raw evidence: [`docs/evidence/m3/nfr1_results.json`](../evidence/m3/nfr1_results.json).
- **Caveat:** measurement uses the deterministic stub embedder with the
  cooldown validation override and pre-warmed process. Real InsightFace
  `buffalo_l` inference adds server time and has not been measured (see gaps).

---

## 3. NFR-2 — In-exam presence monitor FPS / CPU (target ≥ 15 FPS, ≤ 40% CPU on a typical dual-core laptop)

**Method.** Measured on the real `/student/exam` page with the presence monitor
**and** the exam UI active during an `in_progress` session. Fake camera feed
`fake_tom.y4m` (640×480 @ 25 fps, 3 s loop of a single face image); MediaPipe
Face Landmarker `VIDEO` mode, `numFaces: 2`, throttled to the research policy
cap of 20 FPS (`DETECTION_INTERVAL_MS = 50 ms`, deduped on
`video.currentTime`); 15 s steady-state window after start; detection count
from `window.__examPresenceMetrics`, CPU deltas from CDP
`SystemInfo.getProcessInfo` (browser-wide) and `Performance.getMetrics`.

| Metric | Value |
|---|---|
| Detect FPS (15.06 s window) | **17.33 FPS** (261 detects / 15.06 s) |
| Face frames detected | 261 / 261 (100%, exactly 1 face) |
| Source video delivery | 24.9 fps (`currentTime` 15.83 s over 15.06 s wall) |
| Renderer CPU delta | 7.08 s over 15.06 s = 0.47 core = **23.5% of a 2-core budget** |
| Renderer `TaskDuration` | 7.31 s |
| Total browser CPU delta | 36.37 s = 241.5% of 1 core = 20.1% of 12 logical CPUs |
| Per-process CPU delta | renderer 7.08 s, GPU 29.05 s (SwiftShader), browser 0.07 s, video capture 0.17 s |

- **FPS:** **PASS** — 17.33 FPS ≥ 15 FPS target with the exam UI active and a
  genuinely detected face (100% of processed frames).
- **CPU:** supported for renderer-side inference: 0.47 core = 23.5% of a
  dual-core budget, within the 40% target. The headless GPU-process delta
  (29.05 s) is SwiftShader software rasterization overhead, not representative
  of a hardware GPU. The ≤ 40% target is **not conclusively validated on a
  physical dual-core laptop with a hardware GPU**.
- **Finding fixed during validation:** the initial run selected the MediaPipe
  **GPU delegate** under SwiftShader and reached only **5.99 FPS**
  (93 detects / 15.54 s; mean detect 150 ms; GPU-process CPU 148.5 s). M3
  added software-renderer detection (`isSoftwareRendererName`) in
  `src/liveness/mediapipe.js` so software GL (SwiftShader/llvmpipe/software/
  basic render) skips the GPU delegate and uses CPU directly; hardware GPU
  renderers still try GPU first with CPU fallback. Re-running after the fix
  raised the result to 17.33 FPS and cut GPU-process overhead to 29.05 s
  (covered by `src/liveness/mediapipe.test.js`).
- **Throttle change:** M2 throttled at 25 FPS; the M3 research policy uses a
  20 FPS cap because a 66.7 ms throttle quantizes to 12 FPS on 60 Hz rAF and
  would miss the ≥ 15 FPS target. 50 ms yields every third rAF frame (~20 FPS).
- Raw evidence: [`nfr2_results.json`](../evidence/m3/nfr2_results.json),
  [`browser_results.json`](../evidence/m3/browser_results.json).
- **Gap:** real hardware GPU + real webcam + typical dual-core laptop
  confirmation was not executed (no physical webcam/GPU passed through in
  headless automation).

---

## 4. Security, idempotency, retry & error-path negatives

Executed against the live compose stack via API script: **40/40 cases passed**
(raw evidence: [`api_negative_results.json`](../evidence/m3/api_negative_results.json)).
Representative results:

### Session lifecycle

| Case | Expected | Result |
|---|---|---|
| Start own `waiting` session with passed `exam_entry` | `200`, `in_progress` + `started_at` | PASS |
| Start without passed `exam_entry` (no row / latest not passed) | `409` | PASS |
| Repeated start | `409` | PASS |
| Start foreign session / unknown session / malformed UUID | `403` / `404` / `422` | PASS |
| Submit `waiting` session | `409` | PASS |
| Submit own `in_progress` session | `200`, `submitted` + `ended_at` | PASS |
| Repeated submit | `409` | PASS |
| Start / reverify / presence after submit | `409` | PASS |

### Periodic re-verification

| Case | Expected | Result |
|---|---|---|
| First periodic re-verification | `201` `periodic` `passed`, confidence 1.0, GET returns latest periodic row | PASS |
| Immediate second call within cooldown | `409` `"Re-verification cooldown active; retry after 15 seconds"`, no new row | PASS |
| Unsupported media / corrupt bytes / oversized > 5 MB | `415` / `400` / `413` | PASS |
| Re-verification on `waiting` / foreign / unknown session | `409` / `403` / `404` | PASS |
| `cv-identity` stopped → unreachable | `503`, no row persisted, **cooldown not consumed** | PASS |
| Retry after `cv-identity` restart | `201` `periodic` `passed` | PASS |
| Different frame (embedding mismatch) | `201` `periodic` `failed` (`< 0.45` threshold) | PASS |

### Presence events

| Case | Expected | Result |
|---|---|---|
| Create `face_absent` event | `201`, `source=client`, `confidence_score=null`, `model_version=null` | PASS |
| Duplicate same key + same payload on same session | `200`, same row id, no duplicate | PASS |
| Same key different payload / same key other session | `409` | PASS |
| Extra field (`image` base64 payload), naive timestamp, blank idempotency key | `422` | PASS |
| Presence on `waiting` / foreign / unknown session | `409` / `403` / `404` | PASS |
| 30 events in rolling 60 s, 31st call | `429` (`30 events per minute` limit) | PASS |
| Presence after submit | `409` | PASS |

No-/multiple-face `422` mapping and model mismatch `needs_review` are covered
by the cv-identity and API automated suites (the stub embedder does not detect
faces); the live sweep covers the `400/413/415/503` and similarity-threshold
paths.

---

## 5. Privacy verification (NFR-7 / no raw biometrics)

Executed against the live compose stack after all validation runs: **overall
clean** (raw evidence: [`privacy_scan.json`](../evidence/m3/privacy_scan.json)).

- **Schema:** 25 domain tables + `alembic_version` (26), head
  `b3e7c1a4d9f2`. The only image/frame/video/embedding/biometric/bytea-like
  columns are `face_references.embedding_encrypted` (Fernet ciphertext
  `bytea`) and `violation_clips.recording_id` (`uuid` reference) — no frame or
  embedding columns exist in `liveness_challenges`, `identity_verifications`,
  `ai_events`, `audit_logs`, or elsewhere.
- **Content scan:** all 27 text/varchar/jsonb columns scanned for JPEG/PNG/
  base64 markers (`data:image`, `/9j/`, `iVBORw0KGgo`, `base64[,:]`, `JFIF`)
  and long base64-like runs (≥ 200 chars) — **0 matches**.
- **Audit pairing:** 37 `periodic` verification rows (35 passed, 2 failed) =
  **0 unpaired** audit rows; every periodic row has a matching
  `identity_verification_<status>` audit with
  `metadata.verification_type = "periodic"`. Lifecycle audits present
  (`exam_session_started` 5, `exam_session_submitted` 2). Audit metadata keys
  across the whole table are only `challenge_id`, `exam_session_id`,
  `previous_status`, `reason`, `status`, `verification_type`. Append-only
  update/delete/truncate triggers remain present.
- **Presence events:** 17 `face_absent` + 14 `multiple_faces` client rows;
  `confidence_score` and `model_version` are `NULL` on all rows, all
  idempotency keys unique, no frames/embeddings accepted (extra fields
  rejected `422`).
- **Decoupled compute (NFR-5):** `services/api` manifests contain no
  `insightface`, `mediapipe`, `onnxruntime`, `torch`, or `tensorflow`
  dependencies; embedding work stays in `services/cv-identity`.
- **Logs:** API + cv-identity + web container logs (39,367 chars scanned) — no
  raw-frame / base64 / embedding markers.

---

## 6. Browser E2E (Playwright, headless Chromium, fake camera)

### 6.1 Main flow — 21/21 checks passed

Raw output: [`browser_results.json`](../evidence/m3/browser_results.json) /
[`browser_run.log`](../evidence/m3/browser_run.log). Fixture: fake Y4M camera
`fake_tom.y4m` (640×480 single-face loop). The E2E enrolled a reference and a
passed `exam_entry` via the API for `m2.browser@example.edu`, then drove the
real UI:

1. Login leaves `/student/login`; `/student/exam` gate restores the `waiting`
   session with passed `exam_entry` → **Start Exam** ready.
2. Start Exam posts `/start`, transitions to `in_progress`, and renders the
   active exam UI (server-authoritative).
3. Lazy MediaPipe presence monitor loads (vendored assets) and detects exactly
   one face on the fake camera; HUD shows Camera/Active, Presence/Face
   detected, AI Proctoring/Active, Next check countdown.
4. NFR-2 measurement runs inside this same active exam screen (§3).
5. The exam camera canvas capture matches the enrolled browser frame bytes
   (SHA-256 `9280a758…`); required because the stub embedder hashes raw image
   bytes (real InsightFace compares embeddings instead).
6. Reload restores the active session and schedule; the pre-check notice
   appears 10 s before the due time (`Identity re-check in 10s — please face
   the camera.`).
7. Automatic periodic re-verification returns `201` `periodic` `passed`
   (confidence 1.0) and the HUD shows Last check `Passed` with the next check
   scheduled ~180–210 s after `verified_at` (observed due in 197 s).
8. Reload restores `Last check: Passed` from the server and the persisted
   schedule (`sessionStorage` due delta 0 ms), restarting the presence monitor.
9. Submit Exam posts `/submit`, renders the submitted screen, stops the camera
   tracks (`readyState: ended`), and cleans up presence metrics/loop.
10. Reload after submit restores the server `submitted` state.
11. Zero page errors, zero unexpected failed HTTP responses, zero unexpected
    console errors.

Screenshots (captured locally under `/home/sayfeldin/m3_evidence/`, not
committed because binary): `01_m3_start_ready.png`, `02_m3_exam_presence.png`,
`03_m3_precheck_notice.png`, `04_m3_recheck_passed.png`,
`05_m3_reload_restore.png`, `06_m3_submitted.png`,
`07_m3_submitted_restore.png`.

**Note on the stub and byte determinism:** an earlier E2E run failed the
periodic match (`confidence 0.0`) because enrollment captured the frame with
different Chromium GL flags than the E2E browser, producing different JPEG
bytes for the byte-hashing stub. The fixed validation aligns flags and asserts
the exact canvas-capture SHA-256 before the periodic check; the real model path
compares face embeddings, not bytes.

### 6.2 Face-absence negative flow — 6/6 checks passed

Raw output: [`browser_presence_negative.json`](../evidence/m3/browser_presence_negative.json)
/ [`browser_presence_run.log`](../evidence/m3/browser_presence_run.log).
Fixture: `fake_blank.y4m` (640×480 solid gray, no face), `m2.fresh@example.edu`
session in `in_progress`:

1. Presence monitor reports `No face` on the blank camera.
2. Accessible warning strip (`role="alert"`) appears after ~`T_loss`:
   **5921 ms** (`Face not visible — please return to the camera.`).
3. Presence event is posted to the API as `201` `face_absent` client telemetry
   with `source=client`, `confidence_score=null`, `model_version=null`, and
   `presence-…` idempotency key.
4. Metrics confirm zero faces detected (96 detects, 0 face frames).
5. Zero page errors and zero unexpected console errors.

Screenshot: `08_m3_face_absent_warning.png` (local).
The **multiple-faces warning/event path** is covered by Node unit tests
(`src/presence/engine.test.js`) and API tests, not by a two-face browser
fixture.

---

## 7. Automated checks (local run)

| Check | Result |
|---|---|
| API pytest (`services/api/tests`, ephemeral Postgres + migrations) | **80 passed** |
| API ruff / black / compileall | clean |
| Alembic head | `b3e7c1a4d9f2` (14 migrations) |
| cv-identity pytest (`FACE_EMBEDDER=stub`) | **34 passed** |
| cv-identity ruff / black / compileall | clean |
| Shared enum parity | 14 enums matched |
| OpenAPI export | valid, v0.5.0, 34 paths |
| Web `npm test` (`node --test`) | **17 passed** (presence engine/queue/schedule + MediaPipe software-renderer detection) |
| Web `npm run lint` | 0 errors (1 pre-existing `Pill.jsx` fast-refresh warning) |
| Web `npx prettier --check .` | pass |
| Web `npm run build` | pass |
| `docker compose … config --quiet` | pass |
| Live API negative sweep | **40/40** |
| Browser E2E main + presence negative | **21/21** + **6/6** |

---

## Known gaps & not executed

1. **Real webcam / live human subject:** all browser validation used synthetic
   Y4M fixtures. Real-camera lighting, glasses, backlighting, permission-denial
   and device-unplug behavior, and a full live-person periodic re-check through
   the UI were not exercised.
2. **Real InsightFace model path:** all local/CI runs used `FACE_EMBEDDER=stub`.
   The optional `ml` extra (`insightface`, `onnxruntime`) and real model
   weights were not installed or exercised; cv-identity no-face/multiple-face
   `422` behavior and real-model NFR-1 latency remain unvalidated. The browser
   periodic pass matched because the stub hashes identical bytes; real
   embedding similarity behavior through the UI is covered by API/cv tests
   with the stub, not a real model.
3. **NFR-2 on real hardware:** measured on this 6C/12T host in headless
   Chromium with SwiftShader software GL. FPS target met (**17.33 FPS ≥ 15**)
   and renderer CPU 0.47 core ≈ 23.5% of a dual-core budget, but no physical
   dual-core laptop / hardware GPU / real webcam benchmark was run; the GPU
   delegate path on real hardware was not benchmarked.
4. **NFR-1 with real embedder:** p95 27.26 ms measured with stub and a cooldown
   override; real InsightFace inference latency not measured.
5. **NFR-10 network-loss UI:** presence queue retry/backoff/401-stop and
   schedule retry backoff are unit-tested, and API `503`/retry is covered live,
   but browser offline/network-loss transitions were not simulated in the E2E.
6. **Multiple-face browser fixture:** the warning strip/event path is unit- and
   API-tested; the browser E2E used single-face and blank fixtures only.
7. **Platform confirmations:** Windows/WSL2 and macOS cold compose, 8-member
   clone round, and non-admin ruleset enforcement were not executed on this
   single Linux host (carried since M0/M1).
8. **Presence telemetry is not yet enforcement:** `face_absent` /
   `multiple_faces` are persisted as `ai_events` only; violation grouping,
   risk scoring and proctor alerting are M4 scope. M3 never auto-terminates an
   exam.
9. **Client-side spoofing (by design):** a modified client can skip the
   presence monitor, forge presence timestamps, or send a replayed/photo frame;
   M3 mitigates substitution with embedding comparison, single-face checks,
   randomized jitter and a server cooldown, but passive liveness /
   server-initiated sampling remain future hardening (documented in
   `research/continuous_verification/README.md` and
   `services/cv-identity/README.md`).
