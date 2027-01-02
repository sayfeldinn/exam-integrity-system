# Contributing — exam-integrity-system

> Single source of truth for branch workflow, Rulesets, and permissions.
> `docs/STARTING_PLAN.md` Step 2 and `docs/PROJECT_CONTEXT.md` Section 9
> reference this file.

## 1. Branch naming convention (required)

All branches **must** follow:

```
<type>/<member-name>/<short-description>
```

- `type` — one of:

  | Type | Use |
  |---|---|
  | `feat/` | New feature |
  | `fix/` | Bug fix |
  | `docs/` | Documentation only |
  | `refactor/` | Code restructure, no behavior change |
  | `test/` | Tests, test infra |
  | `chore/` | Tooling, deps, CI, housekeeping |

- `member-name` — author's first name in lowercase (e.g. `seif`, `jana`, `adel`, `hana`, `rodaina`, `moatasem`, `ahmed`, `huda`). Use the name your team knows you by.
- `short-description` — kebab-case, short and specific.

**Examples:**

```
feat/jana/face-enrollment
fix/hana/auth-refresh-token
docs/mohamed/enrollment-guide
refactor/sayfeldinn/shared-types
test/adel/health-endpoint
chore/ahmed/ci-pytest
```

Invalid: `feature/cv-face-detection`, `feat/agent-tool-calling` (missing member-name), `feat/Seif/AgentTool` (not kebab/lowercase).

## 2. Branches and promotion flow

| Branch | Purpose | How changes land |
|---|---|---|
| `<type>/<member-name>/<desc>` | Feature/fix branch cut from `develop` | Push branch, open PR → `develop` |
| `develop` | Integration branch — always green | Squash-merge feature PRs after review + CI |
| `main` | Release branch — promotion only | PR `develop → main` (squash-merge) + tag `vX.Y.Z` |

**Never push directly to `main` or `develop`** after the rulesets are active.

### Ruleset — `Protect main` (active)

Target: `main` via `Settings → Rules → Rulesets` (not legacy `Settings → Branches`).

| Rule | State |
|---|---|
| Restrict direct pushes/updates to `main` | **On** (`update`) |
| Restrict deletions | **On** |
| Block force pushes | **On** (`non_fast_forward`) |
| Require a pull request before merging | **On** |
| Require at least 1 approval | **On** (approval by sayfeldinn; `require_last_push_approval` on) |
| Dismiss stale approvals when new commits are pushed | **On** |
| Require conversation resolution before merging | **On** |
| Require status checks + branches up-to-date | **On** — contexts: `api (ruff · black · compile · alembic)`, `api-tests (pytest)`, `cv-identity (ruff · black · pytest)`, `compose config validates`, `web (lint · build)` |
| Allowed merge methods | **Squash only** |
| Bypass | Only repository `Admin` (sayfeldinn), mode **For pull requests only** |

### Ruleset — `Protect release tags` (active)

Target: `refs/tags/v*` — restricts creation, update, deletion, force-update.
Bypass: repository `Admin` only (mode `always`). All tags follow
`v{MAJOR}.{MINOR}.{PATCH}` (`v0.0.x` checkpoints, `v0.1.0` = M0 release,
`v0.2.0` = M1 release, `v0.3.0` = M2 release, `v0.4.0` = M3 release,
`v1.0.0` = defense).

### Permissions

- **sayfeldinn (team lead)** is the only repository `Admin` — the only account that can bypass/modify rulesets.
- Team members have **Write** access and cannot bypass or modify rulesets.
- CODEOWNERS lists `@sayfeldinn` for all paths (see `CODEOWNERS`).

## 3. PR approval ownership

- **sayfeldinn is the final reviewer/approver.** One approval from sayfeldinn is required on PRs to `main`; stale approvals are dismissed on new pushes, and all conversations must be resolved.
- For PRs to `develop`, CI must be green and review is requested from the relevant area owner; sayfeldinn performs the final squash-merge.
- Peers may review and comment for context, but peer approval alone does not satisfy the `main` ruleset.
- SLA: review within **24 hours**. If no review in 24h, ping `#standup`. Code is `Done` only after merge, not after push.

## 4. Git workflow

For every change:

1. `git checkout develop && git pull`
2. `git checkout -b <type>/<member-name>/<short-description>` e.g. `git checkout -b feat/jana/face-enrollment`
3. Commit: `git add . && git commit -m "feat: short summary"` (conventional prefix `feat: fix: docs: refactor: test: chore:`)
4. `git push -u origin <branch>`
5. Open a PR targeting **`develop`** (reference the Issue with `Closes #N`). CI must pass.
6. Resolve all conversations; wait for review and squash-merge.
7. Release: sayfeldinn opens PR `develop → main`, CI must pass, squash-merge, then tag `vX.Y.Z`.

If you need to update after review: push new commits to the same branch — stale approval is dismissed automatically.

### Quick checks before requesting review

- Branch name matches `<type>/<member-name>/<short-description>`?
- You pushed to your feature branch (not `main`/`develop`)?
- `pre-commit run --all-files` (or local ruff/black/eslint/build/compose checks) passes?
- PR has no unresolved conversations and references the issue?

## 5. CODEOWNERS

`CODEOWNERS` requires `@sayfeldinn` for all paths:

```
*               @sayfeldinn
/services/api/  @sayfeldinn
/apps/web/      @sayfeldinn
/infra/         @sayfeldinn
/docs/          @sayfeldinn
```

## 6. Commit style

- Conventional-ish: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:` prefix.
- Keep branch lifetime <3 days; rebase on `develop` before PR; **squash-merge** to keep history linear.
- Never commit `node_modules/`, `.venv/`, `__pycache__/`, `.next/`, `.env`, model weights (`*.pt`), or local databases (`*.db`) — enforced by `.gitignore`/`.dockerignore`.
- ML/experimental code starts in `research/<feature>/` (see `research/README.md` graduation checklist).

## 7. References

- Branch naming & workflow live decision: `docs/PROJECT_CONTEXT.md` §9
- Step-by-step setup: `docs/STARTING_PLAN.md` Step 2
- M0 tasks wiring this: `docs/milestones/M0_IMPLEMENTATION_PLAN.md` M0-5, M0-6 (CODEOWNERS), M0-10 (Ruleset), M0-29 (CI), M0-32 (test PR validation) — index: `docs/milestones/README.md`
