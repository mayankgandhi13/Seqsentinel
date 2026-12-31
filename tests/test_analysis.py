"""Tests for the pre-registered analyses (seqsentinel.bench.analysis)."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from seqsentinel.bench.analysis import (
    UNION,
    alarm_rate,
    at_least,
    at_most,
    below,
    combine,
    consequential_view,
    evaluate_hypotheses,
    hit_rate,
    is_consequential,
    no_difference,
    paired_diff,
    positives,
    rate_estimate,
    render_report,
    union_reports,
    wilson,
)
from seqsentinel.models import (
    CaseLabel,
    CheckReport,
    Effect,
    ErrorType,
    Finding,
    InjectedError,
    Location,
    Severity,
    Visibility,
)

E = ErrorType
BIG = Effect(ran_ok=True, jaccard_vs_clean=0.5)  # consequential
SMALL = Effect(ran_ok=True, jaccard_vs_clean=0.95)  # not consequential


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _label(
    cid: str, t: ErrorType | None, variant: str = "v", effect: Effect | None = BIG
) -> CaseLabel:
    injected = []
    if t is not None:
        injected = [
            InjectedError(
                error_type=t,
                injector="test",
                variant=variant,
                visibility=Visibility.CODE,
                acceptable_locations=[Location(file="analysis.py", line=1)],
                description="test",
            )
        ]
    return CaseLabel(
        case_id=cid,
        dataset_id=f"ds_{cid}",
        analysis_type="bulk_de",
        template="B",
        split="test",
        is_control=t is None,
        injected=injected,
        effect=Effect(ran_ok=True) if t is None else effect,
    )


def _finding(t: ErrorType, conf: float = 0.9, sev: Severity = Severity.WARNING) -> Finding:
    return Finding(error_type=t, severity=sev, confidence=conf, message="m", source="test")


def _report(cid: str, system: str, types: list[ErrorType]) -> CheckReport:
    return CheckReport(analysis=cid, system=system, findings=[_finding(t) for t in types])


def _bench() -> dict[str, CaseLabel]:
    """Large enough that every hypothesis can reach 'supported' with Wilson intervals."""
    labs: list[CaseLabel] = []
    labs += [_label(f"mtc{i}", E.MISSING_MULTIPLE_TESTING) for i in range(40)]
    labs += [_label(f"ctl{i}", None) for i in range(40)]
    labs += [_label(f"fl{i}", E.DESIGN_MISMATCHES_STATED_GOAL, "swap_levels") for i in range(5)]
    labs += [_label(f"ss{i}", E.SAMPLE_LABEL_MISMATCH, "sex_concordant") for i in range(5)]
    labs += [_label(f"dv{i}", E.NORMALIZED_INPUT_TO_COUNT_MODEL) for i in range(5)]
    return {lab.case_id: lab for lab in labs}


Detects = Callable[[CaseLabel], list[ErrorType]]


def _run(labels: dict[str, CaseLabel], system: str, detects: Detects) -> dict[str, CheckReport]:
    return {cid: _report(cid, system, detects(lab)) for cid, lab in labels.items()}


def _planted(lab: CaseLabel) -> ErrorType | None:
    return lab.injected[0].error_type if lab.injected else None


def _sees(*types: ErrorType) -> Detects:
    return lambda lab: [t for t in types if t == _planted(lab)]


def _systems(
    labels: dict[str, CaseLabel], **override: Detects
) -> dict[str, list[dict[str, CheckReport]]]:
    """An ideal world for H1-H6; ``override`` replaces one system's behaviour."""
    spec: dict[str, Detects] = {
        "rules": _sees(E.MISSING_MULTIPLE_TESTING, E.NORMALIZED_INPUT_TO_COUNT_MODEL),
        "llm-plain": _sees(E.MISSING_MULTIPLE_TESTING),
        "llm-code_agent": _sees(E.MISSING_MULTIPLE_TESTING, E.DESIGN_MISMATCHES_STATED_GOAL),
        "llm-hybrid": _sees(
            E.MISSING_MULTIPLE_TESTING,
            E.NORMALIZED_INPUT_TO_COUNT_MODEL,
            E.DESIGN_MISMATCHES_STATED_GOAL,
        ),
    }
    spec.update({k.replace("_", "-", 1): v for k, v in override.items()})
    out = {
        name: [_run(labels, name, d)] * (1 if name == "rules" else 3) for name, d in spec.items()
    }
    out[UNION] = [union_reports(out["rules"][0], p, UNION) for p in out["llm-plain"]]
    return out


def _verdicts(labels: dict[str, CaseLabel], systems: dict[str, list[dict[str, CheckReport]]]):
    return {h.name: h.verdict for h in evaluate_hypotheses(labels, systems)}


# ---------------------------------------------------------------------------
# consequential subset
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("effect", "clean", "expected"),
    [
        (None, None, False),
        (Effect(ran_ok=False, jaccard_vs_clean=0.1), None, False),
        (Effect(ran_ok=True, jaccard_vs_clean=0.79), None, True),
        (Effect(ran_ok=True, jaccard_vs_clean=0.8), None, False),
        (Effect(ran_ok=True, empirical_fdr=0.16, clean_empirical_fdr=0.10), None, True),
        (Effect(ran_ok=True, empirical_fdr=0.14, clean_empirical_fdr=0.10), None, False),
        (
            Effect(ran_ok=True, recall_of_true_de=0.75),
            Effect(ran_ok=True, recall_of_true_de=0.9),
            True,
        ),
        (
            Effect(ran_ok=True, recall_of_true_de=0.85),
            Effect(ran_ok=True, recall_of_true_de=0.9),
            False,
        ),
        (Effect(ran_ok=True, recall_of_true_de=0.1), None, False),  # no clean reference
        (Effect(ran_ok=True, lfc_sign_agreement_vs_clean=0.49), None, True),
        (Effect(ran_ok=True, lfc_sign_agreement_vs_clean=0.5), None, False),
        (Effect(ran_ok=True, n_significant_unrecognized_ids=1), None, True),
        (Effect(ran_ok=True, n_significant_unrecognized_ids=0), None, False),
    ],
)
def test_is_consequential_thresholds(
    effect: Effect | None, clean: Effect | None, expected: bool
) -> None:
    assert is_consequential(effect, clean) is expected


def test_consequential_view_keeps_controls_and_drops_small_effects() -> None:
    labs = {
        "c": _label("c", None),
        "big": _label("big", E.MISSING_MULTIPLE_TESTING, effect=BIG),
        "small": _label("small", E.MISSING_MULTIPLE_TESTING, effect=SMALL),
        "unknown": _label("unknown", E.MISSING_MULTIPLE_TESTING, effect=None),
    }
    assert set(consequential_view(labs)) == {"c", "big"}


# ---------------------------------------------------------------------------
# union, hits, intervals, decision rules
# ---------------------------------------------------------------------------


def test_union_merges_findings_and_accounting() -> None:
    a = {"x": _report("x", "rules", [E.MISSING_MULTIPLE_TESTING])}
    b = {
        "x": CheckReport(
            analysis="x",
            system="llm-plain",
            findings=[_finding(E.IDENTIFIER_CORRUPTION)],
            input_tokens=10,
            output_tokens=5,
            llm_calls=2,
            served_models=["m"],
            error="finding 1 dropped: bad",
        ),
        "y": _report("y", "llm-plain", [E.OTHER]),
    }
    u = union_reports(a, b, UNION)
    assert set(u) == {"x", "y"}
    assert {f.error_type for f in u["x"].findings} == {
        E.MISSING_MULTIPLE_TESTING,
        E.IDENTIFIER_CORRUPTION,
    }
    assert (u["x"].input_tokens, u["x"].output_tokens, u["x"].llm_calls) == (10, 5, 2)
    assert u["x"].served_models == ["m"] and u["x"].error == "finding 1 dropped: bad"
    assert u["x"].system == UNION and [f.error_type for f in u["y"].findings] == [E.OTHER]


def test_hit_rate_averages_runs_and_applies_alarm_threshold() -> None:
    t = E.MISSING_MULTIPLE_TESTING
    hit = {"c": _report("c", "s", [t])}
    miss = {"c": _report("c", "s", [E.OTHER])}
    low = {"c": CheckReport(analysis="c", system="s", findings=[_finding(t, conf=0.3)])}
    info = {"c": CheckReport(analysis="c", system="s", findings=[_finding(t, sev=Severity.INFO)])}
    assert hit_rate([hit, hit, miss], "c", t, 0.5) == pytest.approx(2 / 3)
    assert hit_rate([low], "c", t, 0.5) == 0.0 and hit_rate([low], "c", t, 0.0) == 1.0
    assert hit_rate([info], "c", t, 0.0) == 0.0
    assert hit_rate([{}], "c", t, 0.5) == 0.0  # missing report = no alarm
    assert alarm_rate([hit, miss, {}], "c", 0.5) == pytest.approx(2 / 3)


def test_positives_selects_by_type_and_variant() -> None:
    labs = [
        _label("a", E.SAMPLE_LABEL_MISMATCH, "sex_concordant"),
        _label("b", E.SAMPLE_LABEL_MISMATCH, "sex_discordant"),
        _label("c", None),
    ]
    assert positives(labs, ["sample_label_mismatch"]) == [
        ("a", E.SAMPLE_LABEL_MISMATCH),
        ("b", E.SAMPLE_LABEL_MISMATCH),
    ]
    assert positives(labs, ["sample_label_mismatch:sex_concordant"]) == [
        ("a", E.SAMPLE_LABEL_MISMATCH)
    ]


def test_wilson_does_not_collapse_at_the_boundaries() -> None:
    assert wilson(1.0, 13) == (0.772, 1.0)
    assert wilson(0.0, 13) == (0.0, 0.228)
    lo, hi = wilson(0.5, 100) or (0, 0)
    assert lo == pytest.approx(0.404, abs=0.001) and hi == pytest.approx(0.596, abs=0.001)
    assert wilson(0.5, 0) is None
    e = rate_estimate([1.0] * 13)
    assert e.value == 1.0 and e.ci == (0.772, 1.0) and "Wilson" in e.fmt()


def test_paired_diff_is_zero_width_when_all_cases_agree() -> None:
    d = paired_diff([1, 1, 0], [1, 1, 0])
    assert d.value == 0.0 and d.ci == (0.0, 0.0)
    assert paired_diff([], []).ci is None


def test_decision_rules() -> None:
    assert at_least((0.91, 1.0), 0.9) == "supported"
    assert at_least((0.7, 1.0), 0.9) == "inconclusive"
    assert at_least((0.5, 0.85), 0.9) == "not supported"
    assert at_least(None, 0.9) == "inconclusive"
    assert below((0.0, 0.43), 0.5) == "supported"
    assert below((0.2, 0.6), 0.5) == "inconclusive"
    assert below((0.5, 0.9), 0.5) == "not supported"
    assert at_most((0.0, 0.09), 0.10) == "supported"
    assert at_most((0.0, 0.23), 0.10) == "inconclusive"
    assert at_most((0.11, 0.3), 0.10) == "not supported"
    # H5: a real difference (CI excludes 0) refutes "no difference", even a small one
    assert no_difference((0.02, 0.08)) == "not supported"
    assert no_difference((-0.2, -0.01)) == "not supported"
    assert no_difference((-0.05, 0.05)) == "supported"
    assert no_difference((0.0, 0.0)) == "supported"
    assert no_difference((-0.2, 0.15)) == "inconclusive"
    assert combine(["supported", "supported"]) == "supported"
    assert combine(["supported", "inconclusive"]) == "inconclusive"
    assert combine(["inconclusive", "not supported"]) == "not supported"


# ---------------------------------------------------------------------------
# H1-H6 end to end
# ---------------------------------------------------------------------------


def test_all_hypotheses_supported_in_an_ideal_world() -> None:
    labs = _bench()
    assert _verdicts(labs, _systems(labs)) == {f"H{i}": "supported" for i in range(1, 7)}


def test_hypotheses_can_be_refuted() -> None:
    labs = _bench()
    t = E.MISSING_MULTIPLE_TESTING
    systems = _systems(
        labs,
        # plain sees data-visible bugs too -> no hybrid advantage (H2)
        llm_plain=_sees(t, E.NORMALIZED_INPUT_TO_COUNT_MODEL),
        # hybrid alarms on every control (H4), flags same-sex swaps (H6) and misses raw-p (H1)
        llm_hybrid=lambda lab: (
            [E.OTHER]
            if lab.is_control
            else [
                x
                for x in (E.SAMPLE_LABEL_MISMATCH, E.DESIGN_MISMATCHES_STATED_GOAL)
                if x == _planted(lab)
            ]
        ),
    )
    v = _verdicts(labs, systems)
    assert v["H1"] == v["H2"] == v["H4"] == v["H6"] == "not supported"
    assert v["H5"] == "not supported"  # hybrid now misses raw-p that the union finds


def test_small_samples_stay_inconclusive() -> None:
    """13 controls cannot confirm a <= 0.10 false-alarm bound, even with zero alarms."""
    labs = {k: v for k, v in _bench().items() if not k.startswith("ctl")}
    labs |= {f"ctl{i}": _label(f"ctl{i}", None) for i in range(13)}
    assert _verdicts(labs, _systems(labs))["H4"] == "inconclusive"


def test_primary_view_ignores_inconsequential_misses() -> None:
    labs = _bench()
    # 20 tiny-effect raw-p cases that every LLM misses
    labs |= {
        f"tiny{i}": _label(f"tiny{i}", E.MISSING_MULTIPLE_TESTING, effect=SMALL) for i in range(20)
    }
    misses_tiny = lambda lab: (  # noqa: E731
        []
        if lab.case_id.startswith("tiny")
        else [x for x in (E.MISSING_MULTIPLE_TESTING,) if x == _planted(lab)]
    )
    systems = _systems(labs, llm_plain=misses_tiny)
    primary = {h.name: h.verdict for h in evaluate_hypotheses(labs, systems)}
    secondary = {h.name: h.verdict for h in evaluate_hypotheses(labs, systems, view=None)}
    assert primary["H1"] == "supported"
    assert secondary["H1"] == "not supported"


def test_render_report_sections_and_missing_runs() -> None:
    labs = _bench()
    systems = _systems(labs)
    systems["llm-hybrid"][1] = {k: v for k, v in systems["llm-hybrid"][1].items() if k != "ctl0"}
    md = render_report(labs, systems)
    assert "## Hypotheses (primary: consequential subset)" in md
    assert "## Hypotheses (secondary: all positives)" in md
    assert "## Recall by type: real seeds" in md
    assert "* llm-hybrid: 1 case-runs missing" in md
    assert "* rules: 0 case-runs missing" in md
