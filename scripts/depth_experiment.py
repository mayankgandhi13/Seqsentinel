"""Does feeding rounded normalized counts to DESeq2 hurt more at realistic sequencing depth?

Docs/01 made an untested prediction: at ~20M reads/sample, rounded CPM shrinks counts ~20x
and loses power, while at low depth it barely matters. This script measures it. Depth is
expressed as reads on a full 20k-gene transcriptome (see ``transcriptome_cpm``).

For each depth and seed: simulate raw counts, run pydeseq2 on (raw, rounded CPM, rounded
median-of-ratios), and compare significant genes (padj < 0.05) with the truth and with raw.

    python scripts/depth_experiment.py [--seeds 8] [--out results/depth_experiment.csv]
"""

from __future__ import annotations

import argparse
import contextlib
import io
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from pydeseq2.dds import DeseqDataSet
from pydeseq2.ds import DeseqStats

from seqsentinel.bench.simulate import (
    DatasetSpec,
    equivalent_library_size,
    median_of_ratios_normalize,
    simulate,
    transcriptome_cpm,
)

# ~1.2M, ~4.7M, ~19M, ~47M reads per sample on a 20k-gene transcriptome
DEPTHS = (0.25, 1.0, 4.0, 10.0)
VARIANTS = ("raw", "cpm_rounded", "mor_rounded")


def significant(counts_gxs: pd.DataFrame, meta: pd.DataFrame) -> set[str]:
    cts = counts_gxs[counts_gxs.sum(axis=1) >= 10].T
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        dds = DeseqDataSet(counts=cts, metadata=meta, design="~condition", quiet=True, n_cpus=1)
        dds.deseq2()
        st = DeseqStats(dds, contrast=["condition", "B", "A"], quiet=True, n_cpus=1)
        st.summary()
    res = st.results_df
    return set(res.index[res["padj"] < 0.05])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--out", type=Path, default=Path("results/depth_experiment.csv"))
    args = ap.parse_args()
    rows = []
    for depth in DEPTHS:
        for seed in range(args.seeds):
            spec = DatasetSpec(
                f"d{depth}_{seed}", seed=1000 + seed, template="A", n_per_group=4, depth_scale=depth
            )
            ds = simulate(spec)
            truth = set(ds.de_genes)
            mats = {
                "raw": ds.counts,
                "cpm_rounded": transcriptome_cpm(ds.counts).round().astype(np.int64),
                "mor_rounded": median_of_ratios_normalize(ds.counts).round().astype(np.int64),
            }
            sig = {v: significant(m, ds.metadata) for v, m in mats.items()}
            for v in VARIANTS:
                s, c = sig[v], sig["raw"]
                rows.append(
                    {
                        "depth_scale": depth,
                        "equiv_reads_per_sample": int(equivalent_library_size(ds.counts).median()),
                        "seed": seed,
                        "variant": v,
                        "n_significant": len(s),
                        "recall": len(s & truth) / len(truth),
                        "empirical_fdr": len(s - truth) / len(s) if s else 0.0,
                        "jaccard_vs_raw": len(s & c) / len(s | c) if s | c else 1.0,
                    }
                )
            print(
                f"depth {depth:>5} seed {seed}: "
                + ", ".join(f"{v}={len(sig[v])}" for v in VARIANTS),
                flush=True,
            )
    df = pd.DataFrame(rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    summ = (
        df.groupby(["depth_scale", "variant"])[
            [
                "equiv_reads_per_sample",
                "n_significant",
                "recall",
                "empirical_fdr",
                "jaccard_vs_raw",
            ]
        ]
        .median()
        .round(3)
    )
    print(summ.to_string())


if __name__ == "__main__":
    main()
