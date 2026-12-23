"""
Shared fixtures.

Database: set TEST_DATABASE_URL (e.g. postgresql+asyncpg://...) to run the suite
against Postgres, which is what CI does and the only way to exercise true
row-level locking. Without it, a throw-away SQLite *file* is used (not :memory:)
so that concurrent requests get separate connections, as they would in production.

Redis is replaced by an in-process recorder, so route tests need no Redis server.
Presence / pub-sub behaviour has its own tests (test_presence.py) using fakeredis.
"""
import asyncio
import os
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import Base, get_db
from app.core.security import pwd_context
from app.main import app
from app.services import rate_limit


@pytest.fixture
def db_url(tmp_path):
    return os.getenv("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"


BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")
USING_POSTGRES = TEST_DATABASE_URL.startswith("postgresql")


@pytest.fixture(scope="session", autouse=True)
def migrated_postgres_schema():
    """
    On Postgres the schema is built by running the real Alembic migrations (not
    metadata.create_all), so tests also catch drift between models and migrations
    -- e.g. enum labels that the models write but the migration never created.
    """
    if not USING_POSTGRES:
        return

    async def reset():
        eng = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
        async with eng.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await eng.dispose()

    asyncio.run(reset())
    subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": TEST_DATABASE_URL},
        check=True,
        capture_output=True,
    )


@pytest_asyncio.fixture
async def engine(db_url):
    eng = create_async_engine(db_url, poolclass=NullPool)
    async with eng.begin() as conn:
        if USING_POSTGRES:
            tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        else:
            await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest.fixture
def session_maker(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


@pytest.fixture
def published():
    """Every (board_id, event) the API tried to publish, in order."""
    return []


@pytest_asyncio.fixture
async def client(session_maker, published):
    async def override_get_db():
        async with session_maker() as session:
            yield session

    async def fake_publish(board_id, event):
        published.append((board_id, event))

    app.dependency_overrides[get_db] = override_get_db
    patches = [
        patch("app.api.v1.boards.publish_event", new=fake_publish),
        patch("app.api.v1.boards.invalidate_board_cache", new=AsyncMock()),
        patch("app.api.v1.boards.cache_board", new=AsyncMock()),
        patch("app.api.v1.boards.get_cached_board", new=AsyncMock(return_value=None)),
    ]
    for p in patches:
        p.start()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c
    finally:
        for p in patches:
            p.stop()
        app.dependency_overrides.clear()


@pytest.fixture(scope="session", autouse=True)
def fast_password_hashing():
    """bcrypt at production cost makes every signup ~0.3s; use the minimum for tests."""
    pwd_context.update(bcrypt__rounds=4)


@pytest.fixture(autouse=True)
def redis(monkeypatch):
    """Rate limits start from zero in every test, even where a real Redis is running (as in CI)."""
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def get():
        return r

    monkeypatch.setattr(rate_limit, "get_redis", get)
    return r
