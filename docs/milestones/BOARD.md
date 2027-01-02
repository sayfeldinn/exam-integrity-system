# Board — exam-integrity-system (M3 closed, M4 ready)

> Static snapshot of the GitHub Projects V2 board (updated at M3 close,
> 2027-01-01). Live board: https://github.com/users/sayfeldinn/projects/4
> (linked to `sayfeldinn/exam-integrity-system`). GitHub Milestones + Issues are the
> source of truth; this file mirrors the state for offline review.

**Board fields:** Status single-select → `Backlog` → `This Sprint` → `In Progress` → `In Review (PR open)` → `Done`; WIP limits `This Sprint ≤8`, `In Progress ≤4`, `In Review ≤4` (documented in project description); custom field `Area` (`cv-identity`, `cv-objects`, `audio`, `api`, `web`, `risk-engine`, `ux`, `infra`); built-in `Milestone` mirrors GitHub milestone.

## Milestone state

| Milestone | State | Issues |
|---|---|---|
| `M0 - Repo and Scaffolding` | **Closed** (2026-12-30, release `v0.1.0`) | `#1`–`#21` all closed (21/21) |
| `M1 - Enrollment` | **Closed** (2026-12-31, release `v0.2.0`) | `#69`–`#80` all closed (12/12) |
| `M2 - Liveness Detection` | **Closed** (2027-01-01, release `v0.3.0`) | `#85`–`#96` all closed (12/12) |
| `M3 - Continuous Re-verification` | **Closed** (2027-01-01, release `v0.4.0`) | `#100`–`#111` all closed (12/12) |
| `M4 - Suspicious Activity Detection` | **Open** — ready to start | `#116`–`#127` (12 issues, Backlog) |
| M5–M6 | Open, empty | Drafted at each milestone close |

### M3 evidence summary

- Schema: 25 models / 14 migrations, head `b3e7c1a4d9f2`; 25 domain tables + `alembic_version` (26); 14 shared enums; 34 OpenAPI paths; contract v0.5.0.
- Feature PR `feat/sayfeldinn/m3-continuous-reverification` merged to `develop`, CI 5/5 green (`api`, `api-tests (pytest)`, `cv-identity (ruff · black · pytest)`, `compose config validates`, `web`); release PR `develop → main` squash-merged and annotated tag `v0.4.0` pushed.
- APIs: session lifecycle start/submit (passed `exam_entry` gate, audits), periodic identity re-verification (cooldown, cv-identity `/api/v1/embedding`, `periodic` row + audit), idempotent metadata-only presence ingestion (`face_absent`/`multiple_faces`, rolling 30/min rate limit), optional `verification_type` GET filter; 80 API tests + 34 cv-identity tests passing; live negative sweep 40/40.
- Web: `src/presence/{engine,schedule,queue,capture}.js`, active `/student/exam` presence monitor (20 FPS cap, `T_loss=5 s` warning, multiple-face warning), periodic re-check schedule/jitter/pre-check/capture/upload with retry backoff + idempotent queue, start/submit lifecycle and reload restore; software-renderer CPU-delegate fix in `mediapipe.js`; 17 Node tests (`npm test` in CI web job); lint/prettier/build pass; vendored MediaPipe assets unchanged (no CDN).
- Validation (`docs/milestones/M3_VALIDATION.md`, raw JSON `docs/evidence/m3/`): NFR-1 p95 27.26 ms (≤ 2 s target, stub); NFR-2 17.33 detect FPS on active exam screen (261/261 face frames; raised from 5.99 FPS after CPU-delegate fix), renderer CPU 0.47 core = 23.5% of dual-core budget, total browser 241.5% of 1 core with SwiftShader GPU overhead noted; browser E2E main 21/21 + presence negative 6/6 (warning after 5921 ms, `face_absent` metadata-only 201); privacy scan `overall_clean: true` (no frames/embeddings/base64 in DB or logs; 37 periodic rows paired with audits; API manifests no heavy ML deps).
- Contract/docs: `docs/API_CONTRACT.md` v0.5.0; `docs/database_design.md` rev 5 (migration `b3e7c1a4d9f2`); `PROGRESS_LOG.md` / `supervisor-log.md` M3 entries; M3 plan checked; M4 plan drafted.
- Release: PR `develop → main` squash-merged and annotated tag `v0.4.0` created; M3 milestone closed 12/12; M4 issues `#116`–`#127` created and added to Backlog with Area/Status.
- Carried to M4: real webcam/live human periodic re-check (fake Y4M only), real InsightFace model path + real-model NFR-1 latency/no-multi-face UI behavior, NFR-2 on physical dual-core/hardware GPU, browser offline/network-loss E2E + multiple-face browser fixture, Windows/macOS cold compose + 8-member clone round + non-admin ruleset test (teammate-dependent), client-side monitor/event spoofing residual risk, open decisions Q1/Q2/Q9/Q11/Q16.

## M3 — Continuous Re-verification issues (`#100`–`#111`) — all Done/closed

| # | ID | Issue | Area | Owner (suggested) | Depends |
|---|---|---|---|---|---|
| 100 | M3-01 | Continuous re-verification & face-presence research spike | `area:cv-identity` | Jana + Seif | — |
| 101 | M3-02 | Schema + contract v0.5.0 for session lifecycle, periodic re-verification & presence events | `area:api` | Hana + Rodaina + sayfeldinn | M3-01 |
| 102 | M3-03 | API exam session lifecycle — start & submit endpoints | `area:api` | Hana + Rodaina | M3-02 |
| 103 | M3-04 | API periodic identity re-verification orchestration | `area:api` | Moatasem + Refaat | M3-02, M3-03 |
| 104 | M3-05 | API face-presence & dropout event ingestion | `area:api` | Moatasem + Refaat | M3-02, M3-03 |
| 105 | M3-06 | cv-identity embedding-path readiness for periodic re-checks | `area:cv-identity` | Jana + Seif | M2-04 |
| 106 | M3-07 | Web active-exam face-presence monitor | `area:web` | Adel + Huda | M3-02, M3-05 |
| 107 | M3-08 | Web periodic re-verification prompt & submission flow | `area:web` | Adel + Huda | M3-04, M3-07 |
| 108 | M3-09 | Web exam session lifecycle & reload restore | `area:web` | Adel + Huda | M3-03, M3-07 |
| 109 | M3-10 | M3 tests + CI (lifecycle, re-verification, presence event coverage) | `area:infra` | Ahmed + Hana | M3-03..M3-09 |
| 110 | M3-11 | M3 performance, privacy & security validation | `area:api` | Seif + Jana + Ahmed | M3-04, M3-06..M3-10 |
| 111 | M3-12 | M3 closeout — docs, contract v0.5.0 freeze, v0.4.0 release | `area:api` | sayfeldinn | M3-01..M3-11 |

Full plan: [`M3_IMPLEMENTATION_PLAN.md`](./M3_IMPLEMENTATION_PLAN.md). Validation: [`M3_VALIDATION.md`](./M3_VALIDATION.md).

## M4 — Suspicious Activity Detection issues (`#116`–`#127`) — Backlog

| # | ID | Issue | Area | Owner (suggested) | Depends |
|---|---|---|---|---|---|
| 116 | M4-01 | Suspicious activity & risk-fusion research spike | `area:risk-engine` | Jana + Seif | — |
| 117 | M4-02 | Schema + contract v0.6.0 for activity events, violations & risk | `area:api` | Hana + Rodaina + sayfeldinn | M4-01 |
| 118 | M4-03 | API suspicious-activity event ingestion (head pose, tab switch) | `area:api` | Moatasem + Refaat | M4-02 |
| 119 | M4-04 | API violation normalization + session violations read endpoint | `area:api` | Moatasem + Refaat | M4-02, M4-03 |
| 120 | M4-05 | Versioned baseline risk weights (v1 seed + immutability) | `area:risk-engine` | Hana + Rodaina | M4-01, M4-02 |
| 121 | M4-06 | API risk fusion module + live risk endpoint | `area:risk-engine` | Moatasem + Refaat | M4-04, M4-05 |
| 122 | M4-07 | Web head-pose & multiple-person monitoring | `area:web` | Adel + Huda | M4-02, M4-03, M4-06 |
| 123 | M4-08 | Web tab-switch / window focus-loss monitoring | `area:web` | Adel + Huda | M4-02, M4-03, M3-07 |
| 124 | M4-09 | Web suspicious-activity UX + risk status display | `area:web` | Adel + Huda | M4-06, M4-07, M4-08 |
| 125 | M4-10 | M4 tests + CI (ingestion, normalization, risk scoring coverage) | `area:infra` | Ahmed + Hana | M4-03..M4-09 |
| 126 | M4-11 | M4 performance, privacy & security validation | `area:api` | Seif + Jana + Ahmed | M4-04, M4-06..M4-10 |
| 127 | M4-12 | M4 closeout — docs, contract v0.6.0 freeze, v0.5.0 release | `area:api` | sayfeldinn | M4-01..M4-11 |

Full plan: [`M4_IMPLEMENTATION_PLAN.md`](./M4_IMPLEMENTATION_PLAN.md).

## How to use

- **New joiner:** read `docs/ONBOARDING.md`, then pick an M4 issue from Backlog/This Sprint; ask sayfeldinn to move it to `In Progress`.
- **Daily:** async update (what moved / doing / blocked); Wednesday sync.
- **PR:** branch `<type>/<member-name>/<desc>` from `develop` → PR to `develop` → CI green → resolve conversations → squash-merge (sayfeldinn). Releases: `develop → main` PR + tag.
- **Done:** issue closes via `Closes #N` in the PR; update `docs/PROGRESS_LOG.md` at retro.
