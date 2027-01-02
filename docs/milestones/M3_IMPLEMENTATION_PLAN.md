# M3 Implementation Plan — Continuous Re-verification (Drafted at M2 Close)

> **Status: COMPLETE** — released `v0.4.0` (2027-01-01); all 12 issues
> (`#100`–`#111`) closed. Validation evidence: [`M3_VALIDATION.md`](./M3_VALIDATION.md).

> Scope: **M3 — Continuous Re-verification** (Weeks 7–8). With pre-exam liveness
> complete in M2, M3 keeps identity verified **during an active exam session**:
> the API gains the session lifecycle (`waiting → in_progress → submitted`),
> periodic face-embedding re-checks against the active encrypted reference, and
> face-presence/dropout event ingestion; the web exam screen runs a throttled
> MediaPipe face-presence monitor and scheduled re-verification prompts without
> storing or logging raw frames or embeddings.
>
> Milestone: GitHub Milestone `M3 - Continuous Re-verification` (`#4`). Issues
> `M3-01..M3-12` are GitHub issues `#100`–`#111` (see `BOARD.md`), tagged to
> the M3 milestone and added to the project board Backlog.
> Requirements traceability: **FR-1.4** (continuous re-verification),
> **FR-2.1** (face presence / `face_loss` after `T_loss`, e.g. 5 s),
> **NFR-1** (re-check round trip ≤ 2 s p95 target), **NFR-2** (client loop
> ≥ 15 FPS, ≤ 40% CPU target), **NFR-5** (decoupled ML service), **NFR-7** (no
> raw biometric storage), **NFR-10** (network-loss fallback messaging). The
> frozen contract at M2 close is `docs/API_CONTRACT.md` v0.4.0 and must be
> bumped to **v0.5.0** in M3.

---

## Definition of Done for M3

- [x] Continuous re-verification cadence, face-presence/dropout thresholds
      (`T_loss`), and failure policy validated in `research/continuous_verification/`
      and documented (privacy, performance, spoofing limits)
- [x] Schema + contract v0.5.0: migration on `a7c4e9b1d2f3` adds `periodic` to
      `verification_type` (re-verification rows); session lifecycle and presence
      event shapes documented; `packages/shared` types/enums + enum/OpenAPI
      parity checks updated; `docs/database_design.md` updated
- [x] API session lifecycle: `POST /api/v1/sessions/{id}/start` (only with a
      passed `exam_entry` verification; `waiting → in_progress`, sets
      `started_at`) and `POST /api/v1/sessions/{id}/submit`
      (`in_progress → submitted`, sets `ended_at`), with RBAC, state-conflict
      errors, and tests
- [x] API periodic identity re-verification (`POST /api/v1/sessions/{id}/reverification`):
      owning student on an `in_progress` session submits a frame; API delegates
      embedding to `cv-identity` (`/api/v1/embedding`), compares against the
      active encrypted reference (0.60 pass / 0.45 review), persists a
      `periodic` `identity_verifications` row + audit log, enforces cooldown,
      never stores/logs frames or embeddings
- [x] API face-presence/dropout ingestion (`POST /api/v1/sessions/{id}/presence-events`)
      records face-present/dropout/multiple-face events (idempotent, active
      session only, no raw frames) using existing detection events; `face_loss`
      after `T_loss` threshold is documented and emitted client-side
- [x] Web exam screen monitors face presence via MediaPipe Face Landmarker
      during an active session, shows face-loss / multiple-face warnings, and
      cleans up camera tracks on submit/logout
- [x] Web periodic re-verification prompts on schedule with jitter, captures the
      final frame, submits to the API, and handles passed / needs_review /
      failed / retry / 503 / expired-session states accessibly; reload restores
      active session + verification state
- [x] Tests + CI green: API pytest (lifecycle, re-verification, presence events,
      contract/migration, RBAC negatives), cv-identity tests, web
      lint/prettier/build; required checks updated if a job context changes
- [x] NFR-1/NFR-2 re-measured for periodic re-check + presence monitor;
      negative/privacy checks confirm no frames/embeddings in DB or logs;
      Windows/macOS + real-webcam + real-InsightFace gaps stated explicitly
- [x] `docs/ONBOARDING.md` / `docs/PROGRESS_LOG.md` (dated entry) /
      `docs/supervisor-log.md` / `docs/milestones/README.md` / `BOARD.md`
      updated; PR `develop → main` squash-merged and tagged `v0.4.0`; M3
      milestone closed; M4 issues drafted; board cleaned up

---

## Delivery approach

1. **Session lifecycle gates continuous checks.** A student may `start` only a
   `waiting` session that already has a `passed` `exam_entry` verification
   (M2); start sets `status=in_progress` + `started_at`. Submit transitions
   `in_progress → submitted` + `ended_at`. Both are student-owned and
   server-authoritative (web restores state after reload).
2. **Periodic embedding re-check, not full liveness re-challenge.** At an
   interval (configurable, randomized/jittered client-side) the browser grabs a
   frame and calls `POST /api/v1/sessions/{id}/reverification`. The API calls
   `cv-identity` `POST /api/v1/embedding` (exactly one face, versioned model),
   compares with the encrypted active `face_references` vector (same 0.60 pass /
   0.45 review thresholds), inserts an `exam_entry`-linked `identity_verifications`
   row with `verification_type=periodic`, and writes an `audit_logs` row. No
   challenge row is needed; a short server-enforced cooldown prevents flooding.
3. **Face presence/dropout is telemetry, not a new table.** The browser loop
   tracks face presence / face count and emits `face_absent` / `multiple_faces`
   events (`POST /api/v1/sessions/{id}/presence-events`) with an idempotency
   key; the API validates session ownership/state and persists into `ai_events`
   (existing schema) for later M4 violation/risk fusion. `face_loss` after
   `T_loss` (target 5 s) is enforced client-side and surfaced as a warning.
4. **Privacy unchanged (NFR-7):** final frames are processed in memory and
   discarded; only status/confidence/model_version/timestamps and presence
   event metadata are stored; logs never contain frames, base64 images, or
   embeddings.
5. **Known limitations carried from M2:** client-side proofs/events can be
   spoofed by a modified client; passive/deepfake liveness and server-side
   frame sampling are future hardening. Periodic checks mitigate substitution
   but do not make the client trusted.

---

## Phase 1 — Design, Schema & API Lifecycle (Days 1–4)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M3-01 | Research spike `research/continuous_verification/`: re-check cadence/jitter, face-presence & `T_loss` rules, dropout signal semantics, failure/retry policy, privacy and performance measurement method; update `research/README.md` | — | 5 hr | Jana + Seif |
| M3-02 | Schema + contract v0.5.0: migration on `a7c4e9b1d2f3` adding `periodic` to `verification_type`; session start/submit, periodic re-verification, presence-event schemas; `packages/shared` types/enums; `docs/API_CONTRACT.md` v0.5.0; `docs/database_design.md`; contract/migration tests | M3-01 | 6 hr | Hana + Rodaina + sayfeldinn |
| M3-03 | API session lifecycle: `POST /sessions/{id}/start` (requires passed `exam_entry` verification, `waiting → in_progress`, `started_at`, state/ownership errors) and `POST /sessions/{id}/submit` (`in_progress → submitted`, `ended_at`); tests | M3-02 | 5 hr | Hana + Rodaina |
| M3-04 | API periodic identity re-verification: `POST /sessions/{id}/reverification` multipart frame on `in_progress` session → cv-identity embedding call → decrypt active reference + cosine thresholds → `periodic` verification row + audit; cooldown; 503/422/409 semantics; tests | M3-02, M3-03 | 8 hr | Moatasem + Refaat |
| M3-05 | API face-presence/dropout events: `POST /sessions/{id}/presence-events` (face present / `face_absent` / `multiple_faces`) → `ai_events` with idempotency key, ownership/state/rate-limit validation; no raw frames; tests | M3-02, M3-03 | 5 hr | Moatasem + Refaat |
| M3-06 | cv-identity embedding-path readiness for periodic checks: confirm `/api/v1/embedding` reuse (lazy model, per-request in-memory image, version consistency), document timeout/error mapping, extend tests for image/no-face/multiple-face/InsightFace-unavailable + repeated-call smoke; update README | M2-04 | 4 hr | Jana + Seif |

## Phase 2 — Web Monitoring & Re-verification (Days 4–8)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M3-07 | Web active-exam presence monitor: shared MediaPipe Face Landmarker loop in the exam view, face presence/count tracking, `T_loss` timer emits `face_absent` + warning banner, multiple-face warning, throttled loop and clean camera shutdown; presence state-machine unit checks | M3-02, M3-05 | 8 hr | Adel + Huda |
| M3-08 | Web periodic re-verification flow: schedule periodic checks with jitter from policy, pre-check notice, capture frame + submit, handle passed / needs_review / failed / retry / 503 / expired-session states accessibly, stop tracks on cancel/logout | M3-04, M3-07 | 8 hr | Adel + Huda |
| M3-09 | Web session lifecycle + restore: wire start/submit to API inside the exam gate, show session status/countdown, restore `in_progress` session + latest verification after reload, logout/submit cleanup; lint/build | M3-03, M2-09 | 6 hr | Adel + Huda |

## Phase 3 — Tests, Validation & Closeout (Days 8–10)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M3-10 | M3 tests + CI: extend API pytest (lifecycle, re-verification, presence events, contract/migration, RBAC negatives), cv-identity tests, web lint/prettier/build; update required checks if job contexts change | M3-03..M3-09 | 6 hr | Ahmed + Hana |
| M3-11 | Performance & security validation: NFR-1 periodic re-check round-trip p95 (≤ 2 s target), NFR-2 presence-loop FPS/CPU budget alongside exam UI, negative tests (foreign/waiting/submitted session, cooldown abuse, no/multiple face, duplicate idempotency key, cv-identity down), privacy/log scans, browser E2E; record gaps in `docs/milestones/M3_VALIDATION.md` | M3-04, M3-06..M3-10 | 5 hr | Seif + Jana + Ahmed |
| M3-12 | M3 closeout: docs (`ONBOARDING`, `PROGRESS_LOG` dated entry, `supervisor-log`, plan checkboxes, `milestones/README`, `BOARD`), contract v0.5.0 freeze, release PR `develop → main` + tag `v0.4.0`, close M3 milestone, draft M4 issues, retro | M3-01..M3-11 | 3 hr | sayfeldinn |

---

## Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | Re-verification frequency too high interrupts exams / too low misses substitution | Medium | Medium | Research cadence + jitter (M3-01); configurable interval; server cooldown; pre-check notice |
| 2 | Camera/MediaPipe loop alongside exam UI hurts client performance (NFR-2) | Medium | Medium | Reuse one landmarker instance; throttled detection loop (20 FPS cap); face presence sampling cheaper than full challenge; software-renderer GPU-delegate skip; measure on available hardware + document gaps |
| 3 | False face-loss alerts from lighting/glasses/head turns | Medium | Medium | Hysteresis + `T_loss` (~5 s) + warning-only UX in M3; threshold tuning documented; event idempotency |
| 4 | Re-verification rows mistaken for exam-entry gate | Low | High | Separate `periodic` verification type; gate only reads latest `exam_entry` passed row; contract/tests enforce |
| 5 | Same-person photo/recorded replay during periodic check | Medium | High | Server-side single-face check + embedding match; randomized jitter; document residual client-trust limitation |
| 6 | Raw frames/embeddings leaked via new endpoints/logs | Low | High | In-memory only; no image columns; audit metadata only; privacy tests + log scan (M3-11) |

---

## Exit Checklist (paste into M3 milestone description)

- [x] All Definition of Done items checked
- [x] `alembic current` == head on fresh `docker compose down -v && up --build`; enum migration documented in `database_design.md`
- [x] All CI jobs green (including cv-identity); required checks updated if needed
- [x] Browser E2E on Linux (start session → monitor → periodic re-verification → submit), reload restore, failure/retry paths verified; gaps (real webcam, Windows/macOS) stated
- [x] NFR-1/NFR-2 evidence in `docs/milestones/M3_VALIDATION.md`; privacy/log scan clean
- [x] `docs/API_CONTRACT.md` v0.5.0 frozen; `packages/shared` parity; OpenAPI valid
- [x] `PROGRESS_LOG.md` dated M3 entry; `supervisor-log.md` updated
- [x] PR `develop → main` squash-merged, tag `v0.4.0`, M3 milestone closed
- [x] M4 issues drafted and tagged to `M4 - Suspicious Activity Detection`
- [x] Retro held; board cleaned up

---

## References

- Requirements: `docs/REQUIREMENTS_ANALYSIS.md` §4.1 (FR-1.4), §4.2 (FR-2.1), §5.1 (NFR-1, NFR-2), §5.2 (NFR-5), §5.3 (NFR-7), §5.4 (NFR-10)
- Database design: `docs/database_design.md` §7.2 (`identity_verifications`), §7.5 (`exam_sessions`), detection tables (`ai_events`)
- API contract: `docs/API_CONTRACT.md` v0.4.0 (frozen at M2 close; bumped in M3-02)
- M2 plan + validation: `docs/milestones/M2_IMPLEMENTATION_PLAN.md`, `docs/milestones/M2_VALIDATION.md`
- M3 validation + evidence: `docs/milestones/M3_VALIDATION.md`, `docs/evidence/m3/`
- M4 plan: `docs/milestones/M4_IMPLEMENTATION_PLAN.md`
