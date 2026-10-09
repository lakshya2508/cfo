"""Deterministic checks for structured financial model responses."""

import json
import re
from decimal import Decimal, InvalidOperation

from app.ai.schemas import AnalysisClaim, AnalysisDraft
from app.schemas import EvidenceItem

_PROHIBITED_LANGUAGE = re.compile(
    r"\b(buy|sell|hold|guaranteed?|risk[ -]free|sure[ -]shot)\b|guaranteed\s+returns",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?%?(?![A-Za-z])")


class ModelPolicyViolation(ValueError):
    """Raised when model output conflicts with evidence or financial safety policy."""


def validate_analysis_draft(
    draft: AnalysisDraft,
    evidence: list[EvidenceItem],
    *,
    expected_symbol: str | None = None,
) -> None:
    """Reject uncited claims, unknown evidence IDs, symbol drift, and prohibited language."""
    allowed_ids = {item.id for item in evidence if item.validated and item.model_eligible}
    if not allowed_ids:
        raise ModelPolicyViolation("analysis cannot be grounded without eligible evidence")
    if expected_symbol and draft.symbol and draft.symbol.casefold() != expected_symbol.casefold():
        raise ModelPolicyViolation("model output symbol does not match the resolved instrument")

    claims = _all_claims(draft)
    references = set(draft.summary_evidence_ids)
    for claim in claims:
        references.update(claim.evidence_ids)
    unknown_ids = references - allowed_ids
    if unknown_ids:
        raise ModelPolicyViolation("model output referenced evidence that was not supplied")
    for claim in claims:
        if not claim.evidence_ids:
            raise ModelPolicyViolation("each analysis claim must cite evidence")
        _validate_claim_numbers(claim, evidence)

    _validate_summary_numbers(draft, evidence)

    content = [draft.summary, *(claim.content for claim in claims)]
    if any(_PROHIBITED_LANGUAGE.search(text) for text in content):
        raise ModelPolicyViolation(
            "model output contains prohibited financial recommendation language"
        )


def _all_claims(draft: AnalysisDraft) -> list[AnalysisClaim]:
    return [
        claim
        for field in (
            draft.market_snapshot,
            draft.technical_analysis,
            draft.fundamental_context,
            draft.news_context,
            draft.sector_context,
            draft.observations,
            draft.risks,
        )
        for claim in field
    ]


def _validate_summary_numbers(draft: AnalysisDraft, evidence: list[EvidenceItem]) -> None:
    _validate_numbers(draft.summary, draft.summary_evidence_ids, evidence)


def _validate_claim_numbers(claim: AnalysisClaim, evidence: list[EvidenceItem]) -> None:
    _validate_numbers(claim.content, claim.evidence_ids, evidence)


def _validate_numbers(content: str, evidence_ids: list[str], evidence: list[EvidenceItem]) -> None:
    mentioned = _numeric_values(content)
    if not mentioned:
        return
    allowed: set[Decimal] = set()
    for item in evidence:
        if item.id not in evidence_ids:
            continue
        serialized = json.dumps(
            {
                "value": item.value,
                "metadata": item.metadata,
                "timestamp": item.timestamp.isoformat(),
            },
            ensure_ascii=False,
            allow_nan=False,
        )
        allowed.update(_numeric_values(serialized))
    unsupported = mentioned - allowed
    if unsupported:
        raise ModelPolicyViolation(
            "model output contains numeric values absent from cited evidence"
        )


def _numeric_values(value: str) -> set[Decimal]:
    results: set[Decimal] = set()
    for token in _NUMBER.findall(value):
        try:
            results.add(Decimal(token.replace(",", "").removesuffix("%")).normalize())
        except InvalidOperation:
            continue
    return results
