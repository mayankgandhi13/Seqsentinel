from __future__ import annotations

import json
from pathlib import Path

import pytest

from seqsentinel.bench.build import build
from seqsentinel.bench.score import load_labels, score
from seqsentinel.bench.simulate import DatasetSpec
from seqsentinel.bench.systems import rules_system, run_system
from seqsentinel.models import (
    CaseLabel,
    CheckReport,
    ErrorType,
    Finding,
    InjectedError,
    Location,
    Severity,
    Visibility,
)


def test_build_layout_and_label_hygiene(small_bench: Path) -> None:
    labels = load_labels(small_bench)
    assert len(labels) == len(list((small_bench / "cases").iterdir()))
    assert sum(lab.is_control for lab in labels.values()) == 10
    for cid in labels:
        case = small_bench / "cases" / cid
        # no ground truth or injection hints inside what systems see
        for p in case.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".md"}:
                text = p.read_text().lower()
                assert "inject" not in text and "swap" not in text
        assert not (case / "labels").exists()


def test_injected_mtc_location_points_at_changed_line(small_bench: Path) -> None:
    for cid, lab in load_labels(small_bench).items():
        for e in lab.injected:
            if e.error_type == ErrorType.MISSING_MULTIPLE_TESTING:
                loc = e.acceptable_locations[0]
                line = (
                    (small_bench / "cases" / cid / loc.file)
                    .read_text()
                    .splitlines()[
                        loc.line - 1  # type: ignore[operator]
                    ]
                )
                assert "pvalue" in line and "padj" not in line


def test_rules_end_to_end(small_bench: Path, tmp_path: Path) -> None:
    preds = tmp_path / "rules.jsonl"
    run_system(small_bench, rules_system, preds)
    from seqsentinel.bench.score import load_predictions

    board = score(load_labels(small_bench), load_predictions(preds), min_confidence=0.5)
    by = {t.error_type: t for t in board.per_type}
    # Deterministic checks should fully recover these two injected types.
    assert by["missing_multiple_testing"].recall == 1.0
    assert by["normalized_input_to_count_model"].recall == 1.0
    assert by["missing_multiple_testing"].fp == 0
    assert by["normalized_input_to_count_model"].fp == 0
    assert by["identifier_corruption"].recall == 1.0
    assert by["identifier_corruption"].fp == 0
    # design: pairing omission is caught by data+code rules; flipped contrasts need prose
    assert board.by_variant_recall["design_mismatches_stated_goal:drop_donor_term"] == 1.0
    assert board.by_variant_recall["design_mismatches_stated_goal:swap_levels"] == 0.0
    assert by["design_mismatches_stated_goal"].fp == 0
    assert board.by_variant_recall["batch_confounded_or_unmodeled:confounded"] == 1.0
    assert by["batch_confounded_or_unmodeled"].fp == 0
    assert board.control_false_alarm_rate == 0.0


def test_flipped_contrast_never_shows_in_the_code_token(small_bench: Path) -> None:
    """The flipped case must not be detectable from the contrast token alone."""
    import re

    tokens: dict[str, set[tuple[str, str]]] = {"clean": set(), "flipped": set()}
    for cid, lab in load_labels(small_bench).items():
        if lab.is_control:
            kind = "clean"
        elif lab.injected[0].injector == "flipped_contrast":
            kind = "flipped"
        else:
            continue
        code = next((small_bench / "cases" / cid).glob("*.py")).read_text()
        m = re.search(r'contrast=\["condition", "(\w)", "(\w)"\]', code)
        assert m is not None
        tokens[kind].add((m.group(1), m.group(2)))
    assert tokens["clean"] == tokens["flipped"] == {("A", "B"), ("B", "A")}


def test_date_conversion_changes_only_names(small_bench: Path) -> None:
    from seqsentinel.bench.injectors import spreadsheet_date

    assert spreadsheet_date("SEPT2", "excel_display") == "2-Sep"
    assert spreadsheet_date("MARCH11", "iso_date") == "2026-03-11"
    assert spreadsheet_date("GENE00012", "excel_display") is None
    n = 0
    for lab in load_labels(small_bench).values():
        for e in lab.injected:
            if e.error_type == ErrorType.IDENTIFIER_CORRUPTION:
                n += 1
                assert e.params["converted"], "injector must convert at least one symbol"
    assert n > 0


def _label(cid: str, et: ErrorType | None) -> CaseLabel:
    inj = []
    if et:
        inj = [
            InjectedError(
                error_type=et,
                injector="x",
                variant="v",
                visibility=Visibility.CODE,
                acceptable_locations=[Location(file="a.py", line=10)],
                description="",
            )
        ]
    return CaseLabel(
        case_id=cid,
        dataset_id="d",
        analysis_type="t",
        template="A",
        split="dev",
        is_control=et is None,
        injected=inj,
    )


def _rep(cid: str, et: ErrorType | None, line: int = 10, conf: float = 0.9) -> CheckReport:
    f = (
        [
            Finding(
                error_type=et,
                message="m",
                source="t",
                confidence=conf,
                severity=Severity.ERROR,
                locations=[Location(file="a.py", line=line)],
            )
        ]
        if et
        else []
    )
    return CheckReport(analysis=cid, system="s", findings=f)


def test_score_arithmetic() -> None:
    mtc = ErrorType.MISSING_MULTIPLE_TESTING
    labels = {
        c.case_id: c
        for c in [
            _label("c1", mtc),
            _label("c2", mtc),
            _label("c3", mtc),
            _label("c4", None),
            _label("c5", None),
        ]
    }
    preds = {
        r.analysis: r
        for r in [
            _rep("c1", mtc),
            _rep("c2", mtc, line=30),
            _rep("c3", None),
            _rep("c4", mtc),
            _rep("c5", mtc, conf=0.1),
        ]
    }
    b = score(labels, preds)
    t = b.per_type[0]
    assert (t.tp, t.fn, t.fp) == (2, 1, 2)
    assert t.localization_acc == pytest.approx(0.5)
    assert b.control_false_alarm_rate == pytest.approx(1.0)
    b2 = score(labels, preds, min_confidence=0.5)
    assert b2.per_type[0].fp == 1 and b2.control_false_alarm_rate == pytest.approx(0.5)

    labels["c4"].tags.append("real:pasilla")
    labels["c1"].tags.append("real:pasilla")
    real = score(labels, preds, tag="real:pasilla", min_confidence=0.5)
    assert real.n_cases == 2 and real.control_false_alarm_rate == pytest.approx(1.0)
    sim = score(labels, preds, tag="!real:pasilla", min_confidence=0.5)
    assert sim.n_cases == 3 and sim.control_false_alarm_rate == pytest.approx(0.0)


@pytest.mark.slow
def test_execution_measures_effects(tmp_path: Path) -> None:
    spec = DatasetSpec("X00", seed=1, template="A", n_per_group=4)
    labels = build(tmp_path / "b", [spec], execute=True, seed=1)
    eff = {lab.injected[0].injector if lab.injected else "clean": lab.effect for lab in labels}
    assert all(e is not None and e.ran_ok for e in eff.values())
    # raw p-value thresholding must call more genes and raise empirical FDR
    clean, mtc = eff["clean"], eff["raw_pvalue_threshold"]
    assert mtc.n_significant > clean.n_significant  # type: ignore[union-attr,operator]
    assert mtc.empirical_fdr > clean.empirical_fdr  # type: ignore[union-attr,operator]
    # date conversion: statistics unchanged, but some called genes lose their real names
    assert clean.n_significant_unrecognized_ids == 0  # type: ignore[union-attr]
    dates = eff["gene_date_conversion"]
    assert dates.n_significant == clean.n_significant  # type: ignore[union-attr]
    # flipped contrast: the same genes, every fold change with the opposite sign
    flip = eff["flipped_contrast"]
    assert flip.jaccard_vs_clean == 1.0  # type: ignore[union-attr]
    assert flip.lfc_sign_agreement_vs_clean == 0.0  # type: ignore[union-attr]
    json.dumps([lab.model_dump() for lab in labels])
