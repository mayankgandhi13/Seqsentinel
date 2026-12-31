"""Provider-neutral LLM interface.

The agent loop only talks to ``ChatSession``. Each provider adapter owns its own message
history, so provider-specific state (e.g. thinking blocks that must be sent back unchanged)
never leaks into the loop. Swapping providers = writing one adapter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


class QuotaExhaustedError(RuntimeError):
    """The provider's quota for the current period (e.g. a free tier's daily limit) is used up.

    Benchmark runs stop on this instead of recording the case as failed, so the same command
    can resume later from the first unfinished case.
    """


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    served_model: str = ""


class ChatSession(Protocol):
    def send_user(self, text: str) -> LLMResponse: ...

    def send_tool_results(self, results: list[ToolResult]) -> LLMResponse: ...


class LLMClient(Protocol):
    model: str

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession: ...


# ---------------------------------------------------------------------------
# Scripted fake for tests and dry runs (no network, deterministic)
# ---------------------------------------------------------------------------


@dataclass
class FakeClient:
    """Replays scripted responses. A script item may be a callable receiving the transcript."""

    script: list[LLMResponse | Callable[[list[Any]], LLMResponse]]
    model: str = "fake"
    transcripts: list[list[Any]] = field(default_factory=list)

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession:
        transcript: list[Any] = [("system", system), ("tools", [t.name for t in tools])]
        self.transcripts.append(transcript)
        return _FakeSession(self, transcript)


@dataclass
class _FakeSession:
    client: FakeClient
    transcript: list[Any]

    def _next(self) -> LLMResponse:
        if not self.client.script:
            return LLMResponse(text="", tool_calls=[], stop_reason="end_turn")
        item = self.client.script.pop(0)
        return item(self.transcript) if callable(item) else item

    def send_user(self, text: str) -> LLMResponse:
        self.transcript.append(("user", text))
        return self._next()

    def send_tool_results(self, results: list[ToolResult]) -> LLMResponse:
        self.transcript.append(("tool_results", results))
        return self._next()
