"""Convert normalized market and analytics responses into evidence items."""

from datetime import datetime

from app.config import get_settings
from app.evidence.ranking import rank_evidence
from app.evidence.validation import validate_evidence
from app.schemas import (
    EvidenceCollection,
    EvidenceItem,
    EvidenceSource,
    PriceResponse,
    TechnicalAnalyticsResponse,
)


def build_market_evidence(
    price: PriceResponse,
    analytics: TechnicalAnalyticsResponse,
) -> EvidenceCollection:
    """Build and validate price and indicator evidence, failing closed on unknown sources."""
    source = _source_for(price.provenance.source)
    analytics_timestamp = analytics.as_of or analytics.provenance.observed_at
    return _collection(
        [
            _price_item(price),
            _technical_item(analytics, analytics_timestamp, source),
        ]
    )


def build_price_evidence(price: PriceResponse) -> list[EvidenceItem]:
    """Create one evaluated price evidence item."""
    return _evaluated([_price_item(price)])


def build_technical_evidence(analytics: TechnicalAnalyticsResponse) -> list[EvidenceItem]:
    """Create one evaluated technical-metrics evidence item."""
    timestamp = analytics.as_of or analytics.provenance.observed_at
    return _evaluated(
        [_technical_item(analytics, timestamp, _source_for(analytics.provenance.source))]
    )


def _price_item(price: PriceResponse) -> EvidenceItem:
    instrument = price.instrument
    return EvidenceItem(
        id=f"price:{instrument.exchange}:{instrument.symbol}:{price.provenance.observed_at.isoformat()}",
        type="market_price",
        source=_source_for(price.provenance.source),
        title=f"{instrument.symbol} market price",
        value=price.model_dump(mode="json", exclude={"instrument", "provenance"}),
        timestamp=price.provenance.observed_at,
        relevance=1.0,
            metadata=_instrument_metadata(
                instrument.symbol, instrument.exchange, price.provenance.data_mode
            ),
    )


def _technical_item(
    analytics: TechnicalAnalyticsResponse, timestamp: datetime, source: EvidenceSource
) -> EvidenceItem:
    instrument = analytics.instrument
    return EvidenceItem(
        id=f"technical:{instrument.exchange}:{instrument.symbol}:{timestamp.isoformat()}",
        type="technical_indicator",
        source=source,
        title=f"{instrument.symbol} calculated technical indicators",
        value=analytics.model_dump(
            mode="json",
            include={"trend", "momentum", "volatility", "volume", "returns"},
        ),
        timestamp=timestamp,
        relevance=0.9,
        metadata=_instrument_metadata(
            instrument.symbol, instrument.exchange, analytics.provenance.data_mode
        ),
    )


def _instrument_metadata(symbol: str, exchange: str, data_mode: str) -> dict[str, str]:
    return {"exchange": exchange, "symbol": symbol, "data_mode": data_mode}


def _evaluated(items: list[EvidenceItem]) -> list[EvidenceItem]:
    processed = [validate_evidence(item) for item in items]
    ranked = rank_evidence(processed)
    return ranked


def _collection(items: list[EvidenceItem]) -> EvidenceCollection:
    ranked = _evaluated(items)
    return EvidenceCollection(
        items=ranked,
        model_eligible_count=sum(item.model_eligible for item in ranked),
    )


def _source_for(source_name: str) -> EvidenceSource:
    """Trust only a known mock or an exact operator-approved source name."""
    if source_name == "mock-synthetic":
        source_type = "mock"
    else:
        import json

        configured = json.loads(get_settings().market_data_source_trust_json)
        source_type = configured.get(source_name, "unknown")
    return EvidenceSource(name=source_name, source_type=source_type)
