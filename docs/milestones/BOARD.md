# Board — exam-integrity-system (M0 closed, M1 ready)

> Static snapshot of the GitHub Projects V2 board created via API at M0 close
> (2026-12-30). Live board: https://github.com/users/sayfeldinn/projects/4
> (linked to `sayfeldinn/exam-integrity-system`). GitHub Milestones + Issues are the
> source of truth; this file mirrors the state for offline review.

**Board fields:** Status single-select → `Backlog` → `This Sprint` → `In Progress` → `In Review (PR open)` → `Done`; WIP limits `This Sprint ≤8`, `In Progress ≤4`, `In Review ≤4` (documented in project description); custom field `Area` (`cv-identity`, `cv-objects`, `audio`, `api`, `web`, `risk-engine`, `ux`, `infra`); built-in `Milestone` mirrors GitHub milestone.

## Milestone state

| Milestone | State | Issues |
|---|---|---|
| `M0 - Repo and Scaffolding` | **Closed** (2026-12-30, release `v0.1.0`) | `#1`–`#21` all closed (21/21) |
| `M1 - Enrollment` | **Open** — ready to start | `#69`–`#80` (12 issues, Backlog) |
| M2–M6 | Open, empty | Drafted at each milestone close |

### M0 evidence summary

- Schema: 22 models / 11 migrations, head `e8b3f0c7a164`; 22 domain tables + `alembic_version`.
- Infra PR `#55` merged to `develop` (`f1f72ee`); CI run `52799080792` 3/3 jobs green; cold compose verified on Linux (`api /api/v1/health` → `{"status":"ok","database":"healthy"}`, web `/health` 200).
- Web: React 18 + Vite 6 client (`#53`, `#54`), port 5173.
- CI: `.github/workflows/ci.yml` — `api (ruff · black · compile · alembic)`, `compose config validates`, `web (lint · build)`; all required in `Protect main` ruleset.
- Docs/contract: `docs/API_CONTRACT.md` v0.2.0; `packages/shared` schema v0.1 types; `PROGRESS_LOG.md` / `supervisor-log.md` M0 entries.
- Carried to M1: Windows/macOS teammate confirmation of cold compose + 8-member clone round (scripts `verify-setup.sh/.ps1` and ONBOARDING runbook are in place).

## M1 — Enrollment issues (`#69`–`#80`)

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

## How to use

- **New joiner:** read `docs/ONBOARDING.md`, then pick an M1 issue from Backlog/This Sprint; ask sayfeldinn to move it to `In Progress`.
- **Daily:** async update (what moved / doing / blocked); Wednesday sync.
- **PR:** branch `<type>/<member-name>/<desc>` from `develop` → PR to `develop` → CI green → resolve conversations → squash-merge (sayfeldinn). Releases: `develop → main` PR + tag.
- **Done:** issue closes via `Closes #N` in the PR; update `docs/PROGRESS_LOG.md` at retro.
