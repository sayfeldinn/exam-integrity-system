"""Export OpenAPI schema from the running FastAPI app.

Usage:
    python packages/shared/export_openapi.py > docs/openapi.json
    # or from services/api (with repo .venv):
    uv run python ../../packages/shared/export_openapi.py > ../../docs/openapi.json

Requires the api service dependencies to be installed and env
DATABASE_URL/JWT_SECRET/FACE_EMBEDDING_KEY set (settings fail-fast).
"""

import sys

# Running this file directly puts packages/shared on sys.path; its local
# `types/` subpackage would shadow the standard library `types` module.
sys.path = [
    entry
    for entry in sys.path
    if not (entry and entry.replace("\\", "/").endswith("packages/shared"))
]

import json  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from main import app  # noqa: E402

schema = app.openapi()
print(json.dumps(schema, indent=2))
