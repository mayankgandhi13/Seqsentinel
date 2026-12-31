"""Adapter for any OpenAI-compatible chat-completions endpoint (free options included).

One adapter covers:

* a local model served by Ollama (default: ``http://localhost:11434/v1``, no key, no cost);
* hosted free tiers that expose an OpenAI-compatible endpoint (they need a free account key).

It uses only the standard library (no extra dependency). Tool calling follows the
chat-completions format; models that ignore tools can still answer with a JSON object in
their final text, which the reviewer parses as a fallback. Cost is recorded as 0: set
``price_per_mtok`` if a paid endpoint is used.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from seqsentinel.llm.base import LLMResponse, ToolCall, ToolResult, ToolSpec

OLLAMA_URL = "http://localhost:11434/v1"


@dataclass
class OpenAICompatClient:
    model: str
    base_url: str = OLLAMA_URL
    api_key_env: str | None = None  # name of the env var holding the key, if one is needed
    temperature: float = 0.0
    max_tokens: int = 8000
    timeout_s: float = 600.0
    price_per_mtok: tuple[float, float] = (0.0, 0.0)

    def start(self, system: str, tools: list[ToolSpec]) -> _OpenAICompatSession:
        return _OpenAICompatSession(self, tools, [{"role": "system", "content": system}])

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise RuntimeError(f"environment variable {self.api_key_env} is not set")
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            out: dict[str, Any] = json.loads(resp.read())
        return out


@dataclass
class _OpenAICompatSession:
    cfg: OpenAICompatClient
    tools: list[ToolSpec]
    messages: list[dict[str, Any]] = field(default_factory=list)

    def _call(self) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": self.messages,
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
        }
        if self.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in self.tools
            ]
        data = self.cfg._post(payload)
        choice = data["choices"][0]
        msg = choice.get("message") or {}
        raw_calls = msg.get("tool_calls") or []
        # keep the assistant turn as sent, so tool results can refer to its call ids
        turn: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
        if raw_calls:
            turn["tool_calls"] = raw_calls
        self.messages.append(turn)
        calls = []
        for i, c in enumerate(raw_calls):
            fn = c.get("function") or {}
            args = fn.get("arguments") or "{}"
            try:
                parsed = json.loads(args) if isinstance(args, str) else dict(args)
            except json.JSONDecodeError:
                parsed = {"_unparsed_arguments": args}
            calls.append(
                ToolCall(id=c.get("id") or f"call_{i}", name=fn.get("name", ""), input=parsed)
            )
        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        p_in, p_out = self.cfg.price_per_mtok
        return LLMResponse(
            text=msg.get("content") or "",
            tool_calls=calls,
            stop_reason=str(choice.get("finish_reason")),
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=(in_tok * p_in + out_tok * p_out) / 1e6,
            served_model=str(data.get("model") or self.cfg.model),
        )

    def send_user(self, text: str) -> LLMResponse:
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def send_tool_results(self, results: list[ToolResult]) -> LLMResponse:
        for r in results:
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": r.call_id,
                    "content": ("error: " if r.is_error else "") + r.content,
                }
            )
        return self._call()
