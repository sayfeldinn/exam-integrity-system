# AI-Based Online Exam Integrity System

> Real-time AI proctoring platform: webcam / mic / screen monitoring → suspicious-behavior flagging → live cheating-risk score → instructor dashboard with alerts, recordings, and post-exam reports.

**Type:** Graduation Project — Faculty of Computers and Data Science, Alexandria University (8 members)
**Repo:** `https://github.com/sayfeldin/exam-integrity-system`
**Stack:** React 18 + Vite 6 (web) · FastAPI + SQLAlchemy async · PostgreSQL 16 · Docker Compose · uv · Python 3.11.8 / Node 20 · CV/ML research in `research/`
**Status:** **M1 — Enrollment complete** (released `v0.2.0`, 2026-12-31) · **M2 — Liveness Detection next** (issues `#85`–`#96` drafted)

---

## Documentation

### Core (durable)

| Doc | Purpose |
|---|---|
| `docs/PROJECT_CONTEXT.md` | Full project context — feature set, MVP scope, tech stack, team roles, repo structure, Scrumban process |
| `docs/STARTING_PLAN.md` | **10-min orientation** — why and order for 8 people (thin pointer; if conflict, `M0` wins) |
| `docs/ARCHITECTURE.md` | Service diagram, repo tree, DB schema v0.2, auth/enrollment flow, compose topology |
| `docs/API_CONTRACT.md` | Frozen API contract v0.3.0 — M1 auth/RBAC/courses/exams/enrollment endpoints + canonical types/enums (`packages/shared/`) |
| `docs/database_design.md` | Database requirements & design v0.1 — 24-entity catalog, DDL rules, open decisions |
| `docs/ONBOARDING.md` | OS matrix (Windows/WSL2, macOS, Linux), `scripts/verify-setup`, troubleshooting runbook |
| `CONTRIBUTING.md` | Branch naming `<type>/<member-name>/<desc>`, workflow (`develop` → `main`), Rulesets, permissions |

### Milestone plans

| Doc | Purpose |
|---|---|
| [`docs/milestones/M0_IMPLEMENTATION_PLAN.md`](docs/milestones/M0_IMPLEMENTATION_PLAN.md) | M0 execution spec — Definition of Done, phases, exit checklist (completed `v0.1.0`) |
| [`docs/milestones/M1_IMPLEMENTATION_PLAN.md`](docs/milestones/M1_IMPLEMENTATION_PLAN.md) | M1 execution spec — Enrollment, auth, courses/exams, face enrollment (completed `v0.2.0`) |
| [`docs/milestones/M2_IMPLEMENTATION_PLAN.md`](docs/milestones/M2_IMPLEMENTATION_PLAN.md) | M2 execution spec — Liveness detection, cv-identity service, exam-entry verification (ready) |
| [`docs/milestones/README.md`](docs/milestones/README.md) | Index of `M0–M6` plans, status, and conventions |
| `docs/PROGRESS_LOG.md` | Sprint-by-sprint status (updated at each retro) |
| `docs/supervisor-log.md` | Supervisor summary log (paste-ready per milestone) |

Team roles formal doc: `Team_Roles.docx` (see `docs/PROJECT_CONTEXT.md:6`).

---

## Quick Start

Prerequisites: **Docker Desktop/Engine ≥ 20** (with Compose), **Node ≥ 20**, **Python ≥ 3.11** (uv pins 3.11.8 for the API), **git ≥ 2.40**.

```bash
# 0. Check toolchain + ports (5173, 8000, 5432)
./scripts/verify-setup.sh                 # Linux/macOS/WSL
# powershell -ExecutionPolicy Bypass -File scripts\verify-setup.ps1   # Windows

# 1. Copy env template (never commit infra/.env)
cp infra/.env.example infra/.env

# 2. Validate compose config
docker compose -f infra/docker-compose.yml config --quiet

# 3. Build and start postgres + api + web (api runs alembic upgrade head on boot)
docker compose -f infra/docker-compose.yml up --build

# 4. Verify
curl http://localhost:8000/api/v1/health   # → {"status":"ok","database":"healthy"}
curl -i http://localhost:8000/health       # → 307 → /api/v1/health
# open http://localhost:5173/health        # web renders live health result
# open http://localhost:5173/student/login # M1 sign-in screen (seed accounts first)
```

Database checks (in another terminal):

```bash
docker compose -f infra/docker-compose.yml exec postgres \
  psql -U exam_user -d exam_integrity -c "\dt"     # 24 domain tables + alembic_version (25)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync alembic current                 # == head (f3a1b2c4d5e6)

# Optional demo accounts (temporary passwords; forced password change on first login)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync python scripts/seed_accounts.py --demo
```

Clean reset (reproduces from scratch): `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build`

### Standalone dev (without Docker)

```bash
# api — terminal 1 (needs DATABASE_URL + JWT_SECRET + FACE_EMBEDDING_KEY;
# copy infra/.env.example → infra/.env first; local dev uses FACE_EMBEDDER=stub)
cd services/api && uv sync && uv run uvicorn main:app --reload --port 8000

# web — terminal 2
cd apps/web/client && npm ci
cp .env.example .env.local     # VITE_API_URL=http://localhost:8000
npm run dev                    # http://localhost:5173
```

```bash
# web checks
cd apps/web/client && npm run lint && npx prettier --check . && npm run build

# api checks + tests (pytest creates an ephemeral Postgres DB + migrations)
cd services/api && uv run ruff check . && uv run black --check . && uv run python -m compileall -q . && uv run pytest -q

# pre-commit (optional local hooks; same checks as CI)
pre-commit install && pre-commit run --all-files
```

See `docs/ONBOARDING.md` for Windows/WSL2, macOS, and Linux prerequisites and troubleshooting.

---

## Branch Workflow

- **Integration branch:** `develop` — feature branches are created from `develop` and squash-merged into `develop` after CI is green and review is done.
- **Release branch:** `main` — promotion only via PR `develop → main` (squash-merge, 1 approval from sayfeldinn, required status checks), then tag `vMAJOR.MINOR.PATCH`. Never push directly to `main` or `develop`.
- **Branch naming (required):** `<type>/<member-name>/<short-description>` — allowed types `feat/ fix/ docs/ refactor/ test/ chore/`.

```
feat/jana/face-enrollment
fix/hana/auth-refresh-token
docs/mohamed/enrollment-guide
chore/ahmed/ci-pytest
```

**Rulesets (active):** `Protect main` (PR required, 1 approval, stale approval dismissal, last-push approval, conversation resolution, required status checks `api (ruff · black · compile · alembic)`, `api-tests (pytest)`, `compose config validates`, `web (lint · build)`, branches must be up-to-date, deletions/force-push blocked, squash merges only; Admin bypass for PRs only) and `Protect release tags` (`refs/tags/v*`, Admin-only). Full details: `CONTRIBUTING.md`.

CI runs on every PR and on pushes to `develop`/`main`: `.github/workflows/ci.yml`.

---

## Repo Structure

```
exam-integrity-system/
├── apps/
│   ├── web/
│   │   ├── client/          # React 18 + Vite 6 app (port 5173; nginx in Docker)
│   │   └── server/          # Legacy Express demo (optional, not used by Docker)
│   └── mobile-proctor/      # Flutter proctor app (future — placeholder)
├── services/
│   ├── api/                 # FastAPI + SQLAlchemy async + Alembic (24 models, 12 migrations)
│   ├── cv-identity/         # Face detection/recognition, liveness (placeholder)
│   ├── cv-objects/          # YOLO phone/person detection (placeholder)
│   ├── audio/               # Voice/noise detection (placeholder)
│   └── risk-engine/         # Risk fusion, assistant, reports (placeholder)
├── research/                # Experimental ML (face_recognition, face_monitor, phone_detection)
├── packages/
│   └── shared/              # Canonical contract types (TS + Python enums) + OpenAPI export
├── infra/
│   ├── docker-compose.yml   # postgres + api + web (healthchecks, pgdata, app_net, redis stub)
│   └── .env.example         # canonical env contract
├── scripts/
│   ├── verify-setup.sh      # Linux/macOS/WSL toolchain + port checks
│   └── verify-setup.ps1     # Windows PowerShell equivalent
├── docs/
│   ├── PROJECT_CONTEXT.md / STARTING_PLAN.md / REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md / API_CONTRACT.md / database_design.md
│   ├── ONBOARDING.md / PROGRESS_LOG.md / supervisor-log.md
│   └── milestones/          # M0–M2 plans + README index + BOARD snapshot
├── .github/
│   ├── workflows/ci.yml     # api + api-tests (pytest) + compose + web checks
│   └── ISSUE_TEMPLATE.md
├── .pre-commit-config.yaml
├── CONTRIBUTING.md / CODEOWNERS / LICENSE
└── .gitignore / .dockerignore / .editorconfig / .nvmrc / .python-version
```

---

## Team

| Name | Specialization |
|---|---|
| Seif Eldeen Nasser | AI / ML / Computer Vision (Lead) |
| Jana Mostafa | AI / ML / Computer Vision |
| Adel Serag | ML / Frontend |
| Hana Marwan Negm | Full Stack |
| Rodaina Gomaa | Full Stack |
| Moatasem Mohamed | AI / Flutter |
| Ahmed Refaat | AI / Flutter |
| Huda Mohamed Hasson | UI/UX / ML |

sayfeldinn owns the `main` ruleset and the `services/api` contract. See `docs/PROJECT_CONTEXT.md:6` + `CONTRIBUTING.md`.

---

## Milestones

| Milestone | Target | Scope | Status |
|---|---|---|---|
| M0 — Repo & Scaffolding | Week 1–2 | Skeleton, Dockerfiles + compose, CI + rulesets, 22-table schema, health contract | **Complete** (`v0.1.0`) |
| M1 — Enrollment | Week 3–4 | Auth/JWT, roles, courses/exams, identity tables + face enrollment | **Complete** (`v0.2.0`) |
| M2 — Liveness Detection | Week 5–6 | Live face verification end-to-end | **Next** (issues `#85`–`#96` drafted) |
| M3 — Continuous Re-verification | Week 7–8 | Periodic identity re-checks | Planned |
| M4 — Suspicious Activity Detection | Week 9–10 | Risk fusion → risk score | Planned |
| M5 — Instructor Dashboard | Week 11–12 | Live sessions, alerts, risk scores | Planned |
| M6 — Integration & Defense Prep | Week 13+ | E2E testing, demo, slides | Planned |

Progress and evidence: `docs/PROGRESS_LOG.md`, `docs/supervisor-log.md`, GitHub Milestones/Issues. M2 plan: `docs/milestones/M2_IMPLEMENTATION_PLAN.md`.

---

## Contributing

See `CONTRIBUTING.md` for branch naming, commit style, PR workflow, and permissions. Issues use `.github/ISSUE_TEMPLATE.md` (Area / Milestone / Acceptance / Dependencies).

---

## License

MIT — see `LICENSE`.
