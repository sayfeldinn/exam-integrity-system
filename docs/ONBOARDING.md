# Onboarding — exam-integrity-system

> M0/M1 runbook. Run `scripts/verify-setup.*` first; then
> `cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml up --build`.
> Verified clean on Linux (Arch) at M0 close (2026-12-30); M1 auth/enrollment flow
> verified on the same Linux host (2026-12-30/31) with the stub face embedder.
> Windows/WSL2 and macOS steps are documented in the OS matrix and should be
> confirmed by a teammate on those platforms.

## 1. Prerequisites — OS Matrix

| OS | Setup | Notes |
|---|---|---|
| **Windows 10/11** | Enable WSL2 + install Docker Desktop (Hyper-V enabled, BIOS virtualization on). **Clone inside WSL** (`\\wsl$\...` is slow on Windows FS). `git config core.autocrlf input`. First `docker compose up --build` downloads 5–10 min. | Use `scripts/verify-setup.ps1` from PowerShell (or `./scripts/verify-setup.sh` inside WSL). Port `5432` is often taken by local Postgres — set `POSTGRES_PORT=5433` in `infra/.env`. |
| **macOS (Intel/M1)** | Install Docker Desktop (enable Rosetta on M1), Xcode CLI `xcode-select --install`. | If Docker reports permission errors on bind mounts, keep data inside the named `pgdata` volume (default) and avoid host bind mounts. |
| **Linux** | `sudo usermod -aG docker $USER && newgrp docker`, `docker compose version` ≥ 20. | `verify-setup.sh` checks the daemon and listening ports. |

**Versions:** `node >= 20` (`.nvmrc` 20), `python >= 3.11` (`.python-version` 3.11.8; `uv` installs the pinned version), `uv` (API tooling), `docker >= 20` + Compose v2, `git >= 2.40`.

## 2. One-Command Setup

```bash
# 0. Verify toolchain + ports (5173/8000/5432 by default)
./scripts/verify-setup.sh              # Linux/macOS/WSL
# or Windows PowerShell:
powershell -ExecutionPolicy Bypass -File scripts\verify-setup.ps1

# 1. Env (never commit infra/.env)
cp infra/.env.example infra/.env

# 2. Validate compose (no secrets needed)
docker compose -f infra/docker-compose.yml config --quiet

# 3. Build & start postgres + api + web (one command)
docker compose -f infra/docker-compose.yml up --build

# 4. Verify
curl http://localhost:8000/api/v1/health          # → {"status":"ok","database":"healthy"}
curl -i http://localhost:8000/health              # → 307 → /api/v1/health
# open http://localhost:5173/health — page shows health result or "API unreachable"
# open http://localhost:5173/student/login — M1 sign-in screen

# 5. DB checks (in another terminal)
docker compose -f infra/docker-compose.yml exec postgres \
  psql -U exam_user -d exam_integrity -c "\dt"     # 24 domain tables + alembic_version (25 rows)
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync alembic current                 # == head (f3a1b2c4d5e6)
```

The `api` container runs `alembic upgrade head` before starting `uvicorn`, so a
fresh clone migrates itself. `postgres` uses a TCP healthcheck
(`pg_isready -h 127.0.0.1`) and `api`/`web` wait for `service_healthy`.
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
- Local compose uses `FACE_EMBEDDER=stub` (deterministic embedding only; **no
  face detection**). Production sets `FACE_EMBEDDER=insightface` and installs
  the optional `insightface`/`onnxruntime` packages outside the slim API image.
  Raw images and embeddings are never stored or returned — only Fernet-encrypted
  vectors with `model_version` (never commit real biometric data).
- Refresh tokens rotate on every `/auth/refresh`; reuse returns `401`.

## 4. Standalone Dev (without Docker)

```bash
# api — terminal 1 (needs DATABASE_URL + JWT_SECRET + FACE_EMBEDDING_KEY;
# copy infra/.env.example → infra/.env first, and point DATABASE_URL host at localhost)
cd services/api
uv sync
uv run uvicorn main:app --reload --port 8000

# web — terminal 2
cd apps/web/client
npm ci
cp .env.example .env.local   # VITE_API_URL=http://localhost:8000
npm run dev                  # http://localhost:5173
```

- `services/api` uses Python 3.11.8 pinned in `.python-version`; `uv run` uses the project `.venv`.
- `apps/web` is the React 18 + Vite 6 client in `apps/web/client` (port 5173). `apps/web/server/` is an optional legacy Express demo (port 4000) — not used by Docker and not required.
- CORS: the browser calls the API directly (client-side `fetch`); `CORSMiddleware` allows `CORS_ORIGINS` (default `http://localhost:5173,http://localhost:3000`). Do not proxy `/api` through Vite — it would hide CORS.
- `DATABASE_URL`, `JWT_SECRET`, and `FACE_EMBEDDING_KEY` are required fields in `core/config.py` — missing/invalid values fail fast with a validation error even for commands that do not touch the DB (e.g. `alembic history`).

### Running the M1 checks locally

```bash
# Backend (needs a reachable Postgres where the user can CREATE DATABASE;
# the suite creates an ephemeral DB, runs alembic upgrade head, drops it)
cd services/api
export DATABASE_URL="postgresql+asyncpg://exam_user:change-me-local-only@localhost:5432/exam_integrity"
export JWT_SECRET="local-test-secret" \
       FACE_EMBEDDING_KEY="wPIzS6Ob5oZE76XEqxTwHc_vCcIPH3mKsqflXJU-8Sw=" \
       FACE_EMBEDDER=stub
uv run ruff check . && uv run black --check . && uv run python -m compileall -q .
uv run pytest -q                       # tests/conftest.py provisions its own test DB
uv run python ../../packages/shared/check_enums.py
uv run python ../../packages/shared/export_openapi.py | python -m json.tool > /dev/null

# Web
cd apps/web/client && npm run lint && npx prettier --check . && npm run build
```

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

## 6. Branch Workflow (pointer)

Branch naming `<type>/<member-name>/<desc>` — see `CONTRIBUTING.md:1`.

- Feature branches are cut from `develop` and PR'd to `develop`; CI must pass.
- Releases are promoted via PR `develop → main` (squash-merge) and tagged `vX.Y.Z`.
- Never push directly to `main` or `develop`; `Protect main` and `Protect release tags` rulesets are active.

```
feat/jana/face-enrollment
```

Allowed `feat/ fix/ docs/ refactor/ test/ chore/` all with `<member-name>/`.

## 7. Troubleshooting (updated after M1)

| Symptom | Fix |
|---|---|
| `port is already allocated 5432` (or 8000/5173) | Change `POSTGRES_PORT` / `API_PORT` / `WEB_PORT` in `infra/.env` or stop the conflicting process. The stack binds `127.0.0.1` only. |
| `alembic` / `api` fails with `connection refused` on first boot | **Fixed in M0**: postgres healthcheck now uses `pg_isready -h 127.0.0.1` (TCP) instead of the socket check, which passed during the `initdb` temp-server phase. Pull latest `develop`; verify with `docker compose -f infra/docker-compose.yml config`. |
| `docker: permission denied` (Linux) | `sudo usermod -aG docker $USER && newgrp docker`, then re-login. |
| `docker daemon not reachable` | Start Docker Desktop (Windows/macOS) or `sudo systemctl start docker` (Linux). On Windows ensure WSL2 integration is enabled for your distro. |
| `CRLF` vs `LF` in `.sh` fails on Linux/WSL | `git config core.autocrlf input`, re-checkout inside WSL. Run the `.ps1` from PowerShell on Windows. |
| `pydantic` ValidationError: `DATABASE_URL`, `JWT_SECRET`, or `FACE_EMBEDDING_KEY` missing/invalid | `cp infra/.env.example infra/.env`; generate a Fernet key via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. `core/config.py` searches `../infra/.env`, `../../infra/.env`, `infra/.env`, `.env` relative to `services/api`/repo root. |
| `API unreachable` in web `/health` | Check `docker compose -f infra/docker-compose.yml logs api`. Ensure `VITE_API_URL=http://localhost:8000` (browser-reachable — not `http://api:8000`, which is Docker-network only). Remember `VITE_API_URL` is baked at **build time** in the web image: rebuild after changing it. |
| Health shows `degraded` | API is up but DB is unreachable. Check `docker compose ... logs postgres`; run `docker compose ... ps` and wait for `healthy`. |
| `alembic current` not head (`f3a1b2c4d5e6`) | `docker compose -f infra/docker-compose.yml exec api uv run --no-sync alembic upgrade head`, then check `psql \dt` (24 domain tables + `alembic_version`). |
| `psql` from host cannot connect | Host port is `127.0.0.1:${POSTGRES_PORT:-5432}`. Use `PGPASSWORD=... psql -h 127.0.0.1 -U exam_user -d exam_integrity`, or run inside the container with `docker compose ... exec postgres psql ...`. |
| `uv run pytest` fails to connect to Postgres | Inside compose, `DATABASE_URL` uses host `postgres`; host-run tests need `localhost` (see §4). Tests create/drop an ephemeral database, so the DB user must be allowed to `CREATE DATABASE`. |
| Login returns 403 `Password change required` | Provisioned accounts must call `/auth/change-password` first. The web client redirects to `/change-password` automatically. |
| Face enrollment returns `503` | `FACE_EMBEDDER=insightface` is the production default; the slim API image does not bundle `insightface`/`onnxruntime`. Use `FACE_EMBEDDER=stub` for local UI/dev, or install the optional ML deps in a dedicated deployment. |
| Face enrollment returns `422` on a real webcam photo with stub | The stub does not detect faces (it accepts any decodable image). With `insightface`, 422 means 0 or >1 faces — retake with one centered face. |
| Old containers/volume after model changes | `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build` (recreates DB and re-runs migrations). |
| Slow `node_modules` on Windows | Move clone inside WSL FS (not `C:\` mounted via `/mnt/c`). |
| Frontend demo on port 4000? | Not needed — the real backend is FastAPI on port 8000; `apps/web/server/` is optional legacy demo code. |
| `research/face_recognition` pip install fails | Use the verified pins in `research/face_recognition/requirements.txt` (Python 3.11–3.12) and install with `--no-deps` where noted in the research README. |

Log new fixes here + `docs/PROGRESS_LOG.md` (retro).

## 8. For Late Joiners

Same steps as §2. Ask sayfeldinn for `.env` values (never committed). See `docs/STARTING_PLAN.md` orientation and `docs/milestones/M1_IMPLEMENTATION_PLAN.md` for the current milestone.
