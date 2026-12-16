from __future__ import annotations

import numpy as np
import pytest

from seqsentinel.bench.simulate import (
    DatasetSpec,
    SimulatedDataset,
    cpm,
    median_of_ratios_normalize,
    simulate,
)
from seqsentinel.checks.data import (
    as_feature_by_sample,
    count_matrix_state,
    group_correlation_outliers,
    identifier_corruption,
    sex_concordance,
)


def test_raw_counts_are_raw(sim: SimulatedDataset) -> None:
    assert count_matrix_state(sim.counts).verdict == "raw_counts"


def test_equal_library_raw_counts_are_not_flagged() -> None:
    # Hard negative: raw counts with nearly equal library sizes.
    ds = simulate(DatasetSpec("eq", seed=11, template="A", sf_sdlog=0.03))
    assert count_matrix_state(ds.counts).verdict == "raw_counts"


@pytest.mark.parametrize(
    ("transform", "expected"),
    [
        (lambda c: cpm(c).round(), "normalized_rounded"),
        (lambda c: median_of_ratios_normalize(c).round(), "normalized_rounded"),
        (lambda c: np.log2(cpm(c) + 1).round(), "log_transformed"),
        (lambda c: np.log2(cpm(c) + 1), "log_transformed"),
        (lambda c: cpm(c), "normalized_continuous"),
    ],
)
def test_normalized_inputs_detected(sim: SimulatedDataset, transform, expected) -> None:  # type: ignore[no-untyped-def]
    assert count_matrix_state(transform(sim.counts)).verdict == expected


def test_orientation_inference(sim: SimulatedDataset) -> None:
    mat, orient = as_feature_by_sample(sim.counts.T)
    assert orient == "features_in_columns"
    assert mat.shape == sim.counts.shape


def test_sex_check_ok_then_detects_discordant_swap(sim: SimulatedDataset) -> None:
    assert sex_concordance(sim.counts, sim.metadata).status == "ok"
    m = sim.metadata
    f = m.index[(m.sex == "F") & (m.condition == "A")][0]
    male = m.index[(m.sex == "M") & (m.condition == "B")][0]
    swapped = sim.counts.rename(columns={f: male, male: f})
    res = sex_concordance(swapped, m)
    assert res.status == "mismatch"
    assert set(res.mismatched_samples) == {f, male}


def test_sex_check_not_applicable_without_column(sim: SimulatedDataset) -> None:
    assert sex_concordance(sim.counts, sim.metadata.drop(columns="sex")).status == (
        "not_applicable"
    )


def test_group_outlier_flags_swapped_samples_with_strong_effects() -> None:
    ds = simulate(DatasetSpec("g", seed=5, template="A", n_per_group=6, lfc_mean=2.0, frac_de=0.2))
    m = ds.metadata
    a, b = m.index[m.condition == "A"][0], m.index[m.condition == "B"][0]
    res = group_correlation_outliers(ds.counts.rename(columns={a: b, b: a}), m, "condition")
    assert {a, b} <= set(res.suspicious_samples)


def test_clean_ids_with_legacy_symbols_are_not_flagged(sim: SimulatedDataset) -> None:
    # Hard negative: SEPT2 / MARCH1 / DEC1 themselves are valid (legacy) symbols.
    assert "SEPT2" in sim.counts.index
    ids = [*sim.counts.index, "ENSG00000229807", "ENSG00000229807.12", "HLA-DRB1", "C1orf112"]
    assert identifier_corruption(ids).status == "clean"


@pytest.mark.parametrize(
    "bad", ["2-Sep", "1-Mar", "02-Sep-2026", "Sep-02", "2026-09-02", "2.31E+19"]
)
def test_converted_ids_are_flagged(sim: SimulatedDataset, bad: str) -> None:
    res = identifier_corruption([*sim.counts.index, bad])
    assert res.status == "corrupted" and bad in res.corrupted
