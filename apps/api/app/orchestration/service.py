"""Deterministic intent/entity handling and bounded, evidence-aware orchestration."""

import hashlib
import logging
import re
import time
from datetime import UTC, datetime
from uuid import uuid4

from app.ai.service import EvidenceUnavailableError, FinancialAnalysisService
from app.analytics.service import calculate_technical_analytics
from app.evidence.builders import build_price_evidence, build_technical_evidence
from app.evidence.ranking import rank_evidence
from app.market_data.provider import MarketDataProvider
from app.observability import (
    MODEL_LATENCY,
    MODEL_TOKENS,
    QUERY_LATENCY,
    QUERY_TOTAL,
    TOOL_LATENCY,
    TOOL_TOTAL,
)
from app.orchestration.schemas import (
    ExecutionTrace,
    ModelExecution,
    PlanStep,
    QueryRequest,
    QueryResponse,
    ToolExecution,
)
from app.research.provider import ResearchProvider
from app.research.schemas import ResearchResponse
from app.research.service import ResearchSourceError, build_research_evidence
from app.schemas import EvidenceItem

logger = logging.getLogger(__name__)
_STATUS = re.compile(r"\b(market status|market open|market closed|is market open)\b", re.I)
_MOVEMENT = re.compile(
    r"\b(why|moving|move|movement|today|surge|falling|fell|gained|dropped)\b", re.I
)
_TECHNICAL = re.compile(r"\b(technical|rsi|macd|sma|ema|indicator|bollinger|atr)\b", re.I)
_PRICE = re.compile(r"\b(price|quote|trading at|current value)\b", re.I)
_COMPARE = re.compile(r"\b(compare|versus|vs\.?|between)\b", re.I)
_NEWS = re.compile(r"\b(news|headlines|reported)\b", re.I)
_FILINGS = re.compile(r"\b(filing|filings|announcement|corporate action)\b", re.I)


def detect_intent(query: str) -> str:
    if _COMPARE.search(query):
        return "compare"
    if _STATUS.search(query):
        return "market_status"
    if _NEWS.search(query):
        return "research_news"
    if _FILINGS.search(query):
        return "research_filings"
    if _MOVEMENT.search(query):
        return "stock_movement"
    if _TECHNICAL.search(query):
        return "technical_analysis"
    if _PRICE.search(query):
        return "stock_price"
    return "stock_analysis"


def resolve_entity(query: str, provider: MarketDataProvider):
    """Try exchange-qualified symbol, then bounded contiguous phrases and tokens."""
    qualified = re.search(r"\b(?:NSE|BSE):[A-Z0-9&._-]+\b", query, re.I)
    if qualified:
        return provider.resolve_symbol(qualified.group(0))
    words = re.findall(r"[A-Za-z][A-Za-z0-9&.-]*", query)
    for width in range(min(4, len(words)), 0, -1):
        for start in range(len(words) - width + 1):
            candidate = " ".join(words[start : start + width])
            instrument = provider.resolve_symbol(candidate)
            if instrument:
                return instrument
    return None


class QueryOrchestrator:
    def __init__(
        self,
        provider: MarketDataProvider,
        analysis_service: FinancialAnalysisService | None = None,
        research_provider: ResearchProvider | None = None,
        research_source_domains: dict[str, set[str]] | None = None,
    ) -> None:
        self.provider = provider
        self.analysis_service = analysis_service
        self.research_provider = research_provider
        self.research_source_domains = research_source_domains or {}

    async def execute(
        self,
        request: QueryRequest,
        *,
        user_id: str | None = None,
        request_id: str | None = None,
    ) -> QueryResponse:
        started_clock = time.perf_counter()
        started_at = datetime.now(UTC)
        request_id = request_id or str(uuid4())
        intent = detect_intent(request.query)
        plan: list[PlanStep] = []
        tools: list[ToolExecution] = []
        errors: list[str] = []
        evidence = []
        instrument = None
        price = analytics = market_status = analysis = None
        research = None
        model = ModelExecution()
        status = "unsupported"
        message = "I could not identify a supported market-data request."

        if intent == "market_status":
            exchange_match = re.search(r"\b(NSE|BSE)\b", request.query, re.I)
            exchange = exchange_match.group(1).upper() if exchange_match else "NSE"
            plan.append(PlanStep(name="market.status", purpose="Read exchange session status"))
            t0 = time.perf_counter()
            try:
                market_status = await self.provider.get_market_status(exchange, datetime.now(UTC))
                tools.append(
                    ToolExecution(
                        name="market.status",
                        arguments={"exchange": exchange},
                        status="completed",
                        latency_ms=_elapsed(t0),
                    )
                )
                plan[-1].status = "completed"
                evidence_message = "Exchange status returned by the configured provider."
                status = (
                    "partial" if market_status.provenance.data_mode == "simulated" else "completed"
                )
                message = evidence_message + (
                    " This is simulated development data." if status == "partial" else ""
                )
            except Exception:
                tools.append(
                    ToolExecution(
                        name="market.status",
                        arguments={"exchange": exchange},
                        status="failed",
                        latency_ms=_elapsed(t0),
                        error_code="provider_error",
                    )
                )
                plan[-1].status = "failed"
                errors.append("market_status_unavailable")
                status, message = "unavailable", "I am currently unable to fetch market status."
        elif intent == "compare":
            status, message = (
                "unsupported",
                "Comparison queries are not supported yet. Ask about one symbol at a time.",
            )
        else:
            plan.append(
                PlanStep(
                    name="entity.resolve", purpose="Resolve a supported exchange-listed instrument"
                )
            )
            instrument = resolve_entity(request.query, self.provider)
            plan[-1].status = "completed" if instrument else "failed"
            if instrument is None:
                errors.append("symbol_unresolved")
                status, message = (
                    "unsupported",
                    "I could not resolve a supported symbol in that request.",
                )
            else:
                want_price = intent in {"stock_price", "stock_analysis", "stock_movement"}
                want_analytics = intent in {
                    "technical_analysis",
                    "stock_analysis",
                    "stock_movement",
                }
                if want_price:
                    plan.append(
                        PlanStep(name="market.price", purpose="Retrieve current provider quote")
                    )
                    t0 = time.perf_counter()
                    try:
                        price = await self.provider.get_price(instrument)
                        tools.append(
                            ToolExecution(
                                name="market.price",
                                arguments={"symbol": instrument.symbol},
                                status="completed",
                                latency_ms=_elapsed(t0),
                            )
                        )
                        plan[-1].status = "completed"
                        evidence.extend(build_price_evidence(price))
                    except Exception:
                        tools.append(
                            ToolExecution(
                                name="market.price",
                                arguments={"symbol": instrument.symbol},
                                status="failed",
                                latency_ms=_elapsed(t0),
                                error_code="provider_error",
                            )
                        )
                        plan[-1].status = "failed"
                        errors.append("price_unavailable")
                if want_analytics:
                    plan.append(
                        PlanStep(
                            name="market.ohlcv",
                            purpose="Retrieve daily candles for deterministic analytics",
                        )
                    )
                    t0 = time.perf_counter()
                    try:
                        ohlcv = await self.provider.get_ohlcv(instrument, 250)
                        tools.append(
                            ToolExecution(
                                name="market.ohlcv",
                                arguments={"symbol": instrument.symbol, "limit": 250},
                                status="completed",
                                latency_ms=_elapsed(t0),
                            )
                        )
                        try:
                            analytics = calculate_technical_analytics(
                                instrument, ohlcv.candles, ohlcv.provenance
                            )
                            plan[-1].status = "completed"
                            evidence.extend(build_technical_evidence(analytics))
                        except ValueError:
                            plan[-1].status = "failed"
                            errors.append("invalid_ohlcv")
                    except Exception:
                        tools.append(
                            ToolExecution(
                                name="market.ohlcv",
                                arguments={"symbol": instrument.symbol, "limit": 250},
                                status="failed",
                                latency_ms=_elapsed(t0),
                                error_code="provider_error",
                            )
                        )
                        plan[-1].status = "failed"
                        errors.append("ohlcv_unavailable")

                if intent in {"stock_movement", "research_news", "research_filings"}:
                    research, research_items = await self._retrieve_research(
                        instrument.symbol,
                        intent,
                        plan,
                        tools,
                        errors,
                    )
                    evidence.extend(research_items)

                evidence = rank_evidence(evidence)
                research_only = intent in {"research_news", "research_filings"}
                simulated = not research_only and (
                    instrument.data_mode == "simulated"
                    or any(item.freshness == "SIMULATED" for item in evidence)
                )
                if simulated:
                    status = "unavailable"
                    message = (
                        "I am currently unable to fetch live data for this asset. "
                        "Returned values are simulated development fixtures."
                    )
                elif intent == "stock_price" and price:
                    status, message = (
                        "completed",
                        "Quote retrieved from the configured market-data provider.",
                    )
                elif intent == "technical_analysis" and analytics:
                    status, message = (
                        "completed",
                        "Technical indicators were calculated from the returned OHLCV data.",
                    )
                elif intent in {"research_news", "research_filings"} and research:
                    has_eligible = any(item.model_eligible for item in evidence)
                    status = "completed" if has_eligible else "unavailable"
                    message = (
                        "Verified research records are available with source citations."
                        if has_eligible
                        else "I am currently unable to fetch verified live research for this asset."
                    )
                elif (
                    intent in {"stock_analysis", "stock_movement"}
                    and self.analysis_service
                    and evidence
                ):
                    plan.append(
                        PlanStep(
                            name="analysis.generate",
                            purpose="Generate a grounded explanation from eligible evidence",
                        )
                    )
                    t0 = time.perf_counter()
                    try:
                        analysis = await self.analysis_service.analyze(
                            request.query, evidence, symbol=instrument.symbol
                        )
                        model.status = "completed"
                        meta = analysis.model_metadata
                        model.provider, model.model = meta.provider, meta.model
                        model.latency_ms = _elapsed(t0)
                        model.input_tokens = (meta.usage or {}).get("input_tokens")
                        model.output_tokens = (meta.usage or {}).get("output_tokens")
                        status = "partial" if intent == "stock_movement" else "completed"
                        message = (
                            "Analysis is grounded in the evidence listed."
                            if status == "completed"
                            else (
                                "Available evidence is summarized; current news, filings, "
                                "and sector context are not configured."
                            )
                        )
                        plan[-1].status = "completed"
                    except (EvidenceUnavailableError, RuntimeError, ValueError):
                        model.status = "unavailable"
                        plan[-1].status = "unavailable"
                        status = "unavailable"
                        message = (
                            "I am currently unable to produce a verified analysis from live, "
                            "eligible evidence."
                        )
                        errors.append("analysis_unavailable")
                else:
                    status = "unavailable"
                    message = (
                        "I am currently unable to fetch the live data needed for this request."
                    )

        completed_at = datetime.now(UTC)
        trace = ExecutionTrace(
            request_id=request_id,
            user_id=user_id,
            conversation_id=request.conversation_id,
            query_hash=hashlib.sha256(request.query.encode()).hexdigest(),
            intent=intent,
            resolved_symbol=instrument.symbol if instrument else None,
            plan=plan,
            tools_called=tools,
            model_execution=model,
            evidence_ids=[item.id for item in evidence],
            latency_ms=round((time.perf_counter() - started_clock) * 1000, 2),
            errors=errors,
            final_status=status,
            started_at=started_at,
            completed_at=completed_at,
        )
        QUERY_TOTAL.labels(intent, status).inc()
        QUERY_LATENCY.labels(intent).observe(trace.latency_ms / 1000)
        for tool in tools:
            TOOL_TOTAL.labels(tool.name, tool.status).inc()
            TOOL_LATENCY.labels(tool.name).observe(tool.latency_ms / 1000)
        if model.latency_ms is not None:
            MODEL_LATENCY.labels(model.status).observe(model.latency_ms / 1000)
        if model.input_tokens is not None:
            MODEL_TOKENS.labels("input").inc(model.input_tokens)
        if model.output_tokens is not None:
            MODEL_TOKENS.labels("output").inc(model.output_tokens)
        logger.info(
            "query_execution_complete",
            extra={
                "request_id": request_id,
                "query_hash": trace.query_hash,
                "intent": intent,
                "tools_called": len(tools),
                "model_status": model.status,
                "latency_ms": trace.latency_ms,
                "error_count": len(errors),
                "final_status": status,
            },
        )
        return QueryResponse(
            status=status,
            message=message,
            intent=intent,
            instrument=instrument,
            price=price,
            analytics=analytics,
            market_status=market_status,
            evidence=evidence,
            analysis=analysis,
            research=research,
            trace=trace,
        )

    async def _retrieve_research(
        self,
        symbol: str,
        intent: str,
        plan: list[PlanStep],
        tools: list[ToolExecution],
        errors: list[str],
    ) -> tuple[ResearchResponse, list[EvidenceItem]]:
        requested = {
            "research_news": ("news",),
            "research_filings": ("filings",),
            "stock_movement": ("news", "filings", "sectors"),
        }[intent]
        if self.research_provider is None:
            for name in requested:
                tool_name = "market.sector_performance" if name == "sectors" else f"research.{name}"
                plan.append(
                    PlanStep(
                        name=tool_name,
                        purpose=f"Retrieve verified {name} context",
                        status="unavailable",
                    )
                )
            errors.append("research_provider_not_configured")
            return (
                ResearchResponse(
                    provider=None,
                    status="unavailable",
                    limitation="No authorized research provider is configured.",
                ),
                [],
            )

        records = {"news": [], "filings": [], "sectors": []}
        evidence: list[EvidenceItem] = []
        methods = {
            "news": lambda: self.research_provider.get_news(symbol, 10),
            "filings": lambda: self.research_provider.get_filings(symbol, 10),
            "sectors": lambda: self.research_provider.get_sector_performance(symbol),
        }
        limitations: list[str] = []
        for kind in requested:
            tool_name = "market.sector_performance" if kind == "sectors" else f"research.{kind}"
            step = PlanStep(name=tool_name, purpose=f"Retrieve verified {kind} context")
            plan.append(step)
            t0 = time.perf_counter()
            try:
                result = await methods[kind]()
                for record in result:
                    try:
                        evidence.extend(
                            build_research_evidence(
                                [record], allowed_source_domains=self.research_source_domains
                            )
                        )
                        records[kind].append(record)
                    except ResearchSourceError:
                        limitations.append(f"{kind} source failed validation")
                        errors.append(f"{kind}_source_rejected")
                tools.append(
                    ToolExecution(
                        name=tool_name,
                        arguments={"symbol": symbol},
                        status="completed",
                        latency_ms=_elapsed(t0),
                    )
                )
                step.status = "completed"
            except ResearchSourceError:
                tools.append(
                    ToolExecution(
                        name=tool_name,
                        arguments={"symbol": symbol},
                        status="failed",
                        latency_ms=_elapsed(t0),
                        error_code="source_rejected",
                    )
                )
                step.status = "failed"
                limitations.append(f"{kind} source failed validation")
                errors.append(f"{kind}_source_rejected")
            except Exception:
                tools.append(
                    ToolExecution(
                        name=tool_name,
                        arguments={"symbol": symbol},
                        status="unavailable",
                        latency_ms=_elapsed(t0),
                        error_code="provider_unavailable",
                    )
                )
                step.status = "unavailable"
                limitations.append(f"{kind} provider unavailable")
                errors.append(f"{kind}_unavailable")

        provider_name = self.research_provider.name
        available = any(records.values())
        if not available and not limitations:
            limitations.append("Provider returned no matching current records.")
        return (
            ResearchResponse(
                provider=provider_name,
                status="available" if available else "unavailable",
                limitation="; ".join(limitations) if limitations else None,
                news=records["news"],
                filings=records["filings"],
                sectors=records["sectors"],
            ),
            evidence,
        )


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
