"""Pre-registered analyses (docs/04): consequential subset, union ablation, paired comparisons,
aggregation over repeated runs, and the H1-H6 decision rules.

Everything a hypothesis verdict depends on is fixed here, in code, before any test-split run:

* A **case-level hit** for (case, error type) is the share of a system's runs with at least one
  alarm of that type (finding with severity >= warning and confidence >= the threshold). Rules
  are deterministic and have one run. Averaging over runs keeps every run in the estimate.
* **Primary population**: the consequential subset (docs/04 4.2), plus all clean controls.
  All positives are reported as a secondary analysis.
* **Uncertainty**: 95% intervals over cases.
  * A single rate (recall, false-alarm rate) uses the Wilson score interval with n = number of
    cases and p = mean case-level hit. The percentile bootstrap is not used for these verdicts:
    when every case has the same value it collapses to a point (13/13 hits would read as
    [1.00, 1.00]), while the Wilson interval for 13/13 is [0.77, 1.00].
  * A difference between systems on the same cases uses the paired percentile bootstrap
    (2,000 draws, seed 0), as pre-registered.
* **Decision rules** (CI = the 95% interval above):
  * "metric >= t": supported if CI low >= t; not supported if CI high < t; else inconclusive.
  * "metric < t": supported if CI high < t; not supported if CI low >= t; else inconclusive.
  * "metric <= m": supported if CI high <= m; not supported if CI low > m; else inconclusive.
  * "difference excludes 0": a difference is real if its paired CI excludes 0 (docs/04 4.2).
  * "no difference" (H5): not supported if the paired CI excludes 0; otherwise supported if it
    lies within [-0.10, 0.10]; else inconclusive (CI too wide).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from seqsentinel.bench.score import alarms, score
from seqsentinel.models import CaseLabel, CheckReport, Effect, ErrorType, Severity

N_BOOT = 2000
H5_MARGIN = 0.10
Z95 = 1.959964
Interval = tuple[float, float] | None

# ---------------------------------------------------------------------------
# Consequential subset (pre-registered definition)
# ---------------------------------------------------------------------------


def is_consequential(effect: Effect | None, clean: Effect | None) -> bool:
    """A planted bug is consequential if any pre-registered criterion holds.

    Jaccard vs clean < 0.8; FDR rises by > 0.05; recall of true DE drops by > 0.10;
    fold-change sign agreement < 0.5; >= 1 significant gene with an unrecognized ID.
    Criteria that need DE truth are skipped when it is unknown (real seeds).
    """
    if effect is None or not effect.ran_ok:
        return False
    e = effect
    if e.jaccard_vs_clean is not None and e.jaccard_vs_clean < 0.8:
        return True
    if (
        e.empirical_fdr is not None
        and e.clean_empirical_fdr is not None
        and e.empirical_fdr - e.clean_empirical_fdr > 0.05
    ):
        return True
    if (
        e.recall_of_true_de is not None
        and clean is not None
        and clean.recall_of_true_de is not None
        and clean.recall_of_true_de - e.recall_of_true_de > 0.10
    ):
        return True
    if e.lfc_sign_agreement_vs_clean is not None and e.lfc_sign_agreement_vs_clean < 0.5:
        return True
    return (e.n_significant_unrecognized_ids or 0) >= 1


def consequential_view(labels: dict[str, CaseLabel]) -> dict[str, CaseLabel]:
    """Controls plus the consequential planted bugs (each dataset has one clean control)."""
    clean = {lab.dataset_id: lab.effect for lab in labels.values() if lab.is_control}
    return {
        cid: lab
        for cid, lab in labels.items()
        if lab.is_control or is_consequential(lab.effect, clean.get(lab.dataset_id))
    }


# ---------------------------------------------------------------------------
# Union ablation
# ---------------------------------------------------------------------------


def union_reports(
    a: dict[str, CheckReport], b: dict[str, CheckReport], name: str
) -> dict[str, CheckReport]:
    """Per case, all findings of both systems (no new calls). Cases missing from either are
    kept with what exists."""
    out: dict[str, CheckReport] = {}
    for cid in sorted(set(a) | set(b)):
        ra, rb = a.get(cid), b.get(cid)
        parts = [r for r in (ra, rb) if r is not None]
        out[cid] = CheckReport(
            analysis=cid,
            system=name,
            findings=[f for r in parts for f in r.findings],
            input_tokens=sum(r.input_tokens for r in parts),
            output_tokens=sum(r.output_tokens for r in parts),
            cost_usd=sum(r.cost_usd for r in parts),
            wall_seconds=sum(r.wall_seconds for r in parts),
            llm_calls=sum(r.llm_calls for r in parts),
            served_models=sorted({m for r in parts for m in r.served_models}),
            error="; ".join(r.error for r in parts if r.error) or None,
        )
    return out


# ---------------------------------------------------------------------------
# Case selection and case-level hits
# ---------------------------------------------------------------------------


def _scored(labels: dict[str, CaseLabel], split: str | None) -> list[CaseLabel]:
    """Cases in the split, without non-silent (crashing) bugs, as in ``score``."""
    return [
        lab
        for lab in labels.values()
        if (split is None or lab.split == split) and (lab.effect is None or lab.effect.ran_ok)
    ]


def positives(cases: Sequence[CaseLabel], selectors: Sequence[str]) -> list[tuple[str, ErrorType]]:
    """(case, error type) pairs for planted bugs matching ``type`` or ``type:variant``."""
    out = []
    for lab in cases:
        for e in lab.injected:
            for sel in selectors:
                t, _, v = sel.partition(":")
                if e.error_type.value == t and (not v or e.variant == v):
                    out.append((lab.case_id, e.error_type))
                    break
    return out


Runs = Sequence[dict[str, CheckReport]]


def hit_rate(runs: Runs, cid: str, t: ErrorType, min_confidence: float) -> float:
    """Share of runs with >= 1 alarm of type ``t`` on case ``cid`` (missing report = no alarm)."""
    vals = []
    for run in runs:
        rep = run.get(cid)
        found = alarms(rep.findings, Severity.WARNING, min_confidence) if rep else []
        vals.append(1.0 if any(f.error_type == t for f in found) else 0.0)
    return float(np.mean(vals))


def alarm_rate(runs: Runs, cid: str, min_confidence: float) -> float:
    """Share of runs with any alarm on case ``cid`` (for clean controls)."""
    vals = []
    for run in runs:
        rep = run.get(cid)
        vals.append(1.0 if rep and alarms(rep.findings, Severity.WARNING, min_confidence) else 0.0)
    return float(np.mean(vals))


# ---------------------------------------------------------------------------
# Bootstrap and decision rules
# ---------------------------------------------------------------------------


def boot_ci(x: np.ndarray, rng: np.random.Generator, n: int = N_BOOT) -> Interval:
    if x.size == 0:
        return None
    idx = rng.integers(0, len(x), size=(n, len(x)))
    lo, hi = np.percentile(x[idx].mean(axis=1), [2.5, 97.5])
    return (round(float(lo), 3), round(float(hi), 3))


def wilson(p: float, n: int, z: float = Z95) -> Interval:
    """Wilson score interval for a proportion; ``p`` may be a mean of per-case run shares."""
    if n == 0:
        return None
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * float(np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3))


@dataclass
class Estimate:
    value: float | None
    ci: Interval
    n: int
    method: str

    def fmt(self) -> str:
        if self.value is None or self.ci is None:
            return f"n/a (n={self.n})"
        return f"{self.value:.2f} [{self.ci[0]:.2f}, {self.ci[1]:.2f}] (n={self.n}, {self.method})"


def rate_estimate(x: Sequence[float]) -> Estimate:
    """Mean case-level hit (or alarm) rate with a Wilson interval."""
    arr = np.asarray(x, dtype=float)
    if arr.size == 0:
        return Estimate(None, None, 0, "Wilson")
    m = float(arr.mean())
    return Estimate(m, wilson(m, len(arr)), len(arr), "Wilson")


def paired_diff(a: Sequence[float], b: Sequence[float], seed: int = 0) -> Estimate:
    """Mean of a - b over the same cases, with a paired percentile-bootstrap CI."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if d.size == 0:
        return Estimate(None, None, 0, "paired bootstrap")
    ci = boot_ci(d, np.random.default_rng(seed))
    return Estimate(float(d.mean()), ci, len(d), "paired bootstrap")


def at_least(ci: Interval, t: float) -> str:
    if ci is None:
        return "inconclusive"
    return "supported" if ci[0] >= t else "not supported" if ci[1] < t else "inconclusive"


def below(ci: Interval, t: float) -> str:
    if ci is None:
        return "inconclusive"
    return "supported" if ci[1] < t else "not supported" if ci[0] >= t else "inconclusive"


def at_most(ci: Interval, m: float) -> str:
    if ci is None:
        return "inconclusive"
    return "supported" if ci[1] <= m else "not supported" if ci[0] > m else "inconclusive"


def excludes_zero(ci: Interval) -> bool:
    return ci is not None and (ci[0] > 0 or ci[1] < 0)


def no_difference(ci: Interval, margin: float = H5_MARGIN) -> str:
    if ci is None:
        return "inconclusive"
    if excludes_zero(ci):
        return "not supported"
    return "supported" if -margin <= ci[0] and ci[1] <= margin else "inconclusive"


def combine(verdicts: Sequence[str]) -> str:
    """All parts supported -> supported; any part not supported -> not supported."""
    if all(v == "supported" for v in verdicts):
        return "supported"
    if any(v == "not supported" for v in verdicts):
        return "not supported"
    return "inconclusive"


# ---------------------------------------------------------------------------
# Hypotheses H1-H6
# ---------------------------------------------------------------------------

LLM_SYSTEMS = ("llm-plain", "llm-code_agent", "llm-hybrid")
DATA_VISIBLE = (
    "normalized_input_to_count_model",
    "sample_label_mismatch:sex_discordant",
    "identifier_corruption",
)
FLIPPED = ("design_mismatches_stated_goal:swap_levels",)
SAME_SEX_SWAP = ("sample_label_mismatch:sex_concordant",)
UNION = "rules∪llm-plain"


@dataclass
class HypothesisResult:
    name: str
    claim: str
    verdict: str
    evidence: list[str]


View = Callable[[dict[str, CaseLabel]], dict[str, CaseLabel]]


def evaluate_hypotheses(
    labels: dict[str, CaseLabel],
    systems: Mapping[str, Runs],
    *,
    split: str | None = "test",
    min_confidence: float = 0.5,
    view: View | None = consequential_view,
) -> list[HypothesisResult]:
    """Evaluate H1-H6 with the fixed rules above. ``systems`` maps a system name to its runs;
    it must contain "rules", the three LLM systems and the union ablation ``UNION``. ``view``
    selects the population (primary: consequential subset; ``None``: all positives)."""
    cases = _scored(view(labels) if view else labels, split)

    def hits(name: str, pairs: list[tuple[str, ErrorType]]) -> list[float]:
        return [hit_rate(systems[name], cid, t, min_confidence) for cid, t in pairs]

    out: list[HypothesisResult] = []

    # H1: every LLM system recall >= 0.9 on raw-p; no LLM system beats rules (diff CI > 0)
    mtc = positives(cases, ["missing_multiple_testing"])
    ev, parts = [], []
    for s in LLM_SYSTEMS:
        r = rate_estimate(hits(s, mtc))
        d = paired_diff(hits(s, mtc), hits("rules", mtc))
        beats = d.ci is not None and d.ci[0] > 0
        parts += [at_least(r.ci, 0.9), "not supported" if beats else "supported"]
        ev.append(f"{s}: recall {r.fmt()}; minus rules {d.fmt()}")
    out.append(
        HypothesisResult("H1", "raw-p: LLM recall >= 0.9, none beats rules", combine(parts), ev)
    )

    # H2: hybrid - plain recall on data-visible types >= 0.3
    dv = positives(cases, DATA_VISIBLE)
    d = paired_diff(hits("llm-hybrid", dv), hits("llm-plain", dv))
    out.append(
        HypothesisResult(
            "H2",
            "data-visible types: hybrid - plain >= 0.3",
            at_least(d.ci, 0.3),
            [f"diff {d.fmt()}"],
        )
    )

    # H3: flipped contrasts: rules recall 0; hybrid and code_agent recall >= 0.5
    fl = positives(cases, FLIPPED)
    rr = rate_estimate(hits("rules", fl))
    hy, ca = rate_estimate(hits("llm-hybrid", fl)), rate_estimate(hits("llm-code_agent", fl))
    rules_zero = (
        "inconclusive" if rr.value is None else "supported" if rr.value == 0.0 else "not supported"
    )
    out.append(
        HypothesisResult(
            "H3",
            "flipped contrast: rules 0; hybrid and code_agent >= 0.5",
            combine([rules_zero, at_least(hy.ci, 0.5), at_least(ca.ci, 0.5)]),
            [f"rules {rr.fmt()}", f"llm-hybrid {hy.fmt()}", f"llm-code_agent {ca.fmt()}"],
        )
    )

    # H4: hybrid control false-alarm rate <= rules + 0.10. Rules are deterministic, so their
    # observed rate on these controls is the reference; the hybrid rate carries the uncertainty.
    ctrl = [lab.case_id for lab in cases if lab.is_control]
    fa_h = rate_estimate([alarm_rate(systems["llm-hybrid"], c, min_confidence) for c in ctrl])
    fa_r = rate_estimate([alarm_rate(systems["rules"], c, min_confidence) for c in ctrl])
    bar = (fa_r.value or 0.0) + 0.10
    out.append(
        HypothesisResult(
            "H4",
            "control false alarms: hybrid <= rules + 0.10",
            at_most(fa_h.ci, bar),
            [f"hybrid {fa_h.fmt()}", f"rules {fa_r.fmt()}", f"bar {bar:.2f}"],
        )
    )

    # H5: outside flipped contrasts, hybrid recall within +-0.10 of rules ∪ plain
    all_types = sorted({e.error_type.value for lab in cases for e in lab.injected})
    fl_set = set(fl)
    non_fl = [p for p in positives(cases, all_types) if p not in fl_set]
    d = paired_diff(hits("llm-hybrid", non_fl), hits(UNION, non_fl))
    out.append(
        HypothesisResult(
            "H5",
            f"outside flipped contrasts: hybrid - (rules ∪ plain) within ±{H5_MARGIN}",
            no_difference(d.ci),
            [f"diff {d.fmt()}"],
        )
    )

    # H6: same-sex swaps recall < 0.5 for every system
    ss = positives(cases, SAME_SEX_SWAP)
    ev, parts = [], []
    for s in ("rules", *LLM_SYSTEMS):
        r = rate_estimate(hits(s, ss))
        parts.append(below(r.ci, 0.5))
        ev.append(f"{s}: {r.fmt()}")
    out.append(
        HypothesisResult("H6", "same-sex swaps: every system recall < 0.5", combine(parts), ev)
    )
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def run_summary(
    labels: dict[str, CaseLabel],
    runs: Runs,
    *,
    split: str | None,
    min_confidence: float,
    tag: str | None = None,
    view: Callable[[dict[str, CaseLabel]], dict[str, CaseLabel]] | None = None,
) -> dict[str, tuple[float, float, float]]:
    """Per error type (and control false alarms): mean, min and max over runs."""
    labs = view(labels) if view else labels
    per: dict[str, list[float]] = {}
    for run in runs:
        b = score(labs, run, split=split, tag=tag, min_confidence=min_confidence)
        for t in b.per_type:
            if t.recall is not None:
                per.setdefault(t.error_type, []).append(t.recall)
        per.setdefault("control false-alarm rate", []).append(b.control_false_alarm_rate)
    return {k: (float(np.mean(v)), float(np.min(v)), float(np.max(v))) for k, v in per.items()}


def render_report(
    labels: dict[str, CaseLabel],
    systems: Mapping[str, Runs],
    *,
    split: str | None = "test",
    min_confidence: float = 0.5,
) -> str:
    lines = [f"# Pre-registered analysis (split={split}, primary threshold={min_confidence})", ""]
    for title, hview in (
        ("primary: consequential subset", consequential_view),
        ("secondary: all positives", None),
    ):
        lines += [f"## Hypotheses ({title})", ""]
        lines.append("| | claim | verdict | evidence |")
        lines.append("|---|---|---|---|")
        for h in evaluate_hypotheses(
            labels, systems, split=split, min_confidence=min_confidence, view=hview
        ):
            lines.append(f"| {h.name} | {h.claim} | **{h.verdict}** | {'; '.join(h.evidence)} |")
        lines.append("")
    for title, view, tag in (
        ("all cases", None, None),
        ("consequential subset", consequential_view, None),
        ("simulated seeds", None, "!real:pasilla"),
        ("real seeds (pasilla; report as counts, cases are not independent)", None, "real:pasilla"),
    ):
        for mc in (min_confidence, 0.0):
            lines += ["", f"## Recall by type: {title}, confidence >= {mc}", ""]
            lines.append("| system | runs | " + "type: mean [min–max over runs]" + " |")
            lines.append("|---|---|---|")
            for name, runs in systems.items():
                summ = run_summary(labels, runs, split=split, min_confidence=mc, tag=tag, view=view)
                cells = "; ".join(
                    f"{k} {m:.2f} [{lo:.2f}–{hi:.2f}]" for k, (m, lo, hi) in summ.items()
                )
                lines.append(f"| {name} | {len(runs)} | {cells} |")
    lines += ["", "## Failures and repairs", ""]
    wanted = {lab.case_id for lab in labels.values() if split is None or lab.split == split}
    for name, runs in systems.items():
        missing = sum(len(wanted - set(run)) for run in runs)
        errs = sum(1 for run in runs for r in run.values() if r.system == "error")
        notes = sum(1 for run in runs for r in run.values() if r.error and r.system != "error")
        calls = sum(r.llm_calls for run in runs for r in run.values())
        lines.append(
            f"* {name}: {missing} case-runs missing (never run: the analysis is incomplete if "
            f"this is not 0); {errs} case-runs failed (count as no findings); {notes} case-runs "
            f"with parse repairs or dropped findings; {calls} LLM requests"
        )
    return "\n".join(lines) + "\n"
