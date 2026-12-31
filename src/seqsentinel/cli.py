"""Command-line interface.

seqsentinel check DIR [--llm {plain,code_agent,hybrid}] [--model M] [--json]
    LLM options (check and bench run): [--provider anthropic|openai-compat] [--base-url URL]
    [--api-key-env VAR] [--rpm N]. openai-compat with no --base-url = local Ollama (free).
seqsentinel bench build OUT [--execute] [--n-per-template N] [--seed S] [--real-data DIR]
seqsentinel bench run BENCH --system SYSTEM --out PRED.jsonl [--model M] [--split S] [--limit N]
seqsentinel bench score BENCH PRED.jsonl [PRED2.jsonl ...] [--split S] [--tag T|!T]
    [--min-confidence C]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from seqsentinel.bundle import AnalysisBundle
from seqsentinel.checks.engine import run_rules
from seqsentinel.models import CheckReport, Severity


def _client_factory(a: argparse.Namespace):  # type: ignore[no-untyped-def]
    """Build the LLM client chosen on the command line (Claude, or any OpenAI-compatible API)."""

    def make():  # type: ignore[no-untyped-def]
        if a.provider == "openai-compat":
            from seqsentinel.llm.openai_compat_client import OLLAMA_URL, OpenAICompatClient

            model = a.model if a.model != DEFAULT_CLAUDE_MODEL else "qwen2.5-coder:7b"
            return OpenAICompatClient(
                model=model,
                base_url=a.base_url or OLLAMA_URL,
                api_key_env=a.api_key_env,
                min_interval_s=60.0 / a.rpm if a.rpm else 0.0,
            )
        from seqsentinel.llm.anthropic_client import AnthropicClient

        return AnthropicClient(model=a.model, effort=a.effort)

    return make


DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


def _add_llm_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--provider",
        choices=["anthropic", "openai-compat"],
        default="anthropic",
        help="openai-compat = local Ollama (free) or any OpenAI-compatible endpoint",
    )
    p.add_argument("--model", default=DEFAULT_CLAUDE_MODEL)
    p.add_argument("--effort", default="high", help="Claude only")
    p.add_argument("--base-url", help="openai-compat endpoint (default: local Ollama)")
    p.add_argument("--api-key-env", help="openai-compat: env var holding the key, if needed")
    p.add_argument(
        "--rpm",
        type=float,
        help="openai-compat: max requests per minute to send (set below the provider's limit)",
    )


def cmd_check(a: argparse.Namespace) -> int:
    bundle = AnalysisBundle.from_dir(a.dir)
    if a.llm:
        from seqsentinel.llm.reviewers import Reviewer

        rep = Reviewer(_client_factory(a)(), a.llm).review(bundle, str(a.dir))
    else:
        rep = CheckReport(analysis=str(a.dir), system="rules", findings=run_rules(bundle))
    if a.json:
        print(rep.model_dump_json(indent=2))
    else:
        if not rep.findings:
            print("No findings.")
        for f in rep.findings:
            where = ", ".join(
                f"{loc.file}"
                + (f":{loc.line}" if loc.line else "")
                + (f" [{loc.entity}]" if loc.entity else "")
                for loc in f.locations
            )
            print(
                f"[{f.severity.value.upper()}] {f.error_type.value} "
                f"(conf {f.confidence:.2f}, {f.source})\n  {f.message}\n  at: {where}"
            )
            for e in f.evidence:
                print(f"    - {e}")
            if f.suggested_fix:
                print(f"  fix: {f.suggested_fix}")
        if rep.cost_usd:
            print(f"cost: ${rep.cost_usd:.4f}")
    return 1 if rep.findings else 0


def cmd_build(a: argparse.Namespace) -> int:
    from seqsentinel.bench.build import build, default_specs, real_specs

    specs = default_specs(a.n_per_template, a.seed)
    real_dir = Path(a.real_data) if a.real_data else None
    if real_dir is not None:
        specs += real_specs(a.n_real_per_template, a.seed)
    labels = build(Path(a.out), specs, execute=a.execute, seed=a.seed, real_dir=real_dir)
    print(
        f"built {len(labels)} cases ({sum(lab.is_control for lab in labels)} controls) in {a.out}"
    )
    if a.execute:
        not_silent = [lab.case_id for lab in labels if lab.effect and not lab.effect.ran_ok]
        print(f"non-silent (crashed) cases: {len(not_silent)}")
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    from seqsentinel.bench.score import load_labels
    from seqsentinel.bench.systems import make_system, run_system
    from seqsentinel.llm.base import QuotaExhaustedError

    bench = Path(a.bench)
    out = Path(a.out)
    before = _count_lines(out)
    system = make_system(a.system, _client_factory(a))
    try:
        n = run_system(bench, system, out, labels=load_labels(bench), split=a.split, limit=a.limit)
    except QuotaExhaustedError as e:
        print(f"stopped: provider quota used up ({str(e)[:200]})")
        print(
            f"wrote {_count_lines(out) - before} new predictions to {out}; rerun the same command"
        )
        print("after the quota resets: finished cases are skipped.")
        return 2
    print(f"wrote {n} new predictions to {out}")
    return 0


def _count_lines(path: Path) -> int:
    return sum(1 for ln in path.read_text().splitlines() if ln.strip()) if path.exists() else 0


def cmd_score(a: argparse.Namespace) -> int:
    from seqsentinel.bench.score import load_labels, load_predictions, render_markdown, score

    labels = load_labels(Path(a.bench))
    boards = []
    for p in a.predictions:
        preds = load_predictions(Path(p))
        name = next(iter(preds.values())).system if preds else Path(p).stem
        boards.append(
            score(
                labels,
                preds,
                system=f"{name} ({Path(p).name})",
                split=a.split,
                tag=a.tag,
                min_confidence=a.min_confidence,
                min_severity=Severity(a.min_severity),
            )
        )
    if a.json:
        print(json.dumps([b.model_dump() for b in boards], indent=2))
    else:
        print(render_markdown(boards))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="seqsentinel")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="check one analysis directory")
    c.add_argument("dir")
    c.add_argument("--llm", choices=["plain", "code_agent", "hybrid"])
    _add_llm_args(c)
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)

    b = sub.add_parser("bench", help="benchmark commands")
    bsub = b.add_subparsers(dest="bcmd", required=True)
    bb = bsub.add_parser("build")
    bb.add_argument("out")
    bb.add_argument("--execute", action="store_true", help="run analyses to measure effects")
    bb.add_argument("--n-per-template", type=int, default=10)
    bb.add_argument("--seed", type=int, default=0)
    bb.add_argument(
        "--real-data",
        help="directory from scripts/fetch_real_data.py; adds real (pasilla) seeds",
    )
    bb.add_argument("--n-real-per-template", type=int, default=3)
    bb.set_defaults(fn=cmd_build)

    br = bsub.add_parser("run")
    br.add_argument("bench")
    br.add_argument(
        "--system", required=True, choices=["rules", "llm-plain", "llm-code_agent", "llm-hybrid"]
    )
    br.add_argument("--out", required=True)
    _add_llm_args(br)
    br.add_argument("--split")
    br.add_argument("--limit", type=int)
    br.set_defaults(fn=cmd_run)

    bs = bsub.add_parser("score")
    bs.add_argument("bench")
    bs.add_argument("predictions", nargs="+")
    bs.add_argument("--split")
    bs.add_argument("--tag", help="only cases with this tag; prefix '!' to exclude it")
    bs.add_argument("--min-confidence", type=float, default=0.0)
    bs.add_argument("--min-severity", default="warning", choices=[s.value for s in Severity])
    bs.add_argument("--json", action="store_true")
    bs.set_defaults(fn=cmd_score)

    args = p.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
