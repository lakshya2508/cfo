import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel

from app.ai.policy import ModelPolicyViolation, validate_analysis_draft
from app.ai.prompt_manager import UnknownPromptVersion, load_analysis_prompt
from app.ai.providers import ProviderResult
from app.ai.router import (
    ModelProfile,
    ModelProviderError,
    ModelRouter,
    NoAvailableModelError,
    NoEligibleEvidenceError,
)
from app.ai.schemas import AnalysisDraft, ModelCall, ToolCallProposal, ToolDefinition
from app.ai.service import EvidenceUnavailableError, FinancialAnalysisService
from app.ai.tool_registry import (
    RegisteredTool,
    ToolInputError,
    ToolOutputError,
    ToolPermissionError,
    ToolRegistry,
    UnknownToolError,
)
from app.evidence.validation import validate_evidence
from app.schemas import EvidenceItem, EvidenceSource


class FakeProvider:
    def __init__(self, name: str, *, available: bool = True, structured: Any = None) -> None:
        self.name = name
        self.available = available
        self.structured = structured
        self.calls: list[ModelCall] = []

    async def generate(self, call: ModelCall) -> ProviderResult[str]:
        self.calls.append(call)
        return ProviderResult(value="generated")

    async def generate_structured(
        self, call: ModelCall, output_model: type[BaseModel]
    ) -> ProviderResult[BaseModel]:
        self.calls.append(call)
        return ProviderResult(value=self.structured)  # type: ignore[arg-type]

    async def stream(self, call: ModelCall):
        self.calls.append(call)
        yield "one"
        yield "two"

    async def tool_call(
        self, call: ModelCall, tools: list[ToolDefinition]
    ) -> ProviderResult[ToolCallProposal]:
        self.calls.append(call)
        return ProviderResult(
            value=ToolCallProposal(name="market.price", arguments={"symbol": "TCS"})
        )


def profile(
    provider: str,
    model: str,
    *,
    tasks: frozenset[str] = frozenset({"simple", "complex_analysis", "structured_extraction"}),
    latency: int = 1000,
    cost: float = 1.0,
    reasoning: float = 0.5,
) -> ModelProfile:
    return ModelProfile(
        provider_name=provider,
        model_name=model,
        tasks=tasks,  # type: ignore[arg-type]
        max_latency_ms=latency,
        cost_per_1k_tokens=cost,
        reasoning_score=reasoning,
    )


def trusted_evidence(evidence_id: str = "price-1") -> EvidenceItem:
    item = EvidenceItem(
        id=evidence_id,
        type="market_price",
        source=EvidenceSource(name="Exchange Adapter", source_type="authorized_provider"),
        title="Current TCS price",
        value={"price": 100.0},
        timestamp=datetime.now(UTC),
        relevance=1.0,
    )
    return validate_evidence(item)


def analysis_draft(evidence_id: str = "price-1") -> dict[str, Any]:
    return {
        "symbol": "TCS",
        "summary": "The supplied evidence reports a price of INR 100.",
        "summary_evidence_ids": [evidence_id],
        "market_snapshot": [
            {
                "kind": "observed",
                "content": "The reported price is INR 100.",
                "evidence_ids": [evidence_id],
            }
        ],
        "technical_analysis": [],
        "fundamental_context": [],
        "news_context": [],
        "sector_context": [],
        "observations": [],
        "risks": [],
    }


def test_router_selects_cheap_for_simple_and_stronger_for_complex() -> None:
    cheap = FakeProvider("cheap")
    strong = FakeProvider("strong")
    router = ModelRouter(
        {"cheap": cheap, "strong": strong},
        [
            profile("cheap", "fast", cost=0.1, reasoning=0.3),
            profile("strong", "reasoning", cost=1.0, reasoning=0.95),
        ],
    )

    assert router.select_profile("simple").model_name == "fast"
    assert router.select_profile("complex_analysis", complexity="high").model_name == "reasoning"


def test_router_enforces_provider_availability_task_cost_and_latency() -> None:
    offline = FakeProvider("offline", available=False)
    available = FakeProvider("available")
    router = ModelRouter(
        {"offline": offline, "available": available},
        [
            profile("offline", "cheap", cost=0.01),
            profile("available", "slow", latency=5000, cost=0.02),
        ],
    )

    with pytest.raises(NoAvailableModelError):
        router.select_profile("simple", latency_budget_ms=1000)
    with pytest.raises(NoAvailableModelError):
        router.select_profile("simple", max_cost_per_1k_tokens=0.01)


def test_router_loads_profiles_from_json_configuration() -> None:
    provider = FakeProvider("provider")
    router = ModelRouter.from_json_config(
        {"provider": provider},
        '[{"provider_name":"provider","model_name":"m1","tasks":["simple"],'
        '"max_latency_ms":1000,"cost_per_1k_tokens":0.2,"reasoning_score":0.7}]',
    )

    assert router.select_profile("simple").model_name == "m1"
    with pytest.raises(ValueError, match="configuration is invalid"):
        ModelRouter.from_json_config({}, "not-json")


def test_router_validates_structured_output_and_reports_latency() -> None:
    provider = FakeProvider("provider", structured={"value": 5})
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])

    async def invoke():
        return await router.generate_structured(
            task="structured_extraction",
            system_prompt="system",
            user_prompt="extract",
            output_model=SampleOutput,
        )

    result = asyncio.run(invoke())
    assert result.value == SampleOutput(value=5)
    assert result.latency_ms >= 0
    assert result.provider == "provider"


class SampleOutput(BaseModel):
    value: int


def test_router_rejects_malformed_provider_output() -> None:
    provider = FakeProvider("provider", structured={"wrong": "shape"})
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])

    async def invoke():
        await router.generate_structured(
            task="structured_extraction",
            system_prompt="system",
            user_prompt="extract",
            output_model=SampleOutput,
        )

    with pytest.raises(ModelProviderError, match="malformed structured output"):
        asyncio.run(invoke())


def test_router_supports_text_stream_and_tool_proposal_contracts() -> None:
    provider = FakeProvider("provider")
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])

    async def exercise():
        text = await router.generate(task="simple", system_prompt="system", user_prompt="hello")
        chunks = [
            chunk
            async for chunk in router.stream(
                task="simple", system_prompt="system", user_prompt="stream"
            )
        ]
        tool = await router.tool_call(
            task="simple",
            system_prompt="system",
            user_prompt="get price",
            tools=[ToolDefinition(name="market.price", description="price", input_schema={})],
        )
        return text, chunks, tool

    text, chunks, tool = asyncio.run(exercise())
    assert text.value == "generated"
    assert chunks == ["one", "two"]
    assert tool.value.name == "market.price"


def test_router_obeys_latency_timeout() -> None:
    class SlowProvider(FakeProvider):
        async def generate(self, call: ModelCall) -> ProviderResult[str]:
            await asyncio.sleep(0.05)
            return ProviderResult(value="late")

    provider = SlowProvider("provider")
    router = ModelRouter({"provider": provider}, [profile("provider", "model", latency=5)])

    async def invoke():
        await router.generate(
            task="simple",
            system_prompt="system",
            user_prompt="slow",
            latency_budget_ms=5,
        )

    with pytest.raises(ModelProviderError, match="timed out"):
        asyncio.run(invoke())


def test_prompt_loader_reads_versioned_prompt_and_rejects_unknown_version() -> None:
    prompt = load_analysis_prompt("v1")
    assert "Do not provide Buy, Sell, or Hold recommendations" in prompt.system_prompt
    with pytest.raises(UnknownPromptVersion):
        load_analysis_prompt("v999")
    with pytest.raises(UnknownPromptVersion):
        load_analysis_prompt("../../outside")


def test_response_policy_rejects_unknown_evidence_and_recommendations() -> None:
    evidence = [trusted_evidence()]
    invalid_reference = AnalysisDraft.model_validate(analysis_draft("other-id"))
    prohibited = analysis_draft()
    prohibited["summary"] = "Buy TCS now."

    with pytest.raises(ModelPolicyViolation, match="not supplied"):
        validate_analysis_draft(invalid_reference, evidence)
    with pytest.raises(ModelPolicyViolation, match="prohibited"):
        validate_analysis_draft(AnalysisDraft.model_validate(prohibited), evidence)


def test_response_policy_rejects_numbers_absent_from_cited_evidence() -> None:
    draft = analysis_draft()
    draft["summary"] = "The supplied evidence reports a price of INR 101."

    with pytest.raises(ModelPolicyViolation, match="numeric values absent"):
        validate_analysis_draft(AnalysisDraft.model_validate(draft), [trusted_evidence()])


def test_analysis_refuses_simulated_evidence_before_any_provider_call() -> None:
    provider = FakeProvider("provider", structured=analysis_draft())
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])
    service = FinancialAnalysisService(router)
    simulated = EvidenceItem(
        id="mock-price",
        type="market_price",
        source=EvidenceSource(name="mock-synthetic", source_type="mock"),
        title="Synthetic price",
        value={"price": 123.0},
        timestamp=datetime.now(UTC),
        relevance=1.0,
        metadata={"data_mode": "simulated"},
    )

    async def invoke():
        await service.analyze("Analyze TCS", [simulated], symbol="TCS")

    with pytest.raises(EvidenceUnavailableError, match="unable to fetch live data"):
        asyncio.run(invoke())
    assert provider.calls == []


def test_router_does_not_pass_untrusted_evidence_to_complex_analysis_provider() -> None:
    provider = FakeProvider("provider", structured=analysis_draft())
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])
    simulated = EvidenceItem(
        id="simulated",
        type="market_price",
        source=EvidenceSource(name="mock-synthetic", source_type="mock"),
        title="Synthetic price",
        value={"price": 123.0},
        timestamp=datetime.now(UTC),
        relevance=1.0,
        metadata={"data_mode": "simulated"},
    )

    async def invoke():
        await router.generate_structured(
            task="complex_analysis",
            system_prompt="system",
            user_prompt="analyze",
            output_model=AnalysisDraft,
            evidence=[simulated],
        )

    with pytest.raises(NoEligibleEvidenceError):
        asyncio.run(invoke())
    assert provider.calls == []


def test_analysis_returns_citations_and_server_owned_disclaimer() -> None:
    provider = FakeProvider("provider", structured=analysis_draft())
    router = ModelRouter({"provider": provider}, [profile("provider", "model")])
    service = FinancialAnalysisService(router)
    evidence = [trusted_evidence()]

    response = asyncio.run(service.analyze("Analyze TCS", evidence, symbol="TCS"))

    assert response.query == "Analyze TCS"
    assert response.symbol == "TCS"
    assert response.evidence[0].evidence_id == "price-1"
    assert response.evidence[0].source == "Exchange Adapter"
    assert "not a SEBI-registered" in response.disclaimer
    assert response.model_metadata.prompt_version == "v1"
    assert provider.calls[0].evidence[0].id == "price-1"


def test_tool_registry_checks_allowlist_permissions_arguments_and_output() -> None:
    class ToolInput(BaseModel):
        symbol: str

    class ToolOutput(BaseModel):
        price: float

    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            name="market.price",
            description="Fetch a supported market price",
            input_model=ToolInput,
            output_model=ToolOutput,
            required_permission="market.read",
            handler=lambda request: {"price": 100.0} if request.symbol == "TCS" else {"wrong": 1},
        )
    )
    assert registry.definitions()[0].input_schema["properties"]["symbol"]

    async def allowed():
        return await registry.invoke(
            "market.price", {"symbol": "TCS"}, permissions=frozenset({"market.read"})
        )

    assert asyncio.run(allowed()) == ToolOutput(price=100.0)

    async def denied():
        await registry.invoke("market.price", {"symbol": "TCS"}, permissions=frozenset())

    async def invalid_input():
        await registry.invoke(
            "market.price", {"unknown": "TCS"}, permissions=frozenset({"market.read"})
        )

    async def unknown_tool():
        await registry.invoke("shell", {}, permissions=frozenset())

    async def invalid_output():
        await registry.invoke(
            "market.price", {"symbol": "OTHER"}, permissions=frozenset({"market.read"})
        )

    with pytest.raises(ToolPermissionError):
        asyncio.run(denied())
    with pytest.raises(ToolInputError):
        asyncio.run(invalid_input())
    with pytest.raises(UnknownToolError):
        asyncio.run(unknown_tool())
    with pytest.raises(ToolOutputError):
        asyncio.run(invalid_output())
