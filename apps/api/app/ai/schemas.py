"""Typed model requests, structured analysis output, and tool calls."""

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import EvidenceItem

ModelTask = Literal["simple", "complex_analysis", "structured_extraction"]
ModelComplexity = Literal["low", "medium", "high"]
ClaimKind = Literal["observed", "calculated", "reported", "interpretation"]


class ModelCall(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    task: ModelTask
    model: str
    system_prompt: str
    user_prompt: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    latency_budget_ms: int = Field(default=15_000, ge=1)
    max_cost_per_1k_tokens: float | None = Field(default=None, ge=0)


class ModelUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class AnalysisClaim(BaseModel):
    kind: ClaimKind
    content: str = Field(min_length=1, max_length=3000)
    evidence_ids: list[str] = Field(min_length=1)


class AnalysisDraft(BaseModel):
    """Model-generated analysis body; trusted metadata is added by the application."""

    symbol: str | None = None
    summary: str = Field(min_length=1, max_length=5000)
    summary_evidence_ids: list[str] = Field(min_length=1)
    market_snapshot: list[AnalysisClaim] = Field(default_factory=list)
    technical_analysis: list[AnalysisClaim] = Field(default_factory=list)
    fundamental_context: list[AnalysisClaim] = Field(default_factory=list)
    news_context: list[AnalysisClaim] = Field(default_factory=list)
    sector_context: list[AnalysisClaim] = Field(default_factory=list)
    observations: list[AnalysisClaim] = Field(default_factory=list)
    risks: list[AnalysisClaim] = Field(default_factory=list)


class EvidenceCitation(BaseModel):
    evidence_id: str
    title: str
    source: str
    citation: str | None
    timestamp: datetime
    freshness: str


class ModelMetadata(BaseModel):
    provider: str
    model: str
    prompt_version: str
    latency_ms: int = Field(ge=0)
    usage: ModelUsage | None = None


class FinancialAnalysisResponse(AnalysisDraft):
    query: str
    symbol: str | None = None
    evidence: list[EvidenceCitation]
    timestamp: datetime
    disclaimer: str
    model_metadata: ModelMetadata


class ToolCallProposal(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallResult(BaseModel):
    name: str
    result: Any


class ToolDefinition(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


ModelStream = AsyncIterator[str]
