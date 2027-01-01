# M2 Implementation Plan — Liveness Detection (Drafted at M1 Close)

> **Status: COMPLETE** — released `v0.3.0` (2027-01-01); all 12 issues
> (`#85`–`#96`) closed. Validation evidence: [`M2_VALIDATION.md`](./M2_VALIDATION.md).

> Scope: **M2 — Liveness Detection** (Weeks 5–6 in the original timeline). Ship a
> real pre-exam identity verification flow: the web client runs a randomized
> liveness challenge locally, `services/cv-identity` validates the liveness
> proof + extracts a face embedding, and `services/api` matches it against the
> student's encrypted active face reference and records an `exam_entry`
> `identity_verifications` row.
>
> Milestone: GitHub Milestone `M2 - Liveness Detection` (`#3`). Issues
> `M2-01..M2-12` are GitHub issues `#85`–`#96` (see `BOARD.md`), tagged to
> `M2 - Liveness Detection` and added to the project board Backlog. Requirements traceability:
> **FR-1.3** (liveness detection), **NFR-1** (detection-to-alert latency ≤ 2 s,
> applied here as verification round-trip budget), **NFR-2** (client-side
> landmarking ≥ 15 FPS, ≤ 40% CPU on a typical dual-core laptop), **NFR-5**
> (decoupled ML service), **NFR-7** (no raw biometric storage). The frozen API
> contract at M1 close is `docs/API_CONTRACT.md` v0.3.0 and must be bumped to
> **v0.4.0** in M2.

---

## Definition of Done for M2

- [x] Liveness approach validated in `research/liveness/`: randomized active
      challenge (blink + head-turn) with documented thresholds, limitations
      (client-side proof spoofing risk), and measured FPS/CPU basis
- [x] `services/cv-identity` runs as a decoupled FastAPI service (own
      Dockerfile/uv project/compose service) exposing `/health`, face embedding
      extraction and liveness verification; API does not import InsightFace/
      MediaPipe into its event loop
- [x] API adds exam-session bootstrap + one-time liveness challenge issuance +
      `exam_entry` identity verification orchestration, with RBAC/resource
      scoping (student own session/exam only), replay/expiry protection, and
      `identity_verifications` persistence (no raw frames/embeddings/live
      embeddings stored)
- [x] Enrollment endpoint delegates embedding extraction to `cv-identity`
      (single model/version boundary; M1 public contract response unchanged
      apart from additive version bump if needed)
- [x] Web client runs MediaPipe Face Landmarker in-browser (≥ 15 FPS target),
      guides the student through the randomized challenge, captures the final
      frame, submits the proof/frame, and handles passed / failed / needs_review
      / unavailable / retry states with accessible labels & keyboard support
- [x] Gate: a student cannot reach the exam screen without a passed
      `exam_entry` verification for the current session; refresh/reload restores
      the latest verification state
- [x] Backend + cv-identity tests green in CI (`api-tests` stays green; new
      cv-identity test job + compose validation; OpenAPI/enum parity checks)
- [x] NFR evidence recorded: verification round-trip ≤ 2 s (p95, local compose
      target) and client landmark loop ≥ 15 FPS / ≤ 40% CPU on available
      hardware + teammate confirmation gap noted
- [x] `packages/shared` + `docs/API_CONTRACT.md` v0.4.0 updated for every new
      endpoint/type/enum before merge; `docs/database_design.md` updated if a
      migration adds `liveness_challenges`
- [x] `docs/ONBOARDING.md` / `docs/PROGRESS_LOG.md` (dated entry) /
      `docs/supervisor-log.md` / `docs/milestones/README.md` updated; PR
      `develop → main` squash-merged and tagged `v0.3.0`; M2 milestone closed;
      M3 issues drafted; board cleaned up

---

## Delivery approach (what "liveness" means for M2)

1. **Active challenge, randomized per attempt:** the API issues a one-time,
   short-lived challenge bound to the student + exam session (e.g. sequence drawn
   from blink twice / turn head left / turn head right / smile). The sequence is
   not guessable in advance, which defeats a static photo and a generic
   pre-recorded clip.
2. **Client-side landmarking (NFR-2):** the browser uses MediaPipe Face Landmarker
   (WASM + local model assets, lazy-loaded, frame loop throttled) to compute eye
   aspect ratio/blink and head yaw, renders prompts, and records a compact
   completion proof `{challenge_id, events, fps, completed_at}`. The final frame
   is captured as JPEG and sent with the proof.
3. **Server-side validation + face match (FR-1.2/1.3, NFR-5):**
   `cv-identity` independently validates the frame (exactly one face), runs the
   liveness proof check (action order, timing, min duration, completed actions),
   and extracts the face embedding with a versioned model (`model_version`).
   The API checks the one-time challenge row, compares the embedding against the
   decrypted active `face_references` vector (0.60 pass / 0.45 review thresholds
   from M1), inserts an `exam_entry` `identity_verifications` row linked to the
   `exam_session_id`, and marks the challenge consumed.
4. **Privacy:** no raw frames, videos, live embeddings, or client landmark
   streams are persisted or logged; only verification status/confidence/
   `model_version`/timestamps are stored. The final frame is processed in memory
   and discarded. Challenge rows store no biometric payload.
5. **Known limitation (documented risk):** client-side landmark proofs can be
   forged by a determined attacker with a modified client. M2 establishes the
   randomized active challenge + server-side face match; server-side passive
   liveness/deepfake detection is research/hardening beyond the MVP. This
   limitation must be stated in `services/cv-identity/README.md` and the M2 docs.

## Phase 1 — Liveness Research, Schema & CV Service (Days 1–4)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M2-01 | Liveness research spike in `research/liveness/`: MediaPipe Face Landmarker blink + head-yaw challenge prototype, thresholds, timing, failure cases, FPS/CPU measurement method; update `research/README.md` | — | 6 hr | Jana + Seif |
| M2-02 | Schema + contract v0.4.0: `liveness_challenges` model/migration (if chosen by M2-01/design), update `docs/database_design.md`; Pydantic schemas + `packages/shared` types/enums (`liveness.ts`), `docs/API_CONTRACT.md` v0.4.0, OpenAPI/enum parity checks | M2-01 | 6 hr | Hana + Rodaina + sayfeldinn |
| M2-03 | `services/cv-identity` scaffold: FastAPI + uv + Dockerfile + `/health`, lazy model loading, config (`FACE_EMBEDDER`, timeouts, thresholds), `infra/docker-compose.yml` service + `CV_IDENTITY_URL` env, heap healthcheck; CI static checks job | M2-02 | 5 hr | Ahmed + Moatasem |
| M2-04 | Graduated cv-identity engine: InsightFace embedding extraction (moved from `services/api/services/face_embedding.py`), liveness proof validator (action order/timing/fps), deterministic stub for CI/local, image validation, unit tests (`services/cv-identity/tests/`) | M2-01, M2-03 | 8 hr | Jana + Seif |

## Phase 2 — API Orchestration & Web Flow (Days 4–8)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M2-05 | API session bootstrap + challenge issuance: `POST /api/v1/exams/{exam_id}/sessions` (create/reuse waiting `exam_sessions` for enrolled student on published exam), `POST /api/v1/sessions/{session_id}/liveness-challenges` (one-time challenge, expiry, tests) | M2-02 | 6 hr | Hana + Rodaina |
| M2-06 | API identity verification: `POST /api/v1/sessions/{session_id}/identity-verification` (multipart proof + final frame), `GET /api/v1/sessions/{session_id}/identity-verification` latest state; cv-identity HTTP client with timeout/503 mapping; decrypt active reference + cosine thresholds; insert `exam_entry` `identity_verifications`; consume challenge; tests with mocked cv-identity + RBAC negatives | M2-04, M2-05 | 8 hr | Moatasem + Refaat |
| M2-07 | API enrollment delegation to cv-identity: replace in-process InsightFace call in `POST /api/v1/enrollment/face-reference` with cv-identity embedding call; preserve M1 response contract/encryption/BR-14 behavior and tests; document local stub path | M2-04 | 5 hr | Hana + Rodaina |
| M2-08 | Web liveness capture flow: MediaPipe Face Landmarker locally bundled/lazy-loaded, throttled loop (≥ 15 FPS target), randomized prompt UI (blink/turn), live feedback, final frame capture, proof submission, accessible labels/keyboard, retry/error states | M2-02, M2-06 | 8 hr | Adel + Huda |
| M2-09 | Web entry gate: create/reuse session, fetch challenge, run liveness, display result states (passed / needs_review / failed / cv unavailable / network), gate `/student/exam`, restore state after reload, logout/cleanup camera tracks | M2-08 | 6 hr | Adel + Huda |

## Phase 3 — Tests, Performance Validation & Closeout (Days 8–10)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M2-10 | Tests + CI: cv-identity pytest job; API tests for challenge reuse/expiry + cv-identity errors + verification status mapping; extend compose config env contract; OpenAPI/enum/contract tests for v0.4.0; update required checks if adding a job context | M2-03..M2-09 | 6 hr | Ahmed + Hana |
| M2-11 | Performance & security validation: NFR-1 round-trip latency measurement (p95 ≤ 2 s target) and NFR-2 client FPS/CPU benchmark doc; negative tests for replay/expired challenge, wrong student/session, multiple/no face, photo/static replay; confirm no raw frames/embeddings in DB/logs; demo runbook update | M2-06, M2-08, M2-09 | 5 hr | Seif + Jana + Ahmed |
| M2-12 | M2 closeout: docs (`ONBOARDING`, `PROGRESS_LOG` dated entry, `supervisor-log`, `API_CONTRACT` v0.4.0 freeze, plan checkboxes, milestones README, BOARD), release PR `develop → main` + tag `v0.3.0`, close M2 milestone, draft M3 issues, retro | M2-01..M2-11 | 3 hr | sayfeldinn |

---

## Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | Client-side liveness proof spoofing (modified client) | Medium | High | Randomized one-time challenge + expiry + server-side single-face check + face match; document limitation; leave passive liveness/deepfake hardening as future research |
| 2 | MediaPipe/InsightFace heavy deps break Docker/CI or downloads fail | Medium | Medium | Keep all ML deps in `services/cv-identity` only; lazy imports; self-hosted wasm/model assets in web; deterministic stub in CI; API never imports ML deps |
| 3 | NFR-2 CPU/FPS target missed on low-end laptops | Medium | Medium | Benchmark in M2-01/M2-11, throttle frame loop, downscale inference input, allow 15 FPS target measurement on real hardware and document any gap |
| 4 | Latency from API → cv-identity round trip exceeds 2 s | Medium | Medium | Local compose HTTP, keep-alive/timeouts, avoid frame uploads beyond one final JPEG, measure p95; tune image size/model input |
| 5 | Duplicate model versions / enrollment mismatch between API and cv-identity | Medium | High | M2-04/M2-07 single embedding boundary in cv-identity; `model_version` stored on every reference/verification; reject incompatible dimensions as `needs_review` |
| 6 | Raw biometrics leaked to logs/DB | Low | High | In-memory image processing only; never log frames/embeddings; no image columns; test DB/log absence; reuse Fernet-encrypted references |
| 7 | Team velocity / exam-period availability | Medium | High | Tasks ≤ 8 hr; parallel tracks (cv-identity, API, web); M2-01/M2-02 contracts before UI/API integration |

---

## Exit Checklist (paste into M2 milestone description)

- [x] All Definition of Done items checked
- [x] `alembic current` == head on fresh `docker compose down -v && up --build`; schema additions documented in `database_design.md`
- [x] `services/cv-identity` healthy in compose; API `api-tests` + new cv-identity tests green in CI; required checks updated if needed
- [x] End-to-end browser flow verified on Linux (enrolled student → challenge → passed verification → exam gate), reload persists state, failure/retry paths work — *browser gate/restore/MediaPipe capture verified; full live-person action completion requires a real webcam and is recorded as a gap in `M2_VALIDATION.md`*
- [x] NFR-1/NFR-2 measurement evidence recorded; Windows/macOS confirmation gap stated explicitly if not executed
- [x] `docs/API_CONTRACT.md` v0.4.0 frozen; `packages/shared` types match; OpenAPI valid
- [x] `docs/PROGRESS_LOG.md` dated M2 entry; `docs/supervisor-log.md` updated
- [x] PR `develop → main` squash-merged, tag `v0.3.0` created, M2 milestone closed
- [x] M3 issues drafted and tagged to `M3 - Continuous Re-verification`
- [x] Retro held; board cleaned up

---

## Closeout notes (2027-01-01)

- **Delivered:** research spike (`research/liveness/`), contract/schema v0.4.0 + migration `a7c4e9b1d2f3` (`liveness_challenges`, 25 domain tables), decoupled `services/cv-identity` (FastAPI/uv/Dockerfile, 30 tests), API session bootstrap + one-time challenges + `exam_entry` verification + enrollment delegation (67 tests), web MediaPipe liveness flow + real exam-entry gate, CI job `cv-identity (ruff · black · pytest)` (5 jobs total), release `v0.3.0`.
- **Validation:** `docs/milestones/M2_VALIDATION.md` — NFR-1 p95 140.61 ms (≤ 2 s target), NFR-2 headless CPU-delegate 19.98 FPS with ~0.47 incremental renderer core, replay/RBAC/privacy negatives pass, 11/11 Playwright browser checks.
- **Gaps carried forward:** Windows/WSL2 + macOS cold compose, 8-member clone round, non-admin ruleset enforcement, real InsightFace model path, real webcam full liveness run, NFR-2 on physical dual-core/hardware GPU, NFR-1 with real embedder.
- **Next:** M3 — Continuous Re-verification (`docs/milestones/M3_IMPLEMENTATION_PLAN.md`, issues `#100`–`#111`).

## References

- Requirements: `docs/REQUIREMENTS_ANALYSIS.md` §4.1 (FR-1.3), §5.1 (NFR-1, NFR-2), §5.2 (NFR-5), §5.3 (NFR-7); traceability matrix M2 row
- Database design: `docs/database_design.md` §7.2 (`face_references`, `identity_verifications`), §7.5 (`exam_sessions`), §5 BR-13/BR-14
- API contract: `docs/API_CONTRACT.md` v0.3.0 (frozen at M1 close; bumped in M2-02)
- M1 plan: `docs/milestones/M1_IMPLEMENTATION_PLAN.md`
- M1 implementation evidence: PR `#84`, `docs/PROGRESS_LOG.md`, `docs/supervisor-log.md`
