"""Test fixtures.

Integration tests run against a real PostgreSQL database (TEST_DATABASE_URL, default
careflow_test on the docker-compose server). Once per session the schema is rebuilt from scratch
through Alembic (downgrade base -> upgrade head, which also proves the migration is reversible)
and seeded. Each test then runs inside a transaction that is rolled back, so tests are isolated
even when application code calls commit() (commits become SAVEPOINT releases).
"""

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from app.core.config import get_settings
from app.database.seed import EMAIL_DOMAIN, seed, sid
from app.database.session import get_session
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL") or get_settings().test_database_url
DEMO_PASSWORD = get_settings().seed_user_password


def _alembic(*args: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db_url={TEST_DB_URL}", *args],
        cwd=BACKEND_DIR,
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def migrated_db() -> str:
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    return TEST_DB_URL


@pytest.fixture(scope="session")
async def engine(migrated_db: str) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(migrated_db)
    async with AsyncSession(eng, expire_on_commit=False) as s:
        await seed(s)
    yield eng
    await eng.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as conn:
        trans = await conn.begin()
        try:
            yield conn
        finally:
            await trans.rollback()


@pytest.fixture
async def session(connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    async with AsyncSession(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    ) as s:
        yield s


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _override() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = _override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def email(key: str) -> str:
    return f"{key}@{EMAIL_DOMAIN}"


async def login(client: AsyncClient, key: str) -> dict[str, str]:
    """Logs in a seeded user; returns a bearer header (the cookie is also stored on the client)."""
    r = await client.post(
        "/api/v1/auth/login", json={"email": email(key), "password": DEMO_PASSWORD}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


__all__ = ["DEMO_PASSWORD", "email", "login", "sid"]
