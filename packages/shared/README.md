# packages/shared

Single source of truth for Exam Integrity System contract types.

Both `services/api/schemas/` and `apps/web/client/src/lib/api.ts` mirror/import from this package.

## Structure

```
packages/shared/
  types/
    user.ts         # User, UserRole, StudentProfile, StudentProfileResponse/Update
    auth.ts         # AuthTokens, Login/Refresh/Logout/Patch password request+response types
    session.ts      # ExamSession, SessionStatus, ExamStatus
    violation.ts    # Violation, ViolationType, ViolationStatus
    ai-event.ts     # AiEvent, AiEventSource, AiEventType
    course.ts       # Course, InstructorAssignment, CourseEnrollment types
    exam.ts         # Exam, ExamPublishResponse, ExamEnrollment, ProctorAssignment
    enrollment.ts   # StudentExamItem, RosterStudent, IdentityVerification, FaceReferenceResponse
    liveness.ts     # LivenessProof/Challenge, ExamSession, PresenceEventRequest/Response
  violation.py      # Python enums mirroring services/api/models/enums.py
  check_enums.py    # ENUM parity check (run inside services/api venv)
  export_openapi.py # Export OpenAPI schema from FastAPI app
  README.md
```

## Canonical types (contract v0.5.0 — see `docs/API_CONTRACT.md`)

- **UserRole**: `student | instructor | proctor`
- **SessionStatus**: `waiting | in_progress | submitted | terminated`
- **ExamStatus**: `draft | published | cancelled`
- **VerificationType**: `enrollment | exam_entry | periodic`
- **VerificationStatus**: `passed | failed | needs_review`
- **PresenceEventType**: `face_absent | multiple_faces`
- **PresenceEventRequest / PresenceEventResponse**: client presence/dropout telemetry
  for active sessions (`source: client`, null confidence/model_version, unique
  `idempotency_key`); no frames/embeddings accepted or returned
- **User**: account fields + `roles: UserRole[]` (API never exposes password hashes)
- **StudentProfileResponse**: profile + account display fields (`full_name`, `email`)
- **Auth**: access JWT (15 min) + rotating opaque refresh token (1 day); `must_change_password`
- **Course / Exam**: CRUD metadata plus instructor, proctor, and enrollment assignments
- **FaceReferenceResponse**: active reference metadata + enrollment `IdentityVerification`
  (encrypted embedding is never returned)
- **ViolationType**: `phone | person | face_loss | head_turn | voice | noise | screen_leave`
- **ViolationStatus**: `suspected | confirmed | dismissed`
- **Violation**: `exam_session_id`, `status`, `is_flagged`, `flagged_by/at`, `reviewed_by/at`
- **AiEventSource**: `vision | audio | client`
- **AiEventType**: `phone_detected | multiple_faces | face_absent | head_turn | voice_detected | tab_switch`
- **RiskBand**: `normal | review | high` (in `violation.py`)

## Usage

### TypeScript (frontend)

```ts
import type { ExamSession } from "../../../packages/shared/types/session";
import type { Violation } from "../../../packages/shared/types/violation";
import type { User, UserRole } from "../../../packages/shared/types/user";
import type { LoginResponse } from "../../../packages/shared/types/auth";
```

### Python (API schemas)

```python
from packages.shared.violation import ViolationStatus, SessionStatus
```

> `services/api` runs with its own `pyproject.toml` (no install of the repo-root
> `packages` package); runtime Pydantic schemas mirror these enums and values.
> `packages/shared/check_enums.py` asserts the mirrored enums stay identical.

### Checks

```bash
# Enum parity (needs API deps):
cd services/api && uv run python ../../packages/shared/check_enums.py

# OpenAPI export (needs DATABASE_URL, JWT_SECRET, FACE_EMBEDDING_KEY):
DATABASE_URL=... JWT_SECRET=... FACE_EMBEDDING_KEY=... \
  services/api/.venv/bin/python packages/shared/export_openapi.py > /tmp/openapi.json
```

## Rules

- Types here are the **single source of truth** for the frozen contract
- API schemas mirror these definitions
- Frontend types are imported from these files
- Changes to the contract require updating this package first
- The database schema source of truth is `docs/database_design.md` (v0.1)
