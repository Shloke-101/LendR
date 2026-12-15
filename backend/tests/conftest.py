"""Pytest fixtures for isolated async FastAPI & SQLAlchemy tests.

By default each test gets a fresh SQLite database. Set TEST_DATABASE_URL to run the
same suite against PostgreSQL (row locks, CHECK constraints, real concurrency), e.g.
  TEST_DATABASE_URL=postgresql+asyncpg://lendr:test@localhost:55432/lendr_test
The PostgreSQL database is wiped before every test, so never point it at real data.
"""

import os
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.database as database
import app.main as main_module
from app.scheduler.dispatcher import scheduler
from app.services import limits
from app.services.ws_hub import hub


@pytest_asyncio.fixture
async def db_env(tmp_path: Path):
    """Create an isolated database per test (SQLite, or PostgreSQL if configured)."""
    pg_url = os.getenv("TEST_DATABASE_URL")
    if pg_url:
        # NullPool: the end-to-end tests use the engine from two event loops (test and
        # server thread); pooled asyncpg connections cannot cross loops.
        test_engine = create_async_engine(pg_url, poolclass=NullPool)
        async with test_engine.begin() as conn:
            await conn.run_sync(database._drop_everything)
    else:
        db_file = tmp_path / "test_lendr.db"
        test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", echo=False)
    test_session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )

    orig_engine = database.engine
    orig_session_local = database.AsyncSessionLocal
    database.engine = test_engine
    database.AsyncSessionLocal = test_session_factory
    main_module._rate_limit_buckets.clear()
    # Use the in-process rate limiter, not a shared Redis, during tests.
    main_module._redis_down_until = float("inf")
    limits.use_redis = False
    limits._memory.clear()
    hub._worker_sockets.clear()
    hub._ui_sockets.clear()

    async def _override_get_db():
        async with test_session_factory() as session:
            yield session

    main_module.app.dependency_overrides[database.get_db] = _override_get_db
    await database.init_db()

    try:
        yield test_session_factory
    finally:
        await scheduler.stop()
        main_module.app.dependency_overrides.clear()
        await test_engine.dispose()
        database.engine = orig_engine
        database.AsyncSessionLocal = orig_session_local


@pytest_asyncio.fixture
async def client(db_env):
    """Async HTTPX client bound to FastAPI app."""
    _ = db_env
    transport = ASGITransport(app=main_module.app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

