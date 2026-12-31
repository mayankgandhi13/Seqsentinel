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
from seqsentinel.bench.systems import run_system
from seqsentinel.bundle import AnalysisBundle
from seqsentinel.llm.base import QuotaExhaustedError
from seqsentinel.llm.openai_compat_client import OpenAICompatClient
from seqsentinel.llm.reviewers import Reviewer
from seqsentinel.models import CheckReport, ErrorType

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
    assert rep.llm_calls == 2  # one request per model turn: the unit free tiers ration
    # wire format: system first, tools as functions, tool result tied to its call id
    first, second = requests
    assert first["messages"][0]["role"] == "system"
    assert first["tools"][0]["type"] == "function"
    assert first["temperature"] == 0.0
    assert "reasoning_effort" not in first  # only sent when asked for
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


def test_retries_when_busy_then_succeeds() -> None:
    calls = {"n": 0}

    class Busy(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            calls["n"] += 1
            if calls["n"] < 3:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            out = _reply("submit_findings", {"findings": []}, "c1")
            out["usage"] = {"prompt_tokens": 40, "completion_tokens": 5, "total_tokens": 85}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Busy)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        client = OpenAICompatClient(
            model="m", base_url=f"http://127.0.0.1:{httpd.server_port}/v1", backoff_s=0.01
        )
        resp = client.start("s", []).send_user("hi")
        assert calls["n"] == 3
        assert resp.output_tokens == 45  # reasoning tokens counted via total_tokens
        no_retry = OpenAICompatClient(model="m", base_url=client.base_url, max_retries=0)
        calls["n"] = 0
        with pytest.raises(RuntimeError, match="HTTP 503"):
            no_retry.start("s", []).send_user("hi")
    finally:
        httpd.shutdown()


GEMINI_DAILY_429 = (
    '[{"error": {"code": 429, "message": "You exceeded your current quota. * Quota exceeded '
    "for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, "
    "limit: 20, model: gemini-3.6-flash, description: Generate content requests per day "
    'limit exceeded on Free Tier.", "status": "RESOURCE_EXHAUSTED"}}]'
)
PER_MINUTE_429 = '{"error": {"code": 429, "message": "requests per minute limit exceeded"}}'


def _serve(statuses: list[tuple[int, str]]) -> tuple[HTTPServer, dict[str, int]]:
    """Answer each POST with the next (status, body); a final 200 submits no findings."""
    calls = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            i = calls["n"]
            calls["n"] += 1
            code, body = statuses[i] if i < len(statuses) else (200, "")
            if code == 200:
                body = json.dumps(_reply("submit_findings", {"findings": []}, "c1"))
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, calls


def test_daily_quota_stops_at_once_but_per_minute_limit_is_retried() -> None:
    httpd, calls = _serve([(429, GEMINI_DAILY_429)])
    url = f"http://127.0.0.1:{httpd.server_port}/v1"
    try:
        with pytest.raises(QuotaExhaustedError):
            OpenAICompatClient(model="m", base_url=url, backoff_s=0.01).start("s", []).send_user(
                "x"
            )
        assert calls["n"] == 1  # no pointless retries against a daily limit
    finally:
        httpd.shutdown()

    httpd, calls = _serve([(429, PER_MINUTE_429), (429, PER_MINUTE_429)])
    url = f"http://127.0.0.1:{httpd.server_port}/v1"
    try:
        OpenAICompatClient(model="m", base_url=url, backoff_s=0.01).start("s", []).send_user("x")
        assert calls["n"] == 3
    finally:
        httpd.shutdown()


def test_run_stops_on_quota_and_resumes_at_the_unfinished_case(
    small_bench: Path, tmp_path: Path
) -> None:
    out = tmp_path / "preds.jsonl"
    seen: list[str] = []

    def runs_out_after_two(bundle: AnalysisBundle, cid: str) -> CheckReport:
        if len(seen) == 2:
            raise QuotaExhaustedError("daily quota")
        seen.append(cid)
        return CheckReport(analysis=cid, system="llm-x")

    with pytest.raises(QuotaExhaustedError):
        run_system(small_bench, runs_out_after_two, out, limit=4)
    assert [json.loads(ln)["analysis"] for ln in out.read_text().splitlines()] == seen

    def ok(bundle: AnalysisBundle, cid: str) -> CheckReport:
        return CheckReport(analysis=cid, system="llm-x")

    assert run_system(small_bench, ok, out, limit=4) == 2  # only the two unfinished cases
    lines = [json.loads(ln) for ln in out.read_text().splitlines()]
    assert len(lines) == 4 and all(r["system"] == "llm-x" for r in lines)  # none recorded as error


def test_pacing_spaces_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    import time as time_mod

    slept: list[float] = []
    monkeypatch.setattr(time_mod, "sleep", lambda s: slept.append(s))
    httpd, calls = _serve([])
    url = f"http://127.0.0.1:{httpd.server_port}/v1"
    try:
        client = OpenAICompatClient(model="m", base_url=url, min_interval_s=5.0)
        client.start("s", []).send_user("a")
        client.start("s", []).send_user("b")  # a new case reuses the client: still paced
        assert calls["n"] == 2
        assert len(slept) == 1 and 4.0 < slept[0] <= 5.0
    finally:
        httpd.shutdown()


def test_reasoning_effort_and_temperature_are_sent_when_set(small_bench: Path, server: Any) -> None:
    url, requests, _ = server
    client = OpenAICompatClient(
        model="m", base_url=url, temperature=1.0, reasoning_effort="high", max_tokens=32768
    )
    Reviewer(client, "code_agent").review(AnalysisBundle.from_dir(_mtc_case(small_bench)), "x")
    assert requests[0]["reasoning_effort"] == "high"
    assert requests[0]["temperature"] == 1.0 and requests[0]["max_tokens"] == 32768
