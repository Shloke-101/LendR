"""Pytest fixtures for isolated async FastAPI & SQLAlchemy tests."""

from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.database as database
import app.main as main_module
from app.database import Base
from app.scheduler.dispatcher import scheduler
from app.services.ws_hub import hub


@pytest_asyncio.fixture
async def db_env(tmp_path: Path):
    """Create an isolated temporary SQLite async database per test."""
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

