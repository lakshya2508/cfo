"""Compose deterministic indicators into an API response."""

import math
from collections.abc import Sequence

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
from app.schemas import (
    BollingerAnalytics,
    Instrument,
    MACDAnalytics,
    MarketDataProvenance,
    MomentumAnalytics,
    MovingAverageAnalytics,
    OHLCVCandle,
    ReturnAnalytics,
    TechnicalAnalyticsResponse,
    VolatilityAnalytics,
    VolumeAnalytics,
)


def calculate_technical_analytics(
    instrument: Instrument,
    candles: Sequence[OHLCVCandle],
    provenance: MarketDataProvenance,
) -> TechnicalAnalyticsResponse:
    """Calculate all published Phase 3 metrics from normalized OHLCV candles."""
    if any(
        candles[index].timestamp >= candles[index + 1].timestamp
        for index in range(len(candles) - 1)
    ):
        raise ValueError("candles must have unique timestamps in chronological order")

    closes = [float(candle.close) for candle in candles]
    highs = [float(candle.high) for candle in candles]
    lows = [float(candle.low) for candle in candles]
    volumes = [float(candle.volume) for candle in candles]
    if any(
        not math.isfinite(value) for series in (closes, highs, lows, volumes) for value in series
    ):
        raise ValueError("OHLCV values must all be finite")
    if any(close <= 0 for close in closes):
        raise ValueError("closing prices must be greater than zero")
    if any(
        candle.high < max(candle.open, candle.close)
        or candle.low > min(candle.open, candle.close)
        or candle.high < candle.low
        or candle.volume < 0
        for candle in candles
    ):
        raise ValueError("candle OHLCV values are inconsistent")

    trend = MovingAverageAnalytics(
        sma_20=_last(sma(closes, 20)),
        sma_50=_last(sma(closes, 50)),
        sma_100=_last(sma(closes, 100)),
        sma_200=_last(sma(closes, 200)),
        ema_20=_last(ema(closes, 20)),
        ema_50=_last(ema(closes, 50)),
    )
    macd_line, macd_signal, macd_histogram = macd(closes)
    momentum = MomentumAnalytics(
        rsi_14=_last(rsi(closes, 14)),
        macd=MACDAnalytics(
            line=_last(macd_line), signal=_last(macd_signal), histogram=_last(macd_histogram)
        ),
        roc_12_percent=_last(rate_of_change(closes, 12)),
    )
    lower, middle, upper = bollinger_bands(closes, 20, 2)
    average_volume, volume_ratio = volume_analysis(volumes, 20)
    period_returns = periodic_returns(closes, (1, 5, 21))
    daily, weekly, monthly = (period_returns[period] for period in (1, 5, 21))

    if closes:
        period_high = max(highs)
        period_low = min(lows)
        last_close = closes[-1]
        distance_high = (last_close / period_high - 1.0) * 100.0
        distance_low = (last_close / period_low - 1.0) * 100.0
    else:
        period_high = period_low = distance_high = distance_low = None

    return TechnicalAnalyticsResponse(
        instrument=instrument,
        candles_count=len(candles),
        as_of=candles[-1].timestamp if candles else None,
        trend=trend,
        momentum=momentum,
        volatility=VolatilityAnalytics(
            atr_14=_last(atr(highs, lows, closes, 14)),
            bollinger_20_2=BollingerAnalytics(
                lower=_last(lower), middle=_last(middle), upper=_last(upper)
            ),
            historical_volatility_20_annualized_percent=_last(historical_volatility(closes, 20)),
            max_drawdown_percent=max_drawdown(closes),
            period_high=period_high,
            period_low=period_low,
            distance_from_period_high_percent=distance_high,
            distance_from_period_low_percent=distance_low,
        ),
        volume=VolumeAnalytics(
            average_20=_last(average_volume),
            ratio_to_average_20=_last(volume_ratio),
            relative_volume_20=_last(relative_volume(volumes, 20)),
        ),
        returns=ReturnAnalytics(
            daily_percent=daily, weekly_percent=weekly, monthly_percent=monthly
        ),
        provenance=provenance,
    )


def _last(values: Sequence[float | None]) -> float | None:
    return values[-1] if values else None
