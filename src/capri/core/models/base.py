"""Provider-independent chat model interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from capri.core.cancellation import CancellationToken

Role = Literal["system", "user", "assistant", "tool"]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatMessage:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None  # tool name, for tool-result messages


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass
class ModelResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = ""


@dataclass(frozen=True)
class ModelCapabilities:
    text: bool = True
    tool_calling: bool = False
    structured_output: bool = False
    vision: bool = False
    embeddings: bool = False
    streaming: bool = True
    audio: bool = False
    context_window: int | None = None
    local: bool = False


class ProviderError(Exception):
    """Normalised provider failure. ``kind`` lets callers decide on fallback or messaging."""

    KINDS = ("unavailable", "auth", "rate_limit", "bad_request", "not_found", "server", "timeout", "cancelled",
             "unsupported")

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind if kind in self.KINDS else "server"


TextCallback = Callable[[str], None]


class ModelProvider(ABC):
    provider_id: str = "base"
    display_name: str = "Model"
    is_local: bool = False

    @abstractmethod
    def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        tools: list[dict[str, Any]] | None = None,
        on_text: TextCallback | None = None,
        cancel: CancellationToken | None = None,
        max_tokens: int = 1024,
        temperature: float | None = 0.3,
    ) -> ModelResponse: ...

    @abstractmethod
    def list_models(self) -> list[str]: ...

    def capabilities(self, model: str) -> ModelCapabilities:
        return ModelCapabilities(tool_calling=True, local=self.is_local)

    def health_check(self) -> tuple[bool, str]:
        try:
            models = self.list_models()
        except ProviderError as exc:
            return False, str(exc)
        return True, f"Connected — {len(models)} model(s) available."
