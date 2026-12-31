# Board — exam-integrity-system (M1 closed, M2 ready)

> Static snapshot of the GitHub Projects V2 board (updated at M1 close,
> 2026-12-31). Live board: https://github.com/users/sayfeldinn/projects/4
> (linked to `sayfeldinn/exam-integrity-system`). GitHub Milestones + Issues are the
> source of truth; this file mirrors the state for offline review.

**Board fields:** Status single-select → `Backlog` → `This Sprint` → `In Progress` → `In Review (PR open)` → `Done`; WIP limits `This Sprint ≤8`, `In Progress ≤4`, `In Review ≤4` (documented in project description); custom field `Area` (`cv-identity`, `cv-objects`, `audio`, `api`, `web`, `risk-engine`, `ux`, `infra`); built-in `Milestone` mirrors GitHub milestone.

## Milestone state

| Milestone | State | Issues |
|---|---|---|
| `M0 - Repo and Scaffolding` | **Closed** (2026-12-30, release `v0.1.0`) | `#1`–`#21` all closed (21/21) |
| `M1 - Enrollment` | **Closed** (2026-12-31, release `v0.2.0`) | `#69`–`#80` all closed (12/12) |
| `M2 - Liveness Detection` | **Open** — ready to start | `#85`–`#96` (12 issues, Backlog) |
| M3–M6 | Open, empty | Drafted at each milestone close |

### M1 evidence summary

- Schema: 24 models / 12 migrations, head `f3a1b2c4d5e6`; 24 domain tables + `alembic_version` (25).
- Feature PR `#84` merged to `develop` (`5332226`), CI run `52968759474` 4/4 green (`api`, `api-tests (pytest)`, `compose config validates`, `web`); `develop` push run `52968940167` green.
- Local Linux verification: cold compose, health/redirect, seed demo accounts, auth/refresh rotation/logout/RBAC negatives, course→exam→publish→proctor→roster API flow, encrypted face enrollment with stub, headless Chromium face-capture UI; backend 35 pytest passing, frontend lint/prettier/build.
- Contract/docs: `docs/API_CONTRACT.md` v0.3.0; `packages/shared` types + enum parity (12 enums) + OpenAPI export valid; `PROGRESS_LOG.md` / `supervisor-log.md` M1 entries.
- Release: PR `develop → main` squash-merged and annotated tag `v0.2.0` created; M1 milestone closed; M2 plan and issues created.
- Carried to M2: Windows/macOS cold compose + 8-member clone round + non-admin ruleset test (teammate-dependent); real InsightFace embedding path (local/CI used deterministic stub).

## M1 — Enrollment issues (`#69`–`#80`) — all Done/closed

| # | ID | Issue | Area | Owner (suggested) | Depends |
|---|---|---|---|---|---|
| 69 | M1-01 | Identity tables + constraint migrations (`face_references`, `identity_verifications`, BR-10/11/14/15) | `area:api` | Moatasem + Refaat | — |
| 70 | M1-02 | Auth core: JWT login, rotating refresh tokens | `area:api` | Hana + Rodaina | M0-29 |
| 71 | M1-03 | Auth dependencies, RBAC helpers + forced password change | `area:api` | Hana + Rodaina | M1-02 |
| 72 | M1-04 | Account provisioning script (seed/CSV import) | `area:api` | Moatasem + Refaat | M1-02 |
| 73 | M1-05 | Contract-first Pydantic schemas + shared types + API_CONTRACT v0.3.0 | `area:api` | Hana + Rodaina + sayfeldinn | M1-02, M1-03 |
| 74 | M1-06 | Courses & exams management API | `area:api` | Refaat + Moatasem | M1-03, M1-05 |
| 75 | M1-07 | Student enrollment + roster APIs | `area:api` | Hana + Rodaina | M1-06 |
| 76 | M1-08 | Web auth flow: login, refresh, protected routes | `area:web` | Adel + Huda | M1-02, M1-05 |
| 77 | M1-09 | Student face enrollment capture UI | `area:web` | Adel + Huda | M1-08 |
| 78 | M1-10 | Face embedding enrollment pipeline + endpoint | `area:cv-identity` | Jana + Seif + Moatasem | M1-01, M1-05, M1-07 |
| 79 | M1-11 | Backend pytest suite + CI test job | `area:infra` | Ahmed + Hana | M1-02..M1-07, M1-10 |
| 80 | M1-12 | M1 closeout: docs, contract freeze, v0.2.0 release | `area:api` | sayfeldinn | M1-01..M1-11 |

Full plan: [`M1_IMPLEMENTATION_PLAN.md`](./M1_IMPLEMENTATION_PLAN.md).

## M2 — Liveness Detection issues (`#85`–`#96`) — Backlog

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

Full plan: [`M2_IMPLEMENTATION_PLAN.md`](./M2_IMPLEMENTATION_PLAN.md).

## How to use

- **New joiner:** read `docs/ONBOARDING.md`, then pick an M2 issue from Backlog/This Sprint; ask sayfeldinn to move it to `In Progress`.
- **Daily:** async update (what moved / doing / blocked); Wednesday sync.
- **PR:** branch `<type>/<member-name>/<desc>` from `develop` → PR to `develop` → CI green → resolve conversations → squash-merge (sayfeldinn). Releases: `develop → main` PR + tag.
- **Done:** issue closes via `Closes #N` in the PR; update `docs/PROGRESS_LOG.md` at retro.
