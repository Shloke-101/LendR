"""FastAPI entrypoint for the LendR coordinator service."""

import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

import app.database as database
from app.config import get_settings
from app.routes import (
    auth,
    circles,
    credits,
    files,
    jobs,
    machines,
    marketplace,
    network,
    rentals,
    settings as settings_routes,
    workers,
    ws,
)
from app.scheduler.dispatcher import scheduler

settings = get_settings()
log = logging.getLogger("lendr")

# Fallback limiter used when Redis is unreachable (per process).
_rate_limit_buckets: dict[str, deque[float]] = defaultdict(deque)
_redis_down_until = 0.0


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.app_env != "development" and (
        settings.jwt_secret_key.startswith("dev-only")
        or settings.node_token_pepper.startswith("dev-only")
    ):
        raise RuntimeError(
            "JWT_SECRET_KEY and NODE_TOKEN_PEPPER must be set to real secrets outside development."
        )
    await database.init_db()
    scheduler.start(database.AsyncSessionLocal)
    try:
        yield
    finally:
        await scheduler.stop()
        await database.close_connections()


app = FastAPI(
    title=f"{settings.app_name} API",
    version="1.0.0",
    description="Coordinator API for the LendR peer-to-peer computing marketplace.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    # In development accept the dashboard on any local port (Vite may move ports).
    allow_origin_regex=(
        r"http://(localhost|127\.0\.0\.1)(:\d+)?" if settings.app_env == "development" else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    """Return validation errors as one readable message plus field details."""
    errors = exc.errors()
    messages = []
    for err in errors:
        msg = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
        field = ".".join(str(p) for p in err.get("loc", [])[1:])
        messages.append(f"{field}: {msg}" if field else msg)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": messages[0] if messages else "Invalid request.", "errors": messages},
    )


@app.exception_handler(DBAPIError)
async def database_error_handler(_: Request, exc: DBAPIError):
    """Database unreachable (restart, network blip): tell clients to retry, not crash."""
    log.warning("Database error: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "The service is temporarily unavailable. Please try again in a moment."},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(OSError)
async def connection_error_handler(request: Request, exc: OSError):
    return await database_error_handler(request, exc)  # type: ignore[arg-type]


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception):
    log.exception("Unhandled error", exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Something went wrong on our side. Please try again."},
    )


async def _over_limit(client_ip: str) -> bool:
    """Fixed one-minute window per client IP, shared through Redis across API
    processes; falls back to an in-process sliding window when Redis is down."""
    global _redis_down_until
    limit = settings.rate_limit_requests_per_minute
    now = time.monotonic()
    if now >= _redis_down_until:
        try:
            redis = database.get_redis()
            key = f"lendr:rl:{client_ip}:{int(time.time() // 60)}"
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 65)
            return count > limit
        except Exception:
            _redis_down_until = now + 30.0
    bucket = _rate_limit_buckets[client_ip]
    while bucket and (now - bucket[0]) > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        return True
    bucket.append(now)
    return False


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path == "/health" or request.url.path.startswith("/ws/") or request.method == "OPTIONS":
        return await call_next(request)
    client_ip = request.client.host if request.client else "unknown"
    if await _over_limit(client_ip):
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests. Please retry in a moment."},
        )
    return await call_next(request)


@app.get("/health", tags=["Monitoring"])
async def health_check():
    """API, PostgreSQL and Redis health."""
    postgres = await database.check_postgres_health()
    redis = await database.check_redis_health()
    overall = "ok" if postgres["status"] == "ok" and redis["status"] == "ok" else "degraded"
    return JSONResponse(
        status_code=status.HTTP_200_OK if overall == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": overall,
            "service": "lendr-api",
            "environment": settings.app_env,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dependencies": {"postgres": postgres, "redis": redis},
        },
    )


for module in (auth, machines, workers, marketplace, jobs, files, rentals, circles, credits, network, settings_routes, ws):
    app.include_router(module.router)
