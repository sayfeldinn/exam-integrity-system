# AI-Based Online Exam Integrity System: Database Requirements and Design Document

**Version:** 0.1 (rev 5 — M3 continuous re-verification)
**Scope:** Database layer only (PostgreSQL): entities, attributes, relationships, decisions, problems, and open questions.
**Status:** Implemented through M3 — 25 domain tables + `alembic_version`, 14 migrations, Alembic head `b3e7c1a4d9f2` (SQLAlchemy models + Alembic migrations in `services/api`; original draft in dbdiagram.io).

---

## 1. Purpose

This document records the database design for the AI-Based Online Exam Integrity System. It explains:

- What the system must store and why.
- Which entities exist, what each one represents, and how they relate.
- The reasoning behind key design choices, including relationship cardinalities.
- Problems encountered during design and how they were resolved.
- Decisions still pending.

It is the reference for the backend team (Moatasem, Refaat) and for the supervisor review.

---

## 2. System Overview

The system monitors online exams. Its main parts are:

- **Student Web App:** takes exams after identity verification.
- **Proctor Dashboard and Mobile App:** monitors live sessions, reviews AI alerts, and generates incident reports.
- **Instructor interface:** creates and manages exams for courses they teach.
- **AI service:** detects faces, phones, multiple people, head turns, voices, and similar events. It reports detections to the backend and never writes to the database directly.
- **Backend API (FastAPI):** validates data, applies business rules, enforces authorization, persists records, and serves the frontends.

**Core principle:** an AI detection is not a cheating verdict. The system keeps three separate concepts:

| Concept | Meaning | Table |
|---|---|---|
| AI detection | Raw event reported by the AI or client | `ai_events` |
| Suspected violation | A detection (or group) that crossed a rule threshold | `violations` (status `suspected`) |
| Reviewed violation | A proctor confirmed or dismissed it | `violations` (status `confirmed` or `dismissed`) |

---

## 3. Actors and Roles

| Role | Description | Stored as |
|---|---|---|
| Student | Takes exams, completes identity verification | `user_roles.role = 'student'` plus a `students` row |
| Instructor | Creates exams for courses they teach | `user_roles.role = 'instructor'` |
| Proctor | Monitors and reviews exams assigned to them | `user_roles.role = 'proctor'` |
| Admin | Deferred. Not in the first version. | Not implemented yet |

**Multiple roles:** one user can hold several roles (example: an instructor who also proctors). Roles are stored in `user_roles`, one row per role, and each role can be granted or revoked independently.

### 3.1 Permission Matrix (Proposed)

Status: **proposed, not yet approved by the team.** Rows that depend on an open question point to it (Q11, Q12, Q16).

Rules that apply to every row:

- **A role alone is not enough.** Each check also needs a resource-level rule: a proctor acts only on exams in `proctor_assignments`, an instructor acts only on courses in `course_instructors`, and a student acts only on their own enrollments, sessions, and results.
- **Enforced in the service layer**, not only hidden in the UI.
- **Deny by default.** Any action not listed here is not allowed.
- **Roles are granted by seed script** until the admin role exists (Q12). No user can grant a role to themselves.

| Action | Student | Instructor | Proctor |
|---|---|---|---|
| Take an exam (enrolled, identity verified, before the start time) | Yes (own session only) | No | No |
| View own exam result or risk score | Pending Q11 | No | No |
| Create and edit exams | No | Yes (own courses) | No |
| Import the student list (CSV) for a course | No | Yes (own courses) | No |
| Watch live sessions and AI detections | No | Yes (own courses) | Yes (assigned exams) |
| Review a violation (confirm, dismiss, flag) | No | Yes (own courses; see Q16) | Yes (assigned exams) |
| View a recording | No | Yes (own courses) | Yes (assigned exams) |
| Generate a report | No | Yes (own courses) | Yes (assigned exams) |
| View another student's data | No | Own courses only | Assigned exams only |
| Grant or revoke a role | No | No | No (seed script only) |

---

## 4. Functional Requirements (Summary)

### 4.1 Accounts and Authentication
- Students log in with Student ID or email, plus password.
- Instructors and proctors log in with email and password.
- Users are soft-deleted (`is_active = false`). No hard deletes.
- Deactivated users cannot log in, and their existing tokens are rejected.

### 4.2 Identity Verification
- At enrollment, the student verifies identity with Student ID and face.
- Before each exam entry, the system performs a live face check against the reference.
- On possible mismatch or low confidence, the case goes to manual review. The system never concludes impersonation automatically.
- Biometric data is stored as an encrypted embedding, not as a photo. Live embeddings are not stored.

### 4.3 Courses and Exams
- Courses have one or more instructors and many enrolled students.
- Instructors create exams for their courses with a scheduled start and end time.
- Exams are published explicitly. Publishing copies the course's student list into the exam.
- Students cannot be added to an exam after it starts.
- Exam end time is fixed for all students. A late student ends at the same scheduled end time.

### 4.4 Exam Sessions
- Each student has at most one session per exam.
- Sessions track start and end time and status (`waiting`, `in_progress`, `submitted`, `terminated`).
- Connection drops are recorded as events inside the session. The session continues if the student reconnects in time.

### 4.5 AI Detections and Violations
- Every AI or client detection is stored as an `ai_event`, with source, type, confidence, and timestamp.
- Duplicate events from retries are rejected via an idempotency key.
- A violation is created automatically when detections cross a rule. It starts as `suspected`.
- Proctors review violations: `confirmed` or `dismissed`. They can also set a separate Flag marker.

### 4.6 Risk Score
- Each session has a risk score from 0 to 100, shown live on the Dashboard.
- The score is calculated from violations using weights stored in the database.
- `suspected` and `confirmed` count toward the score. `dismissed` does not.
- Bands: Normal, Review, High. Threshold values are pending supervisor approval.

### 4.7 Recordings
- Each exam session is recorded in full and stored in object storage. The database holds only metadata.
- Short clips around each violation are cut from the full recording.
- Recordings are kept for 90 days by default. The value is configurable in code.
- After retention ends, the file is deleted but the metadata stays.
- Access: assigned proctors and instructors of the course only. Every view or download is logged.

### 4.8 Reports
- An incident report is generated for a session and frozen at generation time.
- Reports reference a risk snapshot and store the timeline as JSON.

### 4.9 Notifications, Audit, and Access Control
- Notifications are delivered in-app (exam upcoming, violation detected, exam published, general).
- Important actions are written to `audit_logs`: role grants, violation reviews, recording views and downloads, report exports.
- Proctors see only exams they are assigned to.
- Instructors see exams for courses they teach.

---

## 5. Business Rules

| # | Rule | Enforced by |
|---|---|---|
| BR-1 | A user can hold multiple roles | Schema (`user_roles`) |
| BR-2 | A student has exactly one `students` row, and only users with the `student` role have one | Service layer |
| BR-3 | A proctor assigned to an exam must have the `proctor` role | Service layer |
| BR-4 | An instructor linked to a course must have the `instructor` role | Service layer |
| BR-5 | A student enrolls in an exam only before its scheduled start | Service layer |
| BR-6 | Exam end time is fixed; late entry does not extend it | Service layer and config |
| BR-7 | One session per student per exam | Unique index |
| BR-8 | A violation must link to at least one AI event | Service layer |
| BR-9 | All events in a violation belong to the violation's session | Service layer or trigger |
| BR-10 | `reviewed_by` and `reviewed_at` are set together | CHECK constraint (migration) |
| BR-11 | `flagged_by` and `flagged_at` are set together, with `is_flagged = true` | CHECK constraint (migration) |
| BR-12 | `scheduled_end_at > scheduled_start_at` | CHECK constraint (migration) |
| BR-13 | Confidence scores are between 0 and 1 | CHECK constraint (migration) |
| BR-14 | Only one active face reference per student | Partial unique index (migration) |
| BR-15 | Audit logs are append-only | Database privileges (migration) |
| BR-16 | Recording access is restricted to assigned proctors and course instructors | Service layer and audit |
| BR-17 | A liveness challenge is bound to one student + exam session, is one-time (consumed or invalidated), and expires (`expires_at > issued_at`); only the latest unconsumed challenge is valid | Service layer + CHECK constraint (M2) |

---

## 6. Entity Catalog

| # | Entity | Purpose | Module |
|---|---|---|---|
| 1 | `users` | Login account for every person | Accounts |
| 2 | `user_roles` | Roles granted to each user | Accounts |
| 3 | `refresh_tokens` | Hashed refresh tokens for JWT sessions | Accounts |
| 4 | `students` | Student-specific data | Accounts |
| 5 | `face_references` | Encrypted reference face embedding per student | Identity |
| 6 | `identity_verifications` | Result of each identity check | Identity |
| 7 | `courses` | Academic course | Academics |
| 8 | `course_enrollments` | Students registered in a course | Academics |
| 9 | `course_instructors` | Instructors teaching a course | Academics |
| 10 | `exams` | Exam scheduled for a course | Exams |
| 11 | `exam_enrollments` | Snapshot of students allowed into an exam | Exams |
| 12 | `proctor_assignments` | Proctors assigned to an exam | Exams |
| 13 | `exam_sessions` | One student's attempt at one exam | Sessions |
| 14 | `connection_events` | Network or client disconnections within a session | Sessions |
| 15 | `recordings` | Metadata for a full session recording | Recordings |
| 16 | `ai_events` | Raw detections from AI or client | Detection |
| 17 | `violations` | Suspected or reviewed violations | Detection |
| 18 | `violation_events` | Links violations to the AI events that formed them | Detection |
| 19 | `violation_clips` | Short video clips around a violation | Recordings |
| 20 | `risk_weights` | Versioned weights per event type | Risk |
| 21 | `risk_snapshots` | Frozen risk score at report time | Risk |
| 22 | `incident_reports` | Frozen incident report | Reports |
| 23 | `notifications` | In-app messages to users | Notifications |
| 24 | `audit_logs` | Append-only record of sensitive actions | Security |
| 25 | `liveness_challenges` | One-time randomized liveness challenge bound to a student exam session (M2) | Identity |

---

## 7. Attribute Definitions

Notation: **PK** primary key, **FK** foreign key, **NN** not null, **U** unique.

### 7.1 Accounts

**`users`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| full_name | varchar(120) | NN | Display name |
| email | varchar(255) | NN | U, login identifier, case-insensitive in migration |
| password_hash | varchar(255) | NN | bcrypt or argon2 |
| is_active | boolean | NN | Default true. False blocks login, keeps history |
| must_change_password | boolean | NN | Default false. Set to true for imported accounts with a temporary password. Cleared when the user changes the password |
| last_login_at | timestamptz | | |
| created_at | timestamptz | NN | Default now() |
| updated_at | timestamptz | NN | Default now() |

**`user_roles`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| user_id | uuid | NN | PK part, FK users.id |
| role | user_role enum | NN | PK part: student, instructor, proctor |
| granted_by | uuid | | FK users.id. Null for seed data |
| created_at | timestamptz | NN | When granted |

**`refresh_tokens`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| user_id | uuid | NN | FK users.id |
| token_hash | varchar(64) | NN | U, SHA-256 of the token. Raw token never stored |
| expires_at | timestamptz | NN | |
| revoked_at | timestamptz | | Set on logout or account deactivation |
| created_at | timestamptz | NN | |

**`students`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| user_id | uuid | NN | PK, FK users.id (1:1) |
| student_code | varchar(20) | NN | U, the Student ID used at login |
| faculty | varchar(100) | | Shown on reports |
| academic_year | smallint | | e.g., 3 for third year |

GPA is excluded on purpose. It changes over time, so reports store the value at generation, not a live read.

### 7.2 Identity

**`face_references`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| student_user_id | uuid | NN | FK students.user_id |
| embedding_encrypted | bytea | NN | Encrypted at application level |
| model_version | varchar(50) | NN | Model that produced the embedding. Embeddings from different models are not comparable |
| is_active | boolean | NN | Default true. Only one active per student (BR-14) |
| created_at | timestamptz | NN | |

**`identity_verifications`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| student_user_id | uuid | NN | FK students.user_id |
| face_reference_id | uuid | | FK face_references.id. Null for enrollment without a reference yet |
| exam_session_id | uuid | | FK exam_sessions.id. Null for enrollment checks |
| verification_type | enum | NN | enrollment, exam_entry, periodic (M3, migration `b3e7c1a4d9f2`) |
| status | enum | NN | passed, failed, needs_review |
| confidence_score | numeric(5,4) | | 0 to 1 (BR-13) |
| model_version | varchar(50) | | Model that ran this comparison |
| verified_at | timestamptz | NN | |
| reviewed_by | uuid | | FK users.id, manual reviewer |
| reviewed_at | timestamptz | | Set with reviewed_by |
| created_at | timestamptz | NN | |

The live embedding is **not stored**. Only the result and confidence are stored.
M3 adds `periodic` to the `verification_type` enum (migration `b3e7c1a4d9f2`, additive,
no new tables/columns): in-exam re-checks insert rows with `verification_type =
periodic`, `exam_session_id`, and the active `face_reference_id`; the exam-entry gate
continues to read only the latest `exam_entry` row. Rejected attempts (validation,
cooldown, `cv-identity` unavailable) insert no row; every persisted row is paired with
an `audit_logs` entry holding metadata only (verification type, session ID, reason).

**`liveness_challenges`** (added in M2, migration `a7c4e9b1d2f3`)

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK (`challenge_id` in API) |
| exam_session_id | uuid | NN | FK exam_sessions.id (ON DELETE CASCADE), indexed |
| student_user_id | uuid | NN | FK students.user_id (ON DELETE CASCADE), indexed; owner for scoping/audit |
| actions | varchar(32)[] | NN | Ordered randomized action sequence (`blink_twice`, `turn_head_left`, `turn_head_right`); 1–5 actions (CHECK) |
| issued_at | timestamptz | NN | Default now() |
| expires_at | timestamptz | NN | Must be after issued_at (CHECK); default TTL 120 s |
| consumed_at | timestamptz | | Set when a verification attempt is evaluated (pass or fail) |
| invalidated_at | timestamptz | | Set when a newer challenge is issued for the same session |
| created_at | timestamptz | NN | Default now() |

No biometric payload (frame, embedding, landmark stream) is stored in this table.
A challenge is usable only while `consumed_at IS NULL AND invalidated_at IS NULL AND
expires_at > now()` (BR-17).

### 7.3 Academics

**`courses`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| course_code | varchar(20) | NN | U, e.g., CS-401 |
| name | varchar(200) | NN | |
| department | varchar(100) | NN | Text for now. Can become a `departments` table later |
| created_at | timestamptz | NN | |
| updated_at | timestamptz | NN | |

**`course_enrollments`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| course_id | uuid | NN | PK part, FK courses.id |
| student_user_id | uuid | NN | PK part, FK students.user_id |
| created_at | timestamptz | NN | Date of enrollment |

**`course_instructors`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| course_id | uuid | NN | PK part, FK courses.id |
| instructor_user_id | uuid | NN | PK part, FK users.id |
| created_at | timestamptz | NN | |

### 7.4 Exams

**`exams`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| course_id | uuid | NN | FK courses.id |
| exam_code | varchar(20) | NN | U, e.g., EX-4821 |
| title | varchar(200) | NN | |
| status | enum | NN | draft, published, cancelled. Default draft |
| scheduled_start_at | timestamptz | NN | Set by instructor |
| scheduled_end_at | timestamptz | NN | Fixed deadline for all students (BR-12) |
| created_by | uuid | NN | FK users.id |
| published_at | timestamptz | | Set when published. Triggers enrollment snapshot |
| created_at | timestamptz | NN | |
| updated_at | timestamptz | NN | |

Live, Scheduled, and Completed are **not stored**. They are computed from the current time against the scheduled times.

**`exam_enrollments`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| exam_id | uuid | NN | PK part, FK exams.id |
| student_user_id | uuid | NN | PK part, FK students.user_id |
| created_at | timestamptz | NN | Time of snapshot copy |

**`proctor_assignments`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| exam_id | uuid | NN | PK part, FK exams.id |
| proctor_user_id | uuid | NN | PK part, FK users.id |
| assigned_by | uuid | NN | FK users.id. Assignment is always an administrative act |
| created_at | timestamptz | NN | |

### 7.5 Sessions

**`exam_sessions`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_id | uuid | NN | FK exams.id |
| student_user_id | uuid | NN | FK students.user_id |
| status | enum | NN | waiting, in_progress, submitted, terminated. Default waiting |
| started_at | timestamptz | | Actual entry time |
| ended_at | timestamptz | | Submission or termination time |
| created_at | timestamptz | NN | |
| updated_at | timestamptz | NN | |

Unique on (exam_id, student_user_id).

**`connection_events`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id |
| event_type | enum | NN | network_loss, client_closed |
| disconnected_at | timestamptz | NN | |
| reconnected_at | timestamptz | | Null if still disconnected or never returned |
| created_at | timestamptz | NN | |

Tab switching is **not** a connection event. It is a detection and goes to `ai_events`.

### 7.6 Recordings

**`recordings`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id |
| storage_provider | varchar(20) | NN | e.g., minio, s3 |
| storage_key | varchar(500) | NN | U, path in bucket |
| size_bytes | bigint | NN | |
| duration_seconds | integer | | |
| checksum_sha256 | varchar(64) | NN | Integrity check |
| started_at | timestamptz | NN | |
| ended_at | timestamptz | | |
| retention_until | timestamptz | NN | started_at + 90 days by default |
| deleted_at | timestamptz | | Set when the file is removed from storage. Metadata kept |
| created_at | timestamptz | NN | |

**`violation_clips`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| violation_id | uuid | NN | FK violations.id |
| recording_id | uuid | NN | FK recordings.id |
| start_offset_seconds | integer | NN | Seconds from the start of the recording. At least 0 |
| end_offset_seconds | integer | NN | Greater than start |
| storage_key | varchar(500) | NN | U |
| size_bytes | bigint | NN | |
| checksum_sha256 | varchar(64) | NN | |
| created_at | timestamptz | NN | |

### 7.7 Detection

**`ai_events`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id |
| source | enum | NN | vision, audio, client |
| event_type | enum | NN | phone_detected, multiple_faces, face_absent, head_turn, voice_detected, tab_switch |
| confidence_score | numeric(5,4) | | Null for client events |
| model_version | varchar(50) | | Null for client events |
| occurred_at | timestamptz | NN | When the event happened |
| received_at | timestamptz | NN | When the backend got it |
| idempotency_key | varchar(100) | NN | U. Prevents duplicate rows from retries |

**M3 presence events:** `POST /api/v1/sessions/{id}/presence-events` persists client
face-presence telemetry into this existing table with `source = client`,
`event_type = face_absent | multiple_faces` (`face_present` heartbeat is not persisted
in M3), `confidence_score = null`, `model_version = null`, and the client-supplied
`occurred_at` + unique `idempotency_key`. Only metadata is accepted/stored — no frames
or embeddings. Clients retry with the same `idempotency_key`, which returns the
existing row; a conflicting payload/session or reuse of a key returns `409`. Rate
limiting is per session over a rolling 60 s window (config, default 30).

**`violations`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id. Duplicated from ai_events for fast queries |
| status | enum | NN | suspected, confirmed, dismissed. Default suspected |
| is_flagged | boolean | NN | Default false. Separate marker, not a status |
| flagged_by | uuid | | FK users.id |
| flagged_at | timestamptz | | |
| reviewed_by | uuid | | FK users.id |
| reviewed_at | timestamptz | | |
| created_at | timestamptz | NN | |
| updated_at | timestamptz | NN | |

**`violation_events`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| violation_id | uuid | NN | PK part, FK violations.id |
| ai_event_id | uuid | NN | PK part, FK ai_events.id |

### 7.8 Risk

**`risk_weights`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| event_type | ai_event_type enum | NN | |
| weight | smallint | NN | 0 to 100 |
| version | smallint | NN | Unique with event_type. Rows are never edited, only added |
| effective_from | timestamptz | NN | |
| created_by | uuid | NN | FK users.id |
| created_at | timestamptz | NN | |

**`risk_snapshots`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id |
| risk_score | smallint | NN | 0 to 100 at generation time |
| risk_band | enum | NN | normal, review, high |
| weights_version | smallint | NN | Version of weights used |
| generated_by | uuid | NN | FK users.id |
| generated_at | timestamptz | NN | |

### 7.9 Reports, Notifications, Audit

**`incident_reports`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| exam_session_id | uuid | NN | FK exam_sessions.id |
| risk_snapshot_id | uuid | NN | U, one-to-one with risk_snapshots |
| content | jsonb | NN | Frozen timeline and details |
| generated_by | uuid | NN | FK users.id |
| generated_at | timestamptz | NN | |

**`notifications`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| recipient_user_id | uuid | NN | FK users.id |
| type | enum | NN | exam_upcoming, violation_detected, exam_published, general |
| title | varchar(200) | NN | |
| body | text | | |
| related_exam_id | uuid | | FK exams.id |
| related_violation_id | uuid | | FK violations.id |
| is_read | boolean | NN | Default false |
| read_at | timestamptz | | |
| created_at | timestamptz | NN | |

**`audit_logs`**

| Attribute | Type | Null | Notes |
|---|---|---|---|
| id | uuid | NN | PK |
| actor_user_id | uuid | | FK users.id. Null for system actions |
| action | varchar(100) | NN | e.g., role.granted, violation.reviewed, recording.viewed |
| entity_type | varchar(50) | NN | Table or entity name |
| entity_id | uuid | | |
| metadata | jsonb | | Flexible details per action |
| ip_address | inet | | |
| created_at | timestamptz | NN | |

---

## 8. Relationships and Cardinality

| # | Relationship | Cardinality | FK location | Reason |
|---|---|---|---|---|
| R1 | users to user_roles | 1 : N | user_roles.user_id | One user can have several roles. |
| R2 | users to user_roles (granted_by) | 1 : N (optional) | user_roles.granted_by | Records who granted each role. Null only for seed data. |
| R3 | users to students | 1 : 0..1 | students.user_id (PK = FK) | Student-only data lives in its own table. The PK is also the FK, which enforces one row per user. |
| R4 | students to face_references | 1 : N | face_references.student_user_id | Several references over time (re-enrollment), but only one active (BR-14). |
| R5 | students to identity_verifications | 1 : N | identity_verifications.student_user_id | Each check is a separate event. History gives an audit trail. |
| R6 | face_references to identity_verifications | 1 : N (optional) | identity_verifications.face_reference_id | Each check is compared against a reference. Enrollment checks may have none yet. |
| R7 | exam_sessions to identity_verifications | 1 : N (optional) | identity_verifications.exam_session_id | An exam_entry check belongs to one session. Enrollment checks have no session. |
| R8 | courses to course_enrollments | 1 : N | course_enrollments.course_id | Junction side of the many-to-many between courses and students. |
| R9 | students to course_enrollments | 1 : N | course_enrollments.student_user_id | Other side of the same many-to-many. |
| R10 | courses to course_instructors | 1 : N | course_instructors.course_id | Junction side of the many-to-many between courses and instructors. |
| R11 | users to course_instructors | 1 : N | course_instructors.instructor_user_id | Other side of the same many-to-many. |
| R12 | courses to exams | 1 : N | exams.course_id | An exam belongs to one course. |
| R13 | users to exams (created_by) | 1 : N | exams.created_by | Records which instructor created the exam. |
| R14 | exams to exam_enrollments | 1 : N | exam_enrollments.exam_id | Junction side of the many-to-many between exams and students. |
| R15 | students to exam_enrollments | 1 : N | exam_enrollments.student_user_id | Other side of the same many-to-many. |
| R16 | exams to proctor_assignments | 1 : N | proctor_assignments.exam_id | Junction side of the many-to-many between exams and proctors. |
| R17 | users to proctor_assignments | 1 : N | proctor_assignments.proctor_user_id | Other side of the same many-to-many. |
| R18 | exams to exam_sessions | 1 : N | exam_sessions.exam_id | One exam has many student attempts. |
| R19 | students to exam_sessions | 1 : N | exam_sessions.student_user_id | One student has many attempts across exams. Unique per (exam, student). |
| R20 | exam_sessions to connection_events | 1 : N | connection_events.exam_session_id | A session can have many disconnections. |
| R21 | exam_sessions to recordings | 1 : N | recordings.exam_session_id | Allows several files per session if chunking is added later. |
| R22 | exam_sessions to ai_events | 1 : N | ai_events.exam_session_id | A session produces many detections. |
| R23 | exam_sessions to violations | 1 : N | violations.exam_session_id | A session can have several violations. |
| R24 | violations to violation_events | 1 : N | violation_events.violation_id | Junction side of the many-to-many between violations and AI events. |
| R25 | ai_events to violation_events | 1 : N | violation_events.ai_event_id | An AI event can contribute to several violations. |
| R26 | violations to violation_clips | 1 : N | violation_clips.violation_id | One violation can have several clips. |
| R27 | recordings to violation_clips | 1 : N | violation_clips.recording_id | Clips are cut from a recording. |
| R28 | exam_sessions to risk_snapshots | 1 : N | risk_snapshots.exam_session_id | Snapshots are taken at different times. |
| R29 | risk_snapshots to incident_reports | 1 : 0..1 | incident_reports.risk_snapshot_id (unique) | One report per snapshot. |
| R30 | users to notifications | 1 : N | notifications.recipient_user_id | Each user receives many notifications. |
| R31 | users to audit_logs | 1 : N (optional) | audit_logs.actor_user_id | Records who performed each action. Null for system actions. |
| R32 | users to violations (reviewed_by, flagged_by) | 1 : N (optional) | violations.reviewed_by, violations.flagged_by | Records who reviewed or flagged. Null until that action happens. |
| R33 | exam_sessions to liveness_challenges | 1 : N | liveness_challenges.exam_session_id | M2: each issuance is a one-time challenge row; only the latest unconsumed one is valid. |

**Where 1:1 is used:**
- `students.user_id` (R3): a student is one specific kind of user.
- `incident_reports.risk_snapshot_id` (R29): one report is generated from one frozen snapshot.

Every other relationship is one-to-many. Many-to-many relationships are resolved with junction tables: `course_enrollments`, `course_instructors`, `exam_enrollments`, `proctor_assignments`, and `violation_events`.

---

## 9. Design Decisions Log

| # | Decision | Reason | Alternative considered |
|---|---|---|---|
| D1 | Roles in a separate `user_roles` table | Users can hold several roles, each granted or revoked on its own | A single `role` column. Rejected: one value cannot hold several roles. |
| D2 | `granted_by` in `user_roles` | Accountability for sensitive access | No audit column. Rejected for traceability. |
| D3 | Soft delete with `is_active` | Sessions, violations, and reports are evidence and must survive deactivation | Hard delete. Rejected: destroys history. |
| D4 | Separate `students` table, 1:1 with `users` | Student-only fields do not belong on staff accounts | Nullable student columns on `users`. Rejected: many empty columns. |
| D5 | GPA excluded from `students` | GPA changes; reports must show the value at generation | Store GPA on the student. Rejected: it changes. |
| D6 | Store encrypted face embedding, not the face image | Smaller privacy footprint. Matching does not need the image. | Store the image. Deferred until reviewers must see the face. |
| D7 | Do not store the live embedding, only result and confidence | Reduces stored biometric data | Store every live embedding. Rejected for privacy. |
| D8 | Separate `face_references` table | The reference is used across many checks | Reference embedding inside `identity_verifications`. Rejected: duplicates data. |
| D9 | `model_version` on reference and verification | Embeddings from different models cannot be compared | No version. Rejected: a model upgrade would corrupt comparisons. |
| D10 | Composite PK on junction tables | Prevents duplicate pairs without an unused surrogate key | Surrogate `id` plus unique constraint. Works, but adds an unused column. |
| D11 | Exams belong to courses (`exams.course_id`) | Enrollment and instructors are defined at course level | Link exams directly to student enrollments. Rejected: repeats the same link for every exam. |
| D12 | `exam_enrollments` is a snapshot copied at publish time | Students cannot join after start; the list must be fixed | Compute live from `course_enrollments`. Rejected: a late-enrolled student could enter after start. |
| D13 | Live, Scheduled, Completed are computed, not stored | These states change with time | Store them. Rejected: goes stale without a background job. |
| D14 | Fixed exam end time for all students | Fairness. Late finishers would expose questions to others. | Per-student duration. Rejected by supervisor's requirement. |
| D15 | One session per student per exam | Prevents gaming through re-entry and keeps evidence in one place | Multiple sessions per attempt. Rejected: splits evidence. |
| D16 | Disconnections are `connection_events` inside a session | Keeps the session continuous and makes the gap visible | A new session per reconnect. Rejected: allows evasion. |
| D17 | `event_type` on connection events | Different causes need different handling | One generic type. Rejected. |
| D18 | Tab switch stored in `ai_events` with `source = client` | Keeps all suspicious activity in one timeline | Separate table for client events. Rejected: splits the timeline. |
| D19 | `ai_events` stores every detection | Evidence and auditability. Raw AI output must be recoverable. | Store only violations. Rejected: loses evidence. |
| D20 | `idempotency_key` unique on `ai_events` | AI retries would otherwise create duplicates | Rely on timestamps. Rejected: timestamps can collide or be retried. |
| D21 | Violations created automatically as `suspected` | Detection is not proof. A human must confirm. | Create confirmed violations directly. Rejected by the principle "detection is not a violation". |
| D22 | Status and Flag are separate | A violation can be confirmed and flagged at once | Flag as a status value. Rejected: statuses would conflict. |
| D23 | `violation_events` junction table | One violation can come from several detections, and one detection can belong to several violations | `violation_id` on `ai_events`. Rejected: wrong direction for many-to-many. |
| D24 | `violations.exam_session_id` duplicated from `ai_events` | Common queries become simple | Derive through `violation_events`. Works, but slower. |
| D25 | Risk score computed on demand for the live view | Always current | Store on every change. Rejected: multiplies writes. |
| D26 | Risk snapshot taken at report generation | Reports must not change after issue | Recompute on read. Rejected: weights may change. |
| D27 | Weights stored in `risk_weights`, versioned | Tunable without deployment; old reports stay explainable | Constants in code or JSON. Rejected: old reports need original values. |
| D28 | `risk_weights` rows are never edited, only added | Keeps history correct | Update in place. Rejected: changes past meaning. |
| D29 | `risk_band` stored on the snapshot | Reports keep the band they were issued with | Compute band on read. Rejected for the same reason. |
| D30 | Full recording per session, plus clips per violation | Full context for review; clips for quick review | Clips only. Rejected: a clip alone can mislead. |
| D31 | Recordings in object storage, metadata in PostgreSQL | Video is large and would slow the database and backups | Video in PostgreSQL. Rejected. |
| D32 | Checksum (SHA-256) for recordings and clips | Detects corruption or tampering | No checksum. Rejected: evidence must be verifiable. |
| D33 | 90-day retention, configured in code | No official university policy exists. Config changes without schema change. | Hard-code in database. Rejected for flexibility. |
| D34 | `deleted_at` on recordings | Files are deleted after retention, but reports still reference violations | Delete the row. Rejected: breaks report references. |
| D35 | Clips use offsets from recording start | Simple and precise cutting | Absolute timestamps. Works, but more error-prone. |
| D36 | Proctors see only assigned exams | Least privilege. Supervisor's requirement. | All exams. Rejected. |
| D37 | Instructors see exams of courses they teach | Least privilege | All exams. Rejected. |
| D38 | `incident_reports` stores JSON content | The timeline is frozen and read as a whole | Normalized timeline tables. Rejected: report is read-only. |
| D39 | `refresh_tokens` stores a hash | A database leak does not expose usable tokens | Store raw token. Rejected for security. |
| D40 | `audit_logs` uses JSONB metadata | Each action has different details | Columns per action. Rejected: mostly empty. |
| D41 | `audit_logs` is append-only | Audit trails lose value if editable | Allow updates. Rejected for integrity. |
| D42 | Migration-only constraints (CHECK, partial unique index) | dbdiagram cannot express them cleanly | Skip them. Rejected: they protect integrity. |
| D44 | Primary keys are UUID (generated by PostgreSQL `gen_random_uuid()`) | Matches the merged M0 migration and API contract. Avoids rewriting a shared migration. Sequential IDs in URLs could be guessed. UUID alone is not security: every endpoint still checks authorization. | bigint identity. Rejected: conflicts with the merged M0 migration and API contract. |
| D45 | Accounts are created by import (CSV) by an instructor or by a seed script, not self-registered. Students get a random temporary password by email and must change it at first login (`must_change_password`). Access token 15 minutes, refresh token 1 day, rotated on every use. | Self-registration: anyone could claim a student code. Admin-created accounts: admin role is deferred. Fixed or user-chosen first password: weak and shared. | Long-lived refresh tokens (7 days). Rejected: longer exposure if stolen, and exam sessions run for hours. |
| D43 | Notifications stored as rows | Users need in-app history and read state | Real-time only. Rejected: users miss alerts when away. |

---

## 10. Problems Encountered and Resolutions

### P1. Single `role` column on users
**Problem:** Only one role per user, but an instructor can also be a proctor.
**Resolution:** `user_roles` table with composite PK.

### P2. Login accepts both Student ID and email
**Problem:** Student ID exists only for students; as a column on `users` it would be empty for everyone else.
**Resolution:** Email stays on `users`. Student ID moved to `students.student_code`. Login checks both.

### P3. dbdiagram warned that `user_roles.user_id` was unique
**Problem:** Writing `[pk]` on each column of a composite key made each column its own PK.
**Resolution:** Composite key declared inside `indexes { (user_id, role) [pk] }`.

### P4. dbdiagram warnings about nullable foreign keys
**Problem:** Optional references (`granted_by`, `reviewed_by`, `face_reference_id`, and others) trigger "Mismatched optional ref constraints".
**Resolution:** Intentional. Expected and documented. The database allows null.

### P5. `incident_reports.risk_snapshot_id` marked as one-to-many
**Problem:** The column is unique, but `>` means one-to-many in DBML.
**Resolution:** Changed to `-` (one-to-one).

### P6. Face embedding vs. face image
**Problem:** Unclear whether to store photos, embeddings, or both.
**Resolution:** Store the encrypted embedding for matching. Photos only if reviewers must see the face (not required yet).

### P7. Who creates exam enrollments, and when?
**Problem:** Course and exam enrollment could drift apart.
**Resolution:** Exam enrollment is a snapshot copied at publish time. No joins after start.

### P8. Exam duration: fixed or per student?
**Problem:** Late entrants could get extra time, which is unfair and risks leaked questions.
**Resolution:** Fixed end time for everyone.

### P9. Live status stored or computed?
**Problem:** Storing "Live" needs constant updates and goes stale.
**Resolution:** Computed from current time. Only draft, published, and cancelled are stored.

### P10. Student count mismatch (142 vs 240)
**Problem:** The Exams screen shows 142 enrolled for CS-401; the Dashboard shows 240 "Students Online".
**Status:** Unresolved. Likely mock data inconsistency or different populations. Needs frontend confirmation (Q7).

### P11. Connection drop vs. tab switch
**Problem:** Both look like "left the exam" but mean different things.
**Resolution:** Network and client disconnects are `connection_events`. Tab switches are `ai_events` with `source = client`.

### P12. Session continuity after reconnect
**Problem:** A new session per reconnect allows evasion.
**Resolution:** One session per student per exam. Gaps are connection events.

### P13. "Review" used with different meanings
**Problem:** The demo uses "Review" as a violation status and as a live risk band.
**Resolution:** Separate enums: `violation_status` and `risk_band`.

### P14. Flag: status or separate marker?
**Problem:** A violation can be both confirmed and flagged.
**Resolution:** Flag is a boolean with its own `flagged_by` and `flagged_at`.

### P15. A violation contains several detections
**Problem:** One violation needs several AI events, and one event can contribute to several violations.
**Resolution:** `violation_events` junction table.

### P16. Risk score stored or computed?
**Problem:** Storing a live score needs constant writes; computing on read changes old reports when weights change.
**Resolution:** Live score computed on demand. Snapshot stored at report time with the weights version.

### P17. Where should weights live?
**Problem:** Weights may change before approval; code or JSON forces a deployment per change.
**Resolution:** `risk_weights` table with versions. Placeholder seed values in the first migration.

### P18. Changing weights after the project starts
**Problem:** Editing an existing Alembic migration breaks teammates' databases.
**Resolution:** Every change gets a new migration. Shared migrations are never edited.

### P19. Recording storage size and cost
**Problem:** Full video in PostgreSQL slows the database; cloud storage has per-GB and egress costs.
**Resolution:** Object storage (S3 API). MinIO in Docker Compose for development. Production provider decided after size estimates.

### P20. Full recording or clips only?
**Problem:** Clips alone may miss context; full recordings are large.
**Resolution:** Full recording per session, plus clips per violation.

### P21. Retention and deleting evidence
**Problem:** Deleting a recording could break a report that references a violation.
**Resolution:** Delete the file, keep the metadata. `deleted_at` marks removal.

### P22. Deactivated users keep tokens
**Problem:** A deactivated user could use an existing token until it expires.
**Resolution:** Hashed `refresh_tokens` with `revoked_at`. Deactivation revokes all tokens. Access tokens are short-lived.

### P23. Audit logs could be edited
**Problem:** Audit records could be changed to hide actions.
**Resolution:** Append-only, enforced by database privileges in a migration.

### P24. Reports must stay frozen
**Problem:** A report built from live data changes when violations are reviewed later.
**Resolution:** `incident_reports.content` stores the timeline as JSON at generation time.

---

## 11. Open Questions and Pending Decisions

| # | Question | Owner | Impact | Needed before |
|---|---|---|---|---|
| Q1 | Final risk weights per event type | Supervisor and AI team | Seed values in `risk_weights` | Revision 1 seed data |
| Q2 | Band thresholds (Normal, Review, High) | Supervisor | Risk band logic | Risk service implementation |
| Q3 | Full recording in the first version, or clips only? | Supervisor | Storage scope | Recording module |
| Q4 | Does the Flag need a reason text? | Product | Adds `flag_reason` if yes | Violation review UI |
| Q5 | Is `incident_reports.exam_session_id` redundant with `risk_snapshots.exam_session_id`? | Team | May remove one column | Final DBML review |
| Q6 | Should `risk_snapshots.weights_version` reference `risk_weights` with a composite FK? | Team | Stronger integrity, more complex migration | Final DBML review |
| Q7 | Resolve the 142 vs 240 student count mismatch | Frontend team | Confirms enrollment logic | Exam enrollment logic |
| Q8 | Which exact event types does the AI team send? | AI team | Enum values in `ai_event_type` | Revision 1 |
| Q9 | Which fields does the AI event payload include? | AI and backend teams | `ai_events` columns | Revision 1 |
| Q10 | Does the Instructor interface need a table for exam drafts? | Product | Possibly none | Final DBML review |
| Q11 | Does a student see their own results or risk score? | Supervisor | Access rules | Student API |
| Q12 | Admin role timing | Supervisor | Adds role and features later | Later phase |
| Q13 | Notification delivery: in-app only, or email too? | Product | Possibly a `delivery_channel` column | Notifications module |
| Q14 | Do we need `departments` as a table? | Team | Normalization of `courses.department` | Final DBML review |
| Q15 | Exam code uniqueness: global or per course? | Supervisor | Unique constraint scope | Revision 1 |
| Q16 | Separation of duties for violation review. Instructors have full access to their own courses (decided). Proposed: (1) a user cannot review a violation they flagged (`reviewed_by` must differ from `flagged_by`, enforced by CHECK); (2) an instructor cannot review violations of an exam they are also assigned to proctor; (3) every review is logged in `audit_logs`. Stronger option, if the university requires it: a second independent reviewer. Supervisor decides. | Supervisor | Permission checks in the review service, one CHECK constraint | Review module |

---

## 12. Migration Plan

1. **Revision 1 (initial):** all tables, enums, primary keys, foreign keys, and unique indexes, with placeholder seed values for `risk_weights`.
2. **Revision 2 (constraints):** CHECK constraints and partial unique index for BR-10 to BR-14.
3. **Revision 3 (audit privileges):** restrict UPDATE and DELETE on `audit_logs`.
4. **Revision 4 (M2 liveness challenges):** migration `a7c4e9b1d2f3` adds `liveness_challenges` (no biometric payload; BR-17 one-time/expiry semantics).
5. **Revision N (weights):** added when the supervisor approves real weights. Inserts new rows, never edits old ones.

Each change gets its own migration. Shared migrations are never edited after they are shared.

---

## 13. Team Responsibilities (Proposed)

| Area | Owner | Reviewer |
|---|---|---|
| Accounts, roles, authentication | Moatasem | Refaat |
| Courses, exams, enrollments | Refaat | Moatasem |
| Identity verification and face references | Moatasem | Refaat |
| Sessions, connection events | Refaat | Moatasem |
| Detection, violations, risk | Moatasem | Refaat |
| Recordings and storage | Refaat | Moatasem |
| Notifications and audit | Moatasem | Refaat |

Changes to the shared DBML or to migrations require agreement from both developers.

---

## 14. Glossary

| Term | Meaning |
|---|---|
| Entity | A table that represents a real-world concept |
| Attribute | A column in a table |
| PK | Primary key, uniquely identifies a row |
| FK | Foreign key, references another table's PK |
| Cardinality | How many rows relate on each side (1:1, 1:N, N:M) |
| Junction table | Table that resolves a many-to-many relationship |
| Snapshot | A copy of data frozen at a point in time |
| Soft delete | Marking a record inactive instead of removing it |
| Embedding | A numeric vector representing a face, used for comparison |
| Idempotency key | A unique value that makes repeated requests safe |
| Migration | A versioned change to the schema, managed by Alembic |
| Append-only | Rows can be added but not changed or deleted |

---

## 15. Next Steps

### 15.1 Team actions
1. Team review of this document and the DBML.
2. Resolve Q5 and Q6 in the DBML.
3. Confirm Q7 with the frontend team.
4. Freeze the schema for Revision 1 once 15.2 is resolved.
5. Write the Alembic initial migration.
6. Write SQLAlchemy models that match the approved DBML exactly.

### 15.2 Supervisor decisions required
These block the risk logic and seed data. Open items for the supervisor meeting:

- **Q1 (risk weights):** Confirm the weight of each event type, or approve placeholder values to be revised later. Agree who owns the final values (supervisor or AI team).
- **Q2 (band thresholds):** Confirm the boundaries for Normal, Review, and High. Proposed starting values: Normal 0 to 30, Review 31 to 69, High 70 to 100.
- **Q3 (recording scope):** Confirm whether full-session recording is required in the first version, or clips only.
- **Q15 (exam code scope):** Confirm whether exam codes must be unique globally or only within a course.

Decisions made at the meeting are recorded here, with the date and the person who approved them.

### 15.3 Decisions already confirmed
- Retention: 90 days by default, configured in code. No official university policy exists.
- Proctor access: only exams they are assigned to.
- Recording access: assigned proctors and course instructors. Every view and download is logged.
- Exam duration: fixed end time for all students.
- Students cannot enroll in an exam after it starts.
- Primary keys: UUID for every table (D44).
- Accounts: created by CSV import (instructor or seed script), temporary password by email, forced change at first login (D45).
- Tokens: access 15 minutes, refresh 1 day, rotated on each use (D45).
