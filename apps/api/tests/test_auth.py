"""Authentication token and password-hashing contract tests."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.rate_limit import enforce_rate_limit
from app.auth.security import (
    AuthenticationError,
    AuthService,
    hash_password,
    verify_password,
)
from app.config import Settings
from app.main import app
from app.market_data.mock_provider import MockMarketDataProvider
from app.orchestration.service import QueryOrchestrator


class MemoryRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.values: dict[str, str] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, seconds: int) -> None:
        return None

    async def exists(self, key: str) -> int:
        return int(key in self.values)

    async def set(self, key: str, value: str, ex: int) -> None:
        self.values[key] = value

    async def aclose(self) -> None:
        return None


def make_service() -> AuthService:
    password_hash = hash_password("correct horse battery staple", rounds=100_000)
    users = [
        {
            "username": "analyst",
            "password_hash": password_hash,
            "scopes": ["analysis:query"],
        }
    ]
    return AuthService(
        Settings(
            auth_jwt_secret=SecretStr("unit-test-secret-value-32-characters-minimum"),
            auth_users_json=json.dumps(users),
        )
    )


def test_password_hash_and_signed_token_round_trip() -> None:
    service = make_service()
    user = service.authenticate("analyst", SecretStr("correct horse battery staple"))
    assert user is not None
    token, _ = service.create_token(user)

    principal = service.verify_token(token)

    assert principal.user_id == "analyst"
    assert principal.scopes == {"analysis:query"}
    assert verify_password("correct horse battery staple", user.password_hash)
    assert not verify_password("wrong password", user.password_hash)


def test_token_signature_tampering_is_rejected() -> None:
    service = make_service()
    user = service.authenticate("analyst", SecretStr("correct horse battery staple"))
    assert user is not None
    token, _ = service.create_token(user)
    header, payload, signature = token.split(".")

    with pytest.raises(AuthenticationError):
        service.verify_token(f"{header}.{payload}.{signature[:-1]}x")


def test_invalid_hash_formats_fail_closed() -> None:
    assert not verify_password("password", "plain-text-password")
    with pytest.raises(ValueError, match="12 characters"):
        hash_password("short")


def test_login_scope_query_and_logout_revocation() -> None:
    with TestClient(app) as client:
        redis = MemoryRedis()
        app.state.auth_service = make_service()
        app.state.redis = redis
        provider = MockMarketDataProvider()
        app.state.market_data_provider = provider
        app.state.query_orchestrator = QueryOrchestrator(provider)

        login = client.post(
            "/auth/token",
            json={"username": "analyst", "password": "correct horse battery staple"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        response = client.post("/analysis/query", json={"query": "Price of TCS"}, headers=headers)
        assert response.status_code == 200
        assert response.json()["trace"]["user_id"] == "analyst"
        assert client.post("/auth/logout", headers=headers).status_code == 204
        assert (
            client.post(
                "/analysis/query", json={"query": "Price of TCS"}, headers=headers
            ).status_code
            == 401
        )


@pytest.mark.asyncio
async def test_rate_limit_rejects_requests_over_quota() -> None:
    redis = MemoryRedis()
    await enforce_rate_limit(redis, namespace="test", identity="user", limit=1)

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        await enforce_rate_limit(redis, namespace="test", identity="user", limit=1)
    assert error.value.status_code == 429
