"""Evidence validation and model-eligibility policy."""

import json
import math
from datetime import UTC, datetime, timedelta

from app.evidence.freshness import classify_freshness
from app.schemas import EvidenceItem

SOURCE_TRUST: dict[str, float] = {
    "official_exchange": 1.0,
    "official_filing": 0.98,
    "authorized_provider": 0.95,
    "reputable_news": 0.78,
    "secondary": 0.55,
    "user_generated": 0.1,
    "mock": 0.0,
    "unknown": 0.0,
}
MINIMUM_MODEL_SOURCE_TRUST = 0.5
_CITATION_REQUIRED_TYPES = {"news", "filing", "company_fundamental"}
_FUTURE_CLOCK_TOLERANCE = timedelta(seconds=5)


def validate_evidence(item: EvidenceItem, now: datetime | None = None) -> EvidenceItem:
    """Validate structure and provenance, then decide whether evidence may ground a model."""
    reference_time = now or datetime.now(UTC)
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    errors: list[str] = []
    if item.timestamp.tzinfo is None or item.timestamp.utcoffset() is None:
        errors.append("timestamp must include a timezone")
    elif item.timestamp.astimezone(UTC) - reference_time.astimezone(UTC) > (
        _FUTURE_CLOCK_TOLERANCE
    ):
        errors.append("timestamp is in the future")
    if item.type in _CITATION_REQUIRED_TYPES and not item.citation and not item.source.url:
        errors.append("reported evidence requires a citation or source URL")
    if not math.isfinite(item.relevance) or not 0.0 <= item.relevance <= 1.0:
        errors.append("relevance must be finite and between 0 and 1")
    try:
        json.dumps(item.value, allow_nan=False)
        json.dumps(item.metadata, allow_nan=False)
    except (TypeError, ValueError):
        errors.append("value and metadata must be JSON-serializable")

    freshness = classify_freshness(item, reference_time)
    source_trust = SOURCE_TRUST[item.source.source_type]
    validated = not errors
    freshness_usable = freshness in {"LIVE", "RECENT"}
    source_usable = source_trust >= MINIMUM_MODEL_SOURCE_TRUST
    model_eligible = validated and freshness_usable and source_usable

    exclusion_reason = None
    if errors:
        exclusion_reason = "; ".join(errors)
    elif freshness == "SIMULATED":
        exclusion_reason = "synthetic development data cannot ground financial analysis"
    elif not source_usable:
        exclusion_reason = "source trust is below the model-use threshold"
    elif not freshness_usable:
        exclusion_reason = f"evidence freshness is {freshness.lower()}"

    return item.model_copy(
        update={
            "freshness": freshness,
            "validated": validated,
            "validation_errors": errors,
            "model_eligible": model_eligible,
            "exclusion_reason": exclusion_reason,
        }
    )
