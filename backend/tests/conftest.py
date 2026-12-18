"""Test fixtures.

Integration tests run against a real PostgreSQL database (TEST_DATABASE_URL, default
careflow_test on the docker-compose server). Once per session the schema is rebuilt from scratch
through Alembic (downgrade base -> upgrade head, which also proves the migrations are reversible)
and seeded.

* `session` / `client`: each test runs inside a transaction that is rolled back, so tests are
  isolated even when application code calls commit() (commits become SAVEPOINT releases).
* `runner` / `live_client`: agent workflows run background tasks with their own DB sessions, so
  they need real commits. Phase 2 workflows never change domain data (bookings etc.); the
  conversations/workflows they create are deleted after each test.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

if sys.platform == "win32":  # psycopg's async mode (LangGraph checkpointer) needs a selector loop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]

from app.core.config import get_settings

# Point *everything* (including code that builds its own engine) at the test database.
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL") or get_settings().test_database_url
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["LLM_PROVIDER"] = "mock"  # tests never call a real model
get_settings.cache_clear()

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.database.seed import EMAIL_DOMAIN, seed, sid  # noqa: E402
from app.database.session import get_session  # noqa: E402
from app.main import build_deps, create_app  # noqa: E402
from app.models import Conversation, User, Workflow  # noqa: E402
from app.orchestration.deps import WorkflowDeps  # noqa: E402
from app.orchestration.graph import initial_state  # noqa: E402
from app.orchestration.runner import WorkflowRunner, open_checkpointer  # noqa: E402
from app.providers.registry import ProviderFactory  # noqa: E402
from app.tools import build_registry  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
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


# --------------------------------------------------------------------------- workflow fixtures


@pytest.fixture
def sm(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def deps(sm: async_sessionmaker[AsyncSession]) -> WorkflowDeps:
    settings = get_settings()
    return WorkflowDeps(
        sessionmaker=sm,
        providers=ProviderFactory(settings),
        tools=build_registry(),
        settings=settings,
    )


@pytest.fixture
async def checkpointer(engine: AsyncEngine) -> AsyncIterator[Any]:
    pool, saver = await open_checkpointer(TEST_DB_URL)
    yield saver
    await pool.close()


@pytest.fixture
async def runner(
    deps: WorkflowDeps, checkpointer: Any, cleanup: list[uuid.UUID]
) -> AsyncIterator[WorkflowRunner]:
    r = WorkflowRunner(deps, checkpointer)
    yield r
    await r.aclose()


@pytest.fixture
async def cleanup(sm: async_sessionmaker[AsyncSession]) -> AsyncIterator[list[uuid.UUID]]:
    """Deletes conversations (and their workflows, messages, events) created during a test."""
    before = None
    async with sm() as s:
        before = set((await s.scalars(select(Conversation.id))).all())
    created: list[uuid.UUID] = []
    yield created
    async with sm() as s:
        after = set((await s.scalars(select(Conversation.id))).all())
        new = list(after - before)
        if new:
            await s.execute(delete(Workflow).where(Workflow.conversation_id.in_(new)))
            await s.execute(delete(Conversation).where(Conversation.id.in_(new)))
        if created:
            await s.execute(delete(Workflow).where(Workflow.id.in_(created)))
        await s.commit()


@pytest.fixture
async def live_client(runner: WorkflowRunner) -> AsyncIterator[AsyncClient]:
    """API client with real commits and a real background runner (no transactional override)."""
    app = create_app()
    app.state.deps = runner.deps
    app.state.runner = runner
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def start_workflow(
    runner: WorkflowRunner, user_key: str, text: str, language: str | None = None
) -> str:
    """Creates a conversation + workflow for a seeded user and runs the first segment inline."""
    sm = runner.deps.sessionmaker
    async with sm() as s:
        user = await s.get(User, sid("user", user_key))
        assert user is not None
        conv = Conversation(user_id=user.id, title="test", language=user.preferred_language)
        s.add(conv)
        await s.flush()
        wf = Workflow(conversation_id=conv.id, user_id=user.id, request_text=text)
        s.add(wf)
        await s.commit()
        wf_id, lang = str(wf.id), language or user.preferred_language.value
    await runner.run_now(wf_id, initial_state(wf_id, str(sid("user", user_key)), lang, text))
    return wf_id


# --------------------------------------------------------------------------- helpers


def email(key: str) -> str:
    return f"{key}@{EMAIL_DOMAIN}"


async def login(client: AsyncClient, key: str) -> dict[str, str]:
    """Logs in a seeded user; returns a bearer header (the cookie is also stored on the client)."""
    r = await client.post(
        "/api/v1/auth/login", json={"email": email(key), "password": DEMO_PASSWORD}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


__all__ = ["DEMO_PASSWORD", "build_deps", "email", "login", "sid", "start_workflow"]
