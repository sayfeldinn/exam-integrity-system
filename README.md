# AI-Based Online Exam Integrity System

> Real-time AI proctoring platform: webcam / mic / screen monitoring → suspicious-behavior flagging → live cheating-risk score → instructor dashboard with alerts, recordings, and post-exam reports.

**Type:** Graduation Project — Faculty of Computers and Data Science, Alexandria University (8 members)
**Repo:** `https://github.com/sayfeldin/exam-integrity-system`
**Stack:** React 18 + Vite 6 (web) + MediaPipe Face Landmarker WASM (vendored) · FastAPI + SQLAlchemy async · decoupled `services/cv-identity` (FastAPI) · PostgreSQL 16 · Docker Compose · uv · Python 3.11.8 / Node 20 · CV/ML research in `research/`
**Status:** **M3 — Continuous Re-verification complete** (released `v0.4.0`, 2027-01-01) · **M4 — Suspicious Activity Detection next** (issues `#116`–`#127` drafted)

---

## Documentation

### Core (durable)

| Doc | Purpose |
|---|---|
| `docs/PROJECT_CONTEXT.md` | Full project context — feature set, MVP scope, tech stack, team roles, repo structure, Scrumban process |
| `docs/STARTING_PLAN.md` | **10-min orientation** — why and order for 8 people (thin pointer; if conflict, `M0` wins) |
| `docs/ARCHITECTURE.md` | Service diagram, repo tree, DB schema v0.4, auth/enrollment/liveness/active-exam flows, compose topology |
| `docs/API_CONTRACT.md` | Frozen API contract v0.5.0 — M1/M2/M3 auth/RBAC/courses/exams/enrollment/liveness/session-lifecycle/re-verification/presence endpoints + canonical types/enums (`packages/shared/`) |
| `docs/database_design.md` | Database requirements & design v0.1 (rev 5) — 25-entity catalog (head `b3e7c1a4d9f2`), DDL rules, open decisions |
| `docs/ONBOARDING.md` | OS matrix (Windows/WSL2, macOS, Linux), `scripts/verify-setup`, troubleshooting runbook |
| `CONTRIBUTING.md` | Branch naming `<type>/<member-name>/<desc>`, workflow (`develop` → `main`), Rulesets, permissions |

### Milestone plans

| Doc | Purpose |
|---|---|
| [`docs/milestones/M0_IMPLEMENTATION_PLAN.md`](docs/milestones/M0_IMPLEMENTATION_PLAN.md) | M0 execution spec — Definition of Done, phases, exit checklist (completed `v0.1.0`) |
| [`docs/milestones/M1_IMPLEMENTATION_PLAN.md`](docs/milestones/M1_IMPLEMENTATION_PLAN.md) | M1 execution spec — Enrollment, auth, courses/exams, face enrollment (completed `v0.2.0`) |
| [`docs/milestones/M2_IMPLEMENTATION_PLAN.md`](docs/milestones/M2_IMPLEMENTATION_PLAN.md) | M2 execution spec — Liveness detection, cv-identity service, exam-entry verification (completed `v0.3.0`) |
| [`docs/milestones/M2_VALIDATION.md`](docs/milestones/M2_VALIDATION.md) | M2 validation evidence — NFR-1/NFR-2, security/privacy negatives, browser E2E, explicit gaps (raw JSON in `docs/evidence/m2/`) |
| [`docs/milestones/M3_IMPLEMENTATION_PLAN.md`](docs/milestones/M3_IMPLEMENTATION_PLAN.md) | M3 execution spec — Continuous re-verification, session lifecycle, presence/dropout monitoring (completed `v0.4.0`) |
| [`docs/milestones/M3_VALIDATION.md`](docs/milestones/M3_VALIDATION.md) | M3 validation evidence — NFR-1/NFR-2, negative/security sweep, privacy scan, browser E2E, explicit gaps (raw JSON in `docs/evidence/m3/`) |
| [`docs/milestones/M4_IMPLEMENTATION_PLAN.md`](docs/milestones/M4_IMPLEMENTATION_PLAN.md) | M4 execution spec — Suspicious activity detection, violation normalization, risk score (ready) |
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

# 3. Build and start postgres + cv-identity + api + web
#    (api runs alembic upgrade head on boot; cv-identity on host port 8001)
docker compose -f infra/docker-compose.yml up --build

# 4. Verify
curl http://localhost:8000/api/v1/health   # → {"status":"ok","database":"healthy"}
curl -i http://localhost:8000/health       # → 307 → /api/v1/health
curl http://localhost:8001/health          # → {"status":"ok","embedder":"stub",...}
# open http://localhost:5173/health        # web renders live health result
# open http://localhost:5173/student/login # M1 sign-in screen (seed accounts first)
# open http://localhost:5173/student/liveness # M2 liveness flow (after enrollment + exam)
# open http://localhost:5173/student/exam?sessionId=… # M3 active exam (start, presence monitor, periodic re-check, submit)
```

Database checks (in another terminal):

```bash
docker compose -f infra/docker-compose.yml exec postgres \
  psql -U exam_user -d exam_integrity -c "\dt"     # 25 domain tables + alembic_version (26)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync alembic current                 # == head (b3e7c1a4d9f2; 14 migrations)

# Optional demo accounts (temporary passwords; forced password change on first login)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync python scripts/seed_accounts.py --demo
```

Clean reset (reproduces from scratch): `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build`

### Standalone dev (without Docker)

```bash
# api — terminal 1 (needs DATABASE_URL + JWT_SECRET + FACE_EMBEDDING_KEY;
# copy infra/.env.example → infra/.env first; API calls cv-identity at CV_IDENTITY_URL)
cd services/api && uv sync && uv run uvicorn main:app --reload --port 8000

# cv-identity — terminal 2 (M2; stub embedder for local dev)
cd services/cv-identity && uv sync --frozen && FACE_EMBEDDER=stub uv run uvicorn main:app --reload --port 8001

# web — terminal 3
cd apps/web/client && npm ci
cp .env.example .env.local     # VITE_API_URL=http://localhost:8000
npm run dev                    # http://localhost:5173
```

```bash
# web checks (lint, prettier, 17 Node unit tests, build)
cd apps/web/client && npm run lint && npx prettier --check . && npm test && npm run build

# api checks + tests (pytest creates an ephemeral Postgres DB + migrations)
cd services/api && uv run ruff check . && uv run black --check . && uv run python -m compileall -q . && uv run pytest -q

# cv-identity checks + tests (stub embedder, no model/network)
cd services/cv-identity && uv run ruff check . && uv run black --check . && FACE_EMBEDDER=stub uv run pytest -q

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

**Rulesets (active):** `Protect main` (PR required, 1 approval, stale approval dismissal, last-push approval, conversation resolution, required status checks `api (ruff · black · compile · alembic)`, `api-tests (pytest)`, `cv-identity (ruff · black · pytest)`, `compose config validates`, `web (lint · build)`, branches must be up-to-date, deletions/force-push blocked, squash merges only; Admin bypass for PRs only) and `Protect release tags` (`refs/tags/v*`, Admin-only). Full details: `CONTRIBUTING.md`.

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
│   ├── api/                 # FastAPI + SQLAlchemy async + Alembic (25 models, 14 migrations)
│   ├── cv-identity/         # Decoupled FastAPI CV service — embeddings + liveness proof validation (M2)
│   ├── cv-objects/          # YOLO phone/person detection (placeholder)
│   ├── audio/               # Voice/noise detection (placeholder)
│   └── risk-engine/         # Risk fusion, assistant, reports (placeholder; M4 fusion lives in api)
├── research/                # Experimental ML (face_recognition, face_monitor, liveness, continuous_verification, phone_detection)
├── packages/
│   └── shared/              # Canonical contract types (TS + Python enums) + OpenAPI export
├── infra/
│   ├── docker-compose.yml   # postgres + cv-identity + api + web (healthchecks, pgdata, app_net, redis stub)
│   └── .env.example         # canonical env contract
├── scripts/
│   ├── verify-setup.sh      # Linux/macOS/WSL toolchain + port checks
│   └── verify-setup.ps1     # Windows PowerShell equivalent
├── docs/
│   ├── PROJECT_CONTEXT.md / STARTING_PLAN.md / REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md / API_CONTRACT.md / database_design.md
│   ├── ONBOARDING.md / PROGRESS_LOG.md / supervisor-log.md
│   ├── evidence/            # Machine-readable validation evidence (m2/, m3/)
│   └── milestones/          # M0–M4 plans + validation docs + README index + BOARD snapshot
├── .github/
│   ├── workflows/ci.yml     # api + api-tests + cv-identity + compose + web checks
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
| M2 — Liveness Detection | Week 5–6 | Live face verification end-to-end | **Complete** (`v0.3.0`) |
| M3 — Continuous Re-verification | Week 7–8 | Periodic identity re-checks during active sessions | **Complete** (`v0.4.0`) |
| M4 — Suspicious Activity Detection | Week 9–10 | Risk fusion → risk score | **Next** (issues `#116`–`#127` drafted) |
| M5 — Instructor Dashboard | Week 11–12 | Live sessions, alerts, risk scores | Planned |
| M6 — Integration & Defense Prep | Week 13+ | E2E testing, demo, slides | Planned |

Progress and evidence: `docs/PROGRESS_LOG.md`, `docs/supervisor-log.md`, `docs/milestones/M2_VALIDATION.md`, `docs/milestones/M3_VALIDATION.md`, GitHub Milestones/Issues. M4 plan: `docs/milestones/M4_IMPLEMENTATION_PLAN.md`.

---

## Contributing

See `CONTRIBUTING.md` for branch naming, commit style, PR workflow, and permissions. Issues use `.github/ISSUE_TEMPLATE.md` (Area / Milestone / Acceptance / Dependencies).

---

## License

MIT — see `LICENSE`.
