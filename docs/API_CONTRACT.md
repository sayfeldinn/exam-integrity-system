# API Contract

**Version:** v0.2.0 — frozen at M0 close (2026-12-30)

> **Source of truth for types:** `packages/shared/` (TypeScript + Python enums).
> **Source of truth for the database schema:** `docs/database_design.md` (v0.1) and the
> SQLAlchemy models in `services/api/models/` (Alembic head `e8b3f0c7a164`, 22 tables).
> Changes to this contract must update `packages/shared/` first, then `docs/API_CONTRACT.md`.

- **Base URL (local):** `http://localhost:8000` (browser-side `VITE_API_URL`)
- **Prefix:** `/api/v1`
- **Content type:** `application/json` (UTF-8)
- **IDs:** UUID v4 strings
- **Timestamps:** ISO-8601 UTC with timezone (`2026-12-30T12:00:00Z`)
- **Auth (from M1):** `Authorization: Bearer <access_token>` on every `/api/v1/*`
  route except `/api/v1/health`. M0 exposes health only.

---

## 1. Implemented endpoints (M0)

### `GET /api/v1/health`

Public health check. Verifies the API process and runs `SELECT 1` against PostgreSQL.

**Response `200 OK` — healthy**

```json
{
  "status": "ok",
  "database": "healthy"
}
```

**Response `200 OK` — degraded (API up, database unreachable)**

```json
{
  "status": "degraded",
  "database": "unhealthy: connection refused"
}
```

| Field | Type | Notes |
|---|---|---|
| `status` | `"ok" \| "degraded"` | `"ok"` only when the DB query succeeds |
| `database` | `string` | `"healthy"` or `"unhealthy: <error>"` |

### `GET /health`

`307 Temporary Redirect` → `/api/v1/health`.

---

## 2. Not yet implemented (M1+)

All other `/api/v1/*` endpoints are added from M1 onward (auth, enrollment,
courses, exams, sessions, violations, …). The legacy M0 placeholder contract
(`GET /api/v1/students/{student_id}/sessions` and
`GET /api/v1/sessions/{session_id}/violations`) was **not implemented** in the
backend and is withdrawn in v0.2.0 — the `sessions`/`violations` tables were
replaced by the schema in `docs/database_design.md`. Any new endpoint must:
1. be implemented under `services/api/routers/` with Pydantic schemas in `services/api/schemas/`;
2. be added to this document and `packages/shared/` in the same PR;
3. be JWT-protected unless explicitly public (only health).

---

## 3. Canonical enums (schema v0.1)

Values mirror `services/api/models/enums.py` and `packages/shared/violation.py`.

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

---

## 4. Canonical domain types (schema v0.1)

These mirror the SQLAlchemy models and `packages/shared/types/*.ts`. They are
the JSON shapes the API returns for each row; endpoints may wrap lists as
`{ "items": [...] }` when added.

### `User` / `StudentProfile`

```json
{
  "id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "full_name": "Ahmed Ali",
  "email": "ahmed.ali@example.edu",
  "is_active": true,
  "must_change_password": false,
  "last_login_at": null,
  "created_at": "2026-12-30T08:00:00Z",
  "updated_at": "2026-12-30T08:00:00Z"
}
```

```json
{
  "user_id": "7d4e9c2a-1b3f-4a8e-9c2d-5f6a7b8c9d0e",
  "student_code": "20210123",
  "faculty": "Computers and Data Science",
  "academic_year": 4
}
```

### `ExamSession` (`exam_sessions`)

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

### `AiEvent` (`ai_events`)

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

### `Violation` (`violations`)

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
  "created_at": "2026-12-30T09:15:35Z",
  "updated_at": "2026-12-30T09:15:35Z"
}
```

A violation links to the AI events that formed it through `violation_events`
(`violation_id`, `ai_event_id`). Review/flag pairs are written together
(BR-10/BR-11). `confidence_score` is `0..1` (BR-13).

### Schema tables (22 migrated in M0)

`users`, `user_roles`, `refresh_tokens`, `students`, `courses`,
`course_enrollments`, `course_instructors`, `exams`, `exam_enrollments`,
`proctor_assignments`, `exam_sessions`, `connection_events`, `recordings`,
`ai_events`, `violations`, `violation_events`, `violation_clips`,
`risk_weights`, `risk_snapshots`, `incident_reports`, `notifications`,
`audit_logs`.

**Pending M1 migration:** `face_references` and `identity_verifications` are
specified in `docs/database_design.md` §7.2 but are not yet in
`services/api/models/`/Alembic — they are required before face-enrollment
endpoints (M1).

---

## 5. OpenAPI snippet

```yaml
openapi: 3.1.0
info:
  title: Exam Integrity System API
  version: 0.2.0
paths:
  /api/v1/health:
    get:
      operationId: healthCheck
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
      operationId: healthRedirect
      summary: Redirect to /api/v1/health
      security: []
      responses:
        "307":
          description: Temporary redirect to /api/v1/health
components:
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
    ExamSession:
      type: object
      required:
        [id, exam_id, student_user_id, status, started_at, ended_at, created_at, updated_at]
      properties:
        id: { type: string, format: uuid }
        exam_id: { type: string, format: uuid }
        student_user_id: { type: string, format: uuid }
        status:
          type: string
          enum: [waiting, in_progress, submitted, terminated]
        started_at: { type: string, format: date-time, nullable: true }
        ended_at: { type: string, format: date-time, nullable: true }
        created_at: { type: string, format: date-time }
        updated_at: { type: string, format: date-time }
    Violation:
      type: object
      required:
        [id, exam_session_id, status, is_flagged, flagged_by, flagged_at,
         reviewed_by, reviewed_at, created_at, updated_at]
      properties:
        id: { type: string, format: uuid }
        exam_session_id: { type: string, format: uuid }
        status:
          type: string
          enum: [suspected, confirmed, dismissed]
        is_flagged: { type: boolean }
        flagged_by: { type: string, format: uuid, nullable: true }
        flagged_at: { type: string, format: date-time, nullable: true }
        reviewed_by: { type: string, format: uuid, nullable: true }
        reviewed_at: { type: string, format: date-time, nullable: true }
        created_at: { type: string, format: date-time }
        updated_at: { type: string, format: date-time }
```

---

## 6. Version history

| Version | Date | Change |
|---|---|---|
| v0.1.0 | 2026-09 | Initial M0 freeze — legacy `students`/`sessions`/`violations` schema (later replaced) |
| v0.2.0 | 2026-12-30 | Re-frozen at M0 close against `docs/database_design.md` v0.1 and the 22 migrated tables; health endpoint documented with `database` field; withdrawn unimplemented legacy session/violation endpoints |
