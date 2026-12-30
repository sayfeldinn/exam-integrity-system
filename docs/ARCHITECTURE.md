# Architecture — AI-Based Online Exam Integrity System (v0.1)

> Updated at M0 close (2026-12-30). Canonical data contract lives in
> `docs/API_CONTRACT.md` (v0.2.0); database design in `docs/database_design.md` (v0.1).
> Service diagram, repo tree, schema summary, auth stub, compose topology.

## 1. Service Diagram

```
Browser (React 18 + Vite 6, apps/web/client)
   │ getUserMedia (WebRTC video/audio) + screen/tab events (future milestones)
   │ fetch VITE_API_URL/api/v1/* (client-side, CORS; no proxy)
   ▼
services/api (FastAPI, Python 3.11.8, uv)  ──► PostgreSQL 16 (22 tables, Alembic head e8b3f0c7a164)
   │  ▲  │
   │  │  └── JWT auth (M1) — health is public in M0
   │  │
   │  └── WebSockets (future M2+) ──► Proctor Dashboard (apps/web)
   │
   ├──► services/cv-identity (future: face detection/recognition, liveness)
   ├──► services/cv-objects  (future: YOLO phone/person)
   ├──► services/audio       (future: VAD, noise)
   └──► services/risk-engine (future: risk fusion, assistant, reports)
```

**Boundaries at M0:**
- `services/api` owns DB models + Alembic migrations, settings, `/api/v1/health` (public) + `/health` redirect, CORS. `routers/` and `schemas/` are placeholders for M1 endpoints.
- `apps/web/client` is the React 18 + Vite 6 SPA (port 5173 dev, nginx + static build in Docker), with `/health` live status page. `apps/web/server` is an optional legacy Express demo, not part of the stack.
- CV/audio/risk-engine service folders are **placeholders** (`.gitkeep`); their experimental work lives under `research/` until graduation.
- `packages/shared` holds typed contract definitions (`types/user.ts`, `types/session.ts`, `types/violation.ts`, `types/ai-event.ts`, `violation.py`) and the OpenAPI export helper. `api.ts` re-exports these types.

## 2. Repo Tree

```
exam-integrity-system/
├── apps/
│   ├── web/
│   │   ├── client/          # React 18 + Vite 6 app; Dockerfile (node:20 build → nginx)
│   │   └── server/          # Legacy Express demo (optional)
│   └── mobile-proctor/      # Flutter — future (placeholder)
├── services/
│   ├── api/                 # FastAPI, 22 models, 11 Alembic migrations, uv.lock, Dockerfile
│   ├── cv-identity/         # placeholder
│   ├── cv-objects/          # placeholder
│   ├── audio/               # placeholder
│   └── risk-engine/         # placeholder
├── research/                # Experimental ML: face_recognition, face_monitor, phone_detection
├── packages/
│   └── shared/              # Canonical TS types + Python enums + OpenAPI export
├── infra/
│   ├── docker-compose.yml   # postgres + api + web; healthchecks, pgdata, app_net, redis stub
│   └── .env.example         # canonical env contract
├── scripts/
│   ├── verify-setup.sh      # Linux/macOS/WSL checks
│   └── verify-setup.ps1     # Windows PowerShell checks
├── docs/
│   ├── PROJECT_CONTEXT.md / STARTING_PLAN.md / REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md / API_CONTRACT.md / database_design.md
│   ├── ONBOARDING.md / PROGRESS_LOG.md / supervisor-log.md
│   └── milestones/          # M0 / M1 plans, README index, BOARD snapshot
├── .github/
│   ├── workflows/ci.yml     # api, compose, web jobs
│   └── ISSUE_TEMPLATE.md
├── .pre-commit-config.yaml
├── CONTRIBUTING.md / CODEOWNERS / LICENSE
└── .gitignore / .dockerignore / .editorconfig / .nvmrc / .python-version
```

## 3. Database Schema v0.1

Defined in `docs/database_design.md` v0.1; implemented as SQLAlchemy models in
`services/api/models/` and 11 Alembic migrations (head `e8b3f0c7a164`, 22 domain
tables + `alembic_version`).

| Group | Tables |
|---|---|
| Accounts | `users`, `user_roles`, `refresh_tokens`, `students` |
| Academics | `courses`, `course_enrollments`, `course_instructors` |
| Exams | `exams`, `exam_enrollments`, `proctor_assignments` |
| Sessions | `exam_sessions`, `connection_events` |
| Detection | `ai_events`, `violations`, `violation_events` |
| Recordings | `recordings`, `violation_clips` |
| Risk | `risk_weights`, `risk_snapshots` |
| Reports | `incident_reports` |
| Platform | `notifications`, `audit_logs` |

**Enums** (`services/api/models/enums.py`): `UserRole` (student/instructor/proctor),
`SessionStatus` (waiting/in_progress/submitted/terminated), `ExamStatus`
(draft/published/cancelled), `ConnectionEventType` (network_loss/client_closed),
`AiEventSource` (vision/audio/client), `AiEventType` (phone_detected,
multiple_faces, face_absent, head_turn, voice_detected, tab_switch),
`ViolationType` (phone/person/face_loss/head_turn/voice/noise/screen_leave),
`ViolationStatus` (suspected/confirmed/dismissed), `NotificationType`,
`RiskBand` (normal/review/high).

**Constraints & invariants already migrated:** UUID PKs, case-insensitive unique
user email (`lower(email)`), one exam session per student/exam, exam
`scheduled_end_at > scheduled_start_at`, confidence in `[0,1]`, risk score in
`[0,100]`, weight in `[0,100]`, time-order checks on connection events /
recordings / clips, one-to-one violation event links and report snapshot.

**Pending (M1):** `face_references` and `identity_verifications` are designed in
`docs/database_design.md` §7.2 but not yet modeled/migrated; the additional
CHECK constraints / partial unique index / audit append-only privileges from the
database design migration plan are future migrations (never edit shared
migrations).

## 4. Auth Flow (v0.1 stub → M1)

- **M0:** only `GET /api/v1/health` and `GET /health` exist; health is public.
  `JWT_SECRET` is required at startup (`core/config.py` fails fast) but JWT
  issuance/verification is not implemented yet.
- **M1:** `POST /api/v1/auth/login` (Student ID or email + password) issues
  short-lived access tokens + rotating refresh tokens stored hashed in
  `refresh_tokens`; `dependencies.get_current_user` guards `/api/v1/*`; role and
  resource-level authorization via `user_roles`, `course_instructors`,
  `proctor_assignments`, `students` (see `docs/database_design.md` §3.1).

## 5. API Contract Pointer

Canonical JSON shapes, enums, and the `GET /api/v1/health` OpenAPI snippet are
frozen in `docs/API_CONTRACT.md` v0.2.0 and mirrored in `packages/shared/`.
`GET /api/v1/health` → ` {"status":"ok","database":"healthy"}`; degraded →
`{"status":"degraded","database":"unhealthy: ..."}`.

## 6. Compose Topology (v0.1)

```
name: exam-integrity
services:
  postgres:
    image: postgres:16-alpine
    env_file: infra/.env
    ports: ["127.0.0.1:${POSTGRES_PORT:-5432}:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck: pg_isready -h 127.0.0.1 -U $POSTGRES_USER -d $POSTGRES_DB
    networks: [app_net]
  api:
    build: services/api (python:3.11.8-slim, uv sync --frozen --no-dev)
    command: uv run --no-sync alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port 8000
    env_file: infra/.env
    ports: ["127.0.0.1:${API_PORT:-8000}:8000"]
    depends_on: postgres: {condition: service_healthy}
    healthcheck: python urllib GET http://localhost:8000/api/v1/health
    networks: [app_net]
  web:
    build: apps/web/client (node:20-alpine build with ARG VITE_API_URL → nginx:1.27-alpine)
    ports: ["127.0.0.1:${WEB_PORT:-5173}:80"]
    depends_on: api: {condition: service_healthy}
    networks: [app_net]
volumes: pgdata
networks: app_net (bridge)
# redis: image: redis:7-alpine # post-MVP M4 — commented stub in compose
```

Validation: `cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml config --quiet`.

## 7. CI & Branch Protection

`.github/workflows/ci.yml` runs 3 jobs on every PR and on pushes to
`develop`/`main`:
- **api** — `uv sync --frozen`, `ruff check`, `black --check`, `compileall`, `alembic history`
- **compose** — `cp infra/.env.example infra/.env && docker compose config --quiet`
- **web** — `npm ci`, `npm run lint`, `npm run build`

`Protect main` ruleset enforces PR + 1 approval + these three status checks +
branch up-to-date + conversation resolution (squash only); `Protect release tags`
guards `refs/tags/v*`. See `CONTRIBUTING.md`.

---

*Update this file per milestone — keep v0.x snapshots in history via git; append v1 decisions when the architecture changes.*
