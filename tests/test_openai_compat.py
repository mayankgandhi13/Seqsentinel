"""OpenAI-compatible adapter against a local fake server (no network, no model)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from seqsentinel.bench.score import load_labels
from seqsentinel.bundle import AnalysisBundle
from seqsentinel.llm.openai_compat_client import OpenAICompatClient
from seqsentinel.llm.reviewers import Reviewer
from seqsentinel.models import ErrorType

FINDING = {
    "error_type": "missing_multiple_testing",
    "severity": "error",
    "confidence": 0.9,
    "message": "raw p-values used for significance",
    "evidence": ["pvalue < 0.05"],
    "locations": [{"file": "de_analysis.py", "line": 30}],
}


def _reply(tool: str, args: dict[str, Any], call_id: str) -> dict[str, Any]:
    return {
        "model": "fake-local-7b",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": tool, "arguments": json.dumps(args)},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 50, "completion_tokens": 10},
    }


@pytest.fixture
def server() -> Iterator[tuple[str, list[dict[str, Any]], list[dict[str, str]]]]:
    requests: list[dict[str, Any]] = []
    headers: list[dict[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            assert self.path == "/v1/chat/completions"
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            headers.append(dict(self.headers))
            # turn 1: browse files; turn 2: submit
            if len(requests) == 1 and any(
                t["function"]["name"] == "list_files" for t in body.get("tools", [])
            ):
                out = _reply("list_files", {}, "c1")
            else:
                out = _reply("submit_findings", {"findings": [FINDING]}, "c2")
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1", requests, headers
    httpd.shutdown()


def _mtc_case(bench: Path) -> Path:
    for cid, lab in load_labels(bench).items():
        if any(e.error_type == ErrorType.MISSING_MULTIPLE_TESTING for e in lab.injected):
            return bench / "cases" / cid
    raise AssertionError


def test_code_agent_round_trip(small_bench: Path, server: Any) -> None:
    url, requests, _ = server
    client = OpenAICompatClient(model="fake-local-7b", base_url=url)
    rep = Reviewer(client, "code_agent").review(
        AnalysisBundle.from_dir(_mtc_case(small_bench)), "x"
    )
    assert rep.error is None
    assert [f.error_type for f in rep.findings] == [ErrorType.MISSING_MULTIPLE_TESTING]
    assert rep.served_models == ["fake-local-7b"] and rep.cost_usd == 0.0
    assert rep.input_tokens == 100
    # wire format: system first, tools as functions, tool result tied to its call id
    first, second = requests
    assert first["messages"][0]["role"] == "system"
    assert first["tools"][0]["type"] == "function"
    assert first["temperature"] == 0.0
    tool_msg = second["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
    assert "de_analysis.py" in tool_msg["content"] or "code" in tool_msg["content"]
    assert second["messages"][-2]["tool_calls"][0]["id"] == "c1"


def test_api_key_comes_from_named_env_var(
    small_bench: Path, server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, _, headers = server
    client = OpenAICompatClient(model="m", base_url=url, api_key_env="SEQSENTINEL_TEST_KEY")
    with pytest.raises(RuntimeError):
        client.start("s", []).send_user("hi")
    monkeypatch.setenv("SEQSENTINEL_TEST_KEY", "dummy-value")
    Reviewer(client, "plain").review(AnalysisBundle.from_dir(_mtc_case(small_bench)), "x")
    assert headers[-1]["Authorization"] == "Bearer dummy-value"
