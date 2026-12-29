"""Null p-value calibration on real data: pasilla untreated samples split 2 vs 2 (no true DE).

Each fake group holds one single-read and one paired-end library; design ~batch + fake.
With 4 samples and 3 coefficients there is 1 residual df, so this is a weak check.

    python scripts/real_null_check.py   (needs scripts/fetch_real_data.py first)
"""

from pathlib import Path

import numpy as np
from pydeseq2.dds import DeseqDataSet
from pydeseq2.ds import DeseqStats

from seqsentinel.bench.real import load_pasilla

counts, meta = load_pasilla(Path("data/real"))
unt = meta.index[meta.condition == "A"]  # S01..S04: batch single,single,paired,paired
c = counts[unt]
c = c[c.sum(axis=1) > 0]
for split in (["S01", "S03"], ["S01", "S04"]):  # each fake group has one of each library type
    m = meta.loc[unt].copy()
    m["fake"] = np.where(m.index.isin(split), "X", "Y")
    dds = DeseqDataSet(counts=c.T, metadata=m, design="~batch + fake", quiet=True)
    dds.deseq2()
    st = DeseqStats(dds, contrast=["fake", "X", "Y"], quiet=True)
    st.summary()
    r = st.results_df
    p = r.pvalue.dropna()
    hi = r.loc[r.baseMean > r.baseMean.median(), "pvalue"].dropna()
    print(
        split,
        f"n={len(p)}",
        " ".join(f"P(p<{t:g})/{t:g}={(p < t).mean() / t:.2f}" for t in (0.05, 0.01, 0.001)),
        f"| high-expr P(p<0.001)/0.001={(hi < 0.001).mean() / 0.001:.2f}",
        f"| padj<0.05: {(r.padj < 0.05).sum()}",
    )
