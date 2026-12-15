"""Stage 1 health endpoint tests."""

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


def test_health_returns_ok_when_dependencies_healthy():
    with (
        patch("app.database.check_postgres_health", new=AsyncMock(return_value={"status": "ok"})),
        patch("app.database.check_redis_health", new=AsyncMock(return_value={"status": "ok"})),
    ):
        client = TestClient(app)
        response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "lendr-api"
    assert payload["dependencies"]["postgres"]["status"] == "ok"
    assert payload["dependencies"]["redis"]["status"] == "ok"


def test_health_returns_503_when_dependency_fails():
    with (
        patch(
            "app.database.check_postgres_health",
            new=AsyncMock(return_value={"status": "error", "detail": "connection refused"}),
        ),
        patch("app.database.check_redis_health", new=AsyncMock(return_value={"status": "ok"})),
    ):
        client = TestClient(app)
        response = client.get("/health")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["dependencies"]["postgres"]["status"] == "error"

