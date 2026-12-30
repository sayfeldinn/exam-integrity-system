# Onboarding — exam-integrity-system

> M0-28/M0-30/M0-33 runbook. Run `scripts/verify-setup.*` first; then
> `cp infra/.env.example infra/.env && docker compose -f infra/docker-compose.yml up --build`.
> Verified clean on Linux (Arch) at M0 close (2026-12-30); Windows/WSL2 and macOS
> steps are documented in the OS matrix and should be confirmed by a teammate on
> those platforms.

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

# 5. DB checks (in another terminal)
docker compose -f infra/docker-compose.yml exec postgres \
  psql -U exam_user -d exam_integrity -c "\dt"     # 22 tables + alembic_version
docker compose -f infra/docker-compose.yml exec api \
  uv run --no-sync alembic current                 # == head (e8b3f0c7a164)
```

The `api` container runs `alembic upgrade head` before starting `uvicorn`, so a
fresh clone migrates itself. `postgres` uses a TCP healthcheck
(`pg_isready -h 127.0.0.1`) and `api`/`web` wait for `service_healthy`.

Fresh clone reproduction: `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build` reproduces cleanly from zero (verified on Linux).

## 3. Standalone Dev (without Docker)

```bash
# api — terminal 1 (needs DATABASE_URL + JWT_SECRET; copy infra/.env.example → infra/.env first)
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
- `DATABASE_URL` and `JWT_SECRET` are required fields in `core/config.py` — missing values fail fast with a validation error even for commands that do not touch the DB (e.g. `alembic history`).

## 4. Verify Scripts (M0-28)

`scripts/verify-setup.sh` (Linux/macOS/WSL) and `scripts/verify-setup.ps1` (Windows PowerShell) check:

- `node >= 20`
- `python >= 3.11` (project pins 3.11.8 via `uv`)
- `uv` present (warning only)
- `git >= 2.40` (warning if older)
- `docker >= 20`, `docker compose` plugin, and Docker daemon reachable
- `infra/.env` present (warning — you can run the script before copying it)
- ports free: `WEB_PORT` (default 5173), `API_PORT` (default 8000), `POSTGRES_PORT` (default 5432), read from `infra/.env` when present

Exit code `0` = all required checks passed; `1` = at least one `[FAIL]`.

## 5. Branch Workflow (pointer)

Branch naming `<type>/<member-name>/<desc>` — see `CONTRIBUTING.md:1`.

- Feature branches are cut from `develop` and PR'd to `develop`; CI must pass.
- Releases are promoted via PR `develop → main` (squash-merge) and tagged `vX.Y.Z`.
- Never push directly to `main` or `develop`; `Protect main` and `Protect release tags` rulesets are active.

```
feat/jana/face-enrollment
```

Allowed `feat/ fix/ docs/ refactor/ test/ chore/` all with `<member-name>/`.

## 6. Troubleshooting (updated from M0-33)

| Symptom | Fix |
|---|---|
| `port is already allocated 5432` (or 8000/5173) | Change `POSTGRES_PORT` / `API_PORT` / `WEB_PORT` in `infra/.env` or stop the conflicting process. The stack binds `127.0.0.1` only. |
| `alembic` / `api` fails with `connection refused` on first boot | **Fixed in M0**: postgres healthcheck now uses `pg_isready -h 127.0.0.1` (TCP) instead of the socket check, which passed during the `initdb` temp-server phase. Pull latest `develop`; verify with `docker compose -f infra/docker-compose.yml config`. |
| `docker: permission denied` (Linux) | `sudo usermod -aG docker $USER && newgrp docker`, then re-login. |
| `docker daemon not reachable` | Start Docker Desktop (Windows/macOS) or `sudo systemctl start docker` (Linux). On Windows ensure WSL2 integration is enabled for your distro. |
| `CRLF` vs `LF` in `.sh` fails on Linux/WSL | `git config core.autocrlf input`, re-checkout inside WSL. Run the `.ps1` from PowerShell on Windows. |
| `pydantic` ValidationError: `DATABASE_URL` or `JWT_SECRET` missing | `cp infra/.env.example infra/.env`; `core/config.py` searches `../infra/.env`, `../../infra/.env`, `infra/.env`, `.env` relative to `services/api`/repo root. |
| `API unreachable` in web `/health` | Check `docker compose -f infra/docker-compose.yml logs api`. Ensure `VITE_API_URL=http://localhost:8000` (browser-reachable — not `http://api:8000`, which is Docker-network only). Remember `VITE_API_URL` is baked at **build time** in the web image: rebuild after changing it. |
| Health shows `degraded` | API is up but DB is unreachable. Check `docker compose ... logs postgres`; run `docker compose ... ps` and wait for `healthy`. |
| `alembic current` not head | `docker compose -f infra/docker-compose.yml exec api uv run --no-sync alembic upgrade head`, then check `psql \dt`. |
| `psql` from host cannot connect | Host port is `127.0.0.1:${POSTGRES_PORT:-5432}`. Use `PGPASSWORD=... psql -h 127.0.0.1 -U exam_user -d exam_integrity`, or run inside the container with `docker compose ... exec postgres psql ...`. |
| Old containers/volume after model changes | `docker compose -f infra/docker-compose.yml down -v && docker compose -f infra/docker-compose.yml up --build` (recreates DB and re-runs migrations). |
| Slow `node_modules` on Windows | Move clone inside WSL FS (not `C:\` mounted via `/mnt/c`). |
| Frontend demo on port 4000? | Not needed — the real backend is FastAPI on port 8000; `apps/web/server/` is optional legacy demo code. |
| `research/face_recognition` pip install fails | Use the verified pins in `research/face_recognition/requirements.txt` (Python 3.11–3.12) and install with `--no-deps` where noted in the research README. |

Log new fixes here + `docs/PROGRESS_LOG.md` (retro).

## 7. For Late Joiners

Same steps as §2. Ask sayfeldinn for `.env` values (never committed). See `docs/STARTING_PLAN.md` orientation and `docs/milestones/M1_IMPLEMENTATION_PLAN.md` for the current milestone.
