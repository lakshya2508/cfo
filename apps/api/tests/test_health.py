from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.main import app


def test_liveness_reports_process_status() -> None:
    with TestClient(app) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_and_cache() -> None:
    with TestClient(app) as client:
        connection = AsyncMock()
        engine = MagicMock()
        engine.connect.return_value.__aenter__ = AsyncMock(return_value=connection)
        engine.connect.return_value.__aexit__ = AsyncMock(return_value=None)
        engine.dispose = AsyncMock()
        redis = MagicMock()
        redis.ping = AsyncMock(return_value=True)
        redis.aclose = AsyncMock()
        app.state.db_engine = engine
        app.state.redis = redis

        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "components": {
            "postgres": {"status": "ok", "detail": None},
            "redis": {"status": "ok", "detail": None},
        },
    }


def test_readiness_returns_service_unavailable_when_dependency_fails() -> None:
    with TestClient(app) as client:
        engine = MagicMock()
        engine.connect.side_effect = RuntimeError("database unavailable")
        engine.dispose = AsyncMock()
        redis = MagicMock()
        redis.ping = AsyncMock(side_effect=RuntimeError("cache unavailable"))
        redis.aclose = AsyncMock()
        app.state.db_engine = engine
        app.state.redis = redis

        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "components": {
            "postgres": {"status": "error", "detail": "unavailable"},
            "redis": {"status": "error", "detail": "unavailable"},
        },
    }
