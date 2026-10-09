"""Allowlisted, permission-checked tool execution for model-proposed calls."""

import inspect
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.ai.schemas import ToolDefinition

logger = logging.getLogger(__name__)


class ToolCallError(RuntimeError):
    """Base exception for rejected or failed tool calls."""


class UnknownToolError(ToolCallError):
    """Raised when a model proposes a tool absent from the application allowlist."""


class ToolPermissionError(ToolCallError):
    """Raised when the caller lacks the registered permission for a tool."""


class ToolInputError(ToolCallError):
    """Raised when tool arguments fail their Pydantic input contract."""


class ToolOutputError(ToolCallError):
    """Raised when a tool result fails its Pydantic output contract."""


Handler = Callable[[BaseModel], Any | Awaitable[Any]]
_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_.-]{0,119}$")


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    required_permission: str
    handler: Handler


class ToolRegistry:
    """Register explicit tool schemas and validate authorization/input/output at execution."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        if not _TOOL_NAME.fullmatch(tool.name):
            raise ValueError("tool name must use a bounded lowercase namespace")
        if not tool.required_permission.strip():
            raise ValueError("registered tools must require an explicit permission")
        if not issubclass(tool.input_model, BaseModel) or not issubclass(
            tool.output_model, BaseModel
        ):
            raise TypeError("tool input and output contracts must be Pydantic models")
        if tool.name in self._tools:
            raise ValueError(f"tool is already registered: {tool.name}")
        self._tools[tool.name] = tool

    def definitions(self) -> list[ToolDefinition]:
        return [
            ToolDefinition(
                name=tool.name,
                description=tool.description,
                input_schema=tool.input_model.model_json_schema(),
            )
            for tool in sorted(self._tools.values(), key=lambda registered: registered.name)
        ]

    async def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        permissions: frozenset[str],
    ) -> BaseModel:
        """Validate registry membership, permission, arguments, execution, then result."""
        tool = self._tools.get(name)
        if tool is None:
            raise UnknownToolError(f"tool is not allowlisted: {name}")
        if tool.required_permission not in permissions:
            raise ToolPermissionError(f"permission denied for tool: {name}")
        try:
            validated_input = tool.input_model.model_validate(arguments)
        except ValidationError as error:
            raise ToolInputError(f"invalid arguments for tool: {name}") from error

        try:
            raw_result = tool.handler(validated_input)
            if inspect.isawaitable(raw_result):
                raw_result = await raw_result
        except Exception as error:
            logger.exception("tool_execution_failed", extra={"tool_name": name})
            raise ToolCallError(f"tool execution failed: {name}") from error

        try:
            return tool.output_model.model_validate(raw_result)
        except ValidationError as error:
            logger.exception("tool_output_invalid", extra={"tool_name": name})
            raise ToolOutputError(f"tool returned invalid output: {name}") from error
