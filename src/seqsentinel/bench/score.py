"""Score system predictions against hidden labels.

Unit of analysis: the case. For error type T:

* TP_T: case has T injected and the system reports >=1 alarm of type T
* FN_T: case has T injected, no alarm of type T
* FP_T: case does NOT have T injected, system reports an alarm of type T
  (on clean controls *and* on cases with a different injected bug)

An *alarm* is a finding with severity >= ``min_severity`` and confidence >= ``min_confidence``.
Localization is reported among TPs: does any type-T finding hit an acceptable location?
Uncertainty: percentile bootstrap over cases (seeded).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from seqsentinel.models import CaseLabel, CheckReport, Finding, Location, Severity

_SEV_ORDER = {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}


class TypeScore(BaseModel):
    error_type: str
    n_positive_cases: int
    tp: int
    fn: int
    fp: int
    precision: float | None
    recall: float | None
    f1: float | None
    recall_ci: tuple[float, float] | None
    precision_ci: tuple[float, float] | None
    localization_acc: float | None


class Scoreboard(BaseModel):
    system: str
    n_cases: int
    n_excluded_not_silent: int
    per_type: list[TypeScore]
    control_false_alarm_rate: float
    control_false_alarm_ci: tuple[float, float] | None
    n_controls: int
    mean_cost_usd: float
    mean_wall_seconds: float
    by_variant_recall: dict[str, float]


def load_labels(bench_dir: Path) -> dict[str, CaseLabel]:
    return {
        p.stem: CaseLabel.model_validate_json(p.read_text())
        for p in sorted((bench_dir / "labels").glob("*.json"))
    }


def load_predictions(path: Path) -> dict[str, CheckReport]:
    out: dict[str, CheckReport] = {}
    for line in path.read_text().splitlines():
        if line.strip():
            r = CheckReport.model_validate_json(line)
            out[r.analysis] = r
    return out


def alarms(
    findings: Iterable[Finding], min_severity: Severity, min_confidence: float
) -> list[Finding]:
    return [
        f
        for f in findings
        if _SEV_ORDER[f.severity] >= _SEV_ORDER[min_severity] and f.confidence >= min_confidence
    ]


def location_hit(found: list[Location], acceptable: list[Location], tol: int = 2) -> bool:
    for f in found:
        for a in acceptable:
            if f.file != a.file:
                continue
            if a.line is not None and (f.line is None or abs(f.line - a.line) > tol):
                continue
            if a.entity is not None and f.entity is not None and f.entity != a.entity:
                continue
            return True
    return False


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _bootstrap(
    values: np.ndarray, stat: str, rng: np.random.Generator, n: int = 2000
) -> tuple[float, float] | None:
    """values: array of shape (cases, 2) holding (numerator_indicator, denominator_indicator)."""
    if values.size == 0 or values[:, 1].sum() == 0:
        return None
    idx = rng.integers(0, len(values), size=(n, len(values)))
    num = values[idx, 0].sum(axis=1)
    den = values[idx, 1].sum(axis=1)
    ok = den > 0
    r = num[ok] / den[ok]
    lo, hi = np.percentile(r, [2.5, 97.5])
    return (round(float(lo), 3), round(float(hi), 3))


def score(
    labels: dict[str, CaseLabel],
    preds: dict[str, CheckReport],
    *,
    system: str = "",
    min_severity: Severity = Severity.WARNING,
    min_confidence: float = 0.0,
    split: str | None = None,
    tag: str | None = None,
    silent_only: bool = True,
    seed: int = 0,
) -> Scoreboard:
    """Score predictions. ``tag`` keeps cases carrying it; ``"!tag"`` keeps cases without it."""
    rng = np.random.default_rng(seed)
    cases = [lab for lab in labels.values() if split is None or lab.split == split]
    if tag is not None:
        want = not tag.startswith("!")
        cases = [c for c in cases if (tag.lstrip("!") in c.tags) == want]
    excluded = [c for c in cases if silent_only and c.effect is not None and not c.effect.ran_ok]
    cases = [c for c in cases if c not in excluded]

    types = sorted({e.error_type for c in cases for e in c.injected}, key=str)
    per_type: list[TypeScore] = []
    variant_hits: dict[str, list[int]] = {}
    for t in types:
        tp = fn = fp = 0
        loc_hits = 0
        rec_rows, prec_rows = [], []
        for c in cases:
            rep = preds.get(c.case_id)
            found = alarms(rep.findings, min_severity, min_confidence) if rep else []
            hit = [f for f in found if f.error_type == t]
            inj = [e for e in c.injected if e.error_type == t]
            if inj:
                if hit:
                    tp += 1
                    locs = [loc for f in hit for loc in f.locations]
                    loc_hits += any(location_hit(locs, e.acceptable_locations) for e in inj)
                else:
                    fn += 1
                rec_rows.append((1 if hit else 0, 1))
                for e in inj:
                    variant_hits.setdefault(f"{t.value}:{e.variant}", []).append(1 if hit else 0)
            elif hit:
                fp += 1
            if hit:
                prec_rows.append((1 if inj else 0, 1))
            else:
                prec_rows.append((0, 0))
        p, r = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
        f1 = 2 * p * r / (p + r) if p is not None and r is not None and (p + r) > 0 else None
        per_type.append(
            TypeScore(
                error_type=t.value,
                n_positive_cases=tp + fn,
                tp=tp,
                fn=fn,
                fp=fp,
                precision=p,
                recall=r,
                f1=f1,
                recall_ci=_bootstrap(np.array(rec_rows, dtype=float), "r", rng),
                precision_ci=_bootstrap(np.array(prec_rows, dtype=float), "p", rng),
                localization_acc=_ratio(loc_hits, tp),
            )
        )

    controls = [c for c in cases if c.is_control]
    ctrl_rows = []
    for c in controls:
        rep = preds.get(c.case_id)
        found = alarms(rep.findings, min_severity, min_confidence) if rep else []
        ctrl_rows.append((1 if found else 0, 1))
    ctrl = np.array(ctrl_rows, dtype=float)
    reps = [preds[c.case_id] for c in cases if c.case_id in preds]
    return Scoreboard(
        system=system,
        n_cases=len(cases),
        n_excluded_not_silent=len(excluded),
        per_type=per_type,
        control_false_alarm_rate=float(ctrl[:, 0].mean()) if len(ctrl) else 0.0,
        control_false_alarm_ci=_bootstrap(ctrl, "fa", rng) if len(ctrl) else None,
        n_controls=len(controls),
        mean_cost_usd=float(np.mean([r.cost_usd for r in reps])) if reps else 0.0,
        mean_wall_seconds=float(np.mean([r.wall_seconds for r in reps])) if reps else 0.0,
        by_variant_recall={k: float(np.mean(v)) for k, v in sorted(variant_hits.items())},
    )


def render_markdown(boards: list[Scoreboard]) -> str:
    def fmt(x: float | None) -> str:
        return "–" if x is None else f"{x:.2f}"

    def ci(x: tuple[float, float] | None) -> str:
        return "" if x is None else f" [{x[0]:.2f}, {x[1]:.2f}]"

    out = []
    for b in boards:
        out.append(f"### {b.system}\n")
        out.append(
            f"cases={b.n_cases} (excluded non-silent: {b.n_excluded_not_silent}), "
            f"controls={b.n_controls}, control false-alarm rate="
            f"{b.control_false_alarm_rate:.2f}{ci(b.control_false_alarm_ci)}, "
            f"mean cost=${b.mean_cost_usd:.4f}, mean wall={b.mean_wall_seconds:.2f}s\n"
        )
        out.append(
            "| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | "
            "F1 | localization |"
        )
        out.append("|---|---|---|---|---|---|---|---|---|")
        for t in b.per_type:
            out.append(
                f"| {t.error_type} | {t.n_positive_cases} | {t.tp} | {t.fn} | {t.fp} | "
                f"{fmt(t.precision)}{ci(t.precision_ci)} | {fmt(t.recall)}{ci(t.recall_ci)} | "
                f"{fmt(t.f1)} | {fmt(t.localization_acc)} |"
            )
        out.append(
            "\nRecall by injection variant: "
            + ", ".join(f"{k}={v:.2f}" for k, v in b.by_variant_recall.items())
            + "\n"
        )
    return "\n".join(out)


def dump(board: Scoreboard, path: Path) -> None:
    path.write_text(json.dumps(board.model_dump(), indent=2))
