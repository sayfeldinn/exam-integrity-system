# API Contract

**Version:** v0.4.0 — M2 Liveness Detection (2026-12-31; frozen at M2 close)

> **Source of truth for types:** `packages/shared/` (TypeScript + Python enums).
> **Source of truth for the database schema:** `docs/database_design.md` (v0.1) and the
> SQLAlchemy models in `services/api/models/` (Alembic head `a7c4e9b1d2f3`, 25 tables).
> Changes to this contract must update `packages/shared/` first, then `docs/API_CONTRACT.md`.
> Canonical OpenAPI export: `python packages/shared/export_openapi.py`.

- **Base URL (local):** `http://localhost:8000` (browser-side `VITE_API_URL`)
- **Prefix:** `/api/v1`
- **Content type:** `application/json` (UTF-8), except face-enrollment upload and exam-entry identity-verification upload (`multipart/form-data`)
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
| `409 Conflict` | Uniqueness or state conflict (duplicate course/exam code, duplicate enrollment/instructor/proctor, last instructor removal, non-draft exam edit, cancelled exam publish/cancel, exam already started enrollment change (BR-5), exam not published for session bootstrap, session closed, liveness challenge consumed/superseded, no active face reference) |
| `410 Gone` | Liveness challenge expired (`"Liveness challenge expired; request a new challenge"`) |
| `413 Content Too Large` | Face image exceeds `FACE_MAX_UPLOAD_BYTES` (default 5 MB) |
| `415 Unsupported Media Type` | Face upload is not JPEG/PNG/WEBP content type |
| `422 Unprocessable Entity` | Request validation failure, end-before-start schedule, face count != 1, malformed/mismatched liveness proof, password policy failure, unknown profile fields |
| `503 Service Unavailable` | `cv-identity` service unavailable/timeout, or its optional InsightFace embedder dependencies are unavailable |

---

## 2. Implemented endpoints (M0 + M1 + M2)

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

Returns the latest `exam_entry` verification row for the session, ordered by
`verified_at DESC, created_at DESC` (used by the web client to restore state after
reload).

**Response `200 OK` — `IdentityVerificationResponse`** (shape above). Errors: `401`
unauthenticated; `403` non-student or foreign session; `404` unknown session or no
verification recorded for the session yet.

---

## 3. Not yet implemented (M3+)

M3 and later add continuous re-verification during an active session, connections,
recordings, AI event ingestion, violations/flags/review, risk scoring, notifications,
reports/analytics, etc. Proctoring and violation-review routes are **not** part of
v0.4.0. Any new endpoint must:

1. be implemented under `services/api/routers/` with Pydantic schemas in `services/api/schemas/`;
2. be added to this document and `packages/shared/` in the same PR;
3. be JWT/RBAC-protected unless explicitly listed in the public allowlist above.

---

## 4. Canonical enums (contract v0.4.0)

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
| `VerificationType` | `enrollment`, `exam_entry` |
| `VerificationStatus` | `passed`, `failed`, `needs_review` |
| `LivenessAction` | `blink_twice`, `turn_head_left`, `turn_head_right` |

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
  rows use `verification_type: "exam_entry"` and set `exam_session_id` + `face_reference_id`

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

### Schema tables (25 migrated in M2)

M0's 22 tables plus `face_references` and `identity_verifications` (migration
`f3a1b2c4d5e6`, which also adds BR-10/BR-11 CHECK constraints and BR-15 append-only
triggers/privilege revokes on `audit_logs`), plus `liveness_challenges` (migration
`a7c4e9b1d2f3`: one-time challenge bound to student + exam session, action sequence
array, issued/expires/consumed/invalidated timestamps; no biometric payload columns).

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
  version: 0.4.0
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
version `0.4.0`, unchanged health shape, bearer security on every non-allowlisted
route, and `401` for unauthenticated requests to every protected route.

---

## 7. Version history

| Version | Date | Change |
|---|---|---|
| v0.1.0 | 2026-09 | Initial M0 freeze — legacy `students`/`sessions`/`violations` schema (later replaced) |
| v0.2.0 | 2026-12-30 | Re-frozen at M0 close against `docs/database_design.md` v0.1 and the 22 migrated tables; health endpoint documented with `database` field; withdrawn unimplemented legacy session/violation endpoints |
| v0.3.0 | 2026-12-30 | M1: auth (login/refresh/logout/me/change-password, JWT + rotating refresh tokens, forced password change), RBAC matrix, students, courses, exams/proctors/publish snapshot, face enrollment endpoint, `VerificationType`/`VerificationStatus` enums, 24 tables/migration `f3a1b2c4d5e6`; health contract unchanged |
| v0.4.0 | 2026-12-31 | M2: exam session bootstrap (`POST /exams/{id}/sessions`), one-time randomized liveness challenges (`POST /sessions/{id}/liveness-challenges`, `liveness_challenges` table/migration `a7c4e9b1d2f3`), exam-entry identity verification (`POST`/`GET /sessions/{id}/identity-verification`), `LivenessAction` enum + liveness proof/challenge types, enrollment embedding delegated to `cv-identity`, 25 tables; existing v0.3.0 shapes preserved (additive only) |
