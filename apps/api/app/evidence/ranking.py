"""Deterministic evidence scoring and ordering."""

from datetime import datetime

from app.evidence.validation import SOURCE_TRUST
from app.schemas import EvidenceItem

_FRESHNESS_SCORE = {
    "LIVE": 1.0,
    "RECENT": 0.8,
    "STALE": 0.4,
    "EXPIRED": 0.0,
    "UNKNOWN": 0.0,
    "SIMULATED": 0.0,
}


def score_evidence(item: EvidenceItem) -> float:
    """Score source trust, freshness, and relevance on a documented 0–1 scale."""
    score = (
        0.4 * SOURCE_TRUST[item.source.source_type]
        + 0.3 * _FRESHNESS_SCORE[item.freshness]
        + 0.3 * item.relevance
    )
    return round(score, 6) if item.validated else 0.0


def rank_evidence(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Return validated, model-eligible evidence first, then other evidence by score."""
    scored = [item.model_copy(update={"ranking_score": score_evidence(item)}) for item in items]
    return sorted(
        scored,
        key=lambda item: (
            item.model_eligible,
            item.ranking_score or 0.0,
            _timestamp_score(item.timestamp),
            item.id,
        ),
        reverse=True,
    )


def _timestamp_score(timestamp: datetime) -> float:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return 0.0
    return timestamp.timestamp()
