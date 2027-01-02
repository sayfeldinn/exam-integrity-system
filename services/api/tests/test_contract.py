from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from main import app

API_PREFIX = "/api/v1"
PUBLIC_PATHS = {
    "/health",
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
}
PATH_PARAM_VALUES = {
    "course_id": str(uuid4()),
    "exam_id": str(uuid4()),
    "student_user_id": str(uuid4()),
    "instructor_user_id": str(uuid4()),
    "proctor_user_id": str(uuid4()),
    "session_id": str(uuid4()),
    "challenge_id": str(uuid4()),
}


def _schema() -> dict:
    return app.openapi()


def test_openapi_contract_version_and_health_shape():
    schema = _schema()
    assert schema["info"]["version"] == "0.5.0"
    for path, method in (
        ("/api/v1/sessions/{session_id}/start", "post"),
        ("/api/v1/sessions/{session_id}/submit", "post"),
        ("/api/v1/sessions/{session_id}/reverification", "post"),
        ("/api/v1/sessions/{session_id}/presence-events", "post"),
    ):
        assert method in schema["paths"][path]

    health = schema["paths"]["/api/v1/health"]["get"]
    assert health["responses"]["200"]["description"] != ""
    health_response_schema = health["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    if "$ref" in health_response_schema:
        ref_name = health_response_schema["$ref"].rsplit("/", 1)[-1]
        health_response_schema = schema["components"]["schemas"][ref_name]
    assert health_response_schema["type"] == "object"
    assert set(health_response_schema["properties"]) == {"status", "database"}
    assert health_response_schema["required"] == ["status", "database"]
    assert schema["paths"]["/health"]["get"]["responses"]["307"]


def test_openapi_protected_routes_declare_bearer_auth():
    schema = _schema()
    security_schemes = schema["components"]["securitySchemes"]
    assert "HTTPBearer" in security_schemes
    assert security_schemes["HTTPBearer"]["scheme"] == "bearer"

    missing_security = []
    for path, methods in schema["paths"].items():
        if path in PUBLIC_PATHS:
            continue
        for method, operation in methods.items():
            if method in {"parameters"}:
                continue
            if not operation.get("security"):
                missing_security.append(f"{method.upper()} {path}")
    assert missing_security == []


async def test_protected_routes_reject_missing_token_with_401(client):
    schema = _schema()
    unexpected = []
    for path, methods in schema["paths"].items():
        if path in PUBLIC_PATHS:
            continue
        concrete_path = path
        for name, value in PATH_PARAM_VALUES.items():
            concrete_path = concrete_path.replace(f"{{{name}}}", value)
        for method in methods:
            if method in {"parameters"}:
                continue
            response = await client.request(method.upper(), concrete_path)
            if response.status_code != 401:
                unexpected.append(
                    f"{method.upper()} {path}: {response.status_code} {response.text}"
                )
            else:
                assert response.headers.get("www-authenticate") == "Bearer"
    assert unexpected == []


def test_public_allowlist_is_exact():
    schema = _schema()
    assert {p for p in schema["paths"] if p.startswith("/api/v1/")} - PUBLIC_PATHS
    # Every non-health v1 path is documented as requiring bearer auth except
    # login/refresh; verify the OpenAPI security list directly.
    public_in_schema = {
        path
        for path, methods in schema["paths"].items()
        if any(
            not op.get("security") for op in methods.values() if isinstance(op, dict)
        )
    }
    assert public_in_schema == PUBLIC_PATHS


async def test_health_endpoints_preserve_contract(client):
    redirect = await client.get("/health", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "/api/v1/health"

    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "database"}
    assert body["status"] in {"ok", "degraded"}
    assert isinstance(body["database"], str)


async def test_auth_public_endpoints_return_domain_errors_not_missing_token(client):
    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "nobody@example.edu", "password": "WrongPassword1!"},
    )
    assert login.status_code == 401
    assert login.json()["detail"] == "Invalid identifier or password"

    refresh = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": "not-a-token"}
    )
    assert refresh.status_code == 401
    assert refresh.json()["detail"] == "Invalid or expired refresh token"


def test_export_openapi_script_is_valid_json_and_matches_app():
    repo_root = Path(__file__).resolve().parents[3]
    result = subprocess.run(
        [sys.executable, str(repo_root / "packages" / "shared" / "export_openapi.py")],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    exported = json.loads(result.stdout)
    assert exported["info"]["version"] == "0.5.0"
    assert set(exported["paths"]) == set(app.openapi()["paths"])


def test_openapi_contract_doc_version_bumped():
    repo_root = Path(__file__).resolve().parents[3]
    contract = (repo_root / "docs" / "API_CONTRACT.md").read_text(encoding="utf-8")
    assert "v0.5.0" in contract
    assert "0.5.0" in contract
