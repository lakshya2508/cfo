"""Provider-neutral language-model contract."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.ai.schemas import ModelCall, ModelStream, ToolCallProposal, ToolDefinition
from app.schemas import EvidenceItem

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ProviderResult[T]:
    value: T
    input_tokens: int | None = None
    output_tokens: int | None = None


class ModelProvider(Protocol):
    """Adapter contract; concrete vendors must implement these methods."""

    name: str

    @property
    def available(self) -> bool:
        """Whether credentials and local configuration allow calls to this provider."""

    async def generate(self, call: ModelCall) -> ProviderResult[str]:
        """Generate unstructured text from a bounded prompt and evidence set."""

    async def generate_structured(
        self, call: ModelCall, output_model: type[T]
    ) -> ProviderResult[T]:
        """Generate output validated against the requested Pydantic schema."""

    def stream(self, call: ModelCall) -> ModelStream:
        """Stream generated text chunks."""

    async def tool_call(
        self, call: ModelCall, tools: Sequence[ToolDefinition]
    ) -> ProviderResult[ToolCallProposal]:
        """Propose one bounded tool call; the application must authorize execution."""


def eligible_evidence(items: Sequence[EvidenceItem]) -> list[EvidenceItem]:
    """Return only evidence that passed validation and model-use policy."""
    return [item for item in items if item.validated and item.model_eligible]
