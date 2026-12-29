"""Real-data seeds, tested on a synthetic directory in pasilla's file format (no network)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from seqsentinel.bench.build import build, real_specs
from seqsentinel.bench.real import PASILLA_DIR, load_pasilla, real_dataset
from seqsentinel.bench.score import load_labels, load_predictions
from seqsentinel.bench.simulate import DatasetSpec
from seqsentinel.bench.systems import rules_system, run_system

# Same column order and annotation order as the real files (they differ on purpose).
_COUNT_COLS = [f"untreated{i}" for i in range(1, 5)] + [f"treated{i}" for i in range(1, 4)]
_ANN = [
    ("treated1fb", "treated", "single-read"),
    ("treated2fb", "treated", "paired-end"),
    ("treated3fb", "treated", "paired-end"),
    ("untreated1fb", "untreated", "single-read"),
    ("untreated2fb", "untreated", "single-read"),
    ("untreated3fb", "untreated", "paired-end"),
    ("untreated4fb", "untreated", "paired-end"),
]


@pytest.fixture(scope="module")
def fake_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("real")
    d = root / PASILLA_DIR
    d.mkdir()
    rng = np.random.default_rng(11)
    n = 1200
    mu = np.exp(rng.normal(5.0, 1.8, size=n))
    batch_of = {name.removesuffix("fb"): t for name, _, t in _ANN}
    # a real-looking library-type effect on a third of genes, so the batch term matters
    shift = np.where(rng.random(n) < 0.3, rng.normal(0, 1.0, n), 0.0)
    cols = {}
    for c in _COUNT_COLS:
        m = mu * np.exp(shift * (batch_of[c] == "paired-end"))
        cols[c] = rng.negative_binomial(5, 5 / (5 + m))
    counts = pd.DataFrame(cols, index=pd.Index([f"FBgn{i:07d}" for i in range(n)]))
    counts.iloc[:5] = 0  # some all-zero genes, as in the real table
    counts.index.name = "gene_id"
    counts.to_csv(d / "pasilla_gene_counts.tsv", sep="\t")
    ann = pd.DataFrame(_ANN, columns=["file", "condition", "type"]).set_index("file")
    ann.to_csv(d / "pasilla_sample_annotation.csv")
    return root


def test_load_pasilla_conventions(fake_real: Path) -> None:
    counts, meta = load_pasilla(fake_real)
    assert list(counts.columns) == [f"S{i:02d}" for i in range(1, 8)]
    assert list(meta.index) == list(counts.columns)
    # sample order follows the count table, annotation is aligned by name not by row
    assert list(meta["condition"]) == ["A"] * 4 + ["B"] * 3
    assert list(meta["batch"]) == [
        "single_read",
        "single_read",
        "paired_end",
        "paired_end",
        "single_read",
        "paired_end",
        "paired_end",
    ]
    assert meta["donor"].is_unique
    assert "sex" not in meta.columns
    assert counts.dtypes.map(lambda t: t == np.int64).all()


def test_real_dataset_subset_and_thinning(fake_real: Path) -> None:
    full = real_dataset(DatasetSpec("R", seed=1, template="A", source="pasilla"), fake_real)
    assert not full.truth_known and full.de_genes == []
    assert (full.counts.sum(axis=1) > 0).all()

    sub = real_dataset(
        DatasetSpec("R", seed=1, template="A", source="pasilla", drop_samples=("S01",)), fake_real
    )
    assert list(sub.counts.columns) == [f"S{i:02d}" for i in range(1, 7)]
    assert list(sub.metadata["condition"]) == ["A"] * 3 + ["B"] * 3

    spec = DatasetSpec("R", seed=1, template="A", source="pasilla", thin=0.25)
    thin = real_dataset(spec, fake_real)
    ratio = thin.counts.to_numpy().sum() / full.counts.to_numpy().sum()
    assert 0.23 < ratio < 0.27
    again = real_dataset(spec, fake_real)
    assert thin.counts.equals(again.counts)  # seeded

    with pytest.raises(ValueError):
        real_dataset(DatasetSpec("R", seed=1, template="A", source="nope"), fake_real)


def test_real_seeds_build_and_rules(fake_real: Path, tmp_path: Path) -> None:
    out = tmp_path / "b"
    build(out, real_specs(n_per_template=1, seed=0), execute=False, seed=0, real_dir=fake_real)
    labels = load_labels(out)
    controls = [c for c, lab in labels.items() if lab.is_control]
    assert controls
    for cid in controls:
        code = next((out / "cases" / cid).rglob("*.py")).read_text()
        assert 'design="~batch + condition"' in code
        truth = json.loads((out / "truth" / f"{labels[cid].dataset_id}.json").read_text())
        assert truth["de_genes"] is None

    dropped = [
        c
        for c, lab in labels.items()
        if any(e.injector == "batch_term_dropped" for e in lab.injected)
    ]
    assert dropped
    for cid in dropped:
        code = next((out / "cases" / cid).rglob("*.py")).read_text()
        assert "batch +" not in code and 'design="~condition"' in code

    preds_path = tmp_path / "rules.jsonl"
    run_system(out, rules_system, preds_path)
    preds = load_predictions(preds_path)
    for cid in controls:  # correct analyses of real-format data: silent
        assert [f.source for f in preds[cid].findings if f.confidence >= 0.5] == []
    for cid in dropped:  # the dropped library-type term is visible in the data
        assert any("D-BAT-002" in f.source for f in preds[cid].findings)
