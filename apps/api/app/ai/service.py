"""Evidence-gated structured financial analysis."""

from datetime import UTC, datetime

from app.ai.policy import ModelPolicyViolation, validate_analysis_draft
from app.ai.prompt_manager import PROMPT_VERSION, load_analysis_prompt
from app.ai.router import ModelRouter
from app.ai.schemas import AnalysisDraft, EvidenceCitation, FinancialAnalysisResponse, ModelMetadata
from app.evidence.ranking import rank_evidence
from app.evidence.validation import validate_evidence
from app.schemas import EvidenceItem

DISCLAIMER = (
    "ai.finance provides analytical and educational market insights. "
    "It is not a SEBI-registered investment adviser and does not provide "
    "personalized investment advice."
)


class EvidenceUnavailableError(RuntimeError):
    """Raised when no validated, current, trusted evidence can support a model call."""


class FinancialAnalysisService:
    """Run model analysis only against evidence that passes current application policy."""

    def __init__(self, router: ModelRouter, prompt_version: str = PROMPT_VERSION) -> None:
        self.router = router
        self.prompt = load_analysis_prompt(prompt_version)

    async def analyze(
        self,
        query: str,
        evidence: list[EvidenceItem],
        *,
        symbol: str | None = None,
        latency_budget_ms: int = 15_000,
        max_cost_per_1k_tokens: float | None = None,
    ) -> FinancialAnalysisResponse:
        """Validate evidence, call a structured provider, enforce policy, and add metadata."""
        if not query.strip():
            raise ValueError("query must not be empty")
        checked = [validate_evidence(item) for item in evidence]
        eligible = [item for item in rank_evidence(checked) if item.model_eligible]
        if not eligible:
            raise EvidenceUnavailableError(
                "I am currently unable to fetch live data for this asset. "
                "No eligible evidence is available."
            )

        routed = await self.router.generate_structured(
            task="complex_analysis",
            system_prompt=self.prompt.system_prompt,
            user_prompt=query.strip(),
            output_model=AnalysisDraft,
            evidence=eligible,
            latency_budget_ms=latency_budget_ms,
            complexity="high",
            max_cost_per_1k_tokens=max_cost_per_1k_tokens,
        )
        draft = routed.value
        validate_analysis_draft(draft, eligible, expected_symbol=symbol)

        used_ids = set(draft.summary_evidence_ids)
        for claims in (
            draft.market_snapshot,
            draft.technical_analysis,
            draft.fundamental_context,
            draft.news_context,
            draft.sector_context,
            draft.observations,
            draft.risks,
        ):
            for claim in claims:
                used_ids.update(claim.evidence_ids)
        used_evidence = [item for item in eligible if item.id in used_ids]
        response_data = draft.model_dump()
        response_data.update(
            {
                "query": query.strip(),
                "symbol": symbol or draft.symbol,
                "evidence": [
                    EvidenceCitation(
                        evidence_id=item.id,
                        title=item.title,
                        source=item.source.name,
                        citation=item.citation or item.source.url,
                        timestamp=item.timestamp,
                        freshness=item.freshness,
                    ).model_dump()
                    for item in used_evidence
                ],
                "timestamp": datetime.now(UTC),
                "disclaimer": DISCLAIMER,
                "model_metadata": ModelMetadata(
                    provider=routed.provider,
                    model=routed.model,
                    prompt_version=self.prompt.version,
                    latency_ms=routed.latency_ms,
                    usage=(
                        {
                            "input_tokens": routed.input_tokens,
                            "output_tokens": routed.output_tokens,
                        }
                        if routed.input_tokens is not None or routed.output_tokens is not None
                        else None
                    ),
                ).model_dump(),
            }
        )
        return FinancialAnalysisResponse.model_validate(response_data)


__all__ = ["EvidenceUnavailableError", "FinancialAnalysisService", "ModelPolicyViolation"]
