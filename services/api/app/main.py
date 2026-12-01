"""FastAPI entrypoint for the LendR coordinator service."""

import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import app.database as database
from app.config import get_settings
from app.routes import auth, jobs, nodes, points, settings as settings_routes, ws
from app.scheduler.dispatcher import scheduler

settings = get_settings()

_rate_limit_buckets: dict[str, deque[float]] = defaultdict(deque)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize schema, start scheduler loop, and close connections cleanly."""
    log = logging.getLogger("lendr")
    if settings.app_env != "development" and (
        settings.jwt_secret_key.startswith("dev-only")
        or settings.node_token_pepper.startswith("dev-only")
    ):
        log.warning("JWT_SECRET_KEY / NODE_TOKEN_PEPPER still use dev defaults; set real secrets.")
    try:
        await database.init_db()
    except Exception:
        # Allows /health inspection when the DB is unreachable at startup
        log.exception("Database initialisation failed")
    scheduler.start(database.AsyncSessionLocal)
    try:
        yield
    finally:
        await scheduler.stop()
        await database.close_connections()


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.2.0",
    description="Distributed computing coordinator API for LendR.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    # In development, accept the dashboard on any local port (Vite moves to 5174,
    # 5175, ... when 5173 is already taken).
    allow_origin_regex=(
        r"http://(localhost|127\.0\.0\.1)(:\d+)?" if settings.app_env == "development" else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Apply basic per-IP sliding-window rate limiting to API routes."""
    if request.url.path == "/health" or request.url.path.startswith("/ws/"):
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = 60.0
    bucket = _rate_limit_buckets[client_ip]

    while bucket and (now - bucket[0]) > window:
        bucket.popleft()

    if len(bucket) >= settings.rate_limit_requests_per_minute:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Rate limit exceeded. Please retry shortly."},
        )

    bucket.append(now)
    return await call_next(request)


@app.get("/health", tags=["Monitoring"])
async def health_check():
    """Report API, PostgreSQL, and Redis health status."""
    postgres = await database.check_postgres_health()
    redis = await database.check_redis_health()
    overall = "ok" if postgres["status"] == "ok" and redis["status"] == "ok" else "degraded"
    http_status = status.HTTP_200_OK if overall == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=http_status,
        content={
            "status": overall,
            "service": "lendr-api",
            "environment": settings.app_env,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dependencies": {
                "postgres": postgres,
                "redis": redis,
            },
        },
    )


app.include_router(auth.router)
app.include_router(nodes.router)
app.include_router(jobs.router)
app.include_router(points.router)
app.include_router(settings_routes.router)
app.include_router(ws.router)
