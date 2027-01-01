# ExamGuard AI — Web Client (React + Vite)

React 18 + Vite 6 frontend for the ExamGuard AI interface. In Docker it is
built with Node 20 and served by nginx; locally it runs on port 5173.

## Requirements
- Node.js 20+ recommended (`.nvmrc` 20)
- npm

## Run locally

### 1. Start the API (FastAPI, port 8000) + cv-identity (port 8001)

```bash
cp infra/.env.example infra/.env       # from repo root
# terminal 1 — API (needs Postgres; local compose is the easiest full stack)
cd services/api && uv sync && uv run uvicorn main:app --reload --port 8000
# terminal 2 — CV identity service (M2; API calls CV_IDENTITY_URL, default http://localhost:8001)
cd services/cv-identity && uv sync --frozen && FACE_EMBEDDER=stub uv run uvicorn main:app --reload --port 8001
```

Or start the whole stack (postgres + cv-identity + api + web) with
`docker compose -f infra/docker-compose.yml up --build` from the repo root.

### 2. Start the frontend

```bash
cd apps/web/client
cp .env.example .env.local   # sets VITE_API_URL=http://localhost:8000
npm ci
npm run dev
```

Frontend runs on http://localhost:5173

### 3. Check the live health page

Open http://localhost:5173/health — it fetches `GET /api/v1/health` from the
FastAPI backend (M0-23/M0-24). Three states: **ok** (green), **degraded**
(API up, database down — amber), **API unreachable** (red).

> The Express starter in `server/` (port 4000) is optional legacy scaffolding
> and is not used by Docker. The real backend is `services/api` (FastAPI, port 8000).

## Lint & format
```bash
npm run lint              # eslint (js/jsx)
npx prettier --check .    # prettier check
npm run format            # prettier --write .
npm run build             # production build
```

## Included
- Dark marketing site matching the ExamGuard website design (home with the interface picker, product page, contact page)
- Student flow: sign in, face enrollment (M1, real API), permissions, system check, **liveness verification `/student/liveness` (M2, real API + in-browser MediaPipe)**, timed exam `/student/exam` with a **server-authoritative exam-entry gate (M2)** and submit dialog
- Proctor dashboard: live monitoring, exams, students, violations, reports, analytics, AI assistant, settings
- Proctor mobile app preview at /mobile
- Responsive mobile navigation
- Live API health page at /health (first real browser → FastAPI integration)
- Typed API client (`src/lib/api.ts`) consuming the frozen contract + `packages/shared` types
- Liveness engine + MediaPipe loader under `src/liveness/`
- Express sample API endpoints and mock data

## M2 liveness flow (`/student/liveness` & `/student/exam`)

1. `/student/verify` (M1) enrolls the student's face reference (Fernet-encrypted server-side; embedding delegated to `cv-identity` in M2).
2. `/student/liveness` lets an enrolled student pick a published exam they're enrolled in. It calls `POST /api/v1/exams/{examId}/sessions` to create/reuse the waiting session, fetches latest state via `GET /api/v1/sessions/{sessionId}/identity-verification`, and requests a one-time randomized challenge via `POST /api/v1/sessions/{sessionId}/liveness-challenges`.
3. Clicking **Enable Camera & Start Check** lazy-loads the vendored MediaPipe Face Landmarker (`src/liveness/mediapipe.js`), runs the throttled (25 FPS) landmark loop, detects blink twice (EAR) and head turns (normalized yaw) via `LivenessTracker` in `src/liveness/engine.js`, then captures a final JPEG frame and submits multipart `challenge_id` + `proof` + `file` to `POST /api/v1/sessions/{sessionId}/identity-verification`.
4. Result states: `passed`, `needs_review`, `failed`, expired/replay error, cv-identity unavailable (503, challenge remains unconsumed), camera denied. The page restores the latest verification state after reload and updates the URL (`?examId=…&sessionId=…`) via `history.replaceState`.
5. `/student/exam?sessionId=…` is gated by `GET /api/v1/sessions/{sessionId}/identity-verification`: only a `passed` `exam_entry` verification allows access; the gate is keyed by `sessionId` and re-fetches on reload.

### Vendored MediaPipe assets (no CDN)

All runtime model assets are served locally from `public/` so the browser makes
no third-party requests during liveness checks:

| Asset | Provenance | SHA-256 |
|---|---|---|
| `public/mediapipe/wasm/vision_wasm_internal.js` | copied from `node_modules/@mediapipe/tasks-vision@1.5.0/wasm/` (pinned exactly `1.5.0` in `package.json`) | `67b4ad679449712b3711f2979a580f893980e05e6ccec74c89149094387ed8b4` |
| `public/mediapipe/wasm/vision_wasm_internal.wasm` | same package | `19a52123f13011bc106556d5c40f5deda922e01220ebb9acca9b2c7292bd0122` |
| `public/models/face_landmarker.task` | MediaPipe Face Landmarker float16 bundle, `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task` (retrieved 2026-12-31; source URL documented in `research/liveness/prototype.py`) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| `public/mediapipe/LICENSE`, `public/mediapipe/NOTICE` | copied from `@mediapipe/tasks-vision@1.5.0` package | — |

`@mediapipe/tasks-vision` itself is pinned to exactly `1.5.0` (no caret) in
`package.json`/`package-lock.json`. `public/` is excluded from ESLint/Prettier
(vendored runtime, not source). To refresh assets, bump the exact dependency,
copy the two `vision_wasm_internal.*` files and `LICENSE`/`NOTICE`, re-download
the model, and update checksums above.

### Local checks
```bash
npm run lint              # eslint src (public/ ignored)
npx prettier --check .    # public/ ignored
npm run build             # production build includes public/ assets
```

## Project structure (client/src)
- `pages/Home.jsx`, `pages/Product.jsx`, `pages/Contact.jsx` - marketing site (shared nav and footer live in `components/SiteLayout.jsx`)
- `pages/Health.jsx` - live API health check against `VITE_API_URL` (M0-23)
- `pages/student/` - login, change-password, face enrollment (`Verify.jsx`), liveness (`Liveness.jsx`), permissions, system check, gated exam (`Exam.jsx`)
- `liveness/engine.js` - landmark geometry (EAR blink, normalized yaw), `LivenessTracker` state machine, `buildProof` (Node-testable)
- `liveness/mediapipe.js` - local Face Landmarker loader (`GPU` → `CPU` fallback, `VIDEO` mode, `numFaces: 2`)
- `pages/proctor/` - dashboard shell plus one file per sidebar page
- `pages/Mobile.jsx` - proctor mobile app preview
- `components/` - small shared pieces (pills, avatars, interface selector)
- `lib/api.ts` - typed fetch client for the FastAPI backend (auth, enrollment, exams, liveness/session verification; contract types re-exported)
- `styles/` - one stylesheet per area; colours and fonts live in `styles/base.css`
- `data.js` - demo/mock data used by the remaining proctor/marketing preview screens

## Important
Auth, face enrollment, liveness verification, and the exam-entry gate talk to the real FastAPI backend (`VITE_API_URL`). The proctor dashboard, marketing previews, and other proctor screens still use demo/mock data. Camera monitoring beyond the M2 pre-exam liveness check (in-exam continuous monitoring) is M3 scope. **Known M2 limitation:** the liveness proof is produced client-side from MediaPipe landmarks, so a modified client can forge timestamps; the server mitigates with randomized one-time challenges, expiry, single-face validation, and face-embedding matching — do not treat the browser as trusted. Before real deployment add full server-side monitoring, passive/deepfake liveness hardening, rate limiting, and consent/privacy controls.

## Demo
Student sign-in now requires a real seeded account (see repo `docs/ONBOARDING.md`). The proctor dashboard and mobile preview still open straight from the landing page ("Choose your interface").
