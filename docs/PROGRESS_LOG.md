# Progress Log

> Filled in every Sunday at the sprint retro (see `PROJECT_CONTEXT.md`
> Section 8 — weekly leadership cadence). Newest entry on top. Keep entries
> short — a few bullets, not essays. This is what gets pasted into instructor
> status updates and what future-you searches when someone asks "why did we
> drop X."

---

## M2 — Liveness Detection — 2027-01-01 — M2 close (released `v0.3.0`)

**Milestone:** M2 — Liveness Detection (COMPLETE, released `v0.3.0`)

- Done:
  - Research spike (`research/liveness/`): MediaPipe Face Landmarker EAR blink-pair + normalized-yaw head-turn thresholds, action ordering/timing (`TURN_HOLD_MIN_MS=400`), failure cases (no/multiple face, lighting, glasses, permission), FPS/CPU measurement method, pinned requirements, and documented client-side proof-spoofing limitation; `research/README.md` updated.
  - Schema/contract v0.4.0: migration `a7c4e9b1d2f3` adds `liveness_challenges` (BR-17 owner/session binding, one-time consumption/invalidations, `expires_at > issued_at`, partial unique latest unconsumed challenge per session) with `LivenessAction` enum; 25 domain tables + `alembic_version` (26), 13 migrations, head `a7c4e9b1d2f3`; `docs/API_CONTRACT.md` v0.4.0 (30 paths), `docs/database_design.md` rev 4, `packages/shared/types/liveness.ts` + `violation.py`, enum parity 13 enums, OpenAPI export valid.
  - Decoupled `services/cv-identity` (FastAPI + uv + Dockerfile, port 8001, own compose service/healthcheck, CI job): `/health`, `POST /api/v1/embedding`, `POST /api/v1/liveness/verify`; lazy optional InsightFace `buffalo_l` (`insightface-buffalo_l-v1`, optional `ml` extra) or deterministic stub (`stub-deterministic-v1`, byte-compatible with M1) for local/CI; proof validation (action order, per-action duration bounds, FPS 10–120, challenge window ±2 s, gap ≤15 s, total span ≤45 s) + single-face image validation; 30 tests (stub, no network/model), ruff/black clean.
  - API M2 endpoints/orchestration: async `httpx` client `services/cv_identity.py` (timeout/5xx mapping); `POST /api/v1/exams/{exam_id}/sessions` idempotent session bootstrap; `POST /api/v1/sessions/{session_id}/liveness-challenges` one-time randomized 1–3 actions (default 2) with TTL 10–900 s (default 120 s); `POST|GET /api/v1/sessions/{session_id}/identity-verification` validating ownership/media/size/proof, row-locking challenge (404 unknown/foreign, 409 consumed/superseded, 410 expired), requiring active `face_references` (409), delegating verification to cv-identity (503 leaves challenge unconsumed; 400 invalid image; 422 malformed proof/no-or-multiple faces), consuming challenge + persisting `exam_entry` row + audit pair atomically, cosine 0.60 pass / 0.45 needs_review (clip/round 4) with model mismatch/corrupt reference → `needs_review` null confidence; failed liveness consumes challenge and persists failed row null confidence; enrollment endpoint now delegates embeddings to cv-identity; 67 API tests on ephemeral Postgres + migrations; config validators for TTL/action count/timeout.
  - Web M2: vendored MediaPipe assets under `apps/web/client/public/` (wasm + `face_landmarker.task` + LICENSE/NOTICE, pinned exact `@mediapipe/tasks-vision@1.5.0`, no CDN, checksums/provenance in `apps/web/README.md`); `src/liveness/{engine.js,mediapipe.js}` (EAR blink pair, normalized yaw, tracker state machine, final proof + frame, lazy local loader GPU→CPU fallback, `VIDEO` mode, `numFaces: 2`); `/student/liveness` page (student-only, exam picker, session bootstrap, latest verification restore, 10 s per-action timeout, 25 FPS throttle, server-clock alignment, result/error/cleanup states, `history.replaceState` URL sync fix); `/student/exam` server-authoritative `ExamGate` keyed by route session id with reload restore; `SystemCheck` links to liveness; lint 0 errors (1 pre-existing `Pill.jsx` warning), prettier pass, build pass.
  - Tests/CI/infra: CI 5 jobs including `cv-identity (ruff · black · pytest)` (+ web Prettier check); `Protect main` required checks updated to 5 contexts (`api (ruff · black · compile · alembic)`, `api-tests (pytest)`, `cv-identity (ruff · black · pytest)`, `compose config validates`, `web (lint · build)`); compose adds `cv-identity` + env vars in `.env.example` (`CV_IDENTITY_PORT`, `CV_IDENTITY_URL=http://cv-identity:8001`, `CV_IDENTITY_TIMEOUT_SECONDS=10`, `FACE_EMBEDDER=stub`, `LIVENESS_CHALLENGE_TTL_SECONDS=120`, `LIVENESS_ACTION_COUNT=2`).
  - M2-11 validation (`docs/milestones/M2_VALIDATION.md`, raw JSON in `docs/evidence/m2/`): NFR-1 verification round trip 30 iters → min 108.18 / median 120.83 / **p95 140.61** / max 141.86 ms (≤ 2 s target; challenge p95 12.27 ms); NFR-2 headless Chromium CPU-delegate vendored-assets fake 640×480 Y4M → **19.98 detect FPS** (300/300 face frames, mean 28.14 ms/max 76.5 ms), incremental renderer CPU ≈ 0.47 core (~23% of dual-core budget) excluding SwiftShader GPU-process overhead (headed X11 software-GL 9.81 FPS); live API negative/security sweep (replay 409, superseded 409, expired 410, malformed/mismatched proof 422, foreign student 403, foreign challenge/unknown session 404, no active face ref 409, invalid image 400, unsupported 415, cv-identity down 503 unconsumed then retry 201, failed liveness consumes + null confidence, latest GET passed); privacy scans (25 domain tables no image/frame/embedding columns; 33 verification rows = 33 audit rows; audit metadata + container logs clean); Playwright browser suite 11/11 checks pass (passed-state restore, exam gate allow/block/reload, blocked gate link, picker bootstrap, vendored MediaPipe load/face detect ~3034 ms, HUD action prompt + face badge, live 640×480 fake camera, cancel cleanup, zero console errors; screenshots captured locally).
  - Integration: feature PR `#112` merged to `develop` (`aaf8b6425b185f53d7a8d80e7acfa9a7d7e15cc6`, 2027-01-01); PR CI run `53146678337` 5/5 green, `develop` push CI run `53146864301` green. Closeout docs PR merged, release PR `develop → main` squash-merged and annotated tag `v0.3.0` pushed; M2 milestone closed 12/12; M3 plan + issues `#100`–`#111` tagged to `M3 - Continuous Re-verification` and added to board Backlog.
- In progress / carried over:
  - Real webcam full blink-twice/head-turn completion + submit through the browser UI not executed (headless fake Y4M covers MediaPipe load/detect/capture/cancel; engine state machine covered by Node checks, full submit at API layer).
  - Real InsightFace model path not exercised locally/CI (stub embedder only; optional `ml` extra/weights not installed) — validate before production; real-model NFR-1 latency unmeasured.
  - NFR-2 not confirmed on physical dual-core laptop / hardware GPU: headless met FPS target, renderer CPU within dual-core budget, but SwiftShader GPU-process overhead dominates headless CPU and headed software-GL reached 9.81 FPS.
  - Windows/WSL2 + macOS cold compose, 8-member clone round, and non-admin ruleset enforcement still unexecuted on this single Linux host (carried from M0/M1).
  - Client-side proof spoofing by a modified client remains a documented residual risk (mitigated by randomized one-time challenges, expiry, server-side single-face validation, encrypted-reference match); passive/deepfake liveness future hardening.
  - Open database-design decisions Q1–Q16 remain with supervisor/team (needed before M4 risk work).
- Blocked:
  - None for M2 code/infra. Platform/hardware/real-model confirmations above require teammates/machines not available in this environment.
- Decisions made this sprint:
  - Contract frozen at `docs/API_CONTRACT.md` v0.4.0 (additive M2 shapes; M1 shapes unchanged); M3 will bump to v0.5.0.
  - Heavy ML dependencies stay out of `services/api`; `cv-identity` owns embedding + liveness verification and API calls it over HTTP with explicit 503 mapping.
  - Liveness challenges are randomized, one-time, TTL-bound, superseded on re-issue, and consumed atomically with persistence/audit; cv-identity unavailability leaves them unconsumed for retry. Failed liveness commits a failed verification row with null confidence; rejected/cv-error attempts leave no verification/audit row.
  - Cosine thresholds 0.60 pass / 0.45 needs_review reused for `exam_entry`; model-version mismatch or corrupt reference degrades to `needs_review` (null confidence) rather than auto-pass.
  - Web serves MediaPipe assets locally (vendored, pinned exact version, recorded SHA-256) to avoid third-party runtime dependency; liveness page syncs query state with `history.replaceState` to avoid router remount resetting capture state.
  - NFR evidence recorded honestly with environment limits: NFR-1 measured with stub; NFR-2 headless CPU-delegate meets FPS and renderer-CPU target, but real hardware-GPU/dual-core confirmation remains an explicit gap.
  - M3 scope drafted in `docs/milestones/M3_IMPLEMENTATION_PLAN.md` and issues `#100`–`#111`: session start/submit lifecycle gated on passed `exam_entry`, periodic identity re-verification via cv-identity embedding, face-presence/dropout events in existing `ai_events`, web presence monitor + periodic prompts, release `v0.4.0`.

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
