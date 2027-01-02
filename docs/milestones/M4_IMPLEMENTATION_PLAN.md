# M4 Implementation Plan — Suspicious Activity Detection (Drafted at M3 Close)

> Scope: **M4 — Suspicious Activity Detection** (Weeks 9–10). With continuous
> re-verification live in M3, M4 turns raw client/AI detections into normalized
> suspicious-activity records and a live cheating-risk score: the web client
> estimates head pose (pitch/yaw/roll) with the existing MediaPipe landmarks,
> raises multiple-person and tab-switch/focus-loss events (plus M3 face-loss
> telemetry), the API ingests and normalizes them into suspected `violations`,
> and a deterministic, versioned risk-fusion module computes a 0–100 score and
> band. No raw frames or embeddings are stored or logged.
>
> Milestone: GitHub Milestone `M4 - Suspicious Activity Detection` (`#5`).
> Issues `M4-01..M4-12` are GitHub issues `#116`–`#127` (see `BOARD.md`), tagged
> to the M4 milestone and added to the project board Backlog.
> Requirements traceability: **FR-2.2** (head pose estimation / `head_turn`),
> **FR-2.4** (multiple-person detection / `person`), **FR-4.1** (tab switch &
> window focus loss / `screen_leave`), **FR-5.1** (violation normalization),
> **FR-5.2** (composite live risk score 0–100 with normal/review/high bands),
> supported by **NFR-1** (detection → risk reflection ≤ 2 s), **NFR-2** (client
> loop ≥ 15 FPS / ≤ 40% CPU), **NFR-7** (no raw biometrics), **NFR-8**
> (foreign-key integrity for violations), **NFR-10** (offline buffering and
> fallback messaging). The frozen contract at M3 close is
> `docs/API_CONTRACT.md` v0.5.0 and must be bumped to **v0.6.0** in M4.
> Out of scope for M4: phone/object detection (`cv-objects`), audio VAD/noise
> (`services/audio`), violation review UI/flags (M5), Gemini assistant/reports
> (M5/M6), and the proctor dashboard (M5).

---

## Definition of Done for M4

- [ ] Suspicious-activity and risk-fusion policy validated in
      `research/suspicious_activity/`: head-pose pitch/yaw/roll thresholds,
      hold/cooldown and aggregation rules; multiple-person and tab-switch
      semantics; event → violation mapping; composite risk formula (weights,
      recency decay, frequency dampening, band thresholds) with a deterministic
      reference simulation; privacy, performance and spoofing limits documented
- [ ] Schema + contract v0.6.0: event/violation/risk shapes documented,
      `packages/shared` types/enums + enum/OpenAPI parity checks updated,
      `docs/database_design.md` updated; migration only if a schema delta is
      required (e.g. safe metadata support on `ai_events`), with tests
- [ ] API suspicious-activity event ingestion: client `head_turn` and
      `tab_switch` events (plus existing `face_absent`/`multiple_faces` path)
      with idempotency, rate limit, ownership/state validation, and strict
      metadata allowlists rejecting frames/base64/embeddings
- [ ] API violation normalization: recorded `ai_events` deterministically map
      to suspected `violations` linked through `violation_events`, with
      normalized read shapes (`session_id`, `type`, `timestamp`, `confidence`,
      `risk_contribution`); read-only list endpoint for a session; no
      auto-confirmation of violations
- [ ] Versioned baseline risk weights (v1, provisional pending Q1/Q2 approval)
      seeded idempotently through a staff-owned script; weights immutable per
      version, new versions appended; documented in research + database design
- [ ] API risk fusion: live 0–100 composite score using versioned weights,
      recency decay and frequency dampening, returning band
      (`normal`/`review`/`high`), `weights_version` and per-type contributions;
      `GET /sessions/{id}/risk` with role/resource scoping; tests
- [ ] Web exam screen estimates head pose from MediaPipe landmarks and emits
      `head_turn` after sustained threshold exceedance; detects multiple faces
      as a `person`/`multiple_faces` signal; detects tab switch/window focus
      loss as `tab_switch` with away duration; accessible warnings and existing
      camera/loop cleanup preserved
- [ ] Web suspicious-activity events reuse the idempotent in-memory queue with
      backoff/offline buffering and same-key retries (NFR-10); risk band /
      event status feedback is shown accessibly without blocking the exam
- [ ] Tests + CI green: API pytest (ingestion, metadata validation,
      normalization, risk scoring, RBAC/state negatives, migration/contract),
      web unit tests (head pose, tab switch, queue/backoff), lint/prettier/build;
      required checks updated only if a job context changes
- [ ] NFR-1/NFR-2 re-measured for event ingestion + risk reflection and the
      head-pose/presence loop; negative/security/privacy checks confirm no
      frames/embeddings in DB or logs; browser E2E (head turn, multi-face,
      tab switch, risk reflection); Windows/macOS + real-webcam + real-hardware
      / calibration gaps stated explicitly in `docs/milestones/M4_VALIDATION.md`
- [ ] `docs/ONBOARDING.md` / `docs/PROGRESS_LOG.md` (dated entry) /
      `docs/supervisor-log.md` / `docs/milestones/README.md` / `BOARD.md`
      updated; contract v0.6.0 frozen; PR `develop → main` squash-merged and
      tagged `v0.5.0`; M4 milestone closed; M5 issues drafted; board cleaned up

---

## Delivery approach

1. **Reuse the M3 monitor loop; add cheap signals.** The presence monitor
   already runs MediaPipe Face Landmarker (`VIDEO` mode, `numFaces: 2`,
   20 FPS cap, 640×480, vendored assets). M4 derives head pose (pitch/yaw/roll)
   from the same landmarks and reuses the face count for multiple-person
   detection; no new model or dependency is added. Tab-switch/focus loss uses
   `visibilitychange` and `window.blur`/`focus` with debounce and away-duration
   tracking. All signals emit metadata only (`direction`, angles, `count`,
   `duration_seconds`, `event` kind) — never images, base64, or embeddings.
2. **Normalized ingestion with strict validation.** Client signals post to a
   dedicated session events endpoint (reusing the M3 idempotency-key + rolling
   rate-limit pattern; existing `presence-events` remains compatible for
   `face_absent`/`multiple_faces`). Only owning students on `in_progress`
   sessions are accepted; duplicates return the existing row (`200`), conflicts
   `409`, bad metadata `422`, abuse `429`, and none of the payloads can carry
   frames. Every row keeps `source=client`, `confidence_score=null`,
   `model_version=null` for client-only signals.
3. **Violations are suspected, not verdicts.** A deterministic rule set maps
   each `ai_event` (from M3/M4) into a suspected `violations` row linked via
   `violation_events` (e.g. `face_absent` → `face_loss`, `multiple_faces` →
   `person`, `head_turn` → `head_turn`, `tab_switch` → `screen_leave`;
   `phone_detected`/`voice_detected` remain schema-ready for later services).
   Aggregation/dedup rules (episode grouping, repeated head turns) come from
   M4-01. Automatic normalization never confirms a violation; human review is
   M5. The normalized API read shape exposes the FR-5.1 fields derived from
   the linked events and current weights.
4. **Risk fusion is a lightweight deterministic module, not a heavy ML
   service.** Scoring lives in `services/api/services/risk.py` (pure functions,
   no ML dependencies) and computes on demand: base weights from the latest
   immutable `risk_weights` version, recency decay (older events contribute
   less), frequency dampening (repeated same-type events have diminishing
   returns), capped at 100; bands follow FR-5.2 defaults (`normal < 30`,
   `review 30–70`, `high > 70`) pending supervisor confirmation of Q2. Live
   scores are computed on read (`GET /sessions/{id}/risk`); `risk_snapshots`
   remains reserved for frozen report generation (M5/M6). Baseline weights v1
   are seeded via a script with a staff `created_by` and are explicitly
   provisional until Q1 is approved (changing values = new version row).
   `services/risk-engine` stays reserved for M5/M6 assistant/report features
   unless the team later decides to graduate scoring there.
5. **Privacy and limitations unchanged.** Frames stay in browser memory and
   are never sent for head pose/activity events; DB/log scans enforce no
   image/base64/embedding payloads. Client-side signals can still be forged by
   a modified client (same residual limitation as M2/M3); server-side sampling
   and passive liveness remain future hardening.

---

## Phase 1 — Design, Schema & API Fusion (Days 1–4)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M4-01 | Research spike `research/suspicious_activity/`: head-pose thresholds/hold/cooldown + aggregation, multiple-person & tab-switch/focus-loss rules, event→violation mapping, composite risk formula (recency decay, frequency dampening, bands), baseline weights v1 proposal (Q1/Q2), privacy/spoofing notes, measurement method + stdlib simulation; update `research/README.md` | — | 5 hr | Jana + Seif |
| M4-02 | Schema + contract v0.6.0: event ingestion / violation normalization / risk summary endpoints & canonical types; migration if needed (e.g. safe metadata support on `ai_events`); `packages/shared` types/enums; `docs/API_CONTRACT.md` v0.6.0; `docs/database_design.md`; contract/migration tests | M4-01 | 6 hr | Hana + Rodaina + sayfeldinn |
| M4-03 | API suspicious-activity event ingestion: `POST /api/v1/sessions/{id}/events` for client `head_turn` / `tab_switch` (shared validation with M3 presence events), metadata allowlist + payload-size rejection, idempotency, rate limit, active-session/ownership/RBAC, tests | M4-02 | 5 hr | Moatasem + Refaat |
| M4-04 | API violation normalization: map `ai_events` (M3 presence + M4 activity) to suspected `violations` + `violation_events` links with aggregation/dedup rules; normalized read shape and `GET /api/v1/sessions/{id}/violations` (role-scoped, read-only); no auto-confirm; tests | M4-02, M4-03 | 6 hr | Moatasem + Refaat |
| M4-05 | Versioned risk weights baseline: provisional v1 weights for all `ai_event_type` values, idempotent seed script with staff owner (`created_by` FK), immutable-version checks and docs (pending Q1/Q2 approval); tests | M4-01, M4-02 | 4 hr | Hana + Rodaina |
| M4-06 | API risk fusion module + live risk endpoint: deterministic 0–100 score from events/violations, recency decay, frequency dampening, bands, `weights_version`, per-type contributions; `GET /api/v1/sessions/{id}/risk` with role/resource scoping; unit + API tests | M4-04, M4-05 | 8 hr | Moatasem + Refaat |

## Phase 2 — Web Suspicious Activity Detection (Days 4–8)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M4-07 | Web head-pose & multiple-person monitoring: derive pitch/yaw/roll from MediaPipe Face Landmarker landmarks, threshold/hold/cooldown state machine, `head_turn` + `multiple_faces` event emission, accessible warnings, loop/camera cleanup; Node unit tests | M4-02, M4-03, M4-06 | 8 hr | Adel + Huda |
| M4-08 | Web tab-switch / window focus-loss monitoring: `visibilitychange` + `blur`/`focus` debounce, away-duration tracking, `tab_switch` event with idempotent key, retry/offline buffering reuse, accessible warning; Node unit tests + NFR-10 fallback messaging | M4-02, M4-03, M3-07 | 5 hr | Adel + Huda |
| M4-09 | Web suspicious-activity UX + risk status: non-blocking warnings/counters for head-turn, multi-face, tab-switch; fetch/subscribe to live risk score & band display accessibly with fallback when unreachable; reload/session restore preserved; lint/build | M4-06, M4-07, M4-08 | 6 hr | Adel + Huda |

## Phase 3 — Tests, Validation & Closeout (Days 8–10)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M4-10 | M4 tests + CI: API pytest (ingestion validation/idempotency/rate-limit, violation normalization, risk scoring/bands/weights, migration/contract/RBAC negatives), web unit tests, lint/prettier/build; update required checks only if a job context changes | M4-03..M4-09 | 6 hr | Ahmed + Hana |
| M4-11 | M4 performance & security validation: NFR-1 event→risk reflection p95 ≤ 2 s, NFR-2 presence + head-pose loop FPS/CPU budget, negative tests (foreign/waiting/submitted, duplicate/conflict keys, payload with frames rejected, rate limit), privacy/log scans, browser E2E (head turn, multi-face, tab switch, risk reflection); gaps recorded in `docs/milestones/M4_VALIDATION.md` | M4-04, M4-06..M4-10 | 5 hr | Seif + Jana + Ahmed |
| M4-12 | M4 closeout: docs (`ONBOARDING`, `PROGRESS_LOG` dated entry, `supervisor-log`, plan checkboxes, `milestones/README`, `BOARD`), contract v0.6.0 freeze, release PR `develop → main` + tag `v0.5.0`, close M4 milestone, draft M5 issues, retro | M4-01..M4-11 | 3 hr | sayfeldinn |

---

## Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | False head-turn alerts from normal reading/writing posture | High | Medium | Thresholds + hold/cooldown + frequency dampening from research; warnings before violations; tunable weights; validate with synthetic + documented real-camera gap |
| 2 | Head-pose derivation adds CPU over the NFR-2 budget | Medium | Medium | Reuse the existing MediaPipe landmark result already computed by M3 loop; derive angles cheaply; no second model; measure alongside exam UI |
| 3 | Tab-switch/blur events double-fire or fire on permission dialogs | Medium | Medium | Debounce/hold, episode idempotency key, duration threshold; controlled `visibilitychange` + blur/focus pairing; unit tests + browser E2E |
| 4 | Risk weights/bands unresolved by supervisor (Q1/Q2) block implementation | Medium | High | Ship provisional versioned v1 baseline from research, clearly flagged; immutable versions allow later approved values without code changes; supervisor sign-off tracked in open decisions |
| 5 | Violation normalization mistaking detections for confirmed cheating | Low | High | Violations always created `suspected`; normalization rules deterministic + tested; no auto-confirm; review workflow remains M5 |
| 6 | New event metadata becomes a covert image/biometric channel | Low | High | Strict allowlists + size caps + reject unknown/base64/image fields (`422`); no frames/embeddings; privacy scan in M4-11 |
| 7 | Risk score unstable due to clock skew/duplicate events | Medium | Medium | Server `received_at` anchors decay; idempotency keys unique; deterministic pure scoring with fixed evaluation timestamp in tests |
| 8 | Scope creep into phone/audio/dashboard/review | Medium | Medium | Explicit M4 boundary in plan; phone/audio/dashboard/review deferred; schema-ready event types only |

---

## Exit Checklist (paste into M4 milestone description)

- [ ] All Definition of Done items checked
- [ ] `alembic current` == head on fresh `docker compose down -v && up --build`; migration documented in `database_design.md`
- [ ] All CI jobs green; required checks updated only if needed
- [ ] Browser E2E on Linux (head turn, multi-face, tab switch, risk reflection), reload restore, failure/retry paths verified; gaps (real webcam, Windows/macOS, risk calibration) stated
- [ ] NFR-1/NFR-2 evidence in `docs/milestones/M4_VALIDATION.md`; privacy/log scan clean
- [ ] `docs/API_CONTRACT.md` v0.6.0 frozen; `packages/shared` parity; OpenAPI valid
- [ ] Risk weights v1 seeded and versioning documented; Q1/Q2 decisions recorded
- [ ] `PROGRESS_LOG.md` dated M4 entry; `supervisor-log.md` updated
- [ ] PR `develop → main` squash-merged, tag `v0.5.0`, M4 milestone closed
- [ ] M5 issues drafted and tagged to `M5 - Instructor Dashboard`
- [ ] Retro held; board cleaned up

---

## References

- Requirements: `docs/REQUIREMENTS_ANALYSIS.md` §4.2 (FR-2.2, FR-2.4), §4.4 (FR-4.1), §4.5 (FR-5.1, FR-5.2), §5.1 (NFR-1, NFR-2), §5.3 (NFR-7, NFR-8), §5.4 (NFR-10)
- Database design: `docs/database_design.md` §7.5 (`exam_sessions`), §7.7 (`ai_events`, `violations`, `violation_events`), §7.8 (`risk_weights`, `risk_snapshots`), §5 D18–D28, §11 Q1/Q2/Q9/Q11/Q16
- API contract: `docs/API_CONTRACT.md` v0.5.0 (frozen at M3 close; bumped in M4-02)
- M3 plan + validation: `docs/milestones/M3_IMPLEMENTATION_PLAN.md`, `docs/milestones/M3_VALIDATION.md`
- Research: `research/continuous_verification/`, `research/face_recognition/`
