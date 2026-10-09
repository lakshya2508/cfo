"""Validate and convert provider records into ranked evidence items."""

import hashlib
from datetime import UTC, datetime
from urllib.parse import urlparse

from app.evidence.ranking import rank_evidence
from app.evidence.validation import validate_evidence
from app.research.schemas import FilingRecord, NewsRecord, SectorPerformanceRecord
from app.schemas import EvidenceItem, EvidenceSource

_ALLOWED_DOMAINS: dict[str, set[str]] = {
    "official_filing": {"nseindia.com", "bseindia.com"},
    "official_exchange": {"nseindia.com", "bseindia.com"},
    "authorized_provider": set(),
    "reputable_news": {
        "reuters.com",
        "bloomberg.com",
        "economictimes.indiatimes.com",
        "moneycontrol.com",
        "business-standard.com",
        "livemint.com",
        "thehindubusinessline.com",
    },
}


class ResearchSourceError(ValueError):
    """A provider result did not meet the application's source policy."""


def build_research_evidence(
    records: list[NewsRecord | FilingRecord | SectorPerformanceRecord],
    *,
    now: datetime | None = None,
    allowed_source_domains: dict[str, set[str]] | None = None,
) -> list[EvidenceItem]:
    """Fail closed on non-HTTPS or non-allowlisted sources, then validate freshness."""
    reference_time = now or datetime.now(UTC)
    items: list[EvidenceItem] = []
    for record in records:
        source_type = record.source_type
        source_url = str(record.source_url)
        _validate_source(source_type, source_url, allowed_source_domains or {})
        if isinstance(record, SectorPerformanceRecord):
            kind = "sector_performance"
            timestamp = record.as_of
            title = f"{record.sector} sector index performance"
            value = {"index_symbol": record.index_symbol, "change_percent": record.change_percent}
            symbol = record.index_symbol
        else:
            kind = "filing" if isinstance(record, FilingRecord) else "news"
            timestamp = record.published_at
            title = record.title
            value = {"summary": record.summary, "provider": record.provider}
            symbol = record.symbol
            if isinstance(record, FilingRecord):
                value["filing_category"] = record.filing_category
        item = EvidenceItem(
            id=(
                f"{kind}:{record.provider}:{symbol}:{timestamp.isoformat()}:"
                f"{hashlib.sha256(source_url.encode()).hexdigest()[:12]}"
            ),
            type=kind,
            source=EvidenceSource(
                name=record.source_name,
                source_type=source_type,
                url=source_url,
            ),
            title=title,
            value=value,
            timestamp=timestamp,
            relevance=0.9,
            citation=source_url,
            metadata={
                "provider": record.provider,
                "retrieved_at": record.retrieved_at.isoformat(),
                "data_mode": "provider",
                "sector": record.sector if isinstance(record, SectorPerformanceRecord) else None,
            },
        )
        items.append(validate_evidence(item, reference_time))
    return rank_evidence(items)


def _validate_source(source_type: str, url: str, configured_domains: dict[str, set[str]]) -> None:
    parsed = urlparse(url)
    domain = (parsed.hostname or "").lower().rstrip(".")
    allowed = _ALLOWED_DOMAINS[source_type] | configured_domains.get(source_type, set())
    if parsed.scheme != "https" or not domain:
        raise ResearchSourceError("research sources must use HTTPS")
    if not any(domain == root or domain.endswith(f".{root}") for root in allowed):
        raise ResearchSourceError("research source domain is not allowlisted")
