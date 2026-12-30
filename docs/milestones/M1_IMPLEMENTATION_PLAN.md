# M1 Implementation Plan — Enrollment (Drafted at M0 Close)

> Scope: **M1 — Enrollment** (Weeks 3–4 in the original timeline). Ship the
> authentication foundation, account provisioning, course/exam management
> needed for enrollment, and the student face-enrollment flow on top of the M0
> scaffold and schema v0.1. No live proctoring/liveness yet (that is M2+).
>
> Milestone: GitHub Milestone `M1 - Enrollment` (`#2`). Issues `M1-01..M1-12`
> are drafted as GitHub issues `#69`–`#80` (see `BOARD.md`) and tagged to M1.
> The database design remains the source of truth:
> `docs/database_design.md` v0.1; the frozen API contract is
> `docs/API_CONTRACT.md` v0.2.0 and must be bumped to v0.3.0 in M1.

---

## Definition of Done for M1

- [ ] `face_references` + `identity_verifications` tables and remaining schema
      constraints migrated (`alembic upgrade head` = new head; `psql \dt` shows
      24 tables), never editing existing shared migrations
- [ ] Auth works end-to-end: login with email **or** Student ID + password,
      15-min access JWT, 1-day rotating hashed refresh token, logout, `/me`,
      forced password change for imported accounts (`must_change_password`)
- [ ] Role + resource authorization enforced on every `/api/v1/*` route
      (except health/login/refresh): students only their own data, instructors
      only their courses, proctors only assigned exams (database_design §3.1)
- [ ] Account provisioning path exists (seed script / CSV import) with
      temporary passwords and roles (`user_roles`)
- [ ] Courses/exams APIs: create course, assign instructors, enroll students,
      create/publish/cancel exam (publish snapshots `exam_enrollments`),
      assign proctors — with validation and tests
- [ ] Student enrollment flow in the web client: login, protected routes,
      role-based landing, baseline face capture, submission result states
- [ ] Face enrollment pipeline: baseline capture → embedding + `model_version`
      → encrypted `face_references` row + enrollment `identity_verifications`
      row (live embedding never stored); no plaintext biometrics in DB/logs
- [ ] `pytest` backend test suite in CI (auth, RBAC, courses/exams/enrollment,
      face enrollment with mocked/deterministic embedding); CI required checks
      updated after merging
- [ ] `packages/shared` + `docs/API_CONTRACT.md` v0.3.0 updated for every new
      endpoint/enum before merge (contract-first); OpenAPI export stays valid
- [ ] `docs/ONBOARDING.md` / `docs/PROGRESS_LOG.md` (dated Sprint entry) /
      `docs/supervisor-log.md` updated; PR `develop → main` squash-merged and
      tagged `v0.2.0`; M1 milestone closed; M2 issues drafted

---

## Phase 1 — Schema Completion & Auth Core (Days 1–4)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M1-01 | Identity tables + constraint migrations: `face_references`, `identity_verifications`, enums (`verification_type`, `verification_status`), BR-10/BR-11/BR-14 constraints (partial unique active face reference), BR-15 audit append-only privileges | — | 4 hr | Moatasem + Refaat |
| M1-02 | Auth core: password hashing (bcrypt/argon2), access token (15 min) + rotating refresh token (1 day, SHA-256 hash stored), `POST /api/v1/auth/login` (email or student_code), `/refresh`, `/logout`, `GET /api/v1/auth/me`; tests | M0 schema | 6 hr | Hana + Rodaina |
| M1-03 | Auth dependencies + RBAC: `get_current_user`, `require_roles`, resource-scope helpers (own student / course instructor / assigned proctor), `POST /api/v1/auth/change-password` clears `must_change_password`; tests | M1-02 | 4 hr | Hana + Rodaina |
| M1-04 | Account provisioning: seed/CLI + CSV import script creating users, `user_roles`, `students` profiles, temporary passwords with `must_change_password=true`; idempotent; documented | M1-02 | 4 hr | Moatasem + Refaat |

## Phase 2 — Courses, Exams & Enrollment API (Days 4–7)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M1-05 | Contract-first schemas: Pydantic request/response models in `services/api/schemas/`; update `packages/shared` types/enums; bump `docs/API_CONTRACT.md` to v0.3.0; wire `packages/shared/export_openapi.py` into CI check | M1-02, M1-03 | 4 hr | Hana + Rodaina + sayfeldinn |
| M1-06 | Courses & exams API: CRUD courses, assign instructors, course enrollments; create/update/publish/cancel exams; publish copies `course_enrollments` → `exam_enrollments`; proctor assignments; role/resource checks + tests | M1-03, M1-05 | 8 hr | Refaat + Moatasem |
| M1-07 | Student enrollment API: `GET/PATCH /api/v1/students/me`, `GET /api/v1/students/me/exams` (published + enrolled), instructor roster views (course/exam enrollments); no enrollment after exam start (BR-5); tests | M1-06 | 5 hr | Hana + Rodaina |

## Phase 3 — Face Enrollment Pipeline & Web Flow (Days 5–9, parallel)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M1-08 | Web auth flow: login page (Student ID/email + password), token storage + refresh handling, forced change-password screen, protected routes + role-based redirect, extend `apps/web/client/src/lib/api.ts`; lint/build pass | M1-02, M1-05 | 6 hr | Adel + Huda |
| M1-09 | Student face enrollment UI: camera permissions (`getUserMedia`), live preview, baseline capture/review/retake, submission states (success/retry/error), accessible labels & keyboard; integrates with M1-08 shell | M1-08 | 6 hr | Adel + Huda |
| M1-10 | Face embedding enrollment pipeline + endpoint: graduate/adapt `research/face_recognition` embedding into `services/cv-identity` (or API module), versioned `model_version`, encryption at rest using env key; `POST /api/v1/enrollment/face-reference` stores encrypted `face_references` + enrollment `identity_verifications` (passed/failed, confidence); live embedding never stored; mocked tests | M1-01, M1-05, M1-07 | 8 hr | Jana + Seif + Moatasem |

## Phase 4 — Tests, CI & Closeout (Days 8–10)

| ID | Task | Depends on | Est. | Owner (suggested) |
|---|---|---|---|---|
| M1-11 | Backend tests + CI: add `pytest`, `pytest-asyncio`, `httpx`; Postgres service in CI; tests for auth/RBAC/provisioning/courses/exams/enrollment/face-reference (mock embedding); add test job + required status check; keep ruff/black/compile green | M1-02..M1-10 | 6 hr | Ahmed + Hana |
| M1-12 | M1 closeout: docs updates (`ONBOARDING`, `PROGRESS_LOG` dated entry, `supervisor-log`, `API_CONTRACT` v0.3.0), release PR `develop → main` squash-merged + tag `v0.2.0`, M1 milestone closed, M2 issues drafted, retro | M1-01..M1-11 | 3 hr | sayfeldinn |

---

## Risks & Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | Biometric data handled insecurely (embedding/key leaks) | Medium | High | Encrypt embeddings at app level, env-managed key, never log embeddings; review by sayfeldinn + Jana/Seif; no live embeddings stored (D7) |
| 2 | Auth/RBAC bugs leave endpoints open | Medium | High | Route-by-route dependency tests (unauthenticated 401, wrong role 403, wrong owner 403); health/login/refresh only public allowlist |
| 3 | Schema drift between models, database_design, and contract | Medium | Medium | M1-01 migration review; contract-first M1-05; one PR updates docs + shared types + models |
| 4 | CV face pipeline pulls heavy deps into API image | Medium | Medium | Keep research deps out of `services/api` image; isolate embedding module / service boundary; mock in CI |
| 5 | Frontend and backend contract mismatch | Medium | Medium | Shared types re-exported in `api.ts`; API_CONTRACT examples updated with real response tests |
| 6 | Team velocity / exam-period availability | Medium | High | Tasks sized ≤8 hr, parallel tracks (API vs web vs CV), `M1-11` tests written alongside features not at end |

---

## Exit Checklist (paste into M1 milestone description)

- [ ] All Definition of Done items checked
- [ ] `alembic current` == head on fresh `docker compose down -v && up --build`; 24 tables
- [ ] Auth + RBAC + enrollment API tests green in CI; required checks include pytest job
- [ ] Web login + face-capture flow works from browser against local API (`/health` still green)
- [ ] `docs/API_CONTRACT.md` v0.3.0 frozen; `packages/shared` types match
- [ ] `docs/PROGRESS_LOG.md` has dated M1 entry; `docs/supervisor-log.md` updated
- [ ] PR `develop → main` squash-merged, tag `v0.2.0` created, M1 milestone closed
- [ ] M2 issues drafted and tagged to `M2 - Liveness Detection`
- [ ] Retro held; board cleaned up

---

## References

- Requirements: `docs/REQUIREMENTS_ANALYSIS.md` §4.1 (FR-1.1, FR-1.2), §5.3 (security/privacy)
- Database design: `docs/database_design.md` §3.1 permissions, §7.1–7.2 identity, §12 migration plan
- API contract: `docs/API_CONTRACT.md` v0.2.0 (frozen at M0 close)
- Process: `CONTRIBUTING.md`; `docs/milestones/M0_IMPLEMENTATION_PLAN.md`
