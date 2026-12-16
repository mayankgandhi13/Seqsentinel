"""Claude adapter for the provider-neutral interface (Anthropic Python SDK, Messages API).

We own the agent loop (instead of a hosted agent) because the benchmark needs per-call
token/cost accounting, deterministic tool sets per baseline, and provider swappability.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from seqsentinel.llm.base import LLMResponse, ToolCall, ToolResult, ToolSpec

# USD per million tokens (input, output). From Anthropic's published price list as cached on
# 2026-11-03 - verify current prices before reporting costs in a paper.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-4-8": (5.0, 25.0),
}


@dataclass
class AnthropicClient:
    model: str = "claude-opus-5-5"
    effort: str = "high"
    max_tokens: int = 16000
    # Server-side refusal fallback. The served model is recorded per call so benchmark
    # results can be filtered to a single model if a fallback ever fires.
    use_fallbacks: bool = True
    _client: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        import anthropic  # optional dependency: pip install 'seqsentinel[llm]'

        self._client = self._client or anthropic.Anthropic()

    def start(self, system: str, tools: list[ToolSpec]) -> _AnthropicSession:
        return _AnthropicSession(self, system, tools)


@dataclass
class _AnthropicSession:
    cfg: AnthropicClient
    system: str
    tools: list[ToolSpec]
    messages: list[dict[str, Any]] = field(default_factory=list)

    def _call(self) -> LLMResponse:
        kwargs: dict[str, Any] = dict(
            model=self.cfg.model,
            max_tokens=self.cfg.max_tokens,
            system=self.system,
            messages=self.messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self.cfg.effort},
        )
        if self.tools:
            kwargs["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.input_schema,
                    "strict": True,
                }
                for t in self.tools
            ]
        if self.cfg.use_fallbacks:
            resp = self.cfg._client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            resp = self.cfg._client.messages.create(**kwargs)
        # Keep the assistant content verbatim (thinking blocks must be sent back unchanged).
        self.messages.append({"role": "assistant", "content": resp.content})
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, input=dict(b.input))
            for b in resp.content
            if getattr(b, "type", "") == "tool_use"
        ]
        in_tok = int(resp.usage.input_tokens or 0)
        out_tok = int(resp.usage.output_tokens or 0)
        p_in, p_out = PRICES_PER_MTOK.get(resp.model, PRICES_PER_MTOK.get(self.cfg.model, (0, 0)))
        return LLMResponse(
            text=text,
            tool_calls=calls,
            stop_reason=str(resp.stop_reason),
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=(in_tok * p_in + out_tok * p_out) / 1e6,
            served_model=str(resp.model),
        )

    def send_user(self, text: str) -> LLMResponse:
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def send_tool_results(self, results: list[ToolResult]) -> LLMResponse:
        # All results of one turn go back in a single user message.
        self.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": r.call_id,
                        "content": r.content,
                        "is_error": r.is_error,
                    }
                    for r in results
                ],
            }
        )
        return self._call()
