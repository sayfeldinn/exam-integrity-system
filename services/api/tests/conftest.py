"""Pytest fixtures for the M1 backend suite (ephemeral Postgres + migrations)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg2
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

API_ROOT = Path(__file__).resolve().parent.parent
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from core.config import settings
from core.database import get_db
from core.security import hash_password
from main import app
from models.enums import UserRole
from models.student import Student
from models.user import User
from models.user_role import UserRoleAssignment


def _psycopg2_params(url) -> dict:
    return {
        "host": url.host or "localhost",
        "port": url.port or 5432,
        "user": url.username,
        "password": url.password,
        "dbname": "postgres",
    }


@pytest.fixture(scope="session")
def test_database_url():
    """Create an ephemeral database, apply all migrations, drop it afterwards."""
    base_url = make_url(settings.DATABASE_URL)
    db_name = f"exam_test_{uuid.uuid4().hex[:12]}"
    params = _psycopg2_params(base_url)
    conn = psycopg2.connect(**params)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        conn.close()

    test_url = base_url.set(database=db_name).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["DATABASE_URL"] = test_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=API_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed:\n{result.stdout}\n{result.stderr}"
        )

    try:
        yield test_url
    finally:
        cleanup = psycopg2.connect(**params)
        cleanup.autocommit = True
        try:
            with cleanup.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (db_name,),
                )
                cur.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        finally:
            cleanup.close()


@pytest_asyncio.fixture
async def db_engine(test_database_url):
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine):
    """Per-test outer transaction with savepoints; every commit rolls back after test."""
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest_asyncio.fixture
async def client(db_session):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        try:
            yield async_client
        finally:
            app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def user_factory(db_session):
    async def _create(
        *,
        email: str,
        full_name: str = "Test User",
        password: str = "Password123!",
        roles: tuple[UserRole, ...] = (),
        student_code: str | None = None,
        faculty: str | None = None,
        academic_year: int | None = None,
        must_change_password: bool = False,
        is_active: bool = True,
    ) -> User:
        user = User(
            full_name=full_name,
            email=email.lower(),
            password_hash=hash_password(password),
            is_active=is_active,
            must_change_password=must_change_password,
        )
        db_session.add(user)
        await db_session.flush()
        for role in roles:
            db_session.add(UserRoleAssignment(user_id=user.id, role=UserRole(role)))
        if student_code is not None:
            if UserRole.STUDENT not in roles:
                roles = (*roles, UserRole.STUDENT)
                db_session.add(
                    UserRoleAssignment(user_id=user.id, role=UserRole.STUDENT)
                )
            db_session.add(
                Student(
                    user_id=user.id,
                    student_code=student_code,
                    faculty=faculty,
                    academic_year=academic_year,
                )
            )
        await db_session.flush()
        return user

    return _create


@pytest_asyncio.fixture
async def login(client):
    async def _login(identifier: str, password: str = "Password123!") -> dict:
        response = await client.post(
            "/api/v1/auth/login",
            json={"identifier": identifier, "password": password},
        )
        assert response.status_code == 200, response.text
        return response.json()

    return _login


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color=(120, 140, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


async def count_rows(db: AsyncSession, table: str) -> int:
    return int(await db.scalar(text(f"SELECT count(*) FROM {table}")))
