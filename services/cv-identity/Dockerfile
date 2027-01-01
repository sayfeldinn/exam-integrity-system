# syntax=docker/dockerfile:1
# M2-03: CV Identity image — uv-managed deps, bytecode-compiled, no dev group.
# The optional InsightFace/ONNX ML extra is intentionally NOT installed in the
# slim image; local compose/CI use FACE_EMBEDDER=stub. For production model
# weights build with `--build-arg UV_EXTRA=ml` (or install the extra) and set
# FACE_EMBEDDER=insightface and INSIGHTFACE_CTX_ID as needed.
FROM python:3.11.8-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    CV_IDENTITY_PORT=8001

ARG UV_EXTRA=""

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && \
    if [ -n "$UV_EXTRA" ]; then \
      uv sync --frozen --no-dev --extra "$UV_EXTRA"; \
    else \
      uv sync --frozen --no-dev; \
    fi

COPY . .

EXPOSE 8001
CMD ["uv", "run", "--no-sync", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
