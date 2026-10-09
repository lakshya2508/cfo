import asyncio
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import app
from app.market_data.mock_provider import MockMarketDataProvider


def test_symbol_resolution_supports_alias_and_exchange_prefix() -> None:
    provider = MockMarketDataProvider()

    instrument = provider.resolve_symbol("BSE:Tata Consultancy Services")

    assert instrument is not None
    assert instrument.symbol == "TCS"
    assert instrument.exchange == "BSE"
    assert instrument.data_mode == "simulated"


def test_symbol_resolution_rejects_unknown_exchange_and_symbol() -> None:
    provider = MockMarketDataProvider()

    assert provider.resolve_symbol("NASDAQ:TCS") is None
    assert provider.resolve_symbol("NOT-A-SYMBOL") is None


def test_mock_ohlcv_is_reproducible_and_marks_data_simulated() -> None:
    provider = MockMarketDataProvider()
    instrument = provider.resolve_symbol("TCS")
    assert instrument is not None

    first = asyncio.run(provider.get_ohlcv(instrument, 5))
    second = asyncio.run(provider.get_ohlcv(instrument, 5))

    first_values = [(c.open, c.high, c.low, c.close, c.volume) for c in first.candles]
    second_values = [(c.open, c.high, c.low, c.close, c.volume) for c in second.candles]
    assert first_values == second_values
    assert len(first.candles) == 5
    assert all(candle.low <= candle.close <= candle.high for candle in first.candles)
    assert first.provenance.data_mode == "simulated"
    assert first.provenance.source == "mock-synthetic"


def test_market_status_discloses_holiday_limitation() -> None:
    provider = MockMarketDataProvider()

    status = asyncio.run(
        provider.get_market_status("NSE", datetime(2026, 10, 1, 6, 0, tzinfo=UTC))
    )

    assert status.exchange == "NSE"
    assert "holidays are not modeled" in status.session_note
    assert status.provenance.freshness == "simulated"


def test_market_price_endpoint_marks_response_as_simulated() -> None:
    with TestClient(app) as client:
        app.state.market_data_provider = MockMarketDataProvider()
        response = client.get("/market/TCS/price")

    assert response.status_code == 200
    assert response.json()["instrument"]["symbol"] == "TCS"
    assert response.json()["provenance"]["data_mode"] == "simulated"


def test_ohlcv_endpoint_enforces_limit_and_unknown_symbols() -> None:
    with TestClient(app) as client:
        app.state.market_data_provider = MockMarketDataProvider()
        too_many = client.get("/market/TCS/ohlcv?limit=251")
        unknown = client.get("/market/UNKNOWN/ohlcv")

    assert too_many.status_code == 422
    assert unknown.status_code == 404


def test_mock_provider_is_rejected_in_production_configuration() -> None:
    with pytest.raises(ValidationError, match="cannot be used in production"):
        Settings(_env_file=None, app_env="production", market_data_provider="mock")
