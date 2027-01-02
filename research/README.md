# research/

Experimental features live here first. Validate, test, review — then graduate to `services/` when production-ready.

## Convention

| Rule | Detail |
|------|--------|
| **Entry** | New features start in `research/<feature-name>/` |
| **Validation** | Test locally, get review, fix issues |
| **Graduation** | Move to `services/<feature-name>/` when production-ready |
| **Naming** | `research/<feature-name>/` (no member names) |
| **Docker** | Research features don't get Dockerfiles until graduation |
| **DB** | Research can use local SQLite; graduation means migrating to Postgres |

## Current Research

| Feature | Status | Owner |
|---------|--------|-------|
| `face_recognition/` | Enrollment + recognition spike, needs review fixes; verified dependency pins restored at M0 close | Jana |
| `face_monitor/` | MediaPipe face visibility monitor, superseded by face_recognition | Jana |
| `phone_detection/` | YOLO11n phone-detection spike with local SQLite logging; clean single-level landing + pinned deps at M0 close, needs tests/graduation | Jana |
| `liveness/` | MediaPipe Face Landmarker blink (EAR) + head-yaw challenge prototype + thresholds/FPS method; **graduated** into `services/cv-identity` + web client (M2) — known limitation: client-side proof can be forged by a modified client | Jana + Seif |
| `continuous_verification/` | Periodic re-check cadence/jitter, face-presence `T_loss`/holds/recovery hysteresis, failure/retry + privacy policy, measurement method + stdlib simulation; **graduated** into M3 API (`periodic` verification, presence events) and web presence monitor/periodic flow — known limitation: client-side monitor/events can be forged or replayed by a modified client | Jana + Seif |

## Graduation Checklist

- [ ] Code review passed
- [ ] Tests written and passing
- [ ] No hardcoded paths/credentials
- [ ] Cross-platform (not Windows-only)
- [ ] DB migrated from SQLite to Postgres (if applicable)
- [ ] Integrated with `services/api` schemas
- [ ] Dockerfile added
