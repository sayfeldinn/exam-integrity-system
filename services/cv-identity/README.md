# CV Identity Service

Decoupled FastAPI service (port `8001`) that owns the face-embedding model
boundary and liveness proof validation for the Exam Integrity System (M2).
The API never imports InsightFace/MediaPipe; it calls this service over HTTP
(`CV_IDENTITY_URL`).

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | `200 {"status":"ok","embedder":"stub\|insightface","model_version":"..."}` — does not load model weights |
| `POST` | `/api/v1/embedding` | `multipart/form-data` `file` (JPEG/PNG/WEBP, ≤ `FACE_MAX_UPLOAD_BYTES`, exactly one face) → `{ embedding: float[512], model_version, dimension }` |
| `POST` | `/api/v1/liveness/verify` | `multipart/form-data` `file` + `proof` (JSON) + `expected_actions` (JSON array) + `challenge_id` + `issued_at` + `expires_at` → `{ liveness_passed, reason, embedding, model_version }` |

`/api/v1/liveness/verify` validates the proof first (action sequence, per-action
duration bounds, FPS 10–120, challenge window ±2 s, gap ≤15 s, total span ≤45 s).
If the proof fails it returns `200` with `liveness_passed: false`, a
machine-readable `reason` code, and `embedding: null`. If the proof passes it
validates the frame (exactly one face) and returns the embedding.

### Periodic re-verification reuse (M3-06)

`POST /api/v1/embedding` is the single embedding path used by **both** M1/M2
enrollment/exam-entry and M3 in-exam periodic re-verification
(`POST /api/v1/sessions/{id}/reverification` in the API). No M3-specific model
path or dependency is added.

- **Request:** one `file` part, `image/jpeg`, `image/jpg`, `image/png`, or
  `image/webp`; non-empty decodable image no larger than `FACE_MAX_UPLOAD_BYTES`
  (default 5 MB). The image is validated and processed strictly in memory for
  that request; nothing is written to disk or persisted.
- **Response (200):** `{ "embedding": [512 finite floats], "model_version":
  string ≤ 50 chars, "dimension": 512 }`. `model_version` is stable per process
  for the configured embedder (`stub-deterministic-v1` locally/CI,
  `insightface-buffalo_l-v1` for production). The API stores only
  `model_version` on `identity_verifications` and compares embeddings only when
  the reference's `model_version` matches; mismatch routes to `needs_review`.
- **Errors:** `400` corrupt/empty/unsupported image bytes; `413` oversized;
  `415` unsupported content type; `422` `No face detected ...` / `Multiple
  faces detected ...` (exactly one face required) or generic embedder rejection;
  `503` optional InsightFace/ONNX dependencies unavailable or lazy model load
  failure; `500` embedder returned an invalid/non-finite vector (details never
  include vector values). The API HTTP client maps `503`, 5xx, timeouts, and
  connection failures to `EmbedderUnavailableError` → API `503`, maps `400`/
  `413`/`415` → `400`, and maps `422` message substrings (`no face`, `multiple
  faces`) to the corresponding API `422` error. Timeout is controlled by the
  API's `CV_IDENTITY_TIMEOUT_SECONDS` (default 10 s).
- **Lazy model / no cross-request state:** `InsightFaceEmbedder` is constructed
  once per process (cached) and imports/loads `insightface` + `buffalo_l` only
  on the first extraction call; each request validates and processes its own
  image bytes in a thread-pool call. Repeated/rapid calls are stateless and
  return identical vectors for identical images (covered by
  `test_embedding_repeated_and_rapid_calls_are_stateless_and_version_consistent`).
- **Testing:** the deterministic stub exercises the same validation/error
  contract as production; the real InsightFace model path remains a documented
  validation gap (no model weights in CI/image).

## Environment

| Variable | Default | Description |
|---|---|---|
| `FACE_EMBEDDER` | `insightface` | `insightface` (lazy optional ML deps) or `stub` (`stub-deterministic-v1`, deterministic 512-d hash; **does not detect faces**, local/CI only) |
| `FACE_MAX_UPLOAD_BYTES` | `5242880` | Max image upload size |
| `CV_IDENTITY_PORT` | `8001` | Container listen port |
| `INSIGHTFACE_CTX_ID` | `-1` | ONNX Runtime context for real InsightFace (`-1` CPU, `0` GPU) |

Local compose sets `FACE_EMBEDDER=stub` via the shared `infra/.env` so the flow
works without model weights. The optional InsightFace/ONNX stack is declared in
`pyproject.toml` (`[project.optional-dependencies].ml`) and installed with
`uv sync --extra ml`; the default image/CI intentionally does not install it.
The real InsightFace model path is not exercised by automated tests (lazy
import; documented gap — validate with a real model mount before production).

## Local development & tests

```bash
cd services/cv-identity
uv sync --frozen
FACE_EMBEDDER=stub uv run pytest -q          # 34 tests (stub, no model/network)
FACE_EMBEDDER=stub uv run uvicorn main:app --reload --port 8001
curl http://localhost:8001/health
```

Ruff/black checks: `uv run ruff check . && uv run black --check .`. The same
commands run in CI job `cv-identity (ruff · black · pytest)`.

Docker build for a real-model deployment: `docker build --build-arg UV_EXTRA=ml
-t cv-identity:ml services/cv-identity` then set `FACE_EMBEDDER=insightface`
(mount/cache the InsightFace model weights; they are not baked into the image).

## Privacy & known limitation

- Images and embeddings are processed in memory and **never persisted or
  logged**; responses are not logged by the service.
- **Client-side proof spoofing:** the browser generates the liveness proof from
  MediaPipe Face Landmarker landmarks. A modified/malicious client can forge
  action timestamps. Mitigations in M2 are randomized one-time challenges with
  expiry, server-side single-face check, and encrypted-reference face matching;
  passive/deepfake liveness detection remains future hardening. M3 periodic
  re-verification compares a submitted frame embedding against the encrypted
  reference and enforces server cooldown, but a modified client can still send
  a replayed/photo frame or skip prompts — server-initiated sampling remains
  future work.
- **Real InsightFace gap:** stub-mode tests verify the HTTP/error/model_version
  contract and per-request isolation, but real `insightface` weights/GPU/CPU
  latency and model-version behavior are not exercised in CI or local M3
  validation; validate with optional ML extras and mounted weights before
  production.
