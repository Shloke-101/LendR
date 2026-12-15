"""Database and Redis connection management."""

from collections.abc import AsyncGenerator
from typing import Optional

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for LendR models."""


settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

_redis_client: Optional[Redis] = None


def _schema_state(sync_conn) -> tuple[bool, int | None]:
    """Return (has_any_lendr_tables, stored_schema_version)."""
    from sqlalchemy import inspect

    insp = inspect(sync_conn)
    tables = set(insp.get_table_names())
    if "lendr_schema" not in tables:
        return bool(tables & {"users", "nodes", "jobs"}), None
    row = sync_conn.execute(
        text("SELECT version FROM lendr_schema WHERE key = 'schema'")
    ).first()
    return True, (int(row[0]) if row else None)


def _drop_everything(sync_conn) -> None:
    from sqlalchemy import MetaData

    meta = MetaData()
    meta.reflect(bind=sync_conn)
    meta.drop_all(bind=sync_conn)


async def init_db() -> None:
    """Create the schema, detecting databases left by an older LendR version.

    There is no migration tool in this MVP. If the stored schema version differs,
    development databases are dropped and recreated (DB_RESET_ON_SCHEMA_CHANGE);
    any other environment refuses to start rather than run against a wrong schema.
    """
    import logging

    import app.models  # noqa: F401
    from app.models.meta import SCHEMA_VERSION

    log = logging.getLogger("lendr")
    async with engine.begin() as conn:
        has_tables, version = await conn.run_sync(_schema_state)
        if has_tables and version != SCHEMA_VERSION:
            if settings.app_env == "development" and settings.db_reset_on_schema_change:
                log.warning(
                    "Database schema version %s != %s: dropping and recreating "
                    "(development only).", version, SCHEMA_VERSION,
                )
                await conn.run_sync(_drop_everything)
            else:
                raise RuntimeError(
                    f"Database schema version {version} does not match {SCHEMA_VERSION}. "
                    "Recreate the database or migrate it manually."
                )
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text("DELETE FROM lendr_schema WHERE key = 'schema'")
        )
        await conn.execute(
            text("INSERT INTO lendr_schema (key, version) VALUES ('schema', :v)"),
            {"v": SCHEMA_VERSION},
        )


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session."""
    async with AsyncSessionLocal() as session:
        yield session


def get_redis() -> Redis:
    """Return a shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
    return _redis_client


async def close_connections() -> None:
    """Dispose database engine and close Redis client on shutdown."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    await engine.dispose()


async def check_postgres_health() -> dict[str, str]:
    """Verify PostgreSQL connectivity with a lightweight query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}


async def check_redis_health() -> dict[str, str]:
    """Verify Redis connectivity with a PING command."""
    try:
        client = get_redis()
        pong = await client.ping()
        return {"status": "ok" if pong else "error"}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}
