"""HMAC-signed short-lived bearer tokens and configured PBKDF2 users."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.config import Settings

_PBKDF2_ROUNDS = 310_000
_TOKEN_HEADER = {"alg": "HS256", "typ": "JWT"}


class ConfiguredUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=100)
    password_hash: str = Field(min_length=20, max_length=300)
    scopes: list[str] = Field(default_factory=list)


class Principal(BaseModel):
    user_id: str
    scopes: frozenset[str]
    token_id: str
    expires_at: int


class AuthenticationError(ValueError):
    """Credentials or bearer token are invalid or expired."""


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self._secret = settings.auth_jwt_secret.get_secret_value().encode()
        self.token_ttl = settings.auth_access_token_ttl_seconds
        try:
            values = json.loads(settings.auth_users_json)
            self._users = {
                user.username: user for user in map(ConfiguredUser.model_validate, values)
            }
        except (json.JSONDecodeError, TypeError, ValidationError) as error:
            raise ValueError("AUTH_USERS_JSON must contain valid configured users") from error

    @property
    def configured(self) -> bool:
        return len(self._secret) >= 32 and bool(self._users)

    def authenticate(self, username: str, password: SecretStr) -> ConfiguredUser | None:
        user = self._users.get(username)
        password_matches = (
            verify_password(password.get_secret_value(), user.password_hash)
            if user
            else _burn_password_check(password.get_secret_value())
        )
        return user if password_matches else None

    def create_token(self, user: ConfiguredUser) -> tuple[str, int]:
        now = int(time.time())
        expiry = now + self.token_ttl
        header = _encode(_TOKEN_HEADER)
        payload = _encode(
            {
                "sub": user.username,
                "scope": user.scopes,
                "iat": now,
                "exp": expiry,
                "jti": str(uuid4()),
            }
        )
        signing_input = f"{header}.{payload}".encode()
        signature = _b64(hmac.new(self._secret, signing_input, hashlib.sha256).digest())
        return f"{header}.{payload}.{signature}", expiry

    def verify_token(self, token: str) -> Principal:
        try:
            header_part, payload_part, signature = token.split(".")
            signing_input = f"{header_part}.{payload_part}".encode()
            expected = _b64(hmac.new(self._secret, signing_input, hashlib.sha256).digest())
            if not hmac.compare_digest(signature, expected):
                raise AuthenticationError("invalid bearer token")
            header = json.loads(_unb64(header_part))
            payload: dict[str, Any] = json.loads(_unb64(payload_part))
            if header != _TOKEN_HEADER:
                raise AuthenticationError("unsupported bearer token")
            user_id = payload["sub"]
            scopes = payload["scope"]
            token_id = payload["jti"]
            expires_at = int(payload["exp"])
            issued_at = int(payload["iat"])
            now = int(time.time())
            if (
                not isinstance(user_id, str)
                or not isinstance(scopes, list)
                or not all(isinstance(scope, str) for scope in scopes)
                or not isinstance(token_id, str)
                or issued_at > now + 5
                or expires_at <= now
                or expires_at - issued_at > 3600
            ):
                raise AuthenticationError("invalid or expired bearer token")
            return Principal(
                user_id=user_id,
                scopes=frozenset(scopes),
                token_id=token_id,
                expires_at=expires_at,
            )
        except AuthenticationError:
            raise
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            raise AuthenticationError("invalid bearer token") from error


def hash_password(password: str, *, rounds: int = _PBKDF2_ROUNDS) -> str:
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters long")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), rounds)
    return f"pbkdf2_sha256${rounds}${salt}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, rounds_text, salt, expected = password_hash.split("$", maxsplit=3)
        rounds = int(rounds_text)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= rounds <= 2_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), rounds).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _burn_password_check(password: str) -> None:
    hashlib.pbkdf2_hmac("sha256", password.encode(), b"ai.finance-unknown-user", _PBKDF2_ROUNDS)


def _encode(value: dict[str, Any]) -> str:
    return _b64(json.dumps(value, separators=(",", ":")).encode())


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
