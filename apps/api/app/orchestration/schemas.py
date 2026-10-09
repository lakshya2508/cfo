"""Typed request, plan, execution trace, and response contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.schemas import FinancialAnalysisResponse
from app.research.schemas import ResearchResponse
from app.schemas import (
    EvidenceItem,
    Instrument,
    MarketStatusResponse,
    PriceResponse,
    TechnicalAnalyticsResponse,
)


class QueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=200)


class PlanStep(BaseModel):
    name: str
    purpose: str
    status: Literal["planned", "completed", "unavailable", "failed", "skipped"] = "planned"


class ToolExecution(BaseModel):
    name: str
    arguments: dict[str, str | int]
    status: Literal["completed", "unavailable", "failed"]
    latency_ms: float
    error_code: str | None = None


class ModelExecution(BaseModel):
    provider: str | None = None
    model: str | None = None
    status: Literal["not_called", "completed", "unavailable", "failed"] = "not_called"
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ExecutionTrace(BaseModel):
    request_id: str
    user_id: str | None = None
    conversation_id: str | None = None
    query_hash: str
    intent: str
    resolved_symbol: str | None = None
    plan: list[PlanStep]
    tools_called: list[ToolExecution]
    model_execution: ModelExecution
    evidence_ids: list[str]
    latency_ms: float
    errors: list[str]
    final_status: Literal["completed", "partial", "unavailable", "unsupported"]
    started_at: datetime
    completed_at: datetime


class QueryResponse(BaseModel):
    status: Literal["completed", "partial", "unavailable", "unsupported"]
    message: str
    intent: str
    instrument: Instrument | None = None
    price: PriceResponse | None = None
    analytics: TechnicalAnalyticsResponse | None = None
    market_status: MarketStatusResponse | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    analysis: FinancialAnalysisResponse | None = None
    research: ResearchResponse | None = None
    trace: ExecutionTrace
