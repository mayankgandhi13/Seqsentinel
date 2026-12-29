"""Real datasets as benchmark seeds.

Real data has no ground truth for which genes are DE, so cases built from it carry
``truth_known=False``: consequence is measured only against the clean twin (overlap of
significant genes, fold-change direction, renamed IDs), never as FDR or recall.

What real seeds add that simulation cannot: realistic expression, dispersion and
correlation structure, and real technical factors. This is the test of whether detectors
stay silent on correct analyses of real data (false alarms).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from seqsentinel.bench.simulate import DatasetSpec, SimulatedDataset

PASILLA_DIR = "pasilla"


def load_pasilla(real_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (genes x samples int counts, metadata) in the benchmark's conventions.

    Conventions: condition A = control (untreated), B = treated (pasilla knock-down); batch =
    library type (single-read / paired-end), a real technical factor; one donor per sample;
    no sex column (cell line, so sex checks must stay silent).
    """
    d = real_dir / PASILLA_DIR
    counts = pd.read_csv(d / "pasilla_gene_counts.tsv", sep="\t", index_col=0)
    ann = pd.read_csv(d / "pasilla_sample_annotation.csv", index_col=0)
    ann.index = [str(i).removesuffix("fb") for i in ann.index]
    ann = ann.loc[list(counts.columns)]
    samples = [f"S{i + 1:02d}" for i in range(counts.shape[1])]
    rename = dict(zip(counts.columns, samples, strict=True))
    counts = counts.rename(columns=rename).astype(np.int64)
    counts.index.name = "gene_id"
    meta = pd.DataFrame(
        {
            "condition": np.where(ann["condition"].to_numpy() == "treated", "B", "A"),
            "donor": [f"D{i + 1:02d}" for i in range(len(samples))],
            "batch": [str(t).replace("-", "_") for t in ann["type"]],
        },
        index=pd.Index(samples, name="sample_id"),
    )
    return counts, meta


def real_dataset(spec: DatasetSpec, real_dir: Path) -> SimulatedDataset:
    """A real seed: optional sample subset and binomial read thinning (seeded)."""
    if spec.source != "pasilla":
        raise ValueError(f"unknown real source {spec.source!r}")
    counts, meta = load_pasilla(real_dir)
    if spec.drop_samples:
        keep = [s for s in counts.columns if s not in spec.drop_samples]
        counts, meta = counts[keep], meta.loc[keep]
        # renumber so sample IDs do not reveal which sample was dropped
        new = [f"S{i + 1:02d}" for i in range(len(keep))]
        counts.columns = pd.Index(new)
        meta.index = pd.Index(new, name="sample_id")
        meta["donor"] = [f"D{i + 1:02d}" for i in range(len(new))]
    if spec.thin < 1.0:
        rng = np.random.default_rng(spec.seed)
        thinned = rng.binomial(counts.to_numpy(), spec.thin)
        counts = pd.DataFrame(thinned, index=counts.index, columns=counts.columns)
    # genes with no reads at all carry no information and are dropped (as most pipelines do)
    counts = counts[counts.sum(axis=1) > 0].astype(np.int64)
    counts.index.name = "gene_id"
    return SimulatedDataset(spec, counts, meta, de_genes=[], truth_known=False)
