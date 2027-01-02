# Architecture — AI-Based Online Exam Integrity System (v0.4)

> Updated at M3 close (2027-01-01). Canonical data contract lives in
> `docs/API_CONTRACT.md` (v0.5.0); database design in `docs/database_design.md` (v0.1, rev 5).
> Service diagram, repo tree, schema summary, auth/enrollment/liveness/active-exam flows,
> compose topology. Validation evidence: `docs/milestones/M2_VALIDATION.md`,
> `docs/milestones/M3_VALIDATION.md`.

## 1. Service Diagram

```
Browser (React 18 + Vite 6, apps/web/client)
   │ getUserMedia (webcam preview / face enrollment / liveness capture / active-exam presence)
   │ MediaPipe Face Landmarker WASM (vendored in public/, no CDN)
   │ fetch VITE_API_URL/api/v1/* (client-side, CORS; no proxy)
   │ Bearer access token + rotating refresh token
   ▼
services/api (FastAPI, Python 3.11.8, uv)  ──► PostgreSQL 16 (25 tables, Alembic head b3e7c1a4d9f2)
   │  ▲  │
   │  │  └── JWT auth + RBAC (M1) — health/login/refresh public
   │  │
   │  └── WebSockets (future) ──► Proctor Dashboard (apps/web)
   │
   ├──► services/cv-identity (M2, HTTP) — face embeddings + liveness proof validation
   │      (M3 reuses POST /api/v1/embedding for periodic re-checks)
   ├──► services/cv-objects  (future: YOLO phone/person)
   ├──► services/audio       (future: VAD, noise)
   └──► services/risk-engine (future: risk fusion, assistant, reports)
```

**Boundaries at M3:**
- `services/api` owns DB models + Alembic migrations, settings (fail-fast env), auth/RBAC (`core/security.py`, `core/deps.py`, `core/access.py`), `/api/v1/auth/*`, provisioning CLI `scripts/seed_accounts.py`, courses/exams/students/enrollment/liveness routers + Pydantic schemas, health, CORS.
- `services/api/services/cv_identity.py` is an async `httpx` client (timeout `CV_IDENTITY_TIMEOUT_SECONDS`) for the internal CV service; **no InsightFace/MediaPipe import ever enters the API event loop** (NFR-5). API failures from the CV service map to `503`.
- `services/cv-identity` (M2, port 8001, own uv project/Dockerfile/compose service) owns:
  - face embedding (`POST /api/v1/embedding`, `POST /api/v1/liveness/verify`): lazy optional InsightFace `buffalo_l` embedder (`insightface-buffalo_l-v1`, optional `ml` extra) or deterministic stub (`FACE_EMBEDDER=stub`, `stub-deterministic-v1`) for local/CI;
  - liveness proof validation (action order/timing/FPS/window) and single-face image validation;
  - `/health` (does not load model weights; reports embedder + `model_version`).
  Images/embeddings are processed in memory and never persisted or logged. M3 reuses
  `POST /api/v1/embedding` as the single embedding path for periodic re-checks (no
  M3-specific model or dependency).
- `services/api/services/face_embedding.py` keeps the embedding validation/normalization + cosine comparison helpers and model-version compatibility checks; encryption at rest uses Fernet (`FACE_EMBEDDING_KEY`) in `core/crypto.py`.
- `apps/web/client` is the React 18 + Vite 6 SPA (port 5173 dev, nginx + static build in Docker): `/health` live status, real login, forced change-password, protected routes + role landing, `/student/verify` face capture (M1), `/student/liveness` MediaPipe liveness flow (M2), and `/student/exam` with a server-authoritative exam-entry gate + active-exam session lifecycle, throttled presence monitor, periodic re-verification prompts and submit/cleanup (M2/M3). MediaPipe wasm/model assets are vendored under `public/mediapipe/` and `public/models/` (no external CDN); `src/liveness/` contains the landmark engine + lazy loader (software-renderer detection skips the GPU delegate); `src/presence/` contains the presence engine, re-check schedule, idempotent retry queue and frame capture helpers (Node-tested via `npm test`). Proctor/marketing screens still use mock data. `apps/web/server` is an optional legacy Express demo, not part of the stack.
- `services/cv-objects`, `services/audio`, `services/risk-engine` are **placeholders** (`.gitkeep`); experimental work lives under `research/` until graduated (M2 graduated liveness, M3 graduated continuous verification).
- `packages/shared` holds typed contract definitions (`types/user.ts` with `roles`, `session.ts`, `violation.ts`, `ai-event.ts`, `auth.ts`, `course.ts`, `exam.ts`, `enrollment.ts`, `liveness.ts` with M3 presence/re-verification types), the enum parity checker `check_enums.py` (14 enums), and the OpenAPI export helper `export_openapi.py` (34 paths). `api.ts` re-exports these types.

## 2. Repo Tree

```
exam-integrity-system/
├── apps/
│   ├── web/
│   │   ├── client/          # React 18 + Vite 6 app; Dockerfile (node:20 build → nginx)
│   │   │   ├── public/      # vendored MediaPipe wasm/model + LICENSE/NOTICE
│   │   │   ├── src/liveness/ # landmark engine + MediaPipe loader (CPU delegate on software GL)
│   │   │   └── src/presence/ # presence engine, re-check schedule, retry queue, capture + tests
│   │   └── server/          # Legacy Express demo (optional)
│   └── mobile-proctor/      # Flutter — future (placeholder)
├── services/
│   ├── api/                 # FastAPI, 25 models, 14 Alembic migrations, uv.lock, Dockerfile
│   │   ├── core/            # config, database, security, crypto, deps, access
│   │   ├── routers/         # auth, students, courses, exams, enrollment, liveness, health
│   │   ├── schemas/         # Pydantic request/response contracts (incl. liveness/presence)
│   │   ├── services/        # cv_identity HTTP client, face_embedding helpers, crypto
│   │   ├── scripts/         # seed_accounts.py (CSV/demo provisioning)
│   │   └── tests/           # pytest suite (ephemeral Postgres + migrations; incl. M3)
│   ├── cv-identity/         # FastAPI CV service (M2): main.py, schemas.py,
│   │                        # services/face_embedding.py, services/liveness.py,
│   │                        # tests/, Dockerfile, uv.lock, README
│   ├── cv-objects/          # placeholder
│   ├── audio/               # placeholder
│   └── risk-engine/         # placeholder
├── research/                # Experimental ML: face_recognition, face_monitor,
│                            # liveness (graduated M2), continuous_verification
│                            # (graduated M3), phone_detection
├── packages/
│   └── shared/              # Canonical TS types + Python enums + enum/OpenAPI checks
├── infra/
│   ├── docker-compose.yml   # postgres + cv-identity + api + web; healthchecks, pgdata, app_net
│   └── .env.example         # canonical env contract (M2 CV/liveness vars included)
├── scripts/
│   ├── verify-setup.sh      # Linux/macOS/WSL checks
│   └── verify-setup.ps1     # Windows PowerShell checks
├── docs/
│   ├── PROJECT_CONTEXT.md / STARTING_PLAN.md / REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md / API_CONTRACT.md / database_design.md
│   ├── ONBOARDING.md / PROGRESS_LOG.md / supervisor-log.md
│   ├── evidence/m2/         # raw NFR/browser validation JSON
│   ├── evidence/m3/         # raw NFR/negative/privacy/browser validation JSON + logs
│   └── milestones/          # M0–M4 plans, M2/M3 validation docs, README index, BOARD snapshot
├── .github/
│   ├── workflows/ci.yml     # api, api-tests, cv-identity, compose, web jobs
│   └── ISSUE_TEMPLATE.md
├── .pre-commit-config.yaml
├── CONTRIBUTING.md / CODEOWNERS / LICENSE
└── .gitignore / .dockerignore / .editorconfig / .nvmrc / .python-version
```

## 3. Database Schema v0.4

Defined in `docs/database_design.md` v0.1 (rev 5); implemented as SQLAlchemy models in
`services/api/models/` and 14 Alembic migrations (head `b3e7c1a4d9f2`, 25 domain
tables + `alembic_version` = 26).

| Group | Tables |
|---|---|
| Accounts | `users`, `user_roles`, `refresh_tokens`, `students` |
| Identity | `face_references`, `identity_verifications`, `liveness_challenges` (M2) |
| Academics | `courses`, `course_enrollments`, `course_instructors` |
| Exams | `exams`, `exam_enrollments`, `proctor_assignments` |
| Sessions | `exam_sessions`, `connection_events` |
| Detection | `ai_events`, `violations`, `violation_events` |
| Recordings | `recordings`, `violation_clips` |
| Risk | `risk_weights`, `risk_snapshots` |
| Reports | `incident_reports` |
| Platform | `notifications`, `audit_logs` |

**Enums** (`services/api/models/enums.py`, 14 total, parity-checked against `packages/shared`):
`UserRole` (student/instructor/proctor), `SessionStatus`
(waiting/in_progress/submitted/terminated), `ExamStatus` (draft/published/cancelled),
`ConnectionEventType` (network_loss/client_closed), `AiEventSource` (vision/audio/client),
`AiEventType` (phone_detected, multiple_faces, face_absent, head_turn, voice_detected,
tab_switch), `ViolationType` (phone/person/face_loss/head_turn/voice/noise/screen_leave),
`ViolationStatus` (suspected/confirmed/dismissed), `NotificationType`,
`RiskBand` (normal/review/high), `VerificationType` (enrollment/exam_entry/periodic),
`VerificationStatus` (passed/failed/needs_review), `LivenessAction`
(blink_twice/turn_head_left/turn_head_right), `PresenceEventType`
(face_absent/multiple_faces).

**Constraints & invariants migrated:** UUID PKs; case-insensitive unique user
email (`lower(email)`); one exam session per student/exam; exam
`scheduled_end_at > scheduled_start_at`; confidence in `[0,1]`; risk score in
`[0,100]`; weight in `[0,100]`; time-order checks on connection events /
recordings / clips; one-to-one violation event links and report snapshot; BR-10
reviewer pair (`reviewed_by`/`reviewed_at`); BR-11 flag pair
(`flagged_by`/`flagged_at`); BR-14 partial unique index (one active
`face_references` row per student); BR-15 append-only `audit_logs` enforced by
privilege revokes and UPDATE/DELETE/TRUNCATE triggers (superuser-safe, reversed
on downgrade); BR-17 liveness challenge bound to one student + exam session,
one-time (consumed or invalidated), `expires_at > issued_at`, partial unique
index on the latest unconsumed challenge per session (migration
`a7c4e9b1d2f3`). Identity enums/columns (`verification_type`, `verification_status`,
`confidence_score` 0–1, reviewer pair) are on `identity_verifications`; active
reference index plus `is_active`, `embedding_encrypted`, `model_version` are on
`face_references`. `liveness_challenges` stores action sequence + lifecycle
timestamps only — no raw frames, embeddings, or landmark streams. M3 migration
`b3e7c1a4d9f2` adds `periodic` to `verification_type` (additive enum value, no new
tables/columns); M3 presence events reuse `ai_events` in metadata-only client rows.

## 4. Auth Flow (M1, unchanged)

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
  resource helpers enforce students only their own data/exams/sessions,
  instructors only their assigned courses, proctors only assigned exams, and
  admins full access (`user_roles`, `course_instructors`,
  `proctor_assignments`, `students`; see `docs/database_design.md` §3.1 and
  `docs/API_CONTRACT.md` RBAC matrix).

## 5. Face Enrollment Flow (M1 + M2 delegation)

`POST /api/v1/enrollment/face-reference` (multipart image) →
content-type/size/decode validation → **HTTP call to `cv-identity`
`POST /api/v1/embedding`** (lazy optional InsightFace `buffalo_l` or deterministic
stub; exactly-one-face validation) → embedding validated/normalized in the API →
Fernet encryption with `FACE_EMBEDDING_KEY` → previous active reference
deactivated and new `face_references` row active (BR-14) → `identity_verifications`
enrollment row (`passed` on first enrollment with null confidence; subsequent
captures compared to prior active reference via cosine: ≥ 0.60 `passed`,
≥ 0.45 `needs_review`, else `failed`). Raw image and live embedding are never
stored, returned, or logged; `cv-identity` unavailability maps to `503`.

## 6. Pre-exam Liveness & Exam-entry Verification Flow (M2)

1. **Session bootstrap:** `POST /api/v1/exams/{exam_id}/sessions` creates/reuses
   the owning student's `waiting` `exam_sessions` row for a published exam in
   which the student is enrolled (idempotent; 409 for submitted/terminated or
   not published).
2. **Challenge issuance:** `POST /api/v1/sessions/{session_id}/liveness-challenges`
   invalidates any previous unconsumed challenge and issues a one-time
   randomized action sequence (1–3 drawn without replacement from
   `blink_twice` / `turn_head_left` / `turn_head_right`; default 2) with TTL
   `LIVENESS_CHALLENGE_TTL_SECONDS` (default 120 s).
3. **Browser capture:** `/student/liveness` lazy-loads the vendored MediaPipe
   Face Landmarker (`src/liveness/mediapipe.js`), runs a 25 FPS-throttled
   `VIDEO` loop, computes 6-point EAR blink pairs and normalized yaw head turns
   (`src/liveness/engine.js`), enforces action order/durations/FPS, aligns
   timestamps to the server clock, captures the final JPEG frame, and builds the
   proof `{challenge_id, events, fps, completed_at}`.
4. **Verification:** `POST /api/v1/sessions/{session_id}/identity-verification`
   (multipart `file`, `challenge_id`, `proof`) validates ownership/media/size/
   proof JSON → row-locks challenge (404 unknown/foreign, 409 consumed/
   superseded, 410 expired) → requires active `face_references` (409) → calls
   `cv-identity` `POST /api/v1/liveness/verify` (proof semantics + single face +
   embedding) → invalid image 400, no/multiple face 422, timeout/5xx 503 leaving
   challenge unconsumed → liveness failure consumes challenge and persists a
   `failed` `exam_entry` verification (null confidence, `model_version`) → else
   cosine comparison with decrypted active reference (clip to [0,1], round 4) →
   ≥ 0.60 `passed`, ≥ 0.45 `needs_review`, < 0.45 `failed`; model-version
   mismatch/corrupt reference → `needs_review` with null confidence; consumes
   challenge and inserts the `exam_entry` verification atomically with an
   `audit_logs` row. Persisted rows never include frames/embeddings.
5. **Gate & restore:** `/student/exam?sessionId=…` is gated by
   `GET /api/v1/sessions/{session_id}/identity-verification` (latest
   `exam_entry` row); only `passed` grants entry and reload re-fetches state.
   `/student/liveness` also restores the latest verification state from the
   server.
6. **Known limitation:** liveness proofs are generated client-side; a modified
   client can forge timestamps. Mitigations are randomized one-time challenges,
   expiry, server-side single-face validation, and encrypted-reference face
   matching. Passive/deepfake liveness is future hardening (documented in
   `services/cv-identity/README.md` and `docs/milestones/M2_VALIDATION.md`).

## 7. Continuous Re-verification & Active-exam Flow (M3)

1. **Session lifecycle:** `POST /api/v1/sessions/{id}/start` requires the owning
   student, a published exam, a `waiting` session and the latest `exam_entry`
   verification `passed`; it sets `status=in_progress` + `started_at` and writes
   audit `exam_session_started` (`409` otherwise). `POST
   /api/v1/sessions/{id}/submit` transitions `in_progress → submitted`, sets
   `ended_at`, and writes audit `exam_session_submitted` (`409` otherwise). Both
   return `200 ExamSessionResponse`.
2. **Presence telemetry:** the browser loop (20 FPS cap, `T_loss=5 s`, multi-face
   hold 1 s, recovery 500 ms) posts metadata-only `face_absent` /
   `multiple_faces` to `POST /api/v1/sessions/{id}/presence-events`. The API
   accepts only the owning student's `in_progress` session, dedupes by idempotency
   key (`201` new / `200` duplicate / `409` conflict), rate-limits 30/min per
   session (`429`), and persists into `ai_events` with `source=client`,
   `confidence_score=null`, `model_version=null`. `face_present` heartbeat is not
   persisted; no audit row is written.
3. **Periodic identity re-check:** every 180 s ± deterministic per-session jitter
   30 s with a 10 s pre-check notice, the browser captures a frame in memory and
   posts multipart `file` to `POST /api/v1/sessions/{id}/reverification`. The API
   validates ownership/media/size (`415`/`413`/`400`), enforces the 15 s cooldown
   (`409`; rejected/503 attempts persist no row and do not consume cooldown),
   requires an active face reference (`409`), calls cv-identity
   `POST /api/v1/embedding`, compares cosine (0.60 pass / 0.45 review; model
   mismatch/corrupt reference → `needs_review`), and atomically persists a
   `periodic` `identity_verifications` row + audit (`identity_verification_<status>`
   with `verification_type=periodic`, session id, reason). Failures map
   `400/422/503`. `GET /api/v1/sessions/{id}/identity-verification?verification_type=periodic`
   reads the latest periodic row; the default remains `exam_entry`.
4. **Web lifecycle & restore:** `/student/exam` restores session status and the
   latest periodic verification from the API plus the persisted due timestamp
   (`sessionStorage` key `exam_integrity.recheck_due.<sessionId>`); retry backoff
   15/30/60 s with an in-memory idempotent queue (401 stops the queue); submit
   stops camera tracks and clears the monitor loop/metrics.
5. **Limitations:** presence/periodic captures are client-originated; a modified
   client can suppress or forge events (mitigated by server cooldown, randomized
   jitter, embedding comparison and single-face checks). Persistent telemetry is
   metadata-only; no frames or embeddings are stored or logged.

## 8. API Contract Pointer

Canonical JSON shapes, enums, RBAC matrix, and the `GET /api/v1/health` OpenAPI
snippet are frozen in `docs/API_CONTRACT.md` v0.5.0 and mirrored in
`packages/shared/`. 34 OpenAPI paths, 14 enums, 25 tables at head
`b3e7c1a4d9f2`. `GET /api/v1/health` → `{"status":"ok","database":"healthy"}`;
degraded → `{"status":"degraded","database":"unhealthy: ..."}`.

## 9. Compose Topology (v0.4)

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
  cv-identity:                     # M2 — builds services/cv-identity
    env_file: infra/.env
    ports: ["127.0.0.1:${CV_IDENTITY_PORT:-8001}:8001"]
    healthcheck: python urllib GET http://localhost:8001/health
    networks: [app_net]
  api:
    build: services/api (python:3.11.8-slim, uv sync --frozen --no-dev)
    command: uv run --no-sync alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port 8000
    env_file: infra/.env
    ports: ["127.0.0.1:${API_PORT:-8000}:8000"]
    depends_on:
      postgres: {condition: service_healthy}
      cv-identity: {condition: service_healthy}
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

`infra/.env` must include `FACE_EMBEDDING_KEY` (valid Fernet key), M2 CV vars
(`CV_IDENTITY_PORT=8001`, `CV_IDENTITY_URL=http://cv-identity:8001`,
`CV_IDENTITY_TIMEOUT_SECONDS=10`, `FACE_EMBEDDER=stub` — local/CI; production
`insightface` needs the optional ML extra not in the slim default image,
`LIVENESS_CHALLENGE_TTL_SECONDS=120`, `LIVENESS_ACTION_COUNT=2`) and M3
continuous re-verification vars (`REVERIFICATION_INTERVAL_SECONDS=180`,
`REVERIFICATION_JITTER_SECONDS=30`, `REVERIFICATION_COOLDOWN_SECONDS=15`,
`PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE=30`). Validation:
`cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml config --quiet`.

## 10. CI & Branch Protection

`.github/workflows/ci.yml` runs 5 jobs on every PR and on pushes to
`develop`/`main`:
- **api** — `uv sync --frozen`, `ruff check`, `black --check`, `compileall`, `alembic history`, shared enum parity (14), OpenAPI export validity (34 paths)
- **api-tests (pytest)** — Postgres 16 service, migration + full pytest suite (80 tests)
- **cv-identity (ruff · black · pytest)** — `uv sync --frozen`, ruff/black/compile, pytest with `FACE_EMBEDDER=stub` (34 tests, no model/network)
- **compose** — `cp infra/.env.example infra/.env && docker compose config --quiet`
- **web** — `npm ci`, `npm run lint`, `npx prettier --check .`, `npm test` (17 Node unit tests), `npm run build`

`Protect main` ruleset enforces PR + 1 approval + these five status checks +
branch up-to-date + conversation resolution (squash only); `Protect release tags`
guards `refs/tags/v*`. See `CONTRIBUTING.md`.

---

*Update this file per milestone — keep v0.x snapshots in history via git; append v1 decisions when the architecture changes.*
