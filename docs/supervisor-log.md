# Supervisor Log — exam-integrity-system

> Updated per sprint retro (see `docs/PROGRESS_LOG.md` + `docs/PROJECT_CONTEXT.md:8` cadence).
> This file is the paste-ready summary for instructor updates.

---

## M2 — Liveness Detection — COMPLETE (2027-01-01, released `v0.3.0`)

**Status:** M2 is **complete**. All 12 M2 tasks (`#85`–`#96`) are implemented, verified, and closed; M2 milestone closed 12/12. M3 — Continuous Re-verification is planned in `docs/milestones/M3_IMPLEMENTATION_PLAN.md` with issues `#100`–`#111` tagged to the M3 milestone and on the board Backlog.

**Delivered:**
- **Research:** `research/liveness/` MediaPipe Face Landmarker blink (EAR pair) + head-turn (normalized yaw) thresholds/durations, challenge ordering/timing, failure cases, FPS/CPU method, pinned requirements; documented client-proof spoofing limitation.
- **Schema/contract:** migration `a7c4e9b1d2f3` adds `liveness_challenges` with BR-17 invariants (owner/session binding, one-time consume, TTL, latest-unconsumed partial unique index); 25 domain tables + `alembic_version` (26), 13 migrations, head `a7c4e9b1d2f3`; `docs/API_CONTRACT.md` v0.4.0 (30 paths, 13 enums), `docs/database_design.md` rev 4, `packages/shared/types/liveness.ts` + parity checks.
- **cv-identity service:** decoupled FastAPI + uv + Dockerfile + compose service (port 8001, healthcheck, CI job); `/health`, `/api/v1/embedding`, `/api/v1/liveness/verify`; lazy optional InsightFace `buffalo_l` (`insightface-buffalo_l-v1`) or deterministic stub (`stub-deterministic-v1`) for local/CI; proof/action timing + single-face validation; 30 tests; images/embeddings never persisted/logged.
- **API:** async `httpx` cv-identity client; session bootstrap (`POST /exams/{id}/sessions`); one-time randomized liveness challenges (`POST /sessions/{id}/liveness-challenges`, TTL/action-count validated); exam-entry verification (`POST|GET /sessions/{id}/identity-verification`) with ownership/challenge locking, active face reference requirement, cv-identity verify delegation, cosine 0.60/0.45 thresholds, atomic challenge consumption + verification + audit, explicit 400/403/404/409/410/415/422/503 semantics (503 leaves challenge unconsumed); enrollment embedding delegated to cv-identity; 67 API tests.
- **Web:** vendored MediaPipe Face Landmarker wasm/model (exact `@mediapipe/tasks-vision@1.5.0`, no CDN, provenance/SHA-256 in `apps/web/README.md`); `src/liveness/{engine.js,mediapipe.js}`; `/student/liveness` flow (student-only exam picker, session bootstrap, restore, 10 s action timeout, 25 FPS throttle, server clock alignment, proof + final JPEG submit, result/error/cancel cleanup); server-authoritative `/student/exam` `ExamGate` keyed by session id with reload restore; lint/prettier/build pass.
- **Validation (`docs/milestones/M2_VALIDATION.md`, raw JSON `docs/evidence/m2/`):** NFR-1 p95 **140.61 ms** (30 iters, ≤ 2 s target; stub); NFR-2 **19.98 detect FPS** headless CPU-delegate with fake 640×480 Y4M and ~0.47 incremental renderer core (~23% of dual-core budget, excluding SwiftShader GPU process; headed software GL 9.81 FPS); negative/security sweep (replay/superseded/expired/foreign/no-reference/cv-down-retry/invalid media); privacy scan (no image/frame/embedding columns, 33 verifications = 33 audits, logs clean); Playwright browser suite 11/11 checks pass with zero console errors.
- **Release/process:** feature PR `#112` merged to `develop` (`aaf8b6425b185f53d7a8d80e7acfa9a7d7e15cc6`), PR CI run `53146678337` 5/5 green (new job `cv-identity (ruff · black · pytest)` added to `Protect main` required checks), `develop` push run `53146864301` green; closeout docs PR and release PR `develop → main` squash-merged, annotated tag `v0.3.0` pushed; M2 milestone closed; M3 plan + issues `#100`–`#111` created.

**Carried into M3 / explicit gaps:**
- Full live-webcam blink/head-turn completion through the browser UI; headless fake Y4M covered load/detection/capture/gate/cancel only (engine state machine + full API submit covered separately).
- Real InsightFace model path/weights and real-model NFR-1 latency not exercised (stub used locally/CI); build with `--build-arg UV_EXTRA=ml` and validate before production.
- NFR-2 not confirmed on physical dual-core laptop/hardware GPU; SwiftShader software GL overhead dominates headless GPU-process CPU.
- Windows/WSL2 + macOS cold compose, 8-member clone round, non-admin ruleset enforcement (carried from M0/M1).
- Client-side liveness proof spoofing by a modified client remains a documented residual risk; passive/deepfake liveness is future hardening.
- Open supervisor decisions in `docs/database_design.md` §11 (risk weights, band thresholds, recording scope, exam-code scope) still needed before M4 risk/recording work.

**Next milestone (M3 — Continuous Re-verification, Weeks 7–8):** exam session start/submit lifecycle gated on passed `exam_entry` verification, periodic identity re-verification via cv-identity embeddings with cooldown, face-presence/dropout event ingestion into `ai_events`, web in-exam presence monitor + periodic re-verification prompts, contract v0.5.0 (add `periodic` verification type), tests/CI, NFR/privacy validation, release `v0.4.0`.

---

## M1 — Enrollment — COMPLETE (2026-12-31, released `v0.2.0`)

**Status:** M1 is **complete**. All 12 M1 tasks (`#69`–`#80`) are implemented, verified, and closed; M1 milestone closed. M2 — Liveness Detection is planned in `docs/milestones/M2_IMPLEMENTATION_PLAN.md` with issues `#85`–`#96` tagged to the M2 milestone.

**Delivered:**
- **Schema:** migration `f3a1b2c4d5e6` adds `face_references` + `identity_verifications` and remaining integrity constraints (BR-10/BR-11/BR-14 partial unique active reference, BR-15 append-only `audit_logs` via revokes + triggers); 24 domain tables + `alembic_version` (25 total), head `f3a1b2c4d5e6`.
- **Auth & RBAC:** bcrypt password hashing; 15-min HS256 access JWT; 1-day rotating opaque refresh token stored as SHA-256 hash with row-lock rotation/reuse rejection; login by email or Student ID; logout/me/change-password; forced password change blocks app routes (403) until changed; role + resource scoping enforced on all `/api/v1/*` routes except health/login/refresh.
- **Provisioning:** `services/api/scripts/seed_accounts.py` supports CSV import and built-in demo accounts, idempotent/additive, temporary passwords (`must_change_password`), optional `chmod 600` credentials export.
- **Courses/exams/enrollment APIs:** course CRUD + instructors + enrollments; exam create/update/publish/cancel with atomic `exam_enrollments` snapshot; proctor assignments; BR-5 no enrollment after start; `/students/me`, `/students/me/exams`, course/exam rosters.
- **Face enrollment:** `POST /api/v1/enrollment/face-reference` validates image, extracts versioned embedding (lazy InsightFace `buffalo_l` or deterministic local/CI stub), Fernet-encrypts at rest (`FACE_EMBEDDING_KEY`), deactivates prior active reference, records enrollment `identity_verifications` (first pass confidence null; later cosine 0.60 pass / 0.45 review); no raw images or embeddings stored/returned/logged.
- **Web:** real login + token refresh/retry + logout, protected routes + role landing, forced change-password page, face capture UI (`getUserMedia` preview, capture/review/retake, submit + result states); verified end-to-end in headless Chromium with fake camera.
- **Contract/shared/tests/CI:** `docs/API_CONTRACT.md` v0.3.0 (27 paths, OpenAPI export valid, health shape unchanged); `packages/shared` expanded with enum parity check (12 enums); pytest suite 35 passing on ephemeral Postgres + migrations; new CI job `api-tests (pytest)` plus enum/OpenAPI checks in `api` job; `Protect main` required checks updated to 4 contexts.
- **Release/process:** PR `#84` merged to `develop` (`5332226`), CI run `52968759474` + develop push run `52968940167` green; cold compose verified on Linux; PR `develop → main` squash-merged and tagged `v0.2.0`; onboarding, progress log, plan, milestones index, board snapshot updated; M2 plan + issues `#85`–`#96` created.

**Carried into M2 / explicit gaps:**
- Windows/WSL2 and macOS cold compose confirmation, 8-member clone round, and non-admin ruleset enforcement test still require teammate machines/accounts; Linux verification only.
- Real InsightFace embedding path not exercised locally/CI (stub used; heavy deps intentionally excluded from slim API image) — graduating a decoupled `services/cv-identity` with real model validation is M2 scope.
- Open supervisor decisions in `docs/database_design.md` §11 (risk weights, band thresholds, recording scope, exam code scope) remain needed before M4 risk/recording work.

**Next milestone (M2 — Liveness Detection, Weeks 5–6):** liveness research + thresholds, schema/contract v0.4.0, decoupled `services/cv-identity` (embedding + liveness proof validation), session bootstrap + one-time challenge + `exam_entry` verification APIs, enrollment delegation, web MediaPipe liveness flow + exam-entry gate, tests/CI, NFR-1/NFR-2 validation, release `v0.3.0`.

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
