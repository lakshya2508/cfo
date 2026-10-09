import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.analytics.indicators import (
    atr,
    bollinger_bands,
    ema,
    historical_volatility,
    macd,
    max_drawdown,
    periodic_returns,
    rate_of_change,
    relative_volume,
    rsi,
    sma,
    volume_analysis,
)
from app.analytics.service import calculate_technical_analytics
from app.main import app
from app.market_data.mock_provider import MockMarketDataProvider
from app.schemas import MarketDataProvenance, OHLCVCandle


def test_sma_and_ema_period_warmup_and_values() -> None:
    assert sma([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]
    assert ema([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]
    assert sma([1, 2], 3) == [None, None]


def test_rsi_defines_rising_falling_flat_and_warmup_series() -> None:
    rising = rsi([float(value) for value in range(15)], 14)
    falling = rsi([float(15 - value) for value in range(15)], 14)
    flat = rsi([100.0] * 15, 14)

    assert rising[:14] == [None] * 14
    assert rising[14] == 100.0
    assert falling[14] == 0.0
    assert flat[14] == 50.0


def test_macd_alignment_and_signal_warmup() -> None:
    line, signal, histogram = macd([float(value) for value in range(50)])

    assert line[24] is None
    assert line[25] is not None
    assert signal[32] is None
    assert signal[33] is not None
    assert histogram[-1] == pytest.approx(line[-1] - signal[-1])


def test_atr_uses_true_range_and_wilder_smoothing() -> None:
    result = atr([10, 12, 13], [8, 9, 11], [9, 11, 12], period=2)

    assert result == [None, 2.5, 2.25]


def test_bollinger_bands_use_population_standard_deviation() -> None:
    lower, middle, upper = bollinger_bands([1, 2, 3], period=2, deviations=2)

    assert lower == [None, 0.5, 1.5]
    assert middle == [None, 1.5, 2.5]
    assert upper == [None, 2.5, 3.5]


def test_volume_average_and_ratio_handle_zero_average() -> None:
    average, ratio = volume_analysis([0, 0, 10], period=2)

    assert average == [None, 0.0, 5.0]
    assert ratio == [None, None, 2.0]
    assert relative_volume([10, 20, 30], period=2) == [None, None, 2.0]


def test_roc_and_daily_weekly_monthly_returns() -> None:
    prices = [100.0 + value for value in range(25)]

    assert rate_of_change(prices, period=2)[-1] == pytest.approx((124 / 122 - 1) * 100)
    returns = periodic_returns(prices, (1, 5, 21))
    assert returns[1] == pytest.approx((124 / 123 - 1) * 100)
    assert returns[5] == pytest.approx((124 / 119 - 1) * 100)
    assert returns[21] == pytest.approx((124 / 103 - 1) * 100)
    assert periodic_returns([100.0], (1,))[1] is None


def test_historical_volatility_and_max_drawdown() -> None:
    flat = historical_volatility([100.0] * 21, period=20)

    assert flat[-1] == 0.0
    assert max_drawdown([100.0, 120.0, 90.0, 110.0]) == pytest.approx(-25.0)
    assert max_drawdown([]) is None


def test_invalid_periods_and_non_finite_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        sma([1.0], 0)
    with pytest.raises(ValueError, match="finite numbers"):
        ema([1.0, float("nan")], 1)
    with pytest.raises(ValueError, match="fast_period"):
        macd([1.0, 2.0], fast_period=26, slow_period=12)


def test_analytics_response_returns_null_for_insufficient_history() -> None:
    async def request() -> tuple[object, object]:
        provider = MockMarketDataProvider()
        instrument = provider.resolve_symbol("TCS")
        assert instrument is not None
        market_data = await provider.get_ohlcv(instrument, 10)
        result = calculate_technical_analytics(
            instrument, market_data.candles, market_data.provenance
        )
        return instrument, result

    _, result = asyncio.run(request())

    assert result.candles_count == 10
    assert result.trend.sma_20 is None
    assert result.momentum.rsi_14 is None
    assert result.provenance.data_mode == "simulated"


def test_analytics_service_rejects_malformed_candles() -> None:
    provider = MockMarketDataProvider()
    instrument = provider.resolve_symbol("TCS")
    assert instrument is not None
    candle = OHLCVCandle(
        timestamp=datetime.now(UTC),
        open=Decimal("100"),
        high=Decimal("99"),
        low=Decimal("95"),
        close=Decimal("98"),
        volume=100,
    )
    provenance = MarketDataProvenance(
        source="unit-test", observed_at=candle.timestamp, freshness="simulated"
    )

    with pytest.raises(ValueError, match="inconsistent"):
        calculate_technical_analytics(instrument, [candle], provenance)


def test_analytics_endpoint_calculates_from_provider_ohlcv() -> None:
    with TestClient(app) as client:
        app.state.market_data_provider = MockMarketDataProvider()
        response = client.get("/market/TCS/analytics?limit=250")

    assert response.status_code == 200
    body = response.json()
    assert body["candles_count"] == 250
    assert body["trend"]["sma_200"] is not None
    assert body["momentum"]["macd"]["histogram"] is not None
    assert body["provenance"]["data_mode"] == "simulated"


def test_analytics_rejects_unknown_symbol_and_invalid_history_limit() -> None:
    with TestClient(app) as client:
        app.state.market_data_provider = MockMarketDataProvider()
        unknown = client.get("/market/UNKNOWN/analytics")
        invalid_limit = client.get("/market/TCS/analytics?limit=251")

    assert unknown.status_code == 404
    assert invalid_limit.status_code == 422
