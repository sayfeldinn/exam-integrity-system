# packages/shared

Single source of truth for Exam Integrity System contract types.

Both `services/api/schemas/` and `apps/web/client/src/lib/api.ts` import from this package.

## Structure

```
packages/shared/
  types/
    user.ts         # User, UserRole, StudentProfile
    session.ts      # ExamSession, SessionStatus, ExamStatus
    violation.ts    # Violation, ViolationType, ViolationStatus
    ai-event.ts     # AiEvent, AiEventSource, AiEventType
  violation.py      # Python enums mirroring services/api/models/enums.py
  export_openapi.py # Export OpenAPI schema from FastAPI app
  README.md
```

## Canonical types (schema v0.1 — see `docs/API_CONTRACT.md`)

- **UserRole**: `student | instructor | proctor`
- **SessionStatus**: `waiting | in_progress | submitted | terminated`
- **ExamStatus**: `draft | published | cancelled`
- **ExamSession**: `exam_id`, `student_user_id`, `status`, `started_at`, `ended_at`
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
import type { User } from "../../../packages/shared/types/user";
```

### Python (API schemas)

```python
from packages.shared.violation import ViolationStatus, SessionStatus
```

> Note: `services/api` runs with its own `pyproject.toml` (no install of the
> repo-root `packages` package yet); runtime Pydantic schemas mirror these enums
> and keep the same values. Wiring the shared Python package into the API is an
> M1 task alongside the first endpoint schemas.

### OpenAPI Export

```bash
python packages/shared/export_openapi.py > docs/openapi.json
```

## Rules

- Types here are the **single source of truth** for the frozen contract
- API schemas mirror these definitions
- Frontend types are imported from these files
- Changes to the contract require updating this package first
- The database schema source of truth is `docs/database_design.md` (v0.1)
