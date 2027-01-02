# API Contract

**Version:** v0.5.0 — M3 Continuous Re-verification (2027-01-01; frozen at M3 close)

> **Source of truth for types:** `packages/shared/` (TypeScript + Python enums).
> **Source of truth for the database schema:** `docs/database_design.md` (v0.1) and the
> SQLAlchemy models in `services/api/models/` (Alembic head `b3e7c1a4d9f2`, 25 tables).
> Changes to this contract must update `packages/shared/` first, then `docs/API_CONTRACT.md`.
> Canonical OpenAPI export: `python packages/shared/export_openapi.py`.

- **Base URL (local):** `http://localhost:8000` (browser-side `VITE_API_URL`)
- **Prefix:** `/api/v1`
- **Content type:** `application/json` (UTF-8), except face-enrollment upload, exam-entry identity-verification upload, and periodic re-verification upload (`multipart/form-data`)
- **IDs:** UUID v4 strings
- **Timestamps:** ISO-8601 UTC with timezone (`2026-12-30T12:00:00Z`)
- **Auth:** `Authorization: Bearer <access_token>` on every `/api/v1/*` route except
  `GET /api/v1/health`, `POST /api/v1/auth/login`, and `POST /api/v1/auth/refresh`.

---

## 1. Authentication & authorization

### Tokens

| Token | Format | Lifetime | Storage / validation |
|---|---|---|---|
| Access | JWT (HS256) | 15 minutes (`expires_in: 900`) | Sent as `Authorization: Bearer <token>`. Claims: `sub` (user UUID), `roles` (string array), `type: "access"`, `iat`, `exp`, `jti`. Validated server-side with `JWT_SECRET`; user active state and roles are re-loaded from the DB on every request. |
| Refresh | Opaque random token | 1 day | Only its SHA-256 hash is stored in `refresh_tokens`. Rotated on every successful `/auth/refresh`: the presented row is locked (`SELECT ... FOR UPDATE`), revoked, and a new token pair is issued. Reuse of a rotated/revoked/expired token returns `401`. |

Passwords are hashed with `bcrypt` (cost factor 12). Imported/provisioned accounts
have `must_change_password: true`; while set, the account may only call
`/auth/me`, `/auth/change-password`, and `/auth/logout` — every other protected
route returns `403` with detail `"Password change required before accessing this resource"`.

Logout revokes the supplied refresh token if it belongs to the authenticated user.
Access tokens are stateless and expire naturally (or can be discarded client-side).

### Public allowlist (deny-by-default)

Only these routes are unauthenticated:

- `GET /api/v1/health` (and `GET /health` redirect)
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`

Every other `/api/v1/*` route requires a valid access token and a permitted role +
resource relationship; missing/invalid/expired tokens return `401` with
`WWW-Authenticate: Bearer`, wrong role/resource returns `403`.

### Role + resource permission matrix (database_design §3.1)

| Route group | Required role / scope |
|---|---|
| `/auth/logout`, `/auth/me`, `/auth/change-password` | Any authenticated user (including `must_change_password=true`) |
| `/students/me`, `/students/me/exams` (GET/PATCH) | `student` (own profile only; `student_code` immutable) |
| `/students/{student_user_id}` | The student themselves, an `instructor` sharing a course or exam enrollment with the student, or a `proctor` assigned to an exam in which the student is enrolled |
| `GET /courses` | `instructor` (courses they instruct) or `student` (courses they are enrolled in) |
| `POST /courses` | Any `instructor` (creator becomes a course instructor; no admin role yet) |
| `GET /courses/{id}`, `GET /courses/{id}/instructors` | Course instructor or course-enrolled student |
| `PATCH /courses/{id}`, instructor add/remove, course enroll add/remove, `GET /courses/{id}/students` | Instructor of that course |
| `POST /courses/{id}/exams` | Instructor of that course |
| `GET /courses/{id}/exams` | Course instructor (all statuses) or course-enrolled student (published only) |
| `GET /exams/{id}` | Course instructor, assigned proctor, or enrolled student (published only) |
| `PATCH /exams/{id}`, `/publish`, `/cancel` | Instructor of the exam's course (draft-only edits; publish is idempotent; cancelled exams cannot be modified/published) |
| `GET /exams/{id}/proctors` | Course instructor or assigned proctor |
| `POST/DELETE /exams/{id}/proctors`, `POST/DELETE /exams/{id}/enrollments` | Instructor of the exam's course |
| `GET /exams/{id}/students` | Course instructor or assigned proctor |
| `POST /exams/{id}/sessions` | `student` enrolled in the published exam (`exam_enrollments`); own waiting session only |
| `POST /sessions/{id}/liveness-challenges` | Owning `student` of the exam session only |
| `POST /sessions/{id}/identity-verification`, `GET /sessions/{id}/identity-verification` | Owning `student` of the exam session only |
| `POST /sessions/{id}/start`, `POST /sessions/{id}/submit` | Owning `student` of the exam session only (`waiting → in_progress` / `in_progress → submitted`) |
| `POST /sessions/{id}/reverification` | Owning `student` on an `in_progress` exam session only |
| `POST /sessions/{id}/presence-events` | Owning `student` on an `in_progress` exam session only |
| `POST /enrollment/face-reference` | `student` with an existing `students` profile |

### Shared error responses

Error bodies use FastAPI's standard shape:

```json
{ "detail": "Human-readable message" }
```

| Status | When |
|---|---|
| `400 Bad Request` | Domain validation (e.g. missing student profile, wrong role target, bad image bytes, incorrect current password, student not in course) |
| `401 Unauthorized` | Missing/invalid/expired access token, bad login credentials, inactive account, invalid/expired/revoked refresh token |
| `403 Forbidden` | Authenticated but wrong role, wrong resource owner/relationship, or `must_change_password=true` on an application route |
| `404 Not Found` | Referenced resource does not exist (or student profile missing) |
| `409 Conflict` | Uniqueness or state conflict (duplicate course/exam code, duplicate enrollment/instructor/proctor, last instructor removal, non-draft exam edit, cancelled exam publish/cancel, exam already started enrollment change (BR-5), exam not published for session bootstrap, session closed, liveness challenge consumed/superseded, no active face reference, invalid session lifecycle transition or missing passed `exam_entry`, periodic re-verification cooldown active or session not `in_progress`, presence event on non-`in_progress` session or conflicting idempotency key) |
| `410 Gone` | Liveness challenge expired (`"Liveness challenge expired; request a new challenge"`) |
| `413 Content Too Large` | Face image exceeds `FACE_MAX_UPLOAD_BYTES` (default 5 MB) |
| `415 Unsupported Media Type` | Face upload is not JPEG/PNG/WEBP content type |
| `422 Unprocessable Entity` | Request validation failure, end-before-start schedule, face count != 1 (including periodic re-verification), malformed/mismatched liveness proof, password policy failure, unknown profile fields, invalid presence event type/timestamp/idempotency key |
| `429 Too Many Requests` | Presence-event rate limit exceeded for the session (`PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE` over rolling 60 s, default 30) |
| `503 Service Unavailable` | `cv-identity` service unavailable/timeout, or its optional InsightFace embedder dependencies are unavailable |

---

## 2. Implemented endpoints (M0 + M1 + M2 + M3)

### Health

#### `GET /api/v1/health` (public)

Verifies the API process and runs `SELECT 1` against PostgreSQL. Response shape is
unchanged from v0.2.0.

**Response `200 OK` — healthy**

```json
{ "status": "ok", "database": "healthy" }
```

**Response `200 OK` — degraded (API up, database unreachable)**

```json
{ "status": "degraded", "database": "unhealthy: connection refused" }
```

| Field | Type | Notes |
|---|---|---|
| `status` | `"ok" \| "degraded"` | `"ok"` only when the DB query succeeds |
| `database` | `string` | `"healthy"` or `"unhealthy: <error>"` |

#### `GET /health` (public)

`307 Temporary Redirect` → `/api/v1/health`.

---

### Auth

#### `POST /api/v1/auth/login` (public)

Body (`LoginRequest`):

```json
{ "identifier": "student@example.edu", "password": "TempPassword1!" }
```

`identifier` accepts an email address (case-insensitive) **or** a `students.student_code`
(e.g. `20260001`). A successful login records `last_login_at` and issues a new refresh token.

**Response `200 OK` — `LoginResponse`**

```json
{
  "access_token": "<jwt>",
  "refresh_token": "<opaque>",
  "token_type": "bearer",
  "expires_in": 900,
  "must_change_password": false,
  "user": {
    "id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
    "full_name": "Ahmed Ali",
    "email": "ahmed.ali@example.edu",
    "is_active": true,
    "must_change_password": false,
    "last_login_at": "2026-12-30T09:00:00Z",
    "created_at": "2026-12-30T08:00:00Z",
    "updated_at": "2026-12-30T09:00:00Z",
    "roles": ["student"]
  }
}
```

Errors: `401` invalid identifier/password (`"Invalid identifier or password"`),
`401` inactive account (`"Account is inactive"`), `422` malformed body.

#### `POST /api/v1/auth/refresh` (public)

Body: `{ "refresh_token": "<opaque>" }`

**Response `200 OK` — `RefreshResponse`** has the same fields as `LoginResponse`
(rotated access + refresh tokens, `must_change_password`, `user`).

Errors: `401` `"Invalid or expired refresh token"` for unknown/expired/revoked tokens;
`401` inactive account. Presenting a previously rotated token is rejected.

#### `POST /api/v1/auth/logout`

Requires `Authorization: Bearer <access_token>` (also allowed while `must_change_password=true`).
Body: `{ "refresh_token": "<opaque>" }`. Revokes the token if it belongs to the caller;
idempotent (unknown/foreign token still returns `200`).

**Response `200 OK` — `MessageResponse`**

```json
{ "message": "Logged out" }
```

#### `GET /api/v1/auth/me`

Requires access token (also allowed while `must_change_password=true`).

**Response `200 OK` — `UserResponse`** (same shape as `login.user`).

#### `POST /api/v1/auth/change-password`

Requires access token (also allowed while `must_change_password=true`).

Body (`ChangePasswordRequest`):

```json
{ "current_password": "TempPassword1!", "new_password": "NewSecurePass9!" }
```

Rules: current password must verify (`400` `"Current password is incorrect"` otherwise);
new password must be at least 8 characters, at most 72 UTF-8 bytes, and differ from the
current password (`422` otherwise). On success, `must_change_password` is cleared.

**Response `200 OK` — `ChangePasswordResponse`**

```json
{ "message": "Password changed", "must_change_password": false }
```

---

### Students

#### `GET /api/v1/students/me` — role `student`

**Response `200 OK` — `StudentProfileResponse`**

```json
{
  "user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "student_code": "20210123",
  "faculty": "Computers and Data Science",
  "academic_year": 4,
  "full_name": "Ahmed Ali",
  "email": "ahmed.ali@example.edu"
}
```

#### `PATCH /api/v1/students/me` — role `student`

Body (`StudentProfileUpdate`, only `faculty` and `academic_year` are editable;
extra fields such as `student_code` are rejected with `422`):

```json
{ "faculty": "Engineering", "academic_year": 3 }
```

Validation: `faculty` ≤ 100 chars (or `null`), `academic_year` 1–10 (or `null`).
Returns `200 OK` with the updated `StudentProfileResponse`.

#### `GET /api/v1/students/me/exams` — role `student`

Lists **published** exams in which the student is enrolled (`exam_enrollments`), joined
with exam/course metadata and an optional existing `exam_sessions` row. Draft and
cancelled exams, and exams without an enrollment, are excluded.

**Response `200 OK` — `StudentExamList`**

```json
{
  "items": [
    {
      "exam_id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
      "exam_code": "CS401-MID",
      "title": "CS401 Midterm",
      "course_id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
      "course_code": "CS-401",
      "course_name": "Algorithms",
      "status": "published",
      "scheduled_start_at": "2027-01-10T09:00:00Z",
      "scheduled_end_at": "2027-01-10T11:00:00Z",
      "published_at": "2027-01-02T10:00:00Z",
      "enrolled_at": "2027-01-02T10:00:00Z",
      "session_id": null,
      "session_status": null
    }
  ]
}
```

#### `GET /api/v1/students/{student_user_id}`

Scoped read (see permission matrix). Returns `200 OK` `StudentProfileResponse`, `403`
outside scope, `404` if the student profile does not exist.

---

### Courses

#### `POST /api/v1/courses` — role `instructor`

Body (`CourseCreate`, extra fields forbidden):

```json
{ "course_code": "CS-401", "name": "Algorithms", "department": "Computers and Data Science" }
```

Creates the course and automatically adds the creator to `course_instructors`.
`course_code` is globally unique (case-sensitive) — duplicate returns `409`.
**Response `201 Created`** — `CourseResponse`:

```json
{
  "id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
  "course_code": "CS-401",
  "name": "Algorithms",
  "department": "Computers and Data Science",
  "created_at": "2026-12-30T08:00:00Z",
  "updated_at": "2026-12-30T08:00:00Z"
}
```

#### `GET /api/v1/courses` — role `instructor` or `student`

Returns only courses the caller instructs (instructor) or is enrolled in (student),
ordered by `course_code`. **Response `200 OK`** — `{ "items": CourseResponse[] }`.

#### `GET /api/v1/courses/{course_id}` — course instructor or enrolled student

**Response `200 OK`** — `CourseResponse`; `403` outside scope, `404` unknown course.

#### `PATCH /api/v1/courses/{course_id}` — course instructor

Body (`CourseUpdate`, optional fields `course_code`, `name`, `department`, extra dropped/forbidden).
Duplicate `course_code` → `409`. **Response `200 OK`** — `CourseResponse`.

#### `GET /api/v1/courses/{course_id}/instructors` — course instructor or enrolled student

**Response `200 OK`** — `{ "items": InstructorResponse[] }` where `InstructorResponse`
is `{ "course_id", "instructor_user_id", "created_at" }`.

#### `POST /api/v1/courses/{course_id}/instructors` — course instructor

Body: `{ "instructor_user_id": "<uuid>" }`. Target must be an active user with the
`instructor` role (`400` otherwise); already assigned → `409`.
**Response `201 Created`** — `InstructorResponse`.

#### `DELETE /api/v1/courses/{course_id}/instructors/{instructor_user_id}` — course instructor

**Response `204 No Content`**. Removing the last remaining instructor is rejected with
`409` (`"Course must retain at least one instructor"`); missing assignment → `404`.

#### `POST /api/v1/courses/{course_id}/enrollments` — course instructor

Body: `{ "student_user_id": "<uuid>" }`. Target must be an active user with the
`student` role and an existing `students` profile (`400` otherwise); duplicate → `409`.
**Response `201 Created`** — `CourseEnrollmentResponse` (`course_id`, `student_user_id`,
`created_at`).

#### `DELETE /api/v1/courses/{course_id}/enrollments/{student_user_id}` — course instructor

**Response `204 No Content`**; missing enrollment → `404`. Does not cascade into
exam enrollment snapshots.

#### `GET /api/v1/courses/{course_id}/students` — course instructor

**Response `200 OK`** — `RosterList`:

```json
{
  "items": [
    {
      "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
      "student_code": "20210123",
      "full_name": "Ahmed Ali",
      "email": "ahmed.ali@example.edu",
      "faculty": "Computers and Data Science",
      "academic_year": 4,
      "enrolled_at": "2026-12-30T10:00:00Z"
    }
  ]
}
```

---

### Exams

#### `POST /api/v1/courses/{course_id}/exams` — course instructor

Body (`ExamCreate`, extra fields forbidden):

```json
{
  "exam_code": "CS401-MID",
  "title": "CS401 Midterm",
  "scheduled_start_at": "2027-01-10T09:00:00Z",
  "scheduled_end_at": "2027-01-10T11:00:00Z"
}
```

Datetimes must include a timezone; `scheduled_end_at` must be after `scheduled_start_at`
(`422` otherwise). `exam_code` is globally unique for now (Q15) — duplicate → `409`.
Created with `status: "draft"`, `published_at: null`, `created_by` = caller.
**Response `201 Created`** — `ExamResponse`:

```json
{
  "id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
  "course_id": "b1c2d3e4-f5a6-4b7c-8d9e-0f1a2b3c4d5e",
  "exam_code": "CS401-MID",
  "title": "CS401 Midterm",
  "status": "draft",
  "scheduled_start_at": "2027-01-10T09:00:00Z",
  "scheduled_end_at": "2027-01-10T11:00:00Z",
  "created_by": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "published_at": null,
  "created_at": "2026-12-30T08:00:00Z",
  "updated_at": "2026-12-30T08:00:00Z"
}
```

#### `GET /api/v1/courses/{course_id}/exams` — course instructor or enrolled student

Instructors of the course see all exams; enrolled students see only `published` exams.
Not enrolled/instructing → `403`. **Response `200 OK`** — `{ "items": ExamResponse[] }`.

#### `GET /api/v1/exams/{exam_id}` — course instructor, assigned proctor, or enrolled student (published only)

**Response `200 OK`** — `ExamResponse`; `403` outside scope, `404` unknown exam.

#### `PATCH /api/v1/exams/{exam_id}` — course instructor, draft only

Body (`ExamUpdate`): optional `exam_code`, `title`, `scheduled_start_at`,
`scheduled_end_at`. Non-draft → `409`; resulting end ≤ start → `422`; duplicate
code → `409`. **Response `200 OK`** — `ExamResponse`.

#### `POST /api/v1/exams/{exam_id}/publish` — course instructor

Publishing atomically locks the exam row, sets `status: "published"` and `published_at`,
and copies the current `course_enrollments` for the course into `exam_enrollments`
(`ON CONFLICT DO NOTHING`). Re-publishing a published exam is idempotent and does **not**
add students enrolled in the course after the first publish. Cancelled exams cannot be
published (`409`).

**Response `200 OK` — `ExamPublishResponse`**

```json
{ "exam": { "...": "ExamResponse" }, "enrolled_count": 2 }
```

#### `POST /api/v1/exams/{exam_id}/cancel` — course instructor

Sets `status: "cancelled"`. Idempotent? No — cancelling an already-cancelled exam
returns `409`. Cancelled exams cannot be edited or published (`409`) and are hidden
from students. **Response `200 OK`** — `ExamResponse`.

#### Proctor assignments

- `GET /api/v1/exams/{exam_id}/proctors` — course instructor or assigned proctor.
  **Response `200 OK`** — `{ "items": ProctorAssignmentResponse[] }` where
  `ProctorAssignmentResponse` is `{ exam_id, proctor_user_id, assigned_by, created_at }`.
- `POST /api/v1/exams/{exam_id}/proctors` — course instructor.
  Body: `{ "proctor_user_id": "<uuid>" }`. Target must be active with role `proctor`
  (`400` otherwise); duplicate → `409`; `assigned_by` = caller.
  **Response `201 Created`** — `ProctorAssignmentResponse`.
- `DELETE /api/v1/exams/{exam_id}/proctors/{proctor_user_id}` — course instructor.
  **Response `204 No Content`**; missing assignment → `404`.

#### Exam enrollments (snapshot edits before exam start)

- `POST /api/v1/exams/{exam_id}/enrollments` — course instructor.
  Body: `{ "student_user_id": "<uuid>" }`. Exam must be `published` (`409` otherwise);
  changes are rejected once `now >= scheduled_start_at` (BR-5, `409`); target must have
  active `student` role + profile and be enrolled in the exam's course (`400` otherwise);
  duplicate → `409`. **Response `201 Created`** — `ExamEnrollmentResponse`
  (`exam_id`, `student_user_id`, `created_at`).
- `DELETE /api/v1/exams/{exam_id}/enrollments/{student_user_id}` — course instructor.
  BR-5 window applies (`409` after start); missing → `404`; **Response `204 No Content`**.

#### `GET /api/v1/exams/{exam_id}/students` — course instructor or assigned proctor

**Response `200 OK`** — `RosterList` (same shape as course roster; `enrolled_at` is the
exam-enrollment snapshot timestamp).

---

### Face enrollment

#### `POST /api/v1/enrollment/face-reference` — role `student`

`multipart/form-data` with a single `file` part (JPEG, PNG, or WEBP; max
`FACE_MAX_UPLOAD_BYTES`, default 5 MB). Student must have a `students` profile
(`404` otherwise).

Pipeline:

1. Validate content type (`415`), size (`413`), and decodable image bytes (`400`).
2. Delegate embedding extraction to the decoupled `services/cv-identity` service over
   HTTP (`CV_IDENTITY_URL`, `CV_IDENTITY_TIMEOUT_SECONDS`). cv-identity validates the
   image and extracts exactly one face embedding; production uses InsightFace
   `buffalo_l` (`model_version: "insightface-buffalo_l-v1"`) via lazy optional imports,
   while local UI/CI may set `FACE_EMBEDDER=stub` (`"stub-deterministic-v1"`, **does
   not** detect faces and must not be used in production). The API never imports
   InsightFace/MediaPipe and does not contact cv-identity at process startup.
3. Encrypt the embedding at rest with Fernet using `FACE_EMBEDDING_KEY` and store it in
   `face_references` (`embedding_encrypted`, `model_version`, `is_active=true`).
   Raw images and live embeddings are never stored or logged. Any previous active
   reference for the student is deactivated (BR-14 partial unique active index).
4. Insert an `identity_verifications` row with `verification_type: "enrollment"`:
   - First enrollment: `status: "passed"`, `confidence_score: null`.
   - Subsequent enrollments: cosine similarity between the new and previous active
     embedding; clipped to `[0, 1]` and rounded to 4 decimals:
     `>= 0.60` → `passed`, `>= 0.45` → `needs_review`, `< 0.45` → `failed`.
     Unreadable/incomparable prior references also produce `needs_review` with null confidence.

**Response `201 Created` — `FaceReferenceResponse`**

```json
{
  "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
  "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "model_version": "insightface-buffalo_l-v1",
  "is_active": true,
  "created_at": "2026-12-30T09:00:00Z",
  "verification": {
    "id": "d1e2f3a4-b5c6-4d7e-8f90-1a2b3c4d5e6f",
    "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
    "face_reference_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
    "exam_session_id": null,
    "verification_type": "enrollment",
    "status": "passed",
    "confidence_score": null,
    "model_version": "insightface-buffalo_l-v1",
    "verified_at": "2026-12-30T09:00:00Z",
    "reviewed_by": null,
    "reviewed_at": null,
    "created_at": "2026-12-30T09:00:00Z"
  }
}
```

Errors: `401` unauthenticated; `403` non-student or `must_change_password=true`;
`404` missing student profile; `400` unreadable/unsupported image; `413` oversized;
`415` wrong content type; `422` no face or multiple faces detected; `503` cv-identity
unavailable/timeout or embedder dependencies unavailable; `500` invalid vector (details
not echoed).

---

### Exam sessions, liveness challenges & exam-entry verification (M2)

The pre-exam flow is: bootstrap/reuse the student's session for a published exam →
request a one-time randomized liveness challenge → browser runs MediaPipe Face
Landmarker locally (blink + head turn) and submits the final frame + proof → API
delegates validation/embedding to `services/cv-identity`, matches the embedding
against the active encrypted `face_references` vector, persists an `exam_entry`
`identity_verifications` row, and consumes the challenge. The web exam screen is
gated on a `passed` exam-entry verification for the session.

No raw frames, videos, live embeddings, or landmark streams are persisted or logged;
challenge rows contain no biometric payload.

#### `POST /api/v1/exams/{exam_id}/sessions` — role `student` (enrolled in the exam)

Creates or reuses the student's `exam_sessions` row for a `published` exam in which the
student has an `exam_enrollments` snapshot (`status: "waiting"` when created; existing
`waiting`/`in_progress` sessions are reused). One session per `(exam_id, student_user_id)`
(unique constraint).

**Response `200 OK` — `ExamSessionResponse`** (same shape as `ExamSession`):

```json
{
  "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "exam_id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
  "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "status": "waiting",
  "started_at": null,
  "ended_at": null,
  "created_at": "2026-12-31T12:00:00Z",
  "updated_at": "2026-12-31T12:00:00Z"
}
```

Errors: `401` unauthenticated; `403` non-student, `must_change_password=true`, or
student not enrolled in the exam; `404` unknown exam; `409` exam not `published`
(draft/cancelled) or existing session is `submitted`/`terminated`; `422` malformed UUID.

#### `POST /api/v1/sessions/{session_id}/liveness-challenges` — owning `student`

Issues a one-time randomized challenge bound to the session/student. The action
sequence is drawn randomly without replacement from
`{blink_twice, turn_head_left, turn_head_right}` (default 2 actions per challenge,
configurable via `LIVENESS_ACTION_COUNT`). Any previous unconsumed challenge for the
session is invalidated (`invalidated_at`). TTL defaults to 120 s
(`LIVENESS_CHALLENGE_TTL_SECONDS`).

**Response `201 Created` — `LivenessChallenge`**

```json
{
  "challenge_id": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d",
  "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "actions": ["blink_twice", "turn_head_right"],
  "issued_at": "2026-12-31T12:00:00Z",
  "expires_at": "2026-12-31T12:02:00Z",
  "ttl_seconds": 120
}
```

Errors: `401` unauthenticated; `403` non-student or session belongs to another student;
`404` unknown session; `409` session is `submitted`/`terminated`; `422` malformed UUID.

#### `POST /api/v1/sessions/{session_id}/identity-verification` — owning `student`

`multipart/form-data` fields:

| Field | Type | Description |
|---|---|---|
| `file` | file | Final frame JPEG/PNG/WEBP, ≤ `FACE_MAX_UPLOAD_BYTES` (5 MB), exactly one face |
| `challenge_id` | string (UUID) | Must match an unconsumed, unexpired challenge bound to this session |
| `proof` | string (JSON) | `LivenessProof`: `{ challenge_id, events: [{ action, started_at, completed_at }], fps, completed_at }`, timestamps ISO-8601 with timezone |

Pipeline:

1. Validate ownership, media type (`415`), size (`413`), image bytes (`400`), proof JSON
   schema (`422`), and that `proof.challenge_id == challenge_id` (`422`).
2. Lock the challenge row: unknown/foreign-session challenge → `404`; superseded or
   consumed → `409`; expired (`now >= expires_at`) → `410`. Rejected attempts do not
   consume the challenge (except expiry) and do not persist a verification or audit row;
   every persisted `identity_verifications` row below is paired with an `audit_logs`
   entry containing no biometric payloads.
3. Require an active `face_references` row for the student (`409` if none).
4. Call `cv-identity` (`POST {CV_IDENTITY_URL}/api/v1/liveness/verify`) with the frame,
   proof, expected actions, and challenge window. cv-identity validates proof
   order/timing/fps/min-duration, requires exactly one face, and extracts a 512-d
   embedding with `model_version`. Timeout/connection/5xx → `503`; invalid/no/multiple
   face → `400`/`422`. The challenge stays unconsumed on `503`/image error so the
   student can retry until expiry.
5. If liveness proof validation fails (`liveness_passed: false`), consume the challenge
   and persist `identity_verifications` with `verification_type: "exam_entry"`,
   `status: "failed"`, `confidence_score: null`, `model_version`, `exam_session_id`,
   and `face_reference_id` (active reference), then return `201` with that row.
6. Otherwise compare the embedding with the decrypted active reference (cosine, same
   thresholds as enrollment): `>= 0.60` → `passed`, `>= 0.45` → `needs_review`,
   `< 0.45` → `failed`; dimension mismatch/decryption failure → `needs_review` with
   null confidence. Clip similarity to `[0, 1]`, round to 4 decimals. Consume the
   challenge and insert the `exam_entry` verification row atomically.

**Response `201 Created` — `IdentityVerificationResponse`** (`verification_type:
"exam_entry"`, `exam_session_id` set, `face_reference_id` = active reference):

```json
{
  "id": "d1e2f3a4-b5c6-4d7e-8f90-1a2b3c4d5e6f",
  "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "face_reference_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
  "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "verification_type": "exam_entry",
  "status": "passed",
  "confidence_score": 0.9123,
  "model_version": "insightface-buffalo_l-v1",
  "verified_at": "2026-12-31T12:00:12Z",
  "reviewed_by": null,
  "reviewed_at": null,
  "created_at": "2026-12-31T12:00:12Z"
}
```

Errors: `401` unauthenticated; `403` non-student or session owned by another student;
`404` unknown session or challenge not bound to this session; `409` challenge
consumed/superseded or no active face reference; `410` challenge expired; `413`
oversized; `415` wrong content type; `422` malformed proof / mismatched challenge_id /
no face / multiple faces; `503` cv-identity unavailable.

#### `GET /api/v1/sessions/{session_id}/identity-verification` — owning `student`

Returns the latest verification row for the session and requested type, ordered by
`verified_at DESC, created_at DESC, id DESC` (used by the web client to restore state
after reload). Optional query parameter `verification_type` defaults to `exam_entry`
(unchanged v0.4.0 behavior); pass `verification_type=periodic` to restore the latest
in-exam periodic re-check.

**Response `200 OK` — `IdentityVerificationResponse`** (shape above). Errors: `401`
unauthenticated; `403` non-student or foreign session; `404` unknown session or no
verification recorded for the session/type yet; `422` invalid `verification_type`.

---

### Continuous re-verification & presence events (M3)

The in-exam flow is: a `waiting` session with a passed `exam_entry` verification is
started (`POST /sessions/{id}/start`) → during `in_progress` the browser runs a
throttled MediaPipe face-presence monitor (emits `face_absent` / `multiple_faces`
telemetry) and scheduled periodic re-verification prompts (upload one frame to
`POST /sessions/{id}/reverification`) → student submits (`POST /sessions/{id}/submit`).
Server state is authoritative; the web client restores session/verification state
after reload. No raw frames or embeddings are stored or logged in any M3 route.

#### `POST /api/v1/sessions/{session_id}/start` — owning `student`

Transitions a student-owned `waiting` session to `in_progress` and sets `started_at`.
Requires the exam to be `published` and the latest `exam_entry` verification for the
session (by `verified_at DESC, created_at DESC, id DESC`) to be `passed`.

**Response `200 OK` — `ExamSessionResponse`** with `status: "in_progress"` and
non-null `started_at`. Persists an `audit_logs` row (`action: "exam_session_started"`,
`entity_type: "exam_session"`, `details: {"previous_status": "waiting", "status": "in_progress"}`).

Errors: `401` unauthenticated; `403` non-student or foreign session; `404` unknown
session/exam; `409` wrong state (repeated start, `submitted`/`terminated`), exam not
`published`, or no/latest non-`passed` `exam_entry` verification; `422` malformed UUID.
Repeated/invalid transitions do not change `started_at` or write an audit row.

#### `POST /api/v1/sessions/{session_id}/submit` — owning `student`

Transitions a student-owned `in_progress` session to `submitted` and sets `ended_at`.

**Response `200 OK` — `ExamSessionResponse`** with `status: "submitted"` and non-null
`ended_at`. Persists an `audit_logs` row (`action: "exam_session_submitted"`,
`details: {"previous_status": "in_progress", "status": "submitted"}`).

Errors: `401` unauthenticated; `403` non-student or foreign session; `404` unknown
session; `409` wrong state (`waiting`, repeated submit, `terminated`); `422` malformed
UUID. Repeated/invalid transitions do not change `ended_at` or write an audit row.

#### `POST /api/v1/sessions/{session_id}/reverification` — owning `student`

`multipart/form-data` field `file`: one JPEG/PNG/WEBP frame ≤
`FACE_MAX_UPLOAD_BYTES` (5 MB), exactly one face. Allowed only while the session is
`in_progress`.

Pipeline:

1. Lock/validate the owning session (`404` unknown, `403` foreign, `409` not
   `in_progress` before any cv call).
2. Validate media type (`415`), size (`413`), and image bytes (`400`).
3. Enforce the server-side cooldown (`REVERIFICATION_COOLDOWN_SECONDS`, default 15 s)
   against the latest `periodic` row for the session: active cooldown → `409` with
   detail `"Re-verification cooldown active; retry after N seconds"` (no cv call, no
   row/audit persisted).
4. Require the active encrypted `face_references` row (`409` if none).
5. Delegate the embedding to `cv-identity` `POST /api/v1/embedding` (timeout
   `CV_IDENTITY_TIMEOUT_SECONDS`, default 10 s). `NoFaceDetectedError` /
   `MultipleFacesDetectedError` / generic embedder rejection → `422`; invalid image →
   `400`; unavailable/timeout/5xx/invalid vector → `503`. Rejected attempts leave no
   `identity_verifications`/audit row and do not consume cooldown.
6. Compare the returned embedding against the decrypted active reference using the
   shared thresholds: cosine `>= 0.60` → `passed`, `>= 0.45` → `needs_review`
   (`reason: "below_pass_threshold"`), `< 0.45` → `failed`
   (`reason: "below_review_threshold"`); `reference.model_version` mismatch →
   `needs_review` (`reason: "model_version_mismatch"`, null confidence); corrupt/
   undecryptable reference or dimension mismatch → `needs_review`
   (`reason: "reference_incomparable"`, null confidence). Similarity is clipped to
   `[0, 1]` and rounded to 4 decimals.
7. Persist an `identity_verifications` row with `verification_type: "periodic"`,
   `status`, `confidence_score`, `model_version`, `exam_session_id`, and
   `face_reference_id`, plus a paired `audit_logs` row (`entity_type:
   "identity_verification"`, `action: "identity_verification_<status>"`, `details:
   {verification_type: "periodic", exam_session_id, reason}`). No frame or embedding
   is persisted or logged.

**Response `201 Created` — `IdentityVerificationResponse`** (`verification_type:
"periodic"`).

Errors: `401` unauthenticated; `403` non-student or foreign session; `404` unknown
session; `409` session not `in_progress`, cooldown active, or no active face
reference; `400`/`413`/`415` bad image upload; `422` no face / multiple faces /
embedder rejection; `503` cv-identity unavailable/timeout/invalid embedding.

#### `POST /api/v1/sessions/{session_id}/presence-events` — owning `student`

JSON body `PresenceEventRequest`:

```json
{
  "event_type": "face_absent",
  "occurred_at": "2027-01-01T12:05:10Z",
  "idempotency_key": "presence-3fa85f64-face_absent-1767269110"
}
```

`event_type` is `face_absent` or `multiple_faces` only (no `face_present` heartbeat
in M3). `occurred_at` must include a timezone; `idempotency_key` is 1–100 non-blank
characters. Extra fields (e.g. images, embeddings) are rejected `422`. The session
must be `in_progress`.

- New event: rate-limited to `PRESENCE_EVENT_RATE_LIMIT_PER_MINUTE` (default 30)
  client events per session in a rolling 60 s window → `429` when exceeded. Persists
  into the existing `ai_events` table with `source: "client"`, `confidence_score:
  null`, `model_version: null`, `occurred_at`, `received_at`; returns `201`.
- Duplicate `idempotency_key`: if the existing row belongs to the same session and
  has the same `event_type` + `occurred_at` (exact timestamp equality), returns the
  existing row with `200` (checked before rate limiting, so client retries are always
  safe). Same key claimed by another session, or same key with a different
  `event_type`/`occurred_at` → `409`.
- Presence events are telemetry: no audit row is written and no frames/embeddings are
  accepted or stored.

**Response `201 Created` (or `200 OK` duplicate) — `PresenceEventResponse`**:

```json
{
  "id": "e1f2a3b4-c5d6-4e7f-8a9b-0c1d2e3f4a5b",
  "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "source": "client",
  "event_type": "face_absent",
  "confidence_score": null,
  "model_version": null,
  "occurred_at": "2027-01-01T12:05:10Z",
  "received_at": "2027-01-01T12:05:11Z",
  "idempotency_key": "presence-3fa85f64-face_absent-1767269110"
}
```

Errors: `401` unauthenticated; `403` non-student or foreign session; `404` unknown
session; `409` session not `in_progress` or idempotency-key conflict; `422` malformed
payload/extra fields; `429` rate limit exceeded.

---

## 3. Not yet implemented (M4+)

M4 and later add client-side/AI detection fusion (phone/person/head-turn/etc.),
connections, recordings, violations/flags/review, risk scoring, notifications,
reports/analytics, etc. Proctoring and violation-review routes are **not** part of
v0.5.0. Any new endpoint must:

1. be implemented under `services/api/routers/` with Pydantic schemas in `services/api/schemas/`;
2. be added to this document and `packages/shared/` in the same PR;
3. be JWT/RBAC-protected unless explicitly listed in the public allowlist above.

---

## 4. Canonical enums (contract v0.5.0)

Values mirror `services/api/models/enums.py` and `packages/shared/violation.py`
(parity checked by `packages/shared/check_enums.py`).

| Enum | Values |
|---|---|
| `UserRole` | `student`, `instructor`, `proctor` |
| `SessionStatus` | `waiting`, `in_progress`, `submitted`, `terminated` |
| `ConnectionEventType` | `network_loss`, `client_closed` |
| `ViolationType` (legacy classification) | `phone`, `person`, `face_loss`, `head_turn`, `voice`, `noise`, `screen_leave` |
| `ExamStatus` | `draft`, `published`, `cancelled` |
| `AiEventSource` | `vision`, `audio`, `client` |
| `AiEventType` | `phone_detected`, `multiple_faces`, `face_absent`, `head_turn`, `voice_detected`, `tab_switch` |
| `ViolationStatus` | `suspected`, `confirmed`, `dismissed` |
| `NotificationType` | `exam_upcoming`, `violation_detected`, `exam_published`, `general` |
| `RiskBand` | `normal`, `review`, `high` |
| `VerificationType` | `enrollment`, `exam_entry`, `periodic` |
| `VerificationStatus` | `passed`, `failed`, `needs_review` |
| `LivenessAction` | `blink_twice`, `turn_head_left`, `turn_head_right` |
| `PresenceEventType` | `face_absent`, `multiple_faces` |

---

## 5. Canonical domain types (schema v0.1)

These mirror the SQLAlchemy models and `packages/shared/types/*.ts`. They are the
JSON shapes the API returns; list endpoints wrap items as `{ "items": [...] }`.

### Auth types

- `LoginRequest`: `{ identifier: string; password: string }`
- `AuthTokens`: `{ access_token: string; refresh_token: string; token_type: "bearer"; expires_in: number }`
- `UserResponse` / `User` (with roles): `User` fields above plus `roles: UserRole[]`
- `LoginResponse` / `RefreshResponse`: `AuthTokens & { must_change_password: boolean; user: UserResponse }`
- `ChangePasswordRequest`: `{ current_password: string; new_password: string }`
- `ChangePasswordResponse`: `{ message: string; must_change_password: boolean }`
- `MessageResponse`: `{ message: string }`

### Student / enrollment types

- `StudentProfileResponse`: `{ user_id, student_code, faculty, academic_year, full_name, email }`
- `StudentProfileUpdate`: `{ faculty?: string | null; academic_year?: number | null }`
- `StudentExamItem` / `StudentExamList`: fields in §2 (student exams)
- `RosterStudent` / `RosterList`: fields in §2 (course/exam roster)
- `IdentityVerification`:

```json
{
  "id": "d1e2f3a4-b5c6-4d7e-8f90-1a2b3c4d5e6f",
  "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "face_reference_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
  "exam_session_id": null,
  "verification_type": "enrollment",
  "status": "passed",
  "confidence_score": null,
  "model_version": "insightface-buffalo_l-v1",
  "verified_at": "2026-12-30T09:00:00Z",
  "reviewed_by": null,
  "reviewed_at": null,
  "created_at": "2026-12-30T09:00:00Z"
}
```

- `FaceReferenceResponse`: `{ id, student_user_id, model_version, is_active, created_at, verification: IdentityVerification }`
  (the encrypted embedding is never returned).

### Liveness / exam-entry types (M2)

- `ExamSessionResponse`: `{ id, exam_id, student_user_id, status, started_at, ended_at, created_at, updated_at }`
  (same shape as `ExamSession`; `status: "waiting"` on bootstrap)
- `LivenessAction`: `"blink_twice" | "turn_head_left" | "turn_head_right"`
- `LivenessEvent`: `{ action: LivenessAction; started_at: string; completed_at: string }`
- `LivenessProof`: `{ challenge_id: string; events: LivenessEvent[]; fps: number; completed_at: string }`
- `LivenessChallenge`: `{ challenge_id, exam_session_id, actions: LivenessAction[], issued_at, expires_at, ttl_seconds }`
- `LivenessChallengeResponse` (API schema) mirrors `LivenessChallenge`
- `IdentityVerification` / `IdentityVerificationResponse`: unchanged shape; exam-entry
  rows use `verification_type: "exam_entry"` and set `exam_session_id` + `face_reference_id`;
  M3 periodic rows use `verification_type: "periodic"` and set `exam_session_id` +
  `face_reference_id`

### Continuous re-verification / presence types (M3)

- `PresenceEventType`: `"face_absent" | "multiple_faces"`
- `PresenceEventRequest`: `{ event_type: PresenceEventType; occurred_at: string; idempotency_key: string }`
- `PresenceEventResponse`: `{ id, exam_session_id, source: "client", event_type: PresenceEventType, confidence_score: null, model_version: null, occurred_at, received_at, idempotency_key }`
- `ExamSessionResponse` is reused by `POST /sessions/{id}/start` and
  `POST /sessions/{id}/submit` (`started_at`/`ended_at` set on the respective transitions).
- Session lifecycle / periodic re-verification / presence-event audit rows carry only
  metadata (previous/current status, verification type, session ID, reason, timestamps).

### Course / exam types

- `Course`: `{ id, course_code, name, department, created_at, updated_at }`
- `CourseCreate`: `{ course_code, name, department }`; `CourseUpdate`: optional subset
- `InstructorResponse`: `{ course_id, instructor_user_id, created_at }`
- `CourseEnrollmentResponse`: `{ course_id, student_user_id, created_at }`
- `Exam`: `{ id, course_id, exam_code, title, status, scheduled_start_at, scheduled_end_at, created_by, published_at, created_at, updated_at }`
- `ExamCreate`: `{ exam_code, title, scheduled_start_at, scheduled_end_at }`; `ExamUpdate`: optional subset
- `ExamPublishResponse`: `{ exam: Exam, enrolled_count: number }`
- `ExamEnrollmentResponse`: `{ exam_id, student_user_id, created_at }`
- `ProctorAssignmentResponse`: `{ exam_id, proctor_user_id, assigned_by, created_at }`

### Legacy (M0-frozen, unchanged) types

#### `ExamSession` (`exam_sessions`)

```json
{
  "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "exam_id": "9b2d0c4e-2f6a-4e8b-8d1c-7a3b5c6d7e8f",
  "student_user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "status": "in_progress",
  "started_at": "2026-12-30T09:00:00Z",
  "ended_at": null,
  "created_at": "2026-12-30T08:55:00Z",
  "updated_at": "2026-12-30T09:00:00Z"
}
```

#### `AiEvent` (`ai_events`)

```json
{
  "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
  "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "source": "vision",
  "event_type": "phone_detected",
  "confidence_score": 0.92,
  "model_version": "yolo11n-v1",
  "occurred_at": "2026-12-30T09:15:32Z",
  "received_at": "2026-12-30T09:15:33Z",
  "idempotency_key": "sess-3fa8-frame-0450-phone"
}
```

#### `Violation` (`violations`)

```json
{
  "id": "a1b2c3d4-5678-9abc-def0-1234567890ab",
  "exam_session_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "suspected",
  "is_flagged": false,
  "flagged_by": null,
  "flagged_at": null,
  "reviewed_by": null,
  "reviewed_at": null,
  "created_at": "2026-12-30T09:35:35Z",
  "updated_at": "2026-12-30T09:35:35Z"
}
```

A violation links to the AI events that formed it through `violation_events`
(`violation_id`, `ai_event_id`). Review/flag pairs are written together (BR-10/BR-11,
enforced by DB CHECK constraints as of M1). `confidence_score` is `0..1` (BR-13).

### Schema tables (25 migrated in M3)

M0's 22 tables plus `face_references` and `identity_verifications` (migration
`f3a1b2c4d5e6`, which also adds BR-10/BR-11 CHECK constraints and BR-15 append-only
triggers/privilege revokes on `audit_logs`), plus `liveness_challenges` (migration
`a7c4e9b1d2f3`: one-time challenge bound to student + exam session, action sequence
array, issued/expires/consumed/invalidated timestamps; no biometric payload columns),
plus migration `b3e7c1a4d9f2` (M3: adds `periodic` to the `verification_type` enum only —
no new tables/columns; periodic rows reuse `identity_verifications` with
`exam_session_id`/`face_reference_id`; presence events reuse `ai_events` with
`source=client` and existing unique `idempotency_key`).

`users`, `user_roles`, `refresh_tokens`, `students`, `courses`,
`course_enrollments`, `course_instructors`, `exams`, `exam_enrollments`,
`proctor_assignments`, `exam_sessions`, `connection_events`, `recordings`,
`ai_events`, `violations`, `violation_events`, `violation_clips`,
`risk_weights`, `risk_snapshots`, `incident_reports`, `notifications`,
`audit_logs`, `face_references`, `identity_verifications`, `liveness_challenges`.

---

## 6. OpenAPI snippet

The full generated schema is available via
`services/api/.venv/bin/python packages/shared/export_openapi.py` (requires
`DATABASE_URL`, `JWT_SECRET`, and `FACE_EMBEDDING_KEY`). Required security scheme:

```yaml
openapi: 3.1.0
info:
  title: Exam Integrity System API
  version: 0.5.0
paths:
  /api/v1/health:
    get:
      summary: Health check (public)
      security: []
      responses:
        "200":
          description: API and database health status
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"
  /health:
    get:
      summary: Redirect to /api/v1/health
      security: []
      responses:
        "307":
          description: Temporary redirect to /api/v1/health
components:
  securitySchemes:
    HTTPBearer:
      type: http
      scheme: bearer
  schemas:
    HealthResponse:
      type: object
      required: [status, database]
      properties:
        status:
          type: string
          enum: [ok, degraded]
        database:
          type: string
```

Every other `/api/v1/*` operation in the generated OpenAPI document declares
`security: [{ HTTPBearer: [] }]`. Automated contract tests assert:
version `0.5.0`, unchanged health shape, bearer security on every non-allowlisted
route, and `401` for unauthenticated requests to every protected route.

---

## 7. Version history

| Version | Date | Change |
|---|---|---|
| v0.1.0 | 2026-09 | Initial M0 freeze — legacy `students`/`sessions`/`violations` schema (later replaced) |
| v0.2.0 | 2026-12-30 | Re-frozen at M0 close against `docs/database_design.md` v0.1 and the 22 migrated tables; health endpoint documented with `database` field; withdrawn unimplemented legacy session/violation endpoints |
| v0.3.0 | 2026-12-30 | M1: auth (login/refresh/logout/me/change-password, JWT + rotating refresh tokens, forced password change), RBAC matrix, students, courses, exams/proctors/publish snapshot, face enrollment endpoint, `VerificationType`/`VerificationStatus` enums, 24 tables/migration `f3a1b2c4d5e6`; health contract unchanged |
| v0.4.0 | 2026-12-31 | M2: exam session bootstrap (`POST /exams/{id}/sessions`), one-time randomized liveness challenges (`POST /sessions/{id}/liveness-challenges`, `liveness_challenges` table/migration `a7c4e9b1d2f3`), exam-entry identity verification (`POST`/`GET /sessions/{id}/identity-verification`), `LivenessAction` enum + liveness proof/challenge types, enrollment embedding delegated to `cv-identity`, 25 tables; existing v0.3.0 shapes preserved (additive only) |
| v0.5.0 | 2027-01-01 | M3: session lifecycle (`POST /sessions/{id}/start`, `POST /sessions/{id}/submit` with `exam_session_started`/`exam_session_submitted` audits), periodic in-exam identity re-verification (`POST /sessions/{id}/reverification`, `verification_type=periodic` enum migration `b3e7c1a4d9f2`, server cooldown), face-presence/dropout ingestion (`POST /sessions/{id}/presence-events` into `ai_events`, `PresenceEventType`, idempotent dedupe, rate limit), optional `verification_type` query on `GET /sessions/{id}/identity-verification`, cv-identity `/api/v1/embedding` reuse documented; 25 tables, 14 shared enums; existing v0.4.0 shapes preserved (additive only) |
