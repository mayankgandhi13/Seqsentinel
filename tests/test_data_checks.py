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
    batch_confounding,
    batch_effect_strength,
    count_matrix_state,
    group_correlation_outliers,
    identifier_corruption,
    pairing_omitted,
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


def test_pairing_omitted_needs_shared_donors() -> None:
    paired = simulate(DatasetSpec("p", seed=5, template="A", n_per_group=4, paired=True))
    assert pairing_omitted(paired.metadata, "condition", {"condition"}).status == "pairing_omitted"
    assert pairing_omitted(paired.metadata, "condition", {"donor", "condition"}).status == "ok"
    # Hard negative: a donor column with one sample per donor is not pairing.
    unpaired = simulate(DatasetSpec("u", seed=5, template="A", n_per_group=4))
    assert pairing_omitted(unpaired.metadata, "condition", {"condition"}).status == "ok"


def test_batch_confounding(sim: SimulatedDataset) -> None:
    assert batch_confounding(sim.metadata, "condition").status == "ok"
    meta = sim.metadata.copy()
    meta["batch"] = meta["condition"].map({"A": "b1", "B": "b2"})
    res = batch_confounding(meta, "condition")
    assert res.status == "confounded" and res.cramers_v == pytest.approx(1.0)


def test_batch_effect_strength_separates_clean_from_shifted() -> None:
    ds = simulate(DatasetSpec("b", seed=9, template="A", n_per_group=6))
    assert batch_effect_strength(ds.counts, ds.metadata, "condition").status == "weak"
    rng = np.random.default_rng(0)
    counts = ds.counts.copy()
    b2 = list(ds.metadata.index[ds.metadata.batch == "b2"])
    genes = list(rng.choice(counts.index[:-6], 450, replace=False))
    counts.loc[genes, b2] = rng.poisson(counts.loc[genes, b2] * 2.0 ** rng.normal(0, 1.0, (450, 1)))
    assert batch_effect_strength(counts, ds.metadata, "condition").status == "strong"


def test_correlation_check_ignores_same_donor_partner_in_paired_designs() -> None:
    # Hard negative: strong donor effects make each sample resemble its own donor's sample in
    # the other condition; that must not look like a label swap.
    flagged = 0
    for seed in range(4):
        ds = simulate(DatasetSpec("p", seed=seed, template="A", n_per_group=4, paired=True))
        res = group_correlation_outliers(ds.counts, ds.metadata, "condition")
        flagged += res.status == "suspicious"
    assert flagged == 0
