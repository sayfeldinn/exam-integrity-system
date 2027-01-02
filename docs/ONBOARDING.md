# Onboarding — exam-integrity-system

> M0–M3 runbook. Run `scripts/verify-setup.*` first; then
> `cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml up --build`.
> Verified clean on Linux (Arch) at M0 close (2026-12-30); M1 auth/enrollment flow
> verified on the same Linux host (2026-12-30/31), M2 liveness/gate flow and M3
> active-exam presence/periodic re-check flow verified on the same host
> (2026-12-31/2027-01-01) with the stub face embedder (`services/cv-identity`).
> Validation evidence and gaps: `docs/milestones/M2_VALIDATION.md` and
> `docs/milestones/M3_VALIDATION.md`. Windows/WSL2 and macOS steps are documented
> in the OS matrix and should be confirmed by a teammate on those platforms.

## 1. Prerequisites — OS Matrix

| OS | Setup | Notes |
|---|---|---|
| **Windows 10/11** | Enable WSL2 + install Docker Desktop (Hyper-V enabled, BIOS virtualization on). **Clone inside WSL** (`\\wsl$\...` is slow on Windows FS). `git config core.autocrlf input`. First `docker compose up --build` downloads 5–10 min. | Use `scripts/verify-setup.ps1` from PowerShell (or `./scripts/verify-setup.sh` inside WSL). Port `5432` is often taken by local Postgres — set `POSTGRES_PORT=5433` in `infra/.env`. |
| **macOS (Intel/M1)** | Install Docker Desktop (enable Rosetta on M1), Xcode CLI `xcode-select --install`. | If Docker reports permission errors on bind mounts, keep data inside the named `pgdata` volume (default) and avoid host bind mounts. |
| **Linux** | `sudo usermod -aG docker $USER && newgrp docker`, `docker compose version` ≥ 20. | `verify-setup.sh` checks the daemon and listening ports. |

**Versions:** `node >= 20` (`.nvmrc` 20), `python >= 3.11` (`.python-version` 3.11.8; `uv` installs the pinned version), `uv` (API tooling), `docker >= 20` + Compose v2, `git >= 2.40`.

## 2. One-Command Setup

```bash
# 0. Verify toolchain + ports (5173/8000/5432 checked by the script;
#    M2 cv-identity also binds host port CV_IDENTITY_PORT, default 8001)
./scripts/verify-setup.sh              # Linux/macOS/WSL
# or Windows PowerShell:
powershell -ExecutionPolicy Bypass -File scripts\verify-setup.ps1

# 1. Env (never commit infra/.env)
cp infra/.env.example infra/.env

# 2. Validate compose (no secrets needed)
docker compose -f infra/docker-compose.yml config --quiet

# 3. Build & start postgres + cv-identity + api + web (one command)
docker compose -f infra/docker-compose.yml up --build

# 4. Verify
curl http://localhost:8000/api/v1/health          # → {"status":"ok","database":"healthy"}
curl -i http://localhost:8000/health              # → 307 → /api/v1/health
curl http://localhost:8001/health                 # → {"status":"ok","embedder":"stub","model_version":"stub-deterministic-v1"}
# open http://localhost:5173/health — page shows health result or "API unreachable"
# open http://localhost:5173/student/login — M1 sign-in screen
# open http://localhost:5173/student/liveness — M2 liveness flow (after M1 face enrollment + exam enrollment)
# open http://localhost:5173/student/exam?sessionId=… — M3 active exam (start, presence monitor, periodic re-check, submit)

# 5. DB checks (in another terminal)
docker compose -f infra/docker-compose.yml exec postgres \
  psql -U exam_user -d exam_integrity -c "\dt"     # 25 domain tables + alembic_version (26 rows)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync alembic current                 # == head (b3e7c1a4d9f2; 14 migrations)
```

The `api` container runs `alembic upgrade head` before starting `uvicorn`, so a
fresh clone migrates itself. `postgres` uses a TCP healthcheck
(`pg_isready -h 127.0.0.1`), `cv-identity` has its own `/health` healthcheck, and
`api`/`web` wait for `service_healthy` (`api` waits for both `postgres` and
`cv-identity`).
`infra/.env.example` includes a valid **non-production** `FACE_EMBEDDING_KEY`
for local use; generate your own with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

Fresh clone reproduction: `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build` reproduces cleanly from zero (verified on Linux).

## 3. M1 Accounts, Auth & Face Enrollment (local)

`services/api/scripts/seed_accounts.py` provisions accounts with temporary
passwords (`must_change_password=true`), roles, and student profiles. It is
idempotent/additive and never changes an existing password or `student_code`.

```bash
# Built-in 5-account demo set (student1/student2, instructor, proctor, instructor+proctor)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync python scripts/seed_accounts.py --demo

# Or import a CSV (full_name,email,roles[,student_code,faculty,academic_year,password])
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync python scripts/seed_accounts.py --csv /tmp/accounts.csv \
  --output /tmp/credentials.csv     # chmod 600, contains one-time passwords
docker compose -f infra/docker-compose.yml cp \
  api:/tmp/credentials.csv ./credentials.csv
```

- The CLI prints `status,full_name,email,student_code,roles,temporary_password`.
  Existing accounts show `status=exists` with an empty password field.
- Login at `http://localhost:5173/student/login` with email **or** `student_code`.
  First login forces `/change-password`; other API routes return `403` until the
  password is changed.
- A student then reaches `/student/verify` (`getUserMedia` camera capture →
  review/retake → `POST /api/v1/enrollment/face-reference`).
- Starting in M2, face embedding is delegated over HTTP to `services/cv-identity`
  (`CV_IDENTITY_URL`); the API keeps only the `face_references` encryption and
  comparison. Local compose runs `cv-identity` with `FACE_EMBEDDER=stub`
  (deterministic embedding only, **no face detection**). Production sets
  `FACE_EMBEDDER=insightface` and builds `cv-identity` with the optional ML extra
  (`docker build --build-arg UV_EXTRA=ml -t cv-identity:ml services/cv-identity`,
  not exercised by local/CI tests). Raw images and embeddings are never stored or
  returned — only Fernet-encrypted vectors with `model_version` (never commit
  real biometric data).
- Refresh tokens rotate on every `/auth/refresh`; reuse returns `401`.

### M2 liveness & exam-entry flow (local)

After an M1 face reference exists (and the student is enrolled in a published exam):

- Open `http://localhost:5173/student/liveness`, choose the exam, and click
  **Enable Camera & Start Check**. The page bootstraps/reuses the waiting
  `exam_sessions` row (`POST /api/v1/exams/{exam_id}/sessions`), requests a
  one-time randomized challenge (`POST /api/v1/sessions/{id}/liveness-challenges`),
  runs MediaPipe Face Landmarker locally (vendored wasm/model in
  `apps/web/client/public/`, no CDN), captures the final JPEG frame with the
  proof, and submits multipart `challenge_id` + `proof` + `file` to
  `POST /api/v1/sessions/{id}/identity-verification`.
- The API validates ownership/challenge state, calls
  `services/cv-identity` (`POST /api/v1/liveness/verify`) for proof validation +
  embedding extraction, compares the embedding against the decrypted active
  `face_references` vector (cosine 0.60 pass / 0.45 review), persists an
  `exam_entry` `identity_verifications` row, consumes the challenge, and writes
  an audit row.
- `/student/exam?sessionId=…` is gated by
  `GET /api/v1/sessions/{id}/identity-verification`: only a `passed` `exam_entry`
  verification grants access; reloading restores state from the server.
- Errors to expect: `404` before any attempt or unknown session/foreign
  challenge; `409` consumed/superseded challenge or no active face reference;
  `410` expired challenge (TTL default 120 s); `422` malformed proof / mismatched
  challenge id / no or multiple faces; `503` cv-identity unavailable (challenge
  stays unconsumed, retry until expiry).
- Env additions in `infra/.env.example`: `CV_IDENTITY_PORT=8001`,
  `CV_IDENTITY_URL=http://cv-identity:8001`, `CV_IDENTITY_TIMEOUT_SECONDS=10`,
  `FACE_EMBEDDER=stub`, `LIVENESS_CHALLENGE_TTL_SECONDS=120` (10–900),
  `LIVENESS_ACTION_COUNT=2` (1–3).
- Privacy: raw frames, videos, live embeddings and landmark streams are never
  persisted or logged; `liveness_challenges` stores only the action sequence and
  issued/expires/consumed timestamps. Local/CI uses the stub embedder, which
  does not detect faces; the real InsightFace path remains a documented gap.

### M3 active-exam flow (local)

After a passed `exam_entry` verification, open `/student/exam?sessionId=…`:

- **Start/submit lifecycle:** **Start Exam** calls
  `POST /api/v1/sessions/{id}/start` (only published exam + latest passed
  `exam_entry`; `waiting → in_progress`, `started_at`, audit
  `exam_session_started`). **Submit Exam** calls `POST /api/v1/sessions/{id}/submit`
  (`in_progress → submitted`, `ended_at`, audit `exam_session_submitted`).
  Invalid transitions return `409`; reload restores the server state.
- **Presence monitor:** the exam screen runs the vendored MediaPipe Face
  Landmarker at a 20 FPS cap (`DETECTION_INTERVAL_MS=50`) while the exam is
  active. One face shows normal status; loss for `T_loss` = 5 s shows an
  accessible warning (`role=alert`) and posts a `face_absent` event; multiple
  faces show a warning and post `multiple_faces`. Events go to
  `POST /api/v1/sessions/{id}/presence-events` as metadata only
  (`source=client`, null confidence/model_version, idempotency key; only
  `face_absent`/`multiple_faces` persisted; `face_present` heartbeat is not
  persisted; rolling 60 s limit 30/session → `429`).
- **Periodic re-verification:** every `REVERIFICATION_INTERVAL_SECONDS` (default
  180 s) ± `REVERIFICATION_JITTER_SECONDS` (default 30 s, deterministic
  per-session), with a 10 s pre-check notice, the screen captures a frame and
  posts multipart `file` to `POST /api/v1/sessions/{id}/reverification`. The API
  enforces a 15 s cooldown (`409 "Re-verification cooldown active; retry after N
  seconds"`), delegates embedding to `cv-identity` `/api/v1/embedding`, compares
  to the active encrypted reference (cosine 0.60 pass / 0.45 review), and
  persists a `periodic` `identity_verifications` row + audit atomically. `503`
  leaves no row/cooldown (retry backoff 15/30/60 s); HUD shows Last check and
  next due; reload restores the schedule from `sessionStorage`.
  `GET /api/v1/sessions/{id}/identity-verification?verification_type=periodic`
  reads the latest periodic row.
- **Cleanup:** submit stops camera tracks and clears presence metrics/loop.
- **Env additions in `infra/.env.example`:** `REVERIFICATION_INTERVAL_SECONDS=180`
  (30–3600), `REVERIFICATION_JITTER_SECONDS=30` (0–300),
  `REVERIFICATION_COOLDOWN_SECONDS=15` (0–600),
  `PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE=30` (1–300).
- **Privacy:** periodic verification persists only status/confidence/model
  version/audit metadata; presence rows store only metadata. No frames, base64,
  or embeddings are stored or logged. Local/CI uses the stub embedder (hashes
  raw image bytes, no face detection), so real-model behavior remains a
  documented gap — see `docs/milestones/M3_VALIDATION.md`.

## 4. Standalone Dev (without Docker)

```bash
# api — terminal 1 (needs DATABASE_URL + JWT_SECRET + FACE_EMBEDDING_KEY;
# copy infra/.env.example → infra/.env first, and point DATABASE_URL host at localhost)
cd services/api
uv sync
uv run uvicorn main:app --reload --port 8000

# cv-identity — terminal 2 (M2; API calls CV_IDENTITY_URL, default http://localhost:8001)
cd services/cv-identity
uv sync --frozen
FACE_EMBEDDER=stub uv run uvicorn main:app --reload --port 8001

# web — terminal 3
cd apps/web/client
npm ci
cp .env.example .env.local   # VITE_API_URL=http://localhost:8000
npm run dev                  # http://localhost:5173
```

- `services/api` uses Python 3.11.8 pinned in `.python-version`; `uv run` uses the project `.venv`.
- `apps/web` is the React 18 + Vite 6 client in `apps/web/client` (port 5173). `apps/web/server/` is an optional legacy Express demo (port 4000) — not used by Docker and not required.
- CORS: the browser calls the API directly (client-side `fetch`); `CORSMiddleware` allows `CORS_ORIGINS` (default `http://localhost:5173,http://localhost:3000`). Do not proxy `/api` through Vite — it would hide CORS.
- `DATABASE_URL`, `JWT_SECRET`, and `FACE_EMBEDDING_KEY` are required fields in `core/config.py` — missing/invalid values fail fast with a validation error even for commands that do not touch the DB (e.g. `alembic history`).

### Running the M2/M3 checks locally

```bash
# Backend (needs a reachable Postgres where the user can CREATE DATABASE;
# the suite creates an ephemeral DB, runs alembic upgrade head, drops it; 80 tests)
cd services/api
export DATABASE_URL="postgresql+asyncpg://exam_user:change-me-local-only@localhost:5432/exam_integrity"
export JWT_SECRET="local-test-secret" \
       FACE_EMBEDDING_KEY="wPIzS6Ob5oZE76XEqxTwHc_vCcIPH3mKsqflXJU-8Sw=" \
       FACE_EMBEDDER=stub
uv run ruff check . && uv run black --check . && uv run python -m compileall -q .
uv run pytest -q                       # tests/conftest.py provisions its own test DB
uv run python ../../packages/shared/check_enums.py          # 14 enums
uv run python ../../packages/shared/export_openapi.py | python -m json.tool > /dev/null  # 34 paths

# CV identity (stub embedder, no model/network; 34 tests)
cd services/cv-identity
uv sync --frozen
uv run ruff check . && uv run black --check . && uv run python -m compileall -q .
FACE_EMBEDDER=stub uv run pytest -q

# Web (lint, prettier, 17 Node unit tests, build)
cd apps/web/client && npm run lint && npx prettier --check . && npm test && npm run build
```

M2 validation evidence (NFR-1/NFR-2, security/privacy negatives, browser E2E,
explicit gaps) is recorded in `docs/milestones/M2_VALIDATION.md` with raw JSON
under `docs/evidence/m2/`. M3 validation evidence (NFR-1/NFR-2 re-measured,
negative/idempotency/rate-limit cases, privacy scan, browser E2E main and
face-absence flows, gaps) is recorded in `docs/milestones/M3_VALIDATION.md`
with raw JSON/logs under `docs/evidence/m3/`.

## 5. Verify Scripts (M0-28)

`scripts/verify-setup.sh` (Linux/macOS/WSL) and `scripts/verify-setup.ps1` (Windows PowerShell) check:

- `node >= 20`
- `python >= 3.11` (project pins 3.11.8 via `uv`)
- `uv` present (warning only)
- `git >= 2.40` (warning if older)
- `docker >= 20`, `docker compose` plugin, and Docker daemon reachable
- `infra/.env` present (warning — you can run the script before copying it)
- ports free: `WEB_PORT` (default 5173), `API_PORT` (default 8000), `POSTGRES_PORT` (default 5432), read from `infra/.env` when present

Exit code `0` = all required checks passed; `1` = at least one `[FAIL]`.
M2 adds the `cv-identity` host port (`CV_IDENTITY_PORT`, default 8001); the
script does not probe it — if 8001 is already in use, set `CV_IDENTITY_PORT` in
`infra/.env` (compose keeps the internal container port/URL at 8001).

## 6. Branch Workflow (pointer)

Branch naming `<type>/<member-name>/<desc>` — see `CONTRIBUTING.md:1`.

- Feature branches are cut from `develop` and PR'd to `develop`; CI must pass.
- Releases are promoted via PR `develop → main` (squash-merge) and tagged `vX.Y.Z`.
- Never push directly to `main` or `develop`; `Protect main` and `Protect release tags` rulesets are active.

```
feat/jana/face-enrollment
```

Allowed `feat/ fix/ docs/ refactor/ test/ chore/` all with `<member-name>/`.

## 7. Troubleshooting (updated after M3)

| Symptom | Fix |
|---|---|
| `port is already allocated 5432` (or 8000/5173/8001) | Change `POSTGRES_PORT` / `API_PORT` / `WEB_PORT` / `CV_IDENTITY_PORT` in `infra/.env` or stop the conflicting process. The stack binds `127.0.0.1` only. `CV_IDENTITY_URL` must stay `http://cv-identity:8001` inside compose (internal network port), even if the host port changes (e.g. `CV_IDENTITY_PORT=8011`). |
| `alembic` / `api` fails with `connection refused` on first boot | **Fixed in M0**: postgres healthcheck now uses `pg_isready -h 127.0.0.1` (TCP) instead of the socket check, which passed during the `initdb` temp-server phase. Pull latest `develop`; verify with `docker compose -f infra/docker-compose.yml config`. |
| `docker: permission denied` (Linux) | `sudo usermod -aG docker $USER && newgrp docker`, then re-login. |
| `docker daemon not reachable` | Start Docker Desktop (Windows/macOS) or `sudo systemctl start docker` (Linux). On Windows ensure WSL2 integration is enabled for your distro. |
| `CRLF` vs `LF` in `.sh` fails on Linux/WSL | `git config core.autocrlf input`, re-checkout inside WSL. Run the `.ps1` from PowerShell on Windows. |
| `pydantic` ValidationError: `DATABASE_URL`, `JWT_SECRET`, or `FACE_EMBEDDING_KEY` missing/invalid | `cp infra/.env.example infra/.env`; generate a Fernet key via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. `core/config.py` searches `../infra/.env`, `../../infra/.env`, `infra/.env`, `.env` relative to `services/api`/repo root. |
| `API unreachable` in web `/health` | Check `docker compose -f infra/docker-compose.yml logs api`. Ensure `VITE_API_URL=http://localhost:8000` (browser-reachable — not `http://api:8000`, which is Docker-network only). Remember `VITE_API_URL` is baked at **build time** in the web image: rebuild after changing it. |
| Health shows `degraded` | API is up but DB is unreachable. Check `docker compose ... logs postgres`; run `docker compose ... ps` and wait for `healthy`. |
| `alembic current` not head (`b3e7c1a4d9f2`, 14 migrations) | `docker compose -f infra/docker-compose.yml exec api uv run --no-sync alembic upgrade head`, then check `psql \dt` (25 domain tables + `alembic_version`). |
| `psql` from host cannot connect | Host port is `127.0.0.1:${POSTGRES_PORT:-5432}`. Use `PGPASSWORD=... psql -h 127.0.0.1 -U exam_user -d exam_integrity`, or run inside the container with `docker compose ... exec postgres psql ...`. |
| `uv run pytest` fails to connect to Postgres | Inside compose, `DATABASE_URL` uses host `postgres`; host-run tests need `localhost` (see §4). Tests create/drop an ephemeral database, so the DB user must be allowed to `CREATE DATABASE`. |
| Login returns 403 `Password change required` | Provisioned accounts must call `/auth/change-password` first. The web client redirects to `/change-password` automatically. |
| Face enrollment, liveness verification, or periodic re-verification returns `503` | If `cv-identity` is down/unhealthy, the API maps it to `503` (the liveness challenge stays unconsumed; periodic re-verification persists no row and does not consume the cooldown — retry after recovery). Check `docker compose -f infra/docker-compose.yml ps cv-identity` and its logs. If `cv-identity` runs with `FACE_EMBEDDER=insightface` without the optional ML extra/model, it also returns `503`: use `FACE_EMBEDDER=stub` locally or build with `--build-arg UV_EXTRA=ml`. |
| Periodic re-verification returns `409` `Re-verification cooldown active; retry after N seconds` | A `periodic` row was persisted within `REVERIFICATION_COOLDOWN_SECONDS` (default 15 s); wait for the window or use the web schedule (180 ± 30 s). Validation/cooldown/503 failures do not consume the cooldown. |
| Presence event returns `429` | Per-session rolling 60 s limit reached (`PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE`, default 30). The web client backs off and retries with the same idempotency key. |
| `Start Exam` returns `409` | Start requires a published exam, the session in `waiting`, and the latest `exam_entry` verification `passed`; submit requires `in_progress`. Reload `/student/exam?sessionId=…` to restore server state. |
| In-exam presence FPS is low in headless/software GL | Headless Chromium uses SwiftShader software WebGL. `src/liveness/mediapipe.js` detects software renderers and uses the CPU delegate directly (software GPU delegate dropped to ~6 FPS); hardware renderers still try GPU then CPU fallback. Measure real-hardware performance on a machine with a hardware GPU. |
| Face enrollment returns `422` on a real webcam photo with stub | The stub (`cv-identity` `FACE_EMBEDDER=stub`) does not detect faces (it accepts any decodable image). With `insightface`, `422` means 0 or >1 faces — retake with one centered face. |
| Liveness verify returns `409` “no active face reference” | Complete M1 face enrollment at `/student/verify` first (or re-enroll if the reference was deactivated). |
| Liveness challenge returns `410` expired | The challenge TTL (default 120 s) elapsed; the page requests a fresh challenge — restart the check before the TTL expires. |
| Liveness verification returns `403`/`404` | `403` = student account is not the owning student of that session (or not a student); `404` = unknown session or challenge not bound to this session. Check you opened `/student/liveness` with the right student account. |
| MediaPipe fails to load / no face detected | Ensure the web image is rebuilt (vendored assets under `apps/web/client/public/mediapipe` and `public/models/`); local dev serves them from `public/`. Good front lighting and one centered face are required for detection. |
| Liveness page stuck after choosing exam / clicking continue | Fixed in M2: URL sync uses `history.replaceState` instead of router navigation so the page state machine is not remounted. Rebuild the web image (`docker compose -f infra/docker-compose.yml up --build -d web`). |
| Old containers/volume after model changes | `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build` (recreates DB and re-runs migrations). |
| Slow `node_modules` on Windows | Move clone inside WSL FS (not `C:\` mounted via `/mnt/c`). |
| Frontend demo on port 4000? | Not needed — the real backend is FastAPI on port 8000; `apps/web/server/` is optional legacy demo code. |
| `research/face_recognition` pip install fails | Use the verified pins in `research/face_recognition/requirements.txt` (Python 3.11–3.12) and install with `--no-deps` where noted in the research README. |

Log new fixes here + `docs/PROGRESS_LOG.md` (retro).

## 8. For Late Joiners

Same steps as §2. Ask sayfeldinn for `.env` values (never committed). See `docs/STARTING_PLAN.md` orientation, `docs/milestones/M2_VALIDATION.md` for what M2 verified, and `docs/milestones/M3_IMPLEMENTATION_PLAN.md` for the current milestone (M3 — Continuous Re-verification, issues `#100`–`#111`).
