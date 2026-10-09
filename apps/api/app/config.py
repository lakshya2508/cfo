"""Validated service configuration."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ai.finance API"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    database_url: str = (
        "postgresql+psycopg://ai_finance:local_dev_only_change_me@localhost:5432/ai_finance"
    )
    redis_url: str = "redis://localhost:6379/0"
    market_data_provider: str = "mock"
    market_data_source_trust_json: str = "{}"
    nse_stockwise_username: str = ""
    nse_stockwise_private_key_path: Path | None = None
    nse_stockwise_known_hosts_path: Path | None = None
    nse_stockwise_symbols: str = ""
    nse_stockwise_poll_seconds: int = 60
    nse_stockwise_max_age_seconds: int = 180
    nse_stockwise_remote_root: str = ""
    model_profiles_json: str = "[]"
    auth_jwt_secret: SecretStr = SecretStr("")
    auth_users_json: str = "[]"
    auth_access_token_ttl_seconds: int = 900
    auth_login_rate_limit: int = 5
    auth_query_rate_limit: int = 60
    metrics_bearer_token: SecretStr = SecretStr("")
    otel_exporter_otlp_endpoint: str = ""

    @model_validator(mode="after")
    def prevent_mock_provider_in_production(self) -> "Settings":
        if self.app_env == "production" and self.market_data_provider == "mock":
            raise ValueError("the mock market-data provider cannot be used in production")
        if self.app_env in {"staging", "production"}:
            if len(self.auth_jwt_secret.get_secret_value()) < 32:
                raise ValueError("AUTH_JWT_SECRET must contain at least 32 characters")
            try:
                configured_users = json.loads(self.auth_users_json)
            except json.JSONDecodeError as error:
                raise ValueError("AUTH_USERS_JSON must be valid JSON") from error
            if not isinstance(configured_users, list) or not configured_users:
                raise ValueError("at least one AUTH_USERS_JSON user must be configured")
        try:
            source_trust = json.loads(self.market_data_source_trust_json)
        except json.JSONDecodeError as error:
            raise ValueError("MARKET_DATA_SOURCE_TRUST_JSON must be valid JSON") from error
        allowed_source_types = {"official_exchange", "authorized_provider"}
        if not isinstance(source_trust, dict) or any(
            not isinstance(name, str) or not name.strip() or trust not in allowed_source_types
            for name, trust in source_trust.items()
        ):
            raise ValueError(
                "market data source trust must map exact source names to official_exchange "
                "or authorized_provider"
            )
        if not 60 <= self.auth_access_token_ttl_seconds <= 3600:
            raise ValueError("auth access-token lifetime must be between 60 and 3600 seconds")
        if self.auth_login_rate_limit < 1 or self.auth_query_rate_limit < 1:
            raise ValueError("authentication rate limits must be positive")
        if self.nse_stockwise_poll_seconds < 10:
            raise ValueError("NSE stock-wise poll interval must be at least 10 seconds")
        if self.nse_stockwise_max_age_seconds < self.nse_stockwise_poll_seconds:
            raise ValueError("NSE stock-wise maximum age must be at least the poll interval")
        return self

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
