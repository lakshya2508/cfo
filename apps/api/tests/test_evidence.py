from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.evidence.freshness import classify_freshness
from app.evidence.ranking import rank_evidence
from app.evidence.validation import validate_evidence
from app.main import app
from app.market_data.mock_provider import MockMarketDataProvider
from app.schemas import EvidenceItem, EvidenceSource

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)


def make_evidence(
    *,
    evidence_id: str = "price-1",
    evidence_type: str = "market_price",
    source_type: str = "authorized_provider",
    age: timedelta = timedelta(seconds=1),
    relevance: float = 0.9,
    timestamp: datetime | None = None,
    citation: str | None = None,
    source_url: str | None = None,
    value: object = 123.45,
    metadata: dict[str, object] | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id=evidence_id,
        type=evidence_type,  # type: ignore[arg-type]
        source=EvidenceSource(name="Test Source", source_type=source_type, url=source_url),  # type: ignore[arg-type]
        title="Evidence for a test",
        value=value,
        timestamp=timestamp or NOW - age,
        freshness="UNKNOWN",
        relevance=relevance,
        citation=citation,
        metadata=metadata or {},
    )


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(seconds=15), "LIVE"),
        (timedelta(seconds=16), "RECENT"),
        (timedelta(minutes=2), "RECENT"),
        (timedelta(minutes=2, seconds=1), "STALE"),
        (timedelta(minutes=15), "STALE"),
        (timedelta(minutes=15, seconds=1), "EXPIRED"),
    ],
)
def test_price_freshness_boundaries(age: timedelta, expected: str) -> None:
    assert classify_freshness(make_evidence(age=age), NOW) == expected


def test_freshness_policy_depends_on_evidence_type() -> None:
    price = make_evidence(age=timedelta(hours=36))
    daily_bar = make_evidence(evidence_type="daily_ohlcv", age=timedelta(hours=36))

    assert classify_freshness(price, NOW) == "EXPIRED"
    assert classify_freshness(daily_bar, NOW) == "RECENT"


def test_small_clock_skew_is_tolerated_but_future_timestamp_is_unknown() -> None:
    slightly_future = make_evidence(timestamp=NOW + timedelta(seconds=2))
    far_future = make_evidence(timestamp=NOW + timedelta(seconds=6))

    assert classify_freshness(slightly_future, NOW) == "LIVE"
    assert validate_evidence(slightly_future, NOW).model_eligible is True
    assert classify_freshness(far_future, NOW) == "UNKNOWN"
    assert "timestamp is in the future" in validate_evidence(far_future, NOW).validation_errors


def test_naive_timestamp_is_invalid_and_unknown() -> None:
    item = make_evidence(timestamp=datetime(2026, 10, 1, 12, 0))

    checked = validate_evidence(item, NOW)

    assert checked.freshness == "UNKNOWN"
    assert checked.validated is False
    assert checked.model_eligible is False
    assert "timestamp must include a timezone" in checked.validation_errors


def test_mock_data_is_simulated_and_never_model_eligible() -> None:
    item = make_evidence(source_type="mock", metadata={"data_mode": "simulated"})

    checked = validate_evidence(item, NOW)

    assert checked.validated is True
    assert checked.freshness == "SIMULATED"
    assert checked.model_eligible is False
    assert "synthetic" in (checked.exclusion_reason or "")


def test_news_and_filings_require_a_citation_or_source_url() -> None:
    missing = validate_evidence(make_evidence(evidence_type="news"), NOW)
    cited = validate_evidence(
        make_evidence(evidence_type="news", citation="https://example.test/article"), NOW
    )

    assert missing.validated is False
    assert "requires a citation" in missing.validation_errors[0]
    assert cited.validated is True
    assert cited.model_eligible is True


def test_non_json_values_and_nan_relevance_are_rejected() -> None:
    unserializable = validate_evidence(make_evidence(value=object()), NOW)
    nan_value = make_evidence(value=float("nan"))
    assert unserializable.validated is False
    assert "JSON-serializable" in unserializable.validation_errors[0]
    assert validate_evidence(nan_value, NOW).validated is False
    with pytest.raises(ValidationError):
        make_evidence(relevance=float("nan"))


def test_untrusted_sources_are_valid_but_not_model_eligible() -> None:
    rumor = make_evidence(source_type="user_generated")

    checked = validate_evidence(rumor, NOW)

    assert checked.validated is True
    assert checked.model_eligible is False
    assert "trust is below" in (checked.exclusion_reason or "")


def test_ranking_places_eligible_authoritative_evidence_first_and_scores_it() -> None:
    authoritative = validate_evidence(
        make_evidence(evidence_id="official", source_type="official_exchange", relevance=0.8), NOW
    )
    rumor = validate_evidence(
        make_evidence(evidence_id="rumor", source_type="user_generated", relevance=1.0), NOW
    )
    old_price = validate_evidence(
        make_evidence(evidence_id="old", age=timedelta(minutes=10), relevance=1.0), NOW
    )

    ranked = rank_evidence([rumor, old_price, authoritative])

    assert [item.id for item in ranked] == ["official", "old", "rumor"]
    assert ranked[0].ranking_score == pytest.approx(0.94)
    assert all(item.ranking_score is not None for item in ranked)


def test_expired_filing_is_not_eligible_even_with_official_source() -> None:
    filing = make_evidence(
        evidence_type="filing",
        source_type="official_filing",
        age=timedelta(days=1500),
        source_url="https://example.test/filing",
    )

    checked = validate_evidence(filing, NOW)

    assert checked.validated is True
    assert checked.freshness == "EXPIRED"
    assert checked.model_eligible is False


def test_freshness_rejects_naive_reference_clock() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        classify_freshness(make_evidence(), datetime(2026, 10, 1, 12, 0))


def test_market_evidence_endpoint_returns_validated_but_ineligible_simulated_items() -> None:
    with TestClient(app) as client:
        app.state.market_data_provider = MockMarketDataProvider()
        response = client.get("/market/TCS/evidence?limit=250")

    assert response.status_code == 200
    body = response.json()
    assert body["model_eligible_count"] == 0
    assert [item["type"] for item in body["items"]] == ["market_price", "technical_indicator"]
    assert all(item["validated"] for item in body["items"])
    assert all(not item["model_eligible"] for item in body["items"])
    assert all(item["freshness"] == "SIMULATED" for item in body["items"])
