"""LLM reviewers: the plain-review baseline and the tool-using agents.

All LLM systems share the system prompt, taxonomy text and output schema; they differ only
in what they can see/do. That keeps the comparison about *information and tools*, not prompts.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from seqsentinel.bundle import AnalysisBundle
from seqsentinel.llm.base import LLMClient, LLMResponse, ToolResult
from seqsentinel.llm.tools import SUBMIT, Toolbox
from seqsentinel.models import CheckReport, Finding, Location
from seqsentinel.taxonomy import describe_for_prompt

SYSTEM_PROMPT = """You review bioinformatics analyses for silent scientific errors: problems \
that let the code run and produce plausible output while the conclusions are wrong.

Error categories (use these IDs):
{taxonomy}

Guidance:
- Many analyses you see are correct. Report a problem only if you have concrete evidence \
that it would change the scientific result. Style issues, missing plots and minor \
inefficiencies are not findings.
- Give each finding a calibrated confidence in [0, 1] and point to the file (and line, or \
sample ID for data problems) where the problem originates.
- Finish by calling submit_findings exactly once, with an empty list if there is no problem.
"""


def _numbered(text: str) -> str:
    return "\n".join(f"{i:5d}  {ln}" for i, ln in enumerate(text.splitlines(), start=1))


def _log_response(resp: LLMResponse) -> dict[str, Any]:
    return {
        "role": "assistant",
        "text": resp.text,
        "tool_calls": [{"name": c.name, "input": c.input} for c in resp.tool_calls],
        "stop_reason": resp.stop_reason,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
    }


_FINDING_KEYS = set(Finding.model_fields) - {"source"}
_LOCATION_KEYS = set(Location.model_fields)


LAST_TURN_NOTE = (
    "\n\n[harness] Turn limit: this is your last turn. "
    "Call submit_findings now with what you have found."
)


def _location_from_text(text: str) -> dict[str, Any] | None:
    """'analysis.py', 'analysis.py:20' or 'analysis.py:20-24' -> a location dict."""
    m = re.fullmatch(r"\s*([^\s:]+)(?::(\d+)(?:-(\d+))?)?\s*", text)
    if not m:
        return None
    loc: dict[str, Any] = {"file": m.group(1)}
    if m.group(2):
        loc["line"] = int(m.group(2))
    if m.group(3):
        loc["line_end"] = int(m.group(3))
    return loc


def _parse_findings(raw: Any, source: str) -> tuple[list[Finding], str | None]:
    """Turn submitted findings into ``Finding`` objects, repairing harmless shape slips.

    Providers without strict schemas sometimes put ``file``/``line`` at the top of a finding
    or add unknown keys. Those are moved into ``locations`` or dropped, and every repair is
    noted in the returned error string, so no finding disappears silently. A finding that
    still fails validation (e.g. an unknown error type) is dropped and noted.
    """
    items = raw.get("findings", []) if isinstance(raw, dict) else raw
    out: list[Finding] = []
    notes: list[str] = []
    for i, it in enumerate(items or []):
        try:
            it = dict(it)
            stray = {k: it.pop(k) for k in list(it) if k in _LOCATION_KEYS - _FINDING_KEYS}
            raw_locs = it.get("locations") or []
            if isinstance(raw_locs, (str, dict)):
                raw_locs = [raw_locs]
            locs = []
            for loc in raw_locs:
                if isinstance(loc, str):
                    parsed = _location_from_text(loc)
                    notes.append(f"finding {i}: parsed text location {loc[:60]!r}")
                    if parsed:
                        locs.append(parsed)
                    continue
                locs.append(
                    {k: v for k, v in dict(loc).items() if v is not None and k in _LOCATION_KEYS}
                )
            ev = it.get("evidence")
            if ev is not None:
                ev_items = ev if isinstance(ev, list) else [ev]
                kept: list[str] = []
                for e in ev_items:
                    if isinstance(e, str):
                        kept.append(e)
                    elif isinstance(e, dict) and e.get("file") and set(e) <= _LOCATION_KEYS:
                        locs.append({k: v for k, v in e.items() if v is not None})
                        notes.append(f"finding {i}: moved a location out of evidence")
                    else:
                        kept.append(json.dumps(e))
                        notes.append(f"finding {i}: evidence item turned into text")
                it["evidence"] = kept
            if isinstance(it.get("suggested_fix"), list):
                it["suggested_fix"] = "\n".join(map(str, it["suggested_fix"]))
            for key in ("severity", "error_type"):
                if isinstance(it.get(key), str):
                    it[key] = it[key].strip().lower()
            if stray.get("file"):
                locs.append({k: v for k, v in stray.items() if v is not None})
            if stray:
                notes.append(f"finding {i}: moved {sorted(stray)} into locations")
            unknown = sorted(k for k in it if k not in _FINDING_KEYS)
            for k in unknown:
                it.pop(k)
            if unknown:
                notes.append(f"finding {i}: dropped unknown keys {unknown}")
            it["locations"] = locs
            it["confidence"] = min(1.0, max(0.0, float(it.get("confidence", 0.5))))
            out.append(Finding(**it, source=source))
        except (ValidationError, TypeError, ValueError) as e:
            notes.append(f"finding {i} dropped: {str(e)[:200]}")
    return out, ("; ".join(notes) or None)


class Reviewer:
    """Runs one review. ``mode`` selects the information/tool budget:

    * ``plain``      - code + README inline, no tools (baseline a)
    * ``code_agent`` - may browse code/docs with tools, cannot read data (baseline b)
    * ``hybrid``     - may read data and run seqsentinel's code/data checks (system d)
    """

    def __init__(
        self,
        client: LLMClient,
        mode: str,
        max_turns: int = 20,
        transcript_dir: Path | None = None,
    ) -> None:
        if mode not in {"plain", "code_agent", "hybrid"}:
            raise ValueError(mode)
        self.client, self.mode, self.max_turns = client, mode, max_turns
        self.transcript_dir = transcript_dir

    def review(self, bundle: AnalysisBundle, analysis_id: str) -> CheckReport:
        log: list[dict[str, Any]] = []
        try:
            return self._review(bundle, analysis_id, log)
        finally:
            if self.transcript_dir is not None:
                self.transcript_dir.mkdir(parents=True, exist_ok=True)
                name = Path(analysis_id).name or "analysis"
                (self.transcript_dir / f"{name}.json").write_text(
                    json.dumps({"analysis": analysis_id, "mode": self.mode, "turns": log}, indent=1)
                )

    def _review(
        self, bundle: AnalysisBundle, analysis_id: str, log: list[dict[str, Any]]
    ) -> CheckReport:
        t0 = time.time()
        report = CheckReport(analysis=analysis_id, system=f"llm-{self.mode}")
        system = SYSTEM_PROMPT.format(taxonomy=describe_for_prompt("bulk_rnaseq_de"))
        if self.mode == "plain":
            toolbox = None
            tools = [SUBMIT]
            parts = [f"## {d}\n{bundle.read_text(d)}" for d in bundle.doc_files]
            parts += [f"## {c}\n{_numbered(bundle.read_text(c))}" for c in bundle.code_files]
            parts.append("Data files present (contents not shown): " + ", ".join(bundle.data_files))
            prompt = "Review this analysis.\n\n" + "\n\n".join(parts)
        else:
            toolbox = Toolbox(
                bundle, allow_data=self.mode == "hybrid", allow_checks=self.mode == "hybrid"
            )
            tools = toolbox.specs()
            prompt = "Review the analysis in this directory. Start with list_files. " + (
                "You can inspect data files and run checks; use them to test "
                "assumptions the code makes about its inputs."
                if self.mode == "hybrid"
                else "You can read code and documentation."
            )
        session = self.client.start(system, tools)
        handlers = toolbox.handlers() if toolbox else {}

        log.append({"role": "user", "text": prompt})
        resp = session.send_user(prompt)
        submitted = False
        # ``turn`` counts model responses; at most ``max_turns`` are requested
        for turn in range(1, self.max_turns + 1):
            self._account(report, resp)
            log.append(_log_response(resp))
            if not resp.tool_calls:
                break
            results = []
            for call in resp.tool_calls:
                if call.name == "submit_findings":
                    found, err = _parse_findings(call.input, source=f"llm-{self.mode}")
                    report.findings, report.error = found, err
                    submitted = True
                    results.append(ToolResult(call.id, "received"))
                    continue
                try:
                    results.append(ToolResult(call.id, handlers[call.name](call.input)[:20000]))
                except Exception as e:  # tool errors go back to the model
                    results.append(ToolResult(call.id, f"error: {e}", is_error=True))
            if not submitted and turn == self.max_turns - 1 and results:
                # the next response is the last one allowed: ask for the submission
                last = results[-1]
                results[-1] = ToolResult(last.call_id, last.content + LAST_TURN_NOTE, last.is_error)
            log += [
                {"role": "tool", "content": r.content[:4000], "is_error": r.is_error}
                for r in results
            ]
            if submitted or turn == self.max_turns:
                break
            resp = session.send_tool_results(results)
        if not submitted:
            # fall back to a JSON object in the final text, if any
            try:
                start = resp.text.index("{")
                found, err = _parse_findings(json.loads(resp.text[start:]), f"llm-{self.mode}")
                report.findings, report.error = found, err
            except (ValueError, json.JSONDecodeError):
                report.error = f"no submit_findings call (stop_reason={resp.stop_reason})"
        report.wall_seconds = time.time() - t0
        return report

    @staticmethod
    def _account(report: CheckReport, resp: LLMResponse) -> None:
        report.input_tokens += resp.input_tokens
        report.output_tokens += resp.output_tokens
        report.cost_usd += resp.cost_usd
        report.llm_calls += 1
        if resp.served_model and resp.served_model not in report.served_models:
            report.served_models.append(resp.served_model)
