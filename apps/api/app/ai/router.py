"""Configurable model selection and provider dispatch."""

import asyncio
import json
import math
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.ai.providers import ModelProvider, ProviderResult
from app.ai.schemas import ModelCall, ModelComplexity, ModelTask, ToolCallProposal, ToolDefinition
from app.evidence.ranking import rank_evidence
from app.evidence.validation import validate_evidence
from app.schemas import EvidenceItem


class NoAvailableModelError(RuntimeError):
    """Raised when no registered provider/model satisfies the route constraints."""


class ModelProviderError(RuntimeError):
    """Raised when a configured provider fails or returns invalid structured output."""


class NoEligibleEvidenceError(RuntimeError):
    """Raised when a financial analysis route has no validated evidence."""


class ModelProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    provider_name: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    tasks: frozenset[ModelTask] = Field(min_length=1)
    max_latency_ms: int = Field(gt=0)
    cost_per_1k_tokens: float = Field(ge=0)
    reasoning_score: float = Field(ge=0, le=1)
    enabled: bool = True


@dataclass(frozen=True)
class RoutedResult[T]:
    provider: str
    model: str
    value: T
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None


class ModelRouter:
    """Select the best available configured profile for a task and dispatch calls."""

    def __init__(
        self,
        providers: dict[str, ModelProvider] | None = None,
        profiles: Sequence[ModelProfile] = (),
    ) -> None:
        self._providers = providers or {}
        self._profiles = tuple(profiles)

    @classmethod
    def from_json_config(cls, providers: dict[str, ModelProvider], config: str) -> "ModelRouter":
        """Build routes from validated JSON configuration, such as an environment value."""
        try:
            raw_profiles = json.loads(config)
            profiles = TypeAdapter(list[ModelProfile]).validate_python(raw_profiles)
        except (json.JSONDecodeError, ValidationError) as error:
            raise ValueError("model profile configuration is invalid") from error
        return cls(providers=providers, profiles=profiles)

    @classmethod
    def from_environment(cls, providers: dict[str, ModelProvider]) -> "ModelRouter":
        """Load route profiles from `MODEL_PROFILES_JSON` after provider adapters are registered."""
        from app.config import get_settings

        return cls.from_json_config(providers, get_settings().model_profiles_json)

    def select_profile(
        self,
        task: ModelTask,
        *,
        latency_budget_ms: int = 15_000,
        complexity: ModelComplexity = "medium",
        max_cost_per_1k_tokens: float | None = None,
    ) -> ModelProfile:
        """Route using task support, availability, latency, complexity, and cost."""
        if latency_budget_ms < 1:
            raise ValueError("latency_budget_ms must be positive")
        if max_cost_per_1k_tokens is not None and (
            not math.isfinite(max_cost_per_1k_tokens) or max_cost_per_1k_tokens < 0
        ):
            raise ValueError("max_cost_per_1k_tokens must be finite and non-negative")
        candidates = [
            profile
            for profile in self._profiles
            if profile.enabled
            and task in profile.tasks
            and profile.max_latency_ms <= latency_budget_ms
            and profile.cost_per_1k_tokens >= 0
            and (
                max_cost_per_1k_tokens is None
                or profile.cost_per_1k_tokens <= max_cost_per_1k_tokens
            )
            and profile.provider_name in self._providers
            and self._providers[profile.provider_name].available
        ]
        if not candidates:
            raise NoAvailableModelError(
                "no configured model meets task, availability, latency, and cost limits"
            )

        if complexity == "high" or task == "complex_analysis":
            return min(candidates, key=_complexity_sort_key)
        return min(candidates, key=_efficiency_sort_key)

    async def generate(
        self,
        *,
        task: ModelTask,
        system_prompt: str,
        user_prompt: str,
        evidence: Sequence[EvidenceItem] = (),
        latency_budget_ms: int = 15_000,
        complexity: ModelComplexity = "medium",
        max_cost_per_1k_tokens: float | None = None,
    ) -> RoutedResult[str]:
        call, profile, provider = self._make_call(
            task,
            system_prompt,
            user_prompt,
            evidence,
            latency_budget_ms,
            complexity,
            max_cost_per_1k_tokens,
        )
        result, latency_ms = await self._dispatch(provider.generate(call), call.latency_budget_ms)
        return self._routed_result(provider, profile, result, latency_ms)

    async def generate_structured[T: BaseModel](
        self,
        *,
        task: ModelTask,
        system_prompt: str,
        user_prompt: str,
        output_model: type[T],
        evidence: Sequence[EvidenceItem] = (),
        latency_budget_ms: int = 15_000,
        complexity: ModelComplexity = "medium",
        max_cost_per_1k_tokens: float | None = None,
    ) -> RoutedResult[T]:
        call, profile, provider = self._make_call(
            task,
            system_prompt,
            user_prompt,
            evidence,
            latency_budget_ms,
            complexity,
            max_cost_per_1k_tokens,
        )
        result, latency_ms = await self._dispatch(
            provider.generate_structured(call, output_model), call.latency_budget_ms
        )
        try:
            validated = output_model.model_validate(result.value)
        except Exception as error:
            raise ModelProviderError("provider returned malformed structured output") from error
        result = ProviderResult(
            value=validated,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
        )
        return self._routed_result(provider, profile, result, latency_ms)

    async def stream(
        self,
        *,
        task: ModelTask,
        system_prompt: str,
        user_prompt: str,
        evidence: Sequence[EvidenceItem] = (),
        latency_budget_ms: int = 15_000,
        complexity: ModelComplexity = "medium",
        max_cost_per_1k_tokens: float | None = None,
    ) -> AsyncIterator[str]:
        call, _, provider = self._make_call(
            task,
            system_prompt,
            user_prompt,
            evidence,
            latency_budget_ms,
            complexity,
            max_cost_per_1k_tokens,
        )
        try:
            async with asyncio.timeout(call.latency_budget_ms / 1000):
                async for chunk in provider.stream(call):
                    yield chunk
        except TimeoutError as error:
            raise ModelProviderError("model streaming timed out") from error
        except Exception as error:
            raise ModelProviderError("model streaming failed") from error

    async def tool_call(
        self,
        *,
        task: ModelTask,
        system_prompt: str,
        user_prompt: str,
        tools: Sequence[ToolDefinition],
        evidence: Sequence[EvidenceItem] = (),
        latency_budget_ms: int = 15_000,
        complexity: ModelComplexity = "medium",
        max_cost_per_1k_tokens: float | None = None,
    ) -> RoutedResult[ToolCallProposal]:
        call, profile, provider = self._make_call(
            task,
            system_prompt,
            user_prompt,
            evidence,
            latency_budget_ms,
            complexity,
            max_cost_per_1k_tokens,
        )
        result, latency_ms = await self._dispatch(
            provider.tool_call(call, tools), call.latency_budget_ms
        )
        return self._routed_result(provider, profile, result, latency_ms)

    def _make_call(
        self,
        task: ModelTask,
        system_prompt: str,
        user_prompt: str,
        evidence: Sequence[EvidenceItem],
        latency_budget_ms: int,
        complexity: ModelComplexity,
        max_cost_per_1k_tokens: float | None,
    ) -> tuple[ModelCall, ModelProfile, ModelProvider]:
        profile = self.select_profile(
            task,
            latency_budget_ms=latency_budget_ms,
            complexity=complexity,
            max_cost_per_1k_tokens=max_cost_per_1k_tokens,
        )
        provider = self._providers[profile.provider_name]
        checked_evidence = [validate_evidence(item) for item in evidence]
        ranked_evidence = rank_evidence(checked_evidence)
        eligible = [item for item in ranked_evidence if item.model_eligible]
        if task == "complex_analysis" and not eligible:
            raise NoEligibleEvidenceError("complex analysis requires current, trusted evidence")
        call = ModelCall(
            task=task,
            model=profile.model_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            evidence=eligible,
            latency_budget_ms=latency_budget_ms,
            max_cost_per_1k_tokens=max_cost_per_1k_tokens,
        )
        return call, profile, provider

    @staticmethod
    async def _dispatch[T](awaitable, timeout_ms: int) -> tuple[ProviderResult[T], int]:
        started = perf_counter()
        try:
            result = await asyncio.wait_for(awaitable, timeout=timeout_ms / 1000)
            latency_ms = round((perf_counter() - started) * 1000)
            return result, latency_ms
        except TimeoutError as error:
            raise ModelProviderError("model provider timed out") from error
        except ModelProviderError:
            raise
        except Exception as error:
            raise ModelProviderError("model provider call failed") from error

    @staticmethod
    def _routed_result[T](
        provider: ModelProvider, profile: ModelProfile, result: ProviderResult[T], latency_ms: int
    ) -> RoutedResult[T]:
        return RoutedResult(
            provider=provider.name,
            model=profile.model_name,
            value=result.value,
            latency_ms=latency_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
        )


def _complexity_sort_key(profile: ModelProfile) -> tuple[float, float, int, str, str]:
    return (
        -profile.reasoning_score,
        profile.cost_per_1k_tokens,
        profile.max_latency_ms,
        profile.provider_name,
        profile.model_name,
    )


def _efficiency_sort_key(profile: ModelProfile) -> tuple[float, int, float, str, str]:
    return (
        profile.cost_per_1k_tokens,
        profile.max_latency_ms,
        -profile.reasoning_score,
        profile.provider_name,
        profile.model_name,
    )
