"""LLM layer tests with a scripted fake client (no network)."""

from __future__ import annotations

import json
from pathlib import Path

from seqsentinel.bench.score import load_labels
from seqsentinel.bundle import AnalysisBundle
from seqsentinel.llm.base import FakeClient, LLMResponse, ToolCall
from seqsentinel.llm.reviewers import Reviewer
from seqsentinel.models import ErrorType


def _case(bench: Path, injector: str | None) -> str:
    for cid, lab in load_labels(bench).items():
        names = [e.injector for e in lab.injected]
        wanted = (injector is None and lab.is_control) or injector in names
        if wanted and lab.template == "A":
            return cid
    raise AssertionError("no such case")


def _submit(findings: list[dict]) -> LLMResponse:  # type: ignore[type-arg]
    return LLMResponse(
        "",
        [ToolCall("s1", "submit_findings", {"findings": findings})],
        "tool_use",
        input_tokens=100,
        output_tokens=20,
        cost_usd=0.001,
    )


def test_hybrid_agent_uses_data_tools_and_submits(small_bench: Path) -> None:
    cid = _case(small_bench, "normalized_counts")
    bundle = AnalysisBundle.from_dir(small_bench / "cases" / cid)
    seen: dict[str, str] = {}

    def after_check(transcript: list) -> LLMResponse:  # type: ignore[type-arg]
        seen["result"] = transcript[-1][1][0].content
        return _submit(
            [
                {
                    "error_type": "normalized_input_to_count_model",
                    "severity": "error",
                    "confidence": 0.9,
                    "message": "counts are normalized",
                    "evidence": ["size factors ~1"],
                    "locations": [{"file": "counts.csv", "line": None, "entity": None}],
                    "suggested_fix": "use raw counts",
                }
            ]
        )

    client = FakeClient(
        [
            LLMResponse("", [ToolCall("t1", "list_files", {})], "tool_use"),
            LLMResponse(
                "", [ToolCall("t2", "check_count_matrix", {"path": "counts.csv"})], "tool_use"
            ),
            after_check,
        ]
    )
    rep = Reviewer(client, "hybrid").review(bundle, cid)
    assert json.loads(seen["result"])["verdict"] != "raw_counts"
    assert rep.findings[0].error_type == ErrorType.NORMALIZED_INPUT_TO_COUNT_MODEL
    assert rep.cost_usd > 0 and rep.error is None


def test_code_agent_cannot_read_data_or_run_checks(small_bench: Path) -> None:
    cid = _case(small_bench, None)
    bundle = AnalysisBundle.from_dir(small_bench / "cases" / cid)
    client = FakeClient(
        [
            LLMResponse(
                "",
                [ToolCall("t1", "read_file", {"path": "counts.csv", "start_line": 1})],
                "tool_use",
            ),
            _submit([]),
        ]
    )
    rep = Reviewer(client, "code_agent").review(bundle, cid)
    tools_offered = client.transcripts[0][1][1]
    assert "check_count_matrix" not in tools_offered
    tool_result = client.transcripts[0][-1][1][0]
    assert tool_result.is_error
    assert rep.findings == []


def test_plain_review_sees_code_not_data(small_bench: Path) -> None:
    cid = _case(small_bench, None)
    bundle = AnalysisBundle.from_dir(small_bench / "cases" / cid)
    client = FakeClient([_submit([])])
    Reviewer(client, "plain").review(bundle, cid)
    prompt = client.transcripts[0][2][1]
    assert "DeseqDataSet" in prompt and "GENE00001" not in prompt
    assert client.transcripts[0][1][1] == ["submit_findings"]


def test_missing_submit_is_recorded_not_crashing(small_bench: Path) -> None:
    cid = _case(small_bench, None)
    bundle = AnalysisBundle.from_dir(small_bench / "cases" / cid)
    rep = Reviewer(FakeClient([LLMResponse("looks fine", [], "end_turn")]), "plain").review(
        bundle, cid
    )
    assert rep.findings == [] and rep.error and "submit_findings" in rep.error


def test_parser_repairs_shape_slips_and_says_so() -> None:
    from seqsentinel.llm.reviewers import _parse_findings

    raw = {
        "findings": [
            {  # file/line at the top level, plus an unknown key (seen from a non-strict provider)
                "error_type": "missing_multiple_testing",
                "message": "raw p-values",
                "confidence": 0.9,
                "file": "analysis.py",
                "line": 30,
                "column": 4,
            },
            {"error_type": "not_a_real_type", "message": "x"},
        ]
    }
    found, note = _parse_findings(raw, "llm-test")
    assert len(found) == 1
    assert found[0].locations[0].file == "analysis.py" and found[0].locations[0].line == 30
    assert note is not None
    assert "moved ['file', 'line']" in note and "dropped unknown keys ['column']" in note
    assert "finding 1 dropped" in note
