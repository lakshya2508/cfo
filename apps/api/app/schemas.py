"""Pydantic response schemas for operational endpoints."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LiveHealthResponse(BaseModel):
    status: Literal["ok"]


class ComponentHealth(BaseModel):
    status: Literal["ok", "error"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ok", "error"]
    components: dict[str, ComponentHealth]


class Instrument(BaseModel):
    symbol: str
    exchange: Literal["NSE", "BSE"]
    name: str
    currency: Literal["INR"] = "INR"
    data_mode: Literal["live", "delayed", "simulated"] = "simulated"


class MarketDataProvenance(BaseModel):
    source: str
    observed_at: datetime
    freshness: Literal["live", "delayed", "simulated"] = "simulated"
    data_mode: Literal["live", "delayed", "simulated"] = "simulated"


class PriceResponse(BaseModel):
    instrument: Instrument
    price: Decimal
    previous_close: Decimal
    change: Decimal
    change_percent: Decimal
    volume: int
    provenance: MarketDataProvenance


class OHLCVCandle(BaseModel):
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


class OHLCVResponse(BaseModel):
    instrument: Instrument
    interval: Literal["1d"]
    candles: list[OHLCVCandle]
    provenance: MarketDataProvenance


class MarketStatusResponse(BaseModel):
    exchange: Literal["NSE", "BSE"]
    status: Literal["open", "closed"]
    session_note: str
    provenance: MarketDataProvenance


class MovingAverageAnalytics(BaseModel):
    sma_20: float | None
    sma_50: float | None
    sma_100: float | None
    sma_200: float | None
    ema_20: float | None
    ema_50: float | None


class MACDAnalytics(BaseModel):
    line: float | None
    signal: float | None
    histogram: float | None


class MomentumAnalytics(BaseModel):
    rsi_14: float | None
    macd: MACDAnalytics
    roc_12_percent: float | None


class BollingerAnalytics(BaseModel):
    lower: float | None
    middle: float | None
    upper: float | None


class VolatilityAnalytics(BaseModel):
    atr_14: float | None
    bollinger_20_2: BollingerAnalytics
    historical_volatility_20_annualized_percent: float | None
    max_drawdown_percent: float | None
    period_high: float | None
    period_low: float | None
    distance_from_period_high_percent: float | None
    distance_from_period_low_percent: float | None


class VolumeAnalytics(BaseModel):
    average_20: float | None
    ratio_to_average_20: float | None
    relative_volume_20: float | None


class ReturnAnalytics(BaseModel):
    daily_percent: float | None
    weekly_percent: float | None
    monthly_percent: float | None


class TechnicalAnalyticsResponse(BaseModel):
    instrument: Instrument
    candles_count: int
    as_of: datetime | None
    trend: MovingAverageAnalytics
    momentum: MomentumAnalytics
    volatility: VolatilityAnalytics
    volume: VolumeAnalytics
    returns: ReturnAnalytics
    provenance: MarketDataProvenance


class EvidenceSource(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    source_type: Literal[
        "official_exchange",
        "authorized_provider",
        "official_filing",
        "reputable_news",
        "secondary",
        "user_generated",
        "mock",
        "unknown",
    ]
    url: str | None = None
    license_reference: str | None = None


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    type: Literal[
        "market_price",
        "intraday_ohlcv",
        "daily_ohlcv",
        "technical_indicator",
        "news",
        "filing",
        "sector_performance",
        "company_fundamental",
        "interpretation",
    ]
    source: EvidenceSource
    title: str = Field(min_length=1, max_length=500)
    value: Any
    timestamp: datetime
    freshness: Literal["LIVE", "RECENT", "STALE", "EXPIRED", "UNKNOWN", "SIMULATED"] = "UNKNOWN"
    relevance: float = Field(ge=0.0, le=1.0)
    citation: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    validated: bool = False
    validation_errors: list[str] = Field(default_factory=list)
    model_eligible: bool = False
    exclusion_reason: str | None = None
    ranking_score: float | None = Field(default=None, ge=0.0, le=1.0)


class EvidenceCollection(BaseModel):
    items: list[EvidenceItem]
    model_eligible_count: int = Field(ge=0)
