"""Freshness policies for evidence types with explicit age boundaries."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.schemas import EvidenceItem


@dataclass(frozen=True)
class FreshnessPolicy:
    """Age thresholds at which evidence becomes recent, stale, then expired."""

    live_for: timedelta
    stale_after: timedelta
    expire_after: timedelta


FRESHNESS_POLICIES: dict[str, FreshnessPolicy] = {
    "market_price": FreshnessPolicy(
        timedelta(seconds=15), timedelta(minutes=2), timedelta(minutes=15)
    ),
    "intraday_ohlcv": FreshnessPolicy(
        timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30)
    ),
    "daily_ohlcv": FreshnessPolicy(timedelta(hours=24), timedelta(days=3), timedelta(days=7)),
    "technical_indicator": FreshnessPolicy(
        timedelta(hours=24), timedelta(days=3), timedelta(days=7)
    ),
    "news": FreshnessPolicy(timedelta(hours=6), timedelta(days=1), timedelta(days=7)),
    "filing": FreshnessPolicy(timedelta(days=365), timedelta(days=730), timedelta(days=1460)),
    "sector_performance": FreshnessPolicy(
        timedelta(minutes=15), timedelta(hours=1), timedelta(days=1)
    ),
    "company_fundamental": FreshnessPolicy(
        timedelta(days=90), timedelta(days=180), timedelta(days=365)
    ),
    "interpretation": FreshnessPolicy(timedelta(minutes=5), timedelta(hours=1), timedelta(days=1)),
}
_FUTURE_CLOCK_TOLERANCE = timedelta(seconds=5)


def classify_freshness(item: EvidenceItem, now: datetime | None = None) -> str:
    """Classify evidence by type-specific age; synthetic evidence stays simulated."""
    if item.source.source_type == "mock" or item.metadata.get("data_mode") == "simulated":
        return "SIMULATED"
    policy = FRESHNESS_POLICIES[item.type]
    reference_time = now or datetime.now(UTC)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if item.timestamp.tzinfo is None or item.timestamp.utcoffset() is None:
        return "UNKNOWN"
    age = reference_time.astimezone(UTC) - item.timestamp.astimezone(UTC)
    if age < -_FUTURE_CLOCK_TOLERANCE:
        return "UNKNOWN"
    age = max(age, timedelta(0))
    if item.metadata.get("data_mode") == "delayed" and age <= policy.stale_after:
        return "RECENT"
    if age <= policy.live_for:
        return "LIVE"
    if age <= policy.stale_after:
        return "RECENT"
    if age <= policy.expire_after:
        return "STALE"
    return "EXPIRED"
