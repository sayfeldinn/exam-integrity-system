# Milestone Plans — exam-integrity-system

> Per-milestone execution specs. Canonical tracking lives in GitHub Milestones/Projects
> (`docs/PROJECT_CONTEXT.md:190-192` — not a doc). This folder is the **verifiable
> how** for each `M0–M6`; `docs/STARTING_PLAN.md:3-7` is the 10-min orientation
> (`M0` wins if conflict). Each plan is created from the `M0` template (`M0:3-17`).

## Index

| # | Plan | Target | Scope | Status |
|---|---|---|---|---|
| M0 | [`M0_IMPLEMENTATION_PLAN.md`](./M0_IMPLEMENTATION_PLAN.md) | Week 1–2 | Skeleton, `services/api` + `apps/web` scaffolded, Ruleset, `docker compose up` on 2 OSes | **COMPLETE** — released `v0.1.0` (2026-12-30); all 21 issues closed; evidence in `PROGRESS_LOG.md` / `supervisor-log.md` |
| M1 | [`M1_IMPLEMENTATION_PLAN.md`](./M1_IMPLEMENTATION_PLAN.md) | Week 3–4 | Auth/JWT + RBAC, identity tables, courses/exams/enrollment APIs, face enrollment flow | **COMPLETE** — released `v0.2.0` (2026-12-31); all 12 issues (`#69`–`#80`) closed; evidence in `PROGRESS_LOG.md` / `supervisor-log.md` |
| M2 | [`M2_IMPLEMENTATION_PLAN.md`](./M2_IMPLEMENTATION_PLAN.md) | Week 5–6 | Live face verification end-to-end (liveness challenge → cv-identity service → API → web gate) | **COMPLETE** — released `v0.3.0` (2027-01-01); all 12 issues (`#85`–`#96`) closed; validation evidence in [`M2_VALIDATION.md`](./M2_VALIDATION.md) and `PROGRESS_LOG.md` / `supervisor-log.md` |
| M3 | [`M3_IMPLEMENTATION_PLAN.md`](./M3_IMPLEMENTATION_PLAN.md) | Week 7–8 | Periodic identity re-checks & presence monitoring during an active exam session | **COMPLETE** — released `v0.4.0` (2027-01-01); all 12 issues (`#100`–`#111`) closed; validation evidence in [`M3_VALIDATION.md`](./M3_VALIDATION.md) and `PROGRESS_LOG.md` / `supervisor-log.md` |
| M4 | [`M4_IMPLEMENTATION_PLAN.md`](./M4_IMPLEMENTATION_PLAN.md) | Week 9–10 | Risk signal fusion (head pose, face loss, etc.) feeding a basic risk score | **Ready to start** — 12 issues drafted (`#116`–`#127`), tagged `M4 - Suspicious Activity Detection` |
| M5 | `M5_IMPLEMENTATION_PLAN.md` | Week 11–12 | Working dashboard: live sessions, alerts, risk scores | Planned |
| M6 | `M6_IMPLEMENTATION_PLAN.md` | Week 13+ | End-to-end testing, demo rehearsal, report/slides finalized | Planned |

Timeline assumes ~12–14 week runway (`docs/PROJECT_CONTEXT.md:222-235`); `M0` due = `D-14w` (defense date `D`).

## How to use

- **New joiner:** read `docs/STARTING_PLAN.md` (10 min), then the active `M*` plan in this folder.
- **sayfeldinn/PM:** each `M*` defines Definition of Done, Phases `ID | Task | Depends on | Est. | Owner`, risks, and Exit Checklist (copy-pasteable into Milestone description). Turn each row into a GitHub Issue tagged `Area` + `Milestone`.
- **Process:** `M0-34` (`M0:182`) drafted M1 issues; `M1-12` (`#80`) closed M1 and froze `docs/API_CONTRACT.md` v0.3.0; `M2-12` (`#96`) closed M2 and froze v0.4.0; `M3-12` (`#111`) closed M3 and froze v0.5.0; `M4-12` (`#127`) will close M4 and freeze v0.6.0. Update this index when a milestone closes.
- **Board:** GitHub Projects V2 `exam-integrity-system Board` — https://github.com/users/sayfeldinn/projects/4 (linked to the repo, columns Backlog / This Sprint / In Progress / In Review (PR open) / Done; WIP limits in project description). Snapshot: [`BOARD.md`](./BOARD.md).

## Conventions

- Compose path: `infra/docker-compose.yml` via `docker compose -f infra/docker-compose.yml up` (not root) — `M0:14`
- Branch naming: `<type>/<member-name>/<short-description>` per `CONTRIBUTING.md` (`feat/ fix/ docs/ refactor/ test/ chore/`)
- Flow: feature PRs target `develop`; releases promote `develop → main` via PR (squash-merge) + tag
- Rulesets: `Settings → Rules → Rulesets` — `Protect main` (PR + 1 approval + required checks + up-to-date + conversation resolution, squash only, Admin bypass per-PR only) and `Protect release tags` (`refs/tags/v*`, Admin only). Both active.
- Tagging: all tags use `v{MAJOR}.{MINOR}.{PATCH}` — `v0.0.x` internal checkpoints, `v0.1.0` M0 (released 2026-12-30), `v0.2.0` M1 (released 2026-12-31), `v0.3.0` M2 (released 2027-01-01), `v0.4.0` M3 (released 2027-01-01), `v0.5.0` M4, … `v1.0.0` M6 defense. Historical tags: `v0.0.0`, `v0.0.1`, `v0.0.2`.
- Durable docs stay flat in `docs/` (`ARCHITECTURE.md`, `API_CONTRACT.md`, `ONBOARDING.md`); per-milestone execution lives here.

## References

- Full feature/MVP context: `docs/PROJECT_CONTEXT.md`
- Durable decisions: `docs/PROJECT_CONTEXT.md:275-310` (Section 9)
- Database design: `docs/database_design.md` v0.1 (rev 5)
- Sprint-by-sprint progress: `docs/PROGRESS_LOG.md`, `docs/supervisor-log.md`
