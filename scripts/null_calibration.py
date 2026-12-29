"""Null calibration check: are pydeseq2 p-values uniform when no gene is truly DE?

Found while investigating why the *correct* benchmark pipeline shows empirical FDR above 5%
(docs/01 §1.5). Simulates 4 vs 4 datasets with frac_de=0 and reports observed/expected
rates of small p-values, overall and by expression tercile.

    python scripts/null_calibration.py
"""

import contextlib
import io
import warnings

import pandas as pd
from pydeseq2.dds import DeseqDataSet
from pydeseq2.ds import DeseqStats

from seqsentinel.bench.simulate import DatasetSpec, simulate

for depth in (1.0, 10.0):
    ps, mus = [], []
    for seed in range(10):
        ds = simulate(
            DatasetSpec(
                "n", seed=700 + seed, template="A", n_per_group=4, depth_scale=depth, frac_de=0.0
            )
        )
        cts = ds.counts[ds.counts.sum(axis=1) >= 10].T
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            dds = DeseqDataSet(
                counts=cts, metadata=ds.metadata, design="~condition", quiet=True, n_cpus=1
            )
            dds.deseq2()
            st = DeseqStats(dds, contrast=["condition", "B", "A"], quiet=True, n_cpus=1)
            st.summary()
        r = st.results_df.drop(
            index=[
                g
                for g in st.results_df.index
                if g in ("XIST", "RPS4Y1", "DDX3Y", "KDM5D", "UTY", "EIF1AY")
            ]
        )
        ps.append(r["pvalue"].dropna())
        mus.append(r.loc[r["pvalue"].notna(), "baseMean"])
    p = pd.concat(ps)
    mu = pd.concat(mus)
    line = " ".join(f"p<{t}: {(p < t).mean() / t:.2f}x" for t in (0.05, 0.01, 0.003, 0.001))
    print(f"depth {depth}: n_null={len(p)}  observed/expected  {line}")
    q = pd.qcut(mu, 3, labels=["low", "mid", "high"])
    print(
        "   by expression, P(p<0.01)/0.01:",
        {str(k): round(float((p[q == k] < 0.01).mean() / 0.01), 2) for k in ["low", "mid", "high"]},
    )
