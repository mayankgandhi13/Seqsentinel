"""Run a detection system over benchmark cases and write predictions (JSONL)."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from seqsentinel.bundle import AnalysisBundle
from seqsentinel.checks.engine import run_rules
from seqsentinel.llm.base import LLMClient, QuotaExhaustedError
from seqsentinel.llm.reviewers import Reviewer
from seqsentinel.models import CaseLabel, CheckReport

SYSTEMS = ("rules", "llm-plain", "llm-code_agent", "llm-hybrid")


def rules_system(bundle: AnalysisBundle, case_id: str) -> CheckReport:
    t0 = time.time()
    findings = run_rules(bundle)
    return CheckReport(
        analysis=case_id, system="rules", findings=findings, wall_seconds=time.time() - t0
    )


def make_system(
    name: str,
    client_factory: Callable[[], LLMClient] | None = None,
    transcript_dir: Path | None = None,
) -> Callable[[AnalysisBundle, str], CheckReport]:
    if name == "rules":
        return rules_system
    if not name.startswith("llm-") or client_factory is None:
        raise ValueError(f"unknown system {name!r} or missing LLM client")
    reviewer = Reviewer(
        client_factory(), mode=name.removeprefix("llm-"), transcript_dir=transcript_dir
    )
    return reviewer.review


def run_system(
    bench_dir: Path,
    system: Callable[[AnalysisBundle, str], CheckReport],
    out_path: Path,
    *,
    labels: dict[str, CaseLabel] | None = None,
    split: str | None = None,
    limit: int | None = None,
    resume: bool = True,
    only: set[str] | None = None,
) -> int:
    """Append one CheckReport per case. Resumable: skips cases already in ``out_path``."""
    done: set[str] = set()
    if resume and out_path.exists():
        done = {
            CheckReport.model_validate_json(ln).analysis
            for ln in out_path.read_text().splitlines()
            if ln.strip()
        }
    cases = sorted(p.name for p in (bench_dir / "cases").iterdir() if p.is_dir())
    if split and labels:
        cases = [c for c in cases if labels[c].split == split]
    if only is not None:
        cases = [c for c in cases if c in only]
    if limit:
        cases = cases[:limit]
    n = 0
    with out_path.open("a") as fh:
        for cid in cases:
            if cid in done:
                continue
            try:
                rep = system(AnalysisBundle.from_dir(bench_dir / "cases" / cid), cid)
            except QuotaExhaustedError:
                raise  # not a result: stop, and let a later rerun resume from this case
            except Exception as e:  # record failures instead of silently dropping cases
                rep = CheckReport(analysis=cid, system="error", error=repr(e)[:500])
            fh.write(rep.model_dump_json() + "\n")
            fh.flush()
            n += 1
    return n
