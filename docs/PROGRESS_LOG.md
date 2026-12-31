# Progress Log

> Filled in every Sunday at the sprint retro (see `PROJECT_CONTEXT.md`
> Section 8 — weekly leadership cadence). Newest entry on top. Keep entries
> short — a few bullets, not essays. This is what gets pasted into instructor
> status updates and what future-you searches when someone asks "why did we
> drop X."

---

## M1 — Enrollment — 2026-12-31 — M1 close (released `v0.2.0`)

**Milestone:** M1 — Enrollment (COMPLETE, released `v0.2.0`)

- Done:
  - Schema v0.2 migration `f3a1b2c4d5e6` on top of `e8b3f0c7a164` adds `face_references` + `identity_verifications` (with `verification_type` / `verification_status` enums), BR-10 reviewed pair, BR-11 flagged pair, BR-14 partial unique active-reference index, and BR-15 append-only `audit_logs` (`REVOKE UPDATE, DELETE, TRUNCATE` + PL/pgSQL triggers so local superuser `exam_user` is also blocked). Cold boot: 24 domain tables + `alembic_version` = 25; `alembic current == f3a1b2c4d5e6`.
  - Auth core (`core/security.py`, `routers/auth.py`): direct `bcrypt` 5.0.0 hashing/constant-time verify; 15-min HS256 access JWT (`sub`, `roles`, `type=access`, `iat`, `exp`, `jti`); 1-day opaque refresh token stored as SHA-256 hash in `refresh_tokens`, row-locked and rotated on every refresh (reuse → 401); login by email or `student_code`; `/auth/logout`, `/auth/me`, `/auth/change-password`; provisioned accounts blocked with 403 until forced password change clears `must_change_password`.
  - RBAC (`core/deps.py`, `core/access.py`): public allowlist only health/login/refresh; authenticated-but-must-change users limited to `/auth/me`, `/auth/change-password`, `/auth/logout`; `require_roles` + resource helpers enforce own student data, course instructor scope, assigned proctor scope.
  - Provisioning: `services/api/scripts/seed_accounts.py --csv/--demo [--output]` creates users, roles, student profiles, temporary passwords (`must_change_password=true`), idempotent/additive, never rewrites existing passwords or `student_code`; `--output` credentials file `chmod 600`. Demo run provisioned 5 accounts.
  - Contract-first: `docs/API_CONTRACT.md` v0.3.0 (27 paths, auth/RBAC matrix, enums, canonical types, 24 tables, head `f3a1b2c4d5e6`, health shape unchanged); Pydantic schemas for all endpoints; `packages/shared` types (`auth.ts`, `course.ts`, `exam.ts`, `enrollment.ts`, `roles` on `User`) + `check_enums.py` parity check (12 enums) + `export_openapi.py` valid.
  - Courses/exams/enrollment APIs (`routers/courses.py`, `exams.py`, `students.py`): course CRUD/instructors/enrollments; exam create/update/publish/cancel with atomic `course_enrollments → exam_enrollments` publish snapshot and re-publish idempotency; proctor assignments; BR-5 no enrollment changes after exam start; `GET/PATCH /students/me`, `GET /students/me/exams`, course/exam rosters with role/resource scopes.
  - Face enrollment (`services/face_embedding.py`, `routers/enrollment.py`, `core/crypto.py`): `POST /api/v1/enrollment/face-reference` validates content-type/size/decode/one face, encrypts embeddings with Fernet (`FACE_EMBEDDING_KEY`), stores only ciphertext + `model_version`, never stores/returns raw image or embedding; new reference becomes active and prior active deactivated (BR-14); first enrollment `passed` with null confidence, later captures compare via cosine (0.60 pass / 0.45 review). Embedder is lazy optional InsightFace `buffalo_l` (`insightface-buffalo_l-v1`) or deterministic stub (`FACE_EMBEDDER=stub`, `stub-deterministic-v1`) for local/CI.
  - Web (`apps/web/client`): typed API client with token storage, single-flight refresh/retry, logout; `AuthProvider` + `ProtectedRoute`; real login (email/Student ID), forced `/change-password`, role-based landing (student → `/student/verify`, instructor → `/instructor`, proctor → `/proctor/dashboard`); face capture page with `getUserMedia` live preview, capture/review/retake, camera-error/permission states, submit + result states. Verified headless Chromium (fake camera) end-to-end: login → change password → live 640×480 preview → capture → submit → `Baseline face enrolled successfully`.
  - Tests/CI: pytest suite in `services/api/tests/` (35 tests: auth, RBAC, provisioning, courses/exams, enrollment, face enrollment, migration, contract) on an ephemeral Postgres DB + migrations; CI `api-tests (pytest)` job with `postgres:16-alpine`; `api` job now also checks enum parity + OpenAPI export; `infra/.env.example` includes dummy `FACE_EMBEDDING_KEY` + `FACE_EMBEDDER=stub`. `Protect main` required checks updated to 4 contexts: `api (ruff · black · compile · alembic)`, `api-tests (pytest)`, `compose config validates`, `web (lint · build)`.
  - Integration: feature PR `#84` merged to `develop` (`5332226`, 2026-12-31); PR CI run `52968759474` 4/4 green, `develop` push CI run `52968940167` green. Local cold compose on Linux (`down -v && up --build`) verified; live API script verified seed/login/refresh rotation/logout/courses/exams/publish/proctor/rosters/RBAC negatives/face enrollment encryption + active-ref rotation. Release PR `develop → main` squash-merged and annotated tag `v0.2.0` pushed; M1 milestone closed 12/12; M2 issues `#85`–`#96` drafted.
- In progress / carried over:
  - Windows/WSL2 and macOS cold compose + onboarding confirmation, 8-member clone/screenshot round, and non-admin ruleset enforcement test remain unexecuted on this single Linux host; runbook/scripts/OS matrix delivered and verified on Linux only — carried as an explicit M1→M2 onboarding gap.
  - Real InsightFace embedding path (non-stub) was not exercised locally or in CI (optional `insightface`/`onnxruntime` deps intentionally not bundled in the slim API image); local/CI used the deterministic stub. Production `cv-identity` graduation + real-model validation is M2 scope (`#85`–`#96`).
  - Open database-design decisions Q1–Q16 (risk weights, band thresholds, etc.) remain with supervisor/team; not blocking M1/M2 identity work but needed before risk scoring (M4).
- Blocked:
  - None for M1 code/infra. Only teammate/platform-dependent confirmations listed above require other machines/accounts.
- Decisions made this sprint:
  - Password hashing uses `bcrypt` 5.0.0 directly (removed `passlib`); opaque refresh tokens stored only as SHA-256 hashes and rotated under row lock.
  - `must_change_password` accounts may only call `/auth/me`, `/auth/change-password`, `/auth/logout`; all other routes return 403 until changed.
  - BR-15 append-only audit log enforced with both privilege revokes and triggers (local `exam_user` is superuser, so revokes alone are insufficient); downgrade reverses both.
  - Face embedder boundary keeps heavy ML deps out of `services/api`: lazy optional InsightFace or deterministic stub selected by `FACE_EMBEDDER`, with distinct `model_version` so stub references are never confused with model output.
  - `/health` stays runtime 307 → `/api/v1/health`; `@app.get("/health", status_code=307)` documents the redirect in OpenAPI without changing the runtime health contract.
  - Contract frozen at `docs/API_CONTRACT.md` v0.3.0; M2 will bump to v0.4.0 and graduate embedding into a decoupled `services/cv-identity`.
  - M2 scope drafted in `docs/milestones/M2_IMPLEMENTATION_PLAN.md` and issues `#85`–`#96` (liveness research, cv-identity scaffold/engine, session+challenge+verification APIs, web liveness flow/gate, tests/CI, NFR validation, closeout `v0.3.0`).

---

## Sprint 1 (continued) — 2026-12-30 — M0 close

**Milestone:** M0 — Repo & Scaffolding (COMPLETE, released `v0.1.0`)

- Done:
  - Schema v0.1 landed: 22 SQLAlchemy models + 11 Alembic migrations (`#59`–`#68`, Moatasem/Refaat), latest head `e8b3f0c7a164`; cold `docker compose down -v && up --build` on Linux created 22 domain tables + `alembic_version` (23 total) and ran `alembic upgrade head` automatically.
  - Web stack running as React 18 + Vite 6 (`apps/web/client`, port 5173, `VITE_API_URL`) with live `/health` page (`#53`, `#54`); Docker image is node:20 build → nginx 1.27, SPA fallback.
  - Infra PR `#55` reworked + merged to `develop` (`f1f72ee`): API `Dockerfile` (python:3.11.8-slim + uv), client `Dockerfile` + `nginx.conf`, `infra/docker-compose.yml` (postgres 16 + api + web, `env_file`, `pgdata`, `app_net`, commented redis stub), `infra/.env.example` aligned to Vite/5173, CI `.github/workflows/ci.yml`.
  - First-run race fixed: postgres healthcheck now `pg_isready -h 127.0.0.1` (TCP) so `api` no longer starts during the `initdb` temp-server phase (`b376a90`).
  - CI 3 jobs green on `#55` run `52799080792` (`api (ruff · black · compile · alembic)`, `compose config validates`, `web (lint · build)`); local cold compose verified 2026-12-30: `/api/v1/health` → `{"status":"ok","database":"healthy"}`, web `/health` HTTP 200, 23 tables, alembic head `e8b3f0c7a164`.
  - Verification scripts added: `scripts/verify-setup.sh` + `scripts/verify-setup.ps1` (node ≥20, python ≥3.11, uv, git ≥2.40, docker ≥20 + compose + daemon, `.env` warning, ports 5173/8000/5432 from env); `.pre-commit-config.yaml` with ruff/black/eslint/prettier hooks; `web` formatting normalized.
  - Docs refreshed to reality (React+Vite, 5173, `VITE_API_URL`, uv, 22-table schema, compose details, troubleshooting from M0-33 friction); contract re-frozen as `docs/API_CONTRACT.md` v0.2.0 with `packages/shared` schema v0.1 types (user/session/violation/ai-event); obsolete unimplemented session/violation endpoints withdrawn.
  - Rulesets activated: `Protect main` (PR, 1 approval, stale dismissal, last-push approval, conversation resolution, required checks `api (ruff · black · compile · alembic)` / `compose config validates` / `web (lint · build)`, branches up to date, squash-only, Admin bypass per-PR only) and `Protect release tags` (`refs/tags/v*`, Admin only). `main` promoted from `develop` via PR and tagged `v0.1.0`.
  - GitHub Projects V2 board created (`https://github.com/users/sayfeldinn/projects/4`, linked to repo) with columns Backlog / This Sprint / In Progress / In Review (PR open) / Done, WIP limits noted in description, `Area` single-select field; all M0 + M1 issues added.
  - M1 issues drafted and tagged to `M1 - Enrollment` (`#69`–`#80`, 12 issues) + `docs/milestones/M1_IMPLEMENTATION_PLAN.md` published; M0 milestone closed.
  - PR cleanup: `#51`/`#52` closed as superseded by the Vite frontend; `#50` phone detection reworked into clean `research/phone_detection/` with attribution and `research/README.md` updated; verified face_recognition pins restored from `fix/sayfeldinn/docs-audit`.
- In progress / carried over:
  - Windows/macOS clean `docker compose down -v && up --build` confirmation and the 8-member clone/screenshot round (M0-28/30/31/33 human steps) could not be executed from this single Linux machine; scripts, OS matrix, and troubleshooting were delivered and the remaining confirmation is carried as an M1 onboarding check-in.
  - `face_references` and `identity_verifications` tables from `docs/database_design.md` §7.2 are not yet migrated — scheduled in M1-01 (`#69`).
  - Open database-design decisions Q1–Q16 (risk weights, band thresholds, etc.) remain with supervisor/team; not blocking M1 auth/enrollment.
- Blocked:
  - None for M0 code/infra. Team-side verification on Windows/macOS requires teammates with those machines.
- Decisions made this sprint:
  - Integration flow: feature PRs target `develop`; releases are `develop → main` promotion PRs (squash-merge) + semver tag (`v0.1.0` = M0, `v0.2.0` = M1, `v1.0.0` = defense); rulesets guard `main` and `v*` tags.
  - Schema v0.1 is the source of truth (`docs/database_design.md`); M0 contract v0.2.0 aligned to it; `packages/shared` carries TS types + Python enums.
  - Frontend is React 18 + Vite 6 (not Next.js); legacy Express demo in `apps/web/server` is optional and out of the Docker path.
  - Compose maps ports to `127.0.0.1` only and uses a TCP postgres healthcheck; `api` runs migrations before uvicorn.
  - Onboarding friction log (M0-33): (1) postgres socket healthcheck race on first run → fixed with `-h 127.0.0.1`; (2) stale face_recognition dependency pins → restored verified set; (3) README/ARCHITECTURE/ONBOARDING still referenced Next.js/3000 → corrected to Vite/5173/`VITE_API_URL`; (4) `.env` requires `DATABASE_URL` + `JWT_SECRET` for any alembic/API command → documented; (5) `VITE_API_URL` is baked at web image build time → documented.

---

## Sprint 1 — 2026-09-02 – 2026-09-03

**Milestone:** M0 — Repo & Scaffolding (Phase 1 Day 1 — Repo Foundation)

- Done:
  - Repo skeleton pushed to `main` (`M0-1..M0-9`) — Section 7 tree + `apps/web`/`services/api` `.gitkeep` until scaffold, other services `services/cv-*`/`audio`/`risk-engine`/`packages/shared` `.gitkeep`, `README.md`, `.gitignore`/`.dockerignore`/`.editorconfig`/`.nvmrc`/`python-version`, `docs/` (`ARCHITECTURE.md` v0, `API_CONTRACT.md`, `ONBOARDING.md`, `supervisor-log.md`), `CONTRIBUTING.md`, `LICENSE`+`CODEOWNERS`, `.github/ISSUE_TEMPLATE.md`, `infra/.env.example` 10-var contract — commits `dcad3a0` `v0.0.1` + `c7310bf` `v0.0.2` on `origin/main`
  - Ruleset active targeting `main` (`M0-10`) — restrict pushes/deletions, block force pushes, require PR + 1 sayfeldinn approval + dismiss stale + conversation resolution + status checks/branches up-to-date, bypass only Admin `For pull requests only`, members `Write` — sayfeldinn `sayfeldinn` only Admin
  - Board infra via API (`M0-11..13`): milestones `M0–M6` (7, `1:M0` 21 open), labels `area:*` (9 new, 19 total), issues `M0-14..M0-34` (21, `#1-21`, `milestone:1` `open`, labels `area:*`) — `gho_***` `repo` scope `2026-09-03`; board UI (`M0-11` Projects V2 `Backlog→Done` WIP `8/4/4` + fields `Area`/`Milestone`) + tag protection `v*`/`m*` (`Settings → Tags`) documented in `docs/milestones/BOARD_SETUP.md` + snapshot `BOARD.md` — auto token lacked `project` scope (`INSUFFICIENT_SCOPES`), manual 1-min Admin step remains but artifact committed `f15a28c` `v0.0.3` + `1858f1b` `v0.0.4`
  - Branch workflow `CONTRIBUTING.md:1` `<type>/<member-name>/<desc>` (`feat/fix/docs/refactor/test/chore`) + workflow `branch→push→PR→sayfeldinn approval→squash-merge` + `Write` vs `Admin`
  - Tagging `v0.0.1` `dcad3a0` skeleton, `v0.0.2` `c7310bf` `.gitkeep`, `v0.0.3` `f15a28c` board setup, `v0.0.4` `1858f1b` board snapshot — `phase1-complete` reference to be tagged
  - Docs structure refactor `docs/milestones/` (`M0_IMPLEMENTATION_PLAN.md` + `README.md` index) + thin pointer `docs/STARTING_PLAN.md:3-7` (`M0` wins if conflict, `CONTRIBUTING.md` branch source)
- In progress / carried over:
  - Manual Projects board creation (`M0-11`) — `Huda` 1-min at `https://github.com/sayfeldinn/exam-integrity-system/projects` → `Backlog/This Sprint/In Progress/In Review/Done` + `Area`/`Milestone` fields + seed `21` issues (`This Sprint` `#1` `M0-14` `Hana` + `#8` `M0-21` `Adel`) — `BOARD_SETUP.md:13-35` checklist ready
  - Manual tag protection `v*`/`m*` (`Settings → Tags` or `Rulesets` `refs/tags/v*`/`m*`) — sayfeldinn 1-min — `BOARD_SETUP.md:45-51`
  - Milestone `due_on` dates for `M0–M6` (`M0-12` `Ahmed` `M0 due = D-14w`, `D<12w` compress `7d` per `M0:80,118` + `docs/PROJECT_CONTEXT.md:222-235`) — TBD until defense date `D`
  - Issue assignees (`M0-13` `Moatasem+Ahmed`) — `21` issues have `Area`+`Milestone` but `assignees []` (GH handles for `Hana`, `Rodaina`, etc. not yet mapped); owners in `BOARD.md:16-41` + bodies are source of truth until handles known
- Blocked:
  - Projects V2 creation via API — token `gho_***` has `gist,repo,workflow` only, `createProjectV2` requires `project`+`read:project` (`INSUFFICIENT_SCOPES`); `gh auth status` not logged in — requires manual UI or token with `project` scope + `gh auth refresh -s project`
  - Tag protection via API — `404` old endpoint `POST /repos/.../tags/protection`, now `Rulesets` for tags (`refs/tags/v*`) — manual UI
- Decisions made this sprint:
  - Thin pointer model `docs/STARTING_PLAN.md:3-7` (`M0` canonical, `M0` wins if conflict)
  - Milestones subfolder `docs/milestones/` (`M0` + `README` index) — `B` migration `2026-09-03` (redirect `docs/M0_IMPLEMENTATION_PLAN.md:554B` for 1 sprint)
  - Empty scaffold dirs kept via `.gitkeep` (`apps/web`, `services/api/*`, `scripts`, `.github/workflows`) until `M0-14`/`M0-21`/`M0-28` (`c7310bf`)
  - Tagging convention `m{0..6}-{slug}` + semver `v0.1.0` … `v1.0.0` — `Admin`-only `v*`/`m*` via tag protection — `v0.0.1` now, release at `M0` green `M0:21-96`

<!-- Add new entries above this line, newest on top -->
