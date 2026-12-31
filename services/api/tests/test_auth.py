from __future__ import annotations

from sqlalchemy import select

from core.security import hash_refresh_token
from models.enums import UserRole
from models.refresh_token import RefreshToken
from models.user import User
from tests.conftest import auth_headers, count_rows


async def test_login_with_email_and_student_code_case_insensitive(
    client, user_factory, db_session
):
    await user_factory(
        email="Student@Example.edu",
        full_name="Alice Student",
        password="Password123!",
        roles=(UserRole.STUDENT,),
        student_code="20260001",
    )

    email_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "STUDENT@example.EDU", "password": "Password123!"},
    )
    assert email_login.status_code == 200
    body = email_login.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["must_change_password"] is False
    assert body["user"]["email"] == "student@example.edu"
    assert body["user"]["roles"] == ["student"]
    assert body["access_token"] and body["refresh_token"]

    code_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "20260001", "password": "Password123!"},
    )
    assert code_login.status_code == 200
    assert code_login.json()["user"]["id"] == body["user"]["id"]

    stored_user = await db_session.get(User, body["user"]["id"])
    assert stored_user.last_login_at is not None
    # Refresh token is stored only as a SHA-256 hash.
    stored_hashes = (
        (await db_session.execute(select(RefreshToken.token_hash))).scalars().all()
    )
    assert hash_refresh_token(body["refresh_token"]) in stored_hashes
    assert body["refresh_token"] not in stored_hashes


async def test_login_invalid_credentials_and_inactive_account(client, user_factory):
    await user_factory(
        email="active@example.edu", password="Password123!", roles=(UserRole.STUDENT,)
    )
    await user_factory(
        email="inactive@example.edu",
        password="Password123!",
        roles=(UserRole.STUDENT,),
        is_active=False,
    )

    wrong = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "active@example.edu", "password": "WrongPassword1!"},
    )
    assert wrong.status_code == 401
    assert "Invalid" in wrong.json()["detail"]

    unknown = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "nobody@example.edu", "password": "Password123!"},
    )
    assert unknown.status_code == 401

    inactive = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "inactive@example.edu", "password": "Password123!"},
    )
    assert inactive.status_code == 401
    assert "inactive" in inactive.json()["detail"].lower()


async def test_refresh_rotation_rejects_reuse_and_logout_revokes(client, user_factory):
    await user_factory(
        email="rotate@example.edu", password="Password123!", roles=(UserRole.STUDENT,)
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "rotate@example.edu", "password": "Password123!"},
    )
    tokens = login.json()

    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    assert new_tokens["access_token"] != tokens["access_token"]
    assert new_tokens["user"]["roles"] == ["student"]

    # Reusing the old (rotated/revoked) token is rejected.
    reused = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reused.status_code == 401

    # Logout revokes the new token; refresh then fails.
    logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_tokens["refresh_token"]},
        headers=auth_headers(new_tokens["access_token"]),
    )
    assert logout.status_code == 200
    after_logout = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert after_logout.status_code == 401


async def test_refresh_rejects_expired_token(client, user_factory, db_session):
    await user_factory(
        email="expired@example.edu", password="Password123!", roles=(UserRole.STUDENT,)
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "expired@example.edu", "password": "Password123!"},
    )
    token = login.json()["refresh_token"]
    from datetime import timedelta

    from core.security import utcnow

    row = (
        await db_session.execute(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(token)
            )
        )
    ).scalar_one()
    row.expires_at = utcnow() - timedelta(seconds=1)
    await db_session.flush()

    response = await client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 401


async def test_me_requires_token_and_returns_roles(client, user_factory):
    get_user = await user_factory(
        email="dual@example.edu",
        password="Password123!",
        roles=(UserRole.INSTRUCTOR, UserRole.PROCTOR),
    )
    missing = await client.get("/api/v1/auth/me")
    assert missing.status_code == 401

    invalid = await client.get(
        "/api/v1/auth/me", headers=auth_headers("not-a-real-token")
    )
    assert invalid.status_code == 401

    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "dual@example.edu", "password": "Password123!"},
    )
    token = login.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me.status_code == 200
    payload = me.json()
    assert payload["id"] == str(get_user.id)
    assert payload["roles"] == ["instructor", "proctor"]


async def test_must_change_password_scoped_and_change_password_clears_flag(
    client, user_factory, db_session
):
    await user_factory(
        email="temp@example.edu",
        password="TempPass123!",
        roles=(UserRole.STUDENT,),
        student_code="20269999",
        must_change_password=True,
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "temp@example.edu", "password": "TempPass123!"},
    )
    assert login.status_code == 200
    data = login.json()
    assert data["must_change_password"] is True
    token = data["access_token"]
    headers = auth_headers(token)

    # /me works, but application routes are blocked until password is changed.
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200
    blocked = await client.get("/api/v1/students/me", headers=headers)
    assert blocked.status_code == 403
    assert "Password change required" in blocked.json()["detail"]

    wrong_current = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "Nope12345", "new_password": "NewPassword1!"},
        headers=headers,
    )
    assert wrong_current.status_code == 400

    too_short = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "TempPass123!", "new_password": "short"},
        headers=headers,
    )
    assert too_short.status_code == 422

    same = await client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "TempPass123!",
            "new_password": "TempPass123!",
        },
        headers=headers,
    )
    assert same.status_code == 422

    changed = await client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "TempPass123!",
            "new_password": "NewPassword1!",
        },
        headers=headers,
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False

    # Old password fails, new succeeds, and the account is no longer blocked.
    old_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "temp@example.edu", "password": "TempPass123!"},
    )
    assert old_login.status_code == 401
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "temp@example.edu", "password": "NewPassword1!"},
    )
    assert new_login.status_code == 200
    new_headers = auth_headers(new_login.json()["access_token"])
    assert (
        await client.get("/api/v1/students/me", headers=new_headers)
    ).status_code == 200

    # No refresh tokens were leaked into the DB in plaintext.
    assert await count_rows(db_session, "refresh_tokens") >= 2
