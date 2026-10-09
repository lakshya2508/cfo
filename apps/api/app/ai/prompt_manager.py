"""Load versioned, reviewable system prompts from package resources."""

import re
from dataclasses import dataclass
from pathlib import Path

PROMPT_VERSION = "v1"
_PROMPT_ROOT = Path(__file__).resolve().parent / "prompt_versions"


class UnknownPromptVersion(ValueError):
    """Raised when the requested prompt version is not packaged."""


@dataclass(frozen=True)
class PromptTemplate:
    version: str
    system_prompt: str


def load_analysis_prompt(version: str = PROMPT_VERSION) -> PromptTemplate:
    """Load the requested static prompt version, rejecting unknown versions."""
    if not re.fullmatch(r"v[1-9][0-9]*", version):
        raise UnknownPromptVersion(f"analysis prompt version is unavailable: {version}")
    path = _PROMPT_ROOT / version / "financial_analyst.md"
    if not path.is_file():
        raise UnknownPromptVersion(f"analysis prompt version is unavailable: {version}")
    return PromptTemplate(version=version, system_prompt=path.read_text(encoding="utf-8").strip())
