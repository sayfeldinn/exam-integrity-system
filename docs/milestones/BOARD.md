# Board — exam-integrity-system (M2 closed, M3 ready)

> Static snapshot of the GitHub Projects V2 board (updated at M2 close,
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
| `M3 - Continuous Re-verification` | **Open** — ready to start | `#100`–`#111` (12 issues, Backlog) |
| M4–M6 | Open, empty | Drafted at each milestone close |

### M2 evidence summary

- Schema: 25 models / 13 migrations, head `a7c4e9b1d2f3`; 25 domain tables + `alembic_version` (26); 13 shared enums; 30 OpenAPI paths.
- Feature PR `#112` merged to `develop` (`aaf8b6425b185f53d7a8d80e7acfa9a7d7e15cc6`), CI run `53146678337` 5/5 green (`api`, `api-tests (pytest)`, `cv-identity (ruff · black · pytest)`, `compose config validates`, `web`); `develop` push run `53146864301` green.
- New decoupled `services/cv-identity` (port 8001, compose service + healthcheck, CI job); `/api/v1/embedding` + `/api/v1/liveness/verify`, optional InsightFace `buffalo_l` or deterministic stub.
- APIs: session bootstrap, one-time randomized liveness challenges, `exam_entry` verification orchestration with atomic challenge consumption + audit, enrollment embedding delegation; 67 API tests + 30 cv-identity tests passing; live negative/security/privacy sweep clean.
- Web: vendored MediaPipe Face Landmarker assets (no CDN, checksums in `apps/web/README.md`), `/student/liveness` flow, server-authoritative `/student/exam` gate; lint/prettier/build pass; Playwright browser suite 11/11 checks pass.
- Validation (`docs/milestones/M2_VALIDATION.md`, raw JSON `docs/evidence/m2/`): NFR-1 p95 140.61 ms (≤ 2 s target, stub); NFR-2 19.98 detect FPS headless CPU delegate, ~0.47 incremental renderer core (~23% dual-core budget) excluding SwiftShader GPU-process overhead; headed software-GL 9.81 FPS.
- Contract/docs: `docs/API_CONTRACT.md` v0.4.0; `docs/database_design.md` rev 4 (BR-17/R33); `PROGRESS_LOG.md` / `supervisor-log.md` M2 entries; M2 plan checked; M3 plan drafted.
- Release: PR `develop → main` squash-merged and annotated tag `v0.3.0` created; M2 milestone closed; M3 issues `#100`–`#111` created.
- Carried to M3: real webcam full liveness completion (fake Y4M only), real InsightFace model path + real-model NFR-1 latency, NFR-2 on physical dual-core/hardware GPU, Windows/macOS cold compose + 8-member clone round + non-admin ruleset test (teammate-dependent), client-proof spoofing residual risk.

## M2 — Liveness Detection issues (`#85`–`#96`) — all Done/closed

| # | ID | Issue | Area | Owner (suggested) | Depends |
|---|---|---|---|---|---|
| 85 | M2-01 | Liveness research spike — MediaPipe blink + head-turn challenge | `area:cv-identity` | Jana + Seif | — |
| 86 | M2-02 | Schema + contract v0.4.0 for liveness challenges and exam-entry verification | `area:api` | Hana + Rodaina + sayfeldinn | M2-01 |
| 87 | M2-03 | Scaffold decoupled `services/cv-identity` FastAPI service + compose | `area:cv-identity` | Ahmed + Moatasem | M2-02 |
| 88 | M2-04 | Graduate cv-identity engine — face embedding + liveness proof validation | `area:cv-identity` | Jana + Seif | M2-01, M2-03 |
| 89 | M2-05 | API exam session bootstrap + one-time liveness challenge issuance | `area:api` | Hana + Rodaina | M2-02 |
| 90 | M2-06 | API exam-entry identity verification orchestration | `area:api` | Moatasem + Refaat | M2-04, M2-05 |
| 91 | M2-07 | API enrollment delegates embedding extraction to cv-identity | `area:api` | Hana + Rodaina | M2-04 |
| 92 | M2-08 | Web liveness capture flow with MediaPipe Face Landmarker | `area:web` | Adel + Huda | M2-02, M2-06 |
| 93 | M2-09 | Web exam-entry gate with verification state restore | `area:web` | Adel + Huda | M2-08 |
| 94 | M2-10 | M2 tests + CI (cv-identity job, challenge/verification contract tests) | `area:infra` | Ahmed + Hana | M2-03..M2-09 |
| 95 | M2-11 | M2 performance & security validation (NFR-1/NFR-2, replay negatives) | `area:api` | Seif + Jana + Ahmed | M2-06, M2-08, M2-09 |
| 96 | M2-12 | M2 closeout — docs, contract v0.4.0 freeze, v0.3.0 release | `area:api` | sayfeldinn | M2-01..M2-11 |

Full plan: [`M2_IMPLEMENTATION_PLAN.md`](./M2_IMPLEMENTATION_PLAN.md). Validation: [`M2_VALIDATION.md`](./M2_VALIDATION.md).

## M3 — Continuous Re-verification issues (`#100`–`#111`) — Backlog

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
| 108 | M3-09 | Web exam session lifecycle & reload restore | `area:web` | Adel + Huda | M3-03 |
| 109 | M3-10 | M3 tests + CI (lifecycle, re-verification, presence event coverage) | `area:infra` | Ahmed + Hana | M3-03..M3-09 |
| 110 | M3-11 | M3 performance, privacy & security validation | `area:api` | Seif + Jana + Ahmed | M3-04, M3-06..M3-10 |
| 111 | M3-12 | M3 closeout — docs, contract v0.5.0 freeze, v0.4.0 release | `area:api` | sayfeldinn | M3-01..M3-11 |

Full plan: [`M3_IMPLEMENTATION_PLAN.md`](./M3_IMPLEMENTATION_PLAN.md).

## How to use

- **New joiner:** read `docs/ONBOARDING.md`, then pick an M3 issue from Backlog/This Sprint; ask sayfeldinn to move it to `In Progress`.
- **Daily:** async update (what moved / doing / blocked); Wednesday sync.
- **PR:** branch `<type>/<member-name>/<desc>` from `develop` → PR to `develop` → CI green → resolve conversations → squash-merge (sayfeldinn). Releases: `develop → main` PR + tag.
- **Done:** issue closes via `Closes #N` in the PR; update `docs/PROGRESS_LOG.md` at retro.
