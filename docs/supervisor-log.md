# Supervisor Log — exam-integrity-system

> Updated per sprint retro (see `docs/PROGRESS_LOG.md` + `docs/PROJECT_CONTEXT.md:8` cadence).
> This file is the paste-ready summary for instructor updates.

---

## M0 — Repo & Scaffolding — COMPLETE (2026-12-30, released `v0.1.0`)

**Status:** M0 is **complete**. All 21 M0 tasks are closed; M1 — Enrollment issues (`#69`–`#80`) are drafted, planned in `docs/milestones/M1_IMPLEMENTATION_PLAN.md`, and tagged to the M1 milestone.

**Delivered:**
- **Backend:** FastAPI service (`services/api`) with uv/pyproject pins, pydantic-settings config (fail-fast `DATABASE_URL`/`JWT_SECRET`), async SQLAlchemy + asyncpg, CORS, public `/api/v1/health` (DB-checked) and `/health` redirect. Schema v0.1 fully migrated: 22 models / 11 Alembic migrations (head `e8b3f0c7a164`) covering accounts, academics, exams, sessions, detection, recordings, risk, reports, notifications, audit — cold boot creates 23 tables including `alembic_version`.
- **Frontend:** React 18 + Vite 6 client (`apps/web/client`) with design-token layout and live `/health` page consuming `VITE_API_URL` + shared contract types; nginx static image for Docker.
- **Infra:** `infra/docker-compose.yml` wires postgres 16 + api + web with healthchecks (TCP postgres check), `depends_on: service_healthy`, auto `alembic upgrade head`, named `pgdata` volume, `app_net`, 127.0.0.1 port mappings, commented Redis stub; `.env.example` validates via `docker compose config`. Cold `down -v && up --build` verified on Linux; `/api/v1/health` → `{"status":"ok","database":"healthy"}`, web `/health` 200.
- **CI / quality:** `.github/workflows/ci.yml` (api ruff/black/compile/alembic, compose config validation, web lint/build) green; pre-commit config; `verify-setup.sh` + `verify-setup.ps1` OS checks; rulesets active on `main` (PR, 1 approval, required checks, up-to-date, conversation resolution, squash only) and `v*` tags.
- **Docs/process:** API contract v0.2.0 re-frozen; `packages/shared` schema v0.1 types; README/ARCHITECTURE/ONBOARDING/CONTRIBUTING updated to current stack and workflow; Projects board created with Backlog/This Sprint/In Progress/In Review/Done + Area field; M1 implementation plan and 12 M1 issues ready; `main` promoted via PR and tagged `v0.1.0`.

**Carried into M1:**
- `face_references` + `identity_verifications` migration and remaining constraints (M1-01).
- Teammate confirmation on Windows/macOS cold compose + 8-member clone round (scripts/docs ready; only Linux verification executed this session).
- Open supervisor decisions in `docs/database_design.md` §11 (risk weights, band thresholds, recording scope, exam code scope) — needed before risk/recording modules, not blocking M1.

**Next milestone (M1 — Enrollment, Weeks 3–4):** identity tables + constraints, JWT auth/login/refresh with Student ID or email, RBAC + forced password change, account provisioning, courses/exams/enrollment APIs, web login + face-capture flow, encrypted face embedding enrollment, pytest CI, contract v0.3.0, release `v0.2.0`.

---

## M0 — Repo & Scaffolding (2026-09-02 – 2026-09-03) — Phase 1 COMPLETE

**Status:** Phase 1 **complete** — `M0-1..M0-13` repo foundation done, `M0-14..M0-34` ready in `This Sprint`/`Backlog` for `Day 2-4` parallel. Tag `phase1-complete` + `v0.1.0` reference (see below).

**Done (Phase 1 Day 1 — 13 tasks, 2 commits `dcad3a0` `v0.0.1` + `c7310bf` `v0.0.2`, pushed `origin/main`):**
- Folder skeleton `M0-1` `M0:107` Section 7 tree + `.gitkeep` until scaffold: `apps/mobile-proctor` `services/cv-*`/`audio`/`risk-engine`/`packages/shared` + `apps/web`/`services/api/*`/`scripts`/`workflows` `.gitkeep` fix `c7310bf`
- `README.md` `M0:108` + `.gitignore`/`.dockerignore`/`.editorconfig`/`.nvmrc`/`python-version` `M0:109` + `docs/` (`ARCHITECTURE.md` v0 `M0:110` + `API_CONTRACT.md` + `ONBOARDING.md` + `supervisor-log` + `PROJECT_CONTEXT.md`/`STARTING_PLAN.md`) — `dcad3a0` `v0.0.1`
- `CONTRIBUTING.md` `M0:111` `<type>/<member-name>/<desc>` + `LICENSE`/`CODEOWNERS` `@sayfeldinn` `M0:112` + `.github/ISSUE_TEMPLATE.md` `M0:113` + `infra/.env.example` 10-var contract `M0:114` — `dcad3a0`
- Ruleset active targeting `main` `M0-10` `M0:116` — restrict pushes/deletions, block force pushes, require PR + 1 sayfeldinn approval + dismiss stale + conversation resolution + status checks, bypass only Admin `For pull requests only`, members `Write`
- Board infra via API `M0-11..13` `M0:117-119`: milestones `M0–M6` (7, `1:M0` 21 open), labels `area:*` (9 new, 19 total), issues `M0-14..M0-34` (21, `#1-21`, `milestone:1` `open`, labels `area:*`) — `2026-09-03` `gho_***` `repo` scope; board UI + tag protection `v*`/`m*` documented `docs/milestones/BOARD_SETUP.md` + snapshot `BOARD.md` (`Backlog`/`This Sprint` `#1` `M0-14` `Hana` + `#8` `M0-21` `Adel`) — committed `f15a28c` `v0.0.3` + `1858f1b` `v0.0.4`
- Docs refactor `docs/milestones/` (`M0` + `README.md` index) + thin pointer `docs/STARTING_PLAN.md:3-7` (`M0` wins, `CONTRIBUTING.md` branch source)
- Tags `v0.0.1` `dcad3a0` skeleton, `v0.0.2` `c7310bf` `.gitkeep`+docs, `v0.0.3` `f15a28c` board setup, `v0.0.4` `1858f1b` board snapshot — now `phase1-complete` + `v0.1.0` reference on this commit

**In progress / next (Phase 2/3 Day 2-4 `M0:125-156` — `Hana`/`Rodaina`/`Adel` own, you review):**
- `M0-14..M0-20` `feat/hana/api-scaffold` `M0:131-137` FastAPI `pyproject.toml` + `core/config.py` + `GET /api/v1/health` + `asyncpg` + Alembic `students`/`sessions`/`violations` + `docs/API_CONTRACT.md` freeze — PR needs `Seif+Jana` advisory + `sayfeldinn` approval `M0:135,137`
- `M0-21..M0-25` `feat/adel/web-scaffold` `M0:149-153` Next.js `App Router` + `NEXT_PUBLIC_API_URL` browser fetch — parallel, mock `msw` until `M0-16` lands
- Manual 1-min (you): `Settings → Tags` `v*`/`m*` + `Projects` Board create `Backlog/This Sprint/In Progress/In Review/Done` `WIP 8/4/4` + `Area`/`Milestone` fields + seed `21` issues (`This Sprint` `#1` + `#8`) — `BOARD_SETUP.md:13-35,45-51`
- Then `M0-26/27` `sayfeldinn+Hana` Dockerfiles + `infra/docker-compose.yml` `M0:165-166` after `M0-20`/`M0-25` PRs merge `M0:159`

**Decisions Phase 1:**
- `M0` canonical over `STARTING_PLAN` pointer model `docs/STARTING_PLAN.md:3` — `M0` wins if conflict
- Compose path `infra/docker-compose.yml` via `docker compose -f` (not root) `M0:14`
- Milestones subfolder `docs/milestones/` `M0` + `README` + `BOARD_SETUP.md`/`BOARD.md` runbook
- Empty scaffold dirs kept via `.gitkeep` until `M0-14`/`M0-21`/`M0-28`
- Tagging `m{0..6}-{slug}` + semver `v0.1.0` … `v1.0.0` — `Admin`-only `v*`/`m*` — `v0.0.1` now, `phase1-complete` reference at Phase 1, `v0.1.0` at `M0` green `M0:21-96` `M0:349-360`

---

<!-- Add new entries above this line, newest on top -->
