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

Errors: `400` invalid image bytes, `413` oversized, `415` unsupported content
type, `422` malformed proof/actions or zero/multiple faces, `503` optional
InsightFace/ONNX dependencies unavailable, `500` invalid vector.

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
FACE_EMBEDDER=stub uv run pytest -q          # 30 tests (stub, no model/network)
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
  passive/deepfake liveness detection remains future hardening.
