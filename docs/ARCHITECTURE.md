# Architecture — AI-Based Online Exam Integrity System (v0.2)

> Updated at M1 close (2026-12-31). Canonical data contract lives in
> `docs/API_CONTRACT.md` (v0.3.0); database design in `docs/database_design.md` (v0.1).
> Service diagram, repo tree, schema summary, auth/enrollment flow, compose topology.

## 1. Service Diagram

```
Browser (React 18 + Vite 6, apps/web/client)
   │ getUserMedia (webcam preview / baseline face capture)
   │ fetch VITE_API_URL/api/v1/* (client-side, CORS; no proxy)
   │ Bearer access token + rotating refresh token
   ▼
services/api (FastAPI, Python 3.11.8, uv)  ──► PostgreSQL 16 (24 tables, Alembic head f3a1b2c4d5e6)
   │  ▲  │
   │  │  └── JWT auth + RBAC (M1) — health/login/refresh public
   │  │
   │  └── WebSockets (future M2+) ──► Proctor Dashboard (apps/web)
   │
   ├──► services/cv-identity (M2: decoupled face embedding + liveness validation)
   ├──► services/cv-objects  (future: YOLO phone/person)
   ├──► services/audio       (future: VAD, noise)
   └──► services/risk-engine (future: risk fusion, assistant, reports)
```

**Boundaries at M1:**
- `services/api` owns DB models + Alembic migrations, settings (fail-fast env), auth/RBAC (`core/security.py`, `core/deps.py`, `core/access.py`), `/api/v1/auth/*`, provisioning CLI `scripts/seed_accounts.py`, courses/exams/students/enrollment routers + Pydantic schemas, health, CORS.
- Face embedding in M1 lives behind `services/face_embedding.py` with a lazy optional InsightFace `buffalo_l` embedder (`insightface-buffalo_l-v1`) and a deterministic stub (`FACE_EMBEDDER=stub`, `stub-deterministic-v1`) for local/CI; embeddings are Fernet-encrypted (`FACE_EMBEDDING_KEY`) before storage. Heavy ML deps are intentionally not in the slim API image; M2 graduates this boundary into `services/cv-identity`.
- `apps/web/client` is the React 18 + Vite 6 SPA (port 5173 dev, nginx + static build in Docker): `/health` live status, real login, forced change-password, protected routes + role landing, and `/student/verify` face-capture flow. `apps/web/server` is an optional legacy Express demo, not part of the stack.
- CV/audio/risk-engine service folders are **placeholders** (`.gitkeep`); their experimental work lives under `research/` until graduation.
- `packages/shared` holds typed contract definitions (`types/user.ts` with `roles`, `session.ts`, `violation.ts`, `ai-event.ts`, `auth.ts`, `course.ts`, `exam.ts`, `enrollment.ts`, `violation.py`), the enum parity checker `check_enums.py` (12 enums), and the OpenAPI export helper `export_openapi.py`. `api.ts` re-exports these types.

## 2. Repo Tree

```
exam-integrity-system/
├── apps/
│   ├── web/
│   │   ├── client/          # React 18 + Vite 6 app; Dockerfile (node:20 build → nginx)
│   │   └── server/          # Legacy Express demo (optional)
│   └── mobile-proctor/      # Flutter — future (placeholder)
├── services/
│   ├── api/                 # FastAPI, 24 models, 12 Alembic migrations, uv.lock, Dockerfile
│   │   ├── core/            # config, database, security, crypto, deps, access
│   │   ├── routers/         # auth, students, courses, exams, enrollment, health
│   │   ├── schemas/         # Pydantic request/response contracts
│   │   ├── services/        # face_embedding (InsightFace lazy / stub)
│   │   ├── scripts/         # seed_accounts.py (CSV/demo provisioning)
│   │   └── tests/           # pytest suite (ephemeral Postgres + migrations)
│   ├── cv-identity/         # placeholder (graduate in M2)
│   ├── cv-objects/          # placeholder
│   ├── audio/               # placeholder
│   └── risk-engine/         # placeholder
├── research/                # Experimental ML: face_recognition, face_monitor, phone_detection
├── packages/
│   └── shared/              # Canonical TS types + Python enums + enum/OpenAPI checks
├── infra/
│   ├── docker-compose.yml   # postgres + api + web; healthchecks, pgdata, app_net, redis stub
│   └── .env.example         # canonical env contract (includes FACE_EMBEDDING_KEY/FACE_EMBEDDER)
├── scripts/
│   ├── verify-setup.sh      # Linux/macOS/WSL checks
│   └── verify-setup.ps1     # Windows PowerShell checks
├── docs/
│   ├── PROJECT_CONTEXT.md / STARTING_PLAN.md / REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md / API_CONTRACT.md / database_design.md
│   ├── ONBOARDING.md / PROGRESS_LOG.md / supervisor-log.md
│   └── milestones/          # M0–M2 plans, README index, BOARD snapshot
├── .github/
│   ├── workflows/ci.yml     # api, api-tests (pytest), compose, web jobs
│   └── ISSUE_TEMPLATE.md
├── .pre-commit-config.yaml
├── CONTRIBUTING.md / CODEOWNERS / LICENSE
└── .gitignore / .dockerignore / .editorconfig / .nvmrc / .python-version
```

## 3. Database Schema v0.2

Defined in `docs/database_design.md` v0.1; implemented as SQLAlchemy models in
`services/api/models/` and 12 Alembic migrations (head `f3a1b2c4d5e6`, 24 domain
tables + `alembic_version`).

| Group | Tables |
|---|---|
| Accounts | `users`, `user_roles`, `refresh_tokens`, `students` |
| Identity | `face_references`, `identity_verifications` |
| Academics | `courses`, `course_enrollments`, `course_instructors` |
| Exams | `exams`, `exam_enrollments`, `proctor_assignments` |
| Sessions | `exam_sessions`, `connection_events` |
| Detection | `ai_events`, `violations`, `violation_events` |
| Recordings | `recordings`, `violation_clips` |
| Risk | `risk_weights`, `risk_snapshots` |
| Reports | `incident_reports` |
| Platform | `notifications`, `audit_logs` |

**Enums** (`services/api/models/enums.py`, 12 total, parity-checked against `packages/shared`):
`UserRole` (student/instructor/proctor), `SessionStatus`
(waiting/in_progress/submitted/terminated), `ExamStatus` (draft/published/cancelled),
`ConnectionEventType` (network_loss/client_closed), `AiEventSource` (vision/audio/client),
`AiEventType` (phone_detected, multiple_faces, face_absent, head_turn, voice_detected,
tab_switch), `ViolationType` (phone/person/face_loss/head_turn/voice/noise/screen_leave),
`ViolationStatus` (suspected/confirmed/dismissed), `NotificationType`,
`RiskBand` (normal/review/high), `VerificationType` (enrollment/exam_entry),
`VerificationStatus` (passed/failed/needs_review).

**Constraints & invariants migrated:** UUID PKs; case-insensitive unique user
email (`lower(email)`); one exam session per student/exam; exam
`scheduled_end_at > scheduled_start_at`; confidence in `[0,1]`; risk score in
`[0,100]`; weight in `[0,100]`; time-order checks on connection events /
recordings / clips; one-to-one violation event links and report snapshot; BR-10
reviewer pair (`reviewed_by`/`reviewed_at`); BR-11 flag pair
(`flagged_by`/`flagged_at`); BR-14 partial unique index (one active
`face_references` row per student); BR-15 append-only `audit_logs` enforced by
privilege revokes and UPDATE/DELETE/TRUNCATE triggers (superuser-safe, reversed
on downgrade). Identity enums/columns (`verification_type`, `verification_status`,
`confidence_score` 0–1, reviewer pair) are on `identity_verifications`; active
reference index plus `is_active`, `embedding_encrypted`, `model_version` are on
`face_references`.

## 4. Auth Flow (M1, implemented)

- **Public allowlist:** `GET /api/v1/health`, `GET /health` (307 redirect),
  `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`.
- **Login:** `POST /api/v1/auth/login` accepts email (case-insensitive) or
  `students.student_code` + password; bcrypt verification; inactive users and
  bad credentials return 401. Returns a 15-min HS256 access JWT (`sub`, `roles`,
  `type=access`, `iat`, `exp`, `jti`), a 1-day opaque refresh token stored only
  as a SHA-256 hash in `refresh_tokens`, the user with roles, and
  `must_change_password`.
- **Refresh:** `POST /api/v1/auth/refresh` row-locks the token, revokes it, and
  issues a new access + refresh pair; reuse/expired/revoked tokens return 401.
  Web client uses single-flight refresh + replay of the failed request.
- **Logout / me / change-password:** logout revokes the presented refresh token;
  `/auth/me` returns the current user; `/auth/change-password` verifies the
  current password, clears `must_change_password`, and revokes refresh tokens.
- **Forced password change:** accounts provisioned with a temporary password
  (`must_change_password=true`) may only call `/auth/me`,
  `/auth/change-password`, `/auth/logout`; all application routes return 403
  until changed. Web redirects to `/change-password`.
- **RBAC / resource scopes:** `get_current_user`, `require_roles`, and
  resource helpers enforce students only their own data/exams, instructors only
  their assigned courses, proctors only assigned exams, and admins full access
  (`user_roles`, `course_instructors`, `proctor_assignments`, `students`; see
  `docs/database_design.md` §3.1 and `docs/API_CONTRACT.md` RBAC matrix).

## 5. Face Enrollment Flow (M1)

`POST /api/v1/enrollment/face-reference` (multipart image) →
content-type/size/decode validation → embedder (lazy optional InsightFace
`buffalo_l` or deterministic stub) → exactly-one-face validation → embedding
validated/normalized → Fernet encryption with `FACE_EMBEDDING_KEY` → previous
active reference deactivated and new `face_references` row active (BR-14) →
`identity_verifications` enrollment row (`passed` on first enrollment with null
confidence; subsequent captures compared to prior active reference via cosine:
≥ 0.60 `passed`, ≥ 0.45 `needs_review`, else `failed`). Raw image and live
embedding are never stored, returned, or logged.

## 6. API Contract Pointer

Canonical JSON shapes, enums, RBAC matrix, and the `GET /api/v1/health` OpenAPI
snippet are frozen in `docs/API_CONTRACT.md` v0.3.0 and mirrored in
`packages/shared/`. `GET /api/v1/health` → `{"status":"ok","database":"healthy"}`;
degraded → `{"status":"degraded","database":"unhealthy: ..."}`.

## 7. Compose Topology (v0.2)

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

`infra/.env` must include `FACE_EMBEDDING_KEY` (valid Fernet key) and
`FACE_EMBEDDER` (`stub` for local dev; production InsightFace deps are not in
the slim API image). Validation:
`cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml config --quiet`.

## 8. CI & Branch Protection

`.github/workflows/ci.yml` runs 4 jobs on every PR and on pushes to
`develop`/`main`:
- **api** — `uv sync --frozen`, `ruff check`, `black --check`, `compileall`, `alembic history`, shared enum parity, OpenAPI export validity
- **api-tests (pytest)** — Postgres 16 service, migration + full pytest suite
- **compose** — `cp infra/.env.example infra/.env && docker compose config --quiet`
- **web** — `npm ci`, `npm run lint`, `npm run build`

`Protect main` ruleset enforces PR + 1 approval + these four status checks +
branch up-to-date + conversation resolution (squash only); `Protect release tags`
guards `refs/tags/v*`. See `CONTRIBUTING.md`.

---

*Update this file per milestone — keep v0.x snapshots in history via git; append v1 decisions when the architecture changes.*
