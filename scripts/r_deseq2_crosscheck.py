"""Cross-check pydeseq2 against R DESeq2 (docs/01 §1.5; paper limitation "pipeline").

Part 1. Every clean control in benchmarks/bulk_de_v3 (20 simulated, 6 pasilla). Each analysis
script runs as the benchmark runs it. The inputs it passes to pydeseq2 (filtered counts,
sample sheet, design, contrast, alpha) are captured and given unchanged to R DESeq2, so the two
tools see identical data. Compared: significant genes (padj < 0.05), log2 fold changes,
p-values, and empirical FDR / recall against the simulated truth.

Part 2. The null datasets of scripts/null_calibration.py (4 vs 4, no true DE). Both tools run on
the same counts; the rate of small p-values is compared with its expected value.

Part 3. The pasilla null of scripts/real_null_check.py (untreated samples split 2 vs 2).

Needs R with DESeq2 (Ubuntu 24.04: apt-get install r-base-core r-bioc-deseq2) and the benchmark
(README). Writes results/r_crosscheck_cases.csv and results/r_crosscheck_null.csv.

    python scripts/r_deseq2_crosscheck.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pydeseq2.dds as pdds
import pydeseq2.ds as pds
from scipy.stats import false_discovery_control, spearmanr

from seqsentinel.bench.real import load_pasilla
from seqsentinel.bench.score import load_labels
from seqsentinel.bench.simulate import DatasetSpec, simulate

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks" / "bulk_de_v3"
R_SCRIPT = ROOT / "scripts" / "deseq2_r.R"
SEX_GENES = {"XIST", "RPS4Y1", "DDX3Y", "KDM5D", "UTY", "EIF1AY"}
THRESHOLDS = (0.05, 0.01, 0.003, 0.001)

_ORIG_DDS, _ORIG_DS = pdds.DeseqDataSet, pds.DeseqStats
_captured: dict[str, Any] = {}


def _capturing_dds(*args: Any, **kw: Any) -> Any:
    # Keep only the script's own call: with >= 7 replicates per group, pydeseq2 builds a second
    # DeseqDataSet internally to refit genes whose outlier counts were replaced.
    if "counts" not in _captured:
        _captured.update(
            counts=kw["counts"].copy(), metadata=kw["metadata"].copy(), design=kw["design"]
        )
    return _ORIG_DDS(*args, **kw)


def _capturing_ds(dds: Any, *args: Any, **kw: Any) -> Any:
    if "contrast" not in _captured:
        _captured.update(contrast=list(kw["contrast"]), alpha=float(kw.get("alpha", 0.05)))
    return _ORIG_DS(dds, *args, **kw)


def run_script(case_dir: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Run a case's analysis script on a private copy; return its results and DESeq2 inputs."""
    _captured.clear()
    code = next(case_dir.glob("*.py"))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "case"
        shutil.copytree(case_dir, work)
        cwd = os.getcwd()
        os.chdir(work)
        pdds.DeseqDataSet, pds.DeseqStats = _capturing_dds, _capturing_ds
        try:
            with contextlib.redirect_stdout(io.StringIO()), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                runpy.run_path(str(work / code.name), run_name="__main__")
        finally:
            pdds.DeseqDataSet, pds.DeseqStats = _ORIG_DDS, _ORIG_DS
            os.chdir(cwd)
        res = pd.read_csv(work / "outputs" / "de_results.csv", index_col=0)
    return res, dict(_captured)


def run_py(
    counts: pd.DataFrame, meta: pd.DataFrame, design: str, contrast: list[str]
) -> pd.DataFrame:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        dds = _ORIG_DDS(counts=counts, metadata=meta, design=design, quiet=True)
        dds.deseq2()
        st = _ORIG_DS(dds, contrast=contrast, quiet=True)
        st.summary()
    return st.results_df


def run_r(
    counts: pd.DataFrame, meta: pd.DataFrame, design: str, contrast: list[str], alpha: float = 0.05
) -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as tmp:
        c, m, o = (Path(tmp) / n for n in ("counts.csv", "coldata.csv", "res.csv"))
        counts.to_csv(c)
        meta.to_csv(m)
        cmd = ["Rscript", str(R_SCRIPT), str(c), str(m), design, *contrast, str(alpha), str(o)]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return pd.read_csv(o, index_col=0)


def compare(py: pd.DataFrame, r: pd.DataFrame, truth: set[str] | None) -> dict[str, Any]:
    sig_py = set(py.index[py["padj"] < 0.05])
    sig_r = set(r.index[r["padj"] < 0.05])
    union = sig_py | sig_r
    genes = py.index.intersection(r.index)
    a, b = py.loc[genes], r.loc[genes]
    lfc = a["log2FoldChange"].notna() & b["log2FoldChange"].notna()
    pv = a["pvalue"].notna() & b["pvalue"].notna()
    out: dict[str, Any] = {
        "genes_tested": len(genes),
        "sig_pydeseq2": len(sig_py),
        "sig_R": len(sig_r),
        "sig_both": len(sig_py & sig_r),
        "jaccard": round(len(sig_py & sig_r) / len(union), 4) if union else 1.0,
        "lfc_pearson": round(
            float(np.corrcoef(a.loc[lfc, "log2FoldChange"], b.loc[lfc, "log2FoldChange"])[0, 1]), 4
        ),
        "lfc_median_abs_diff": round(
            float((a.loc[lfc, "log2FoldChange"] - b.loc[lfc, "log2FoldChange"]).abs().median()), 4
        ),
        "pvalue_spearman": round(float(spearmanr(a.loc[pv, "pvalue"], b.loc[pv, "pvalue"])[0]), 4),
        "padj_na_pydeseq2": int(a["padj"].isna().sum()),
        "padj_na_R": int(b["padj"].isna().sum()),
        # removed by independent filtering: tested (p-value present) but no padj
        "filtered_pydeseq2": int((a["pvalue"].notna() & a["padj"].isna()).sum()),
        "filtered_R": int((b["pvalue"].notna() & b["padj"].isna()).sum()),
    }
    # pydeseq2's p-values, BH-adjusted over the genes R kept. Compared with sig_R, this separates
    # differences in the statistics from differences in independent filtering.
    keep = genes[b["padj"].notna() & a["pvalue"].notna()]
    padj_rf = false_discovery_control(a.loc[keep, "pvalue"].to_numpy(), method="bh")
    out["sig_pydeseq2_R_filter"] = int((padj_rf < 0.05).sum())
    if truth:
        for name, s in (("pydeseq2", sig_py), ("R", sig_r)):
            out[f"fdr_{name}"] = round(len(s - truth) / len(s), 4) if s else 0.0
            out[f"recall_{name}"] = round(len(s & truth) / len(truth), 4)
    return out


def part1_controls() -> pd.DataFrame:
    labels = load_labels(BENCH)
    rows = []
    for cid, lab in sorted(labels.items()):
        if not lab.is_control:
            continue
        truth_doc = json.loads((BENCH / "truth" / f"{lab.dataset_id}.json").read_text())
        truth = set(truth_doc.get("de_genes") or []) or None
        py, cap = run_script(BENCH / "cases" / cid)
        r = run_r(cap["counts"], cap["metadata"], cap["design"], cap["contrast"], cap["alpha"])
        row = {
            "case_id": cid,
            "dataset": lab.dataset_id,
            "template": lab.template,
            "seed": "real" if "real:pasilla" in (lab.tags or []) else "simulated",
            "design": cap["design"],
            "n_samples": cap["counts"].shape[0],
            **compare(py, r, truth),
        }
        # The script's own significant set must be what the benchmark recorded for this control.
        assert lab.effect is not None and row["sig_pydeseq2"] == lab.effect.n_significant, cid
        rows.append(row)
        print(
            f"{cid} {lab.dataset_id:4s} {row['seed']:9s} n={row['n_samples']:2d} "
            f"sig py={row['sig_pydeseq2']:5d} R={row['sig_R']:5d} jaccard={row['jaccard']:.3f} "
            f"lfc r={row['lfc_pearson']:.4f} p rho={row['pvalue_spearman']:.4f}"
            + (f" FDR py={row['fdr_pydeseq2']:.3f} R={row['fdr_R']:.3f}" if truth else ""),
            flush=True,
        )
    return pd.DataFrame(rows)


def _tail_rates(p: pd.Series) -> dict[str, float]:
    return {f"p<{t:g}": round(float((p < t).mean() / t), 2) for t in THRESHOLDS}


def part2_null() -> list[dict[str, Any]]:
    """Same datasets as scripts/null_calibration.py, both tools on identical counts."""
    out = []
    for depth in (1.0, 10.0):
        ps: dict[str, list[pd.Series]] = {"pydeseq2": [], "R": []}
        mus: dict[str, list[pd.Series]] = {"pydeseq2": [], "R": []}
        for seed in range(10):
            spec = DatasetSpec(
                "n", seed=700 + seed, template="A", n_per_group=4, depth_scale=depth, frac_de=0.0
            )
            ds = simulate(spec)
            cts = ds.counts[ds.counts.sum(axis=1) >= 10].T
            cts = cts.drop(columns=[g for g in cts.columns if g in SEX_GENES])
            for name, fn in (("pydeseq2", run_py), ("R", run_r)):
                res = fn(cts, ds.metadata, "~condition", ["condition", "B", "A"])
                ok = res["pvalue"].notna()
                ps[name].append(res.loc[ok, "pvalue"])
                mus[name].append(res.loc[ok, "baseMean"])
        for name in ("pydeseq2", "R"):
            p, mu = pd.concat(ps[name]), pd.concat(mus[name])
            hi = p[mu > mu.quantile(2 / 3)]
            row = {"check": f"simulated null, depth {depth:g}", "tool": name, "n_null": len(p)}
            row |= _tail_rates(p)
            row["high_expr_p<0.001"] = round(float((hi < 0.001).mean() / 0.001), 2)
            out.append(row)
            print(row, flush=True)
    return out


def part3_real_null() -> list[dict[str, Any]]:
    counts, meta = load_pasilla(ROOT / "data" / "real")
    unt = meta.index[meta.condition == "A"]
    c = counts[unt]
    c = c[c.sum(axis=1) > 0]
    out = []
    for split in (["S01", "S03"], ["S01", "S04"]):
        m = meta.loc[unt].copy()
        m["fake"] = np.where(m.index.isin(split), "X", "Y")
        for name, fn in (("pydeseq2", run_py), ("R", run_r)):
            res = fn(c.T, m, "~batch + fake", ["fake", "X", "Y"])
            p = res["pvalue"].dropna()
            hi = res.loc[res["baseMean"] > res["baseMean"].median(), "pvalue"].dropna()
            row = {
                "check": f"pasilla null {'+'.join(split)} vs rest",
                "tool": name,
                "n_null": len(p),
            }
            row |= _tail_rates(p)
            row["high_expr_p<0.001"] = round(float((hi < 0.001).mean() / 0.001), 2)
            row["padj<0.05"] = int((res["padj"] < 0.05).sum())
            out.append(row)
            print(row, flush=True)
    return out


def main() -> None:
    cases = part1_controls()
    cases.to_csv(ROOT / "results" / "r_crosscheck_cases.csv", index=False)
    null = pd.DataFrame(part2_null() + part3_real_null())
    null.to_csv(ROOT / "results" / "r_crosscheck_null.csv", index=False)
    sim, real = cases[cases.seed == "simulated"], cases[cases.seed == "real"]
    cols = ["jaccard", "lfc_pearson", "pvalue_spearman", "fdr_pydeseq2", "fdr_R"]
    print("\nmedian over simulated controls:")
    print(sim[[*cols, "recall_pydeseq2", "recall_R"]].median())
    print("\nreal controls:")
    cols = ["case_id", "sig_pydeseq2", "sig_pydeseq2_R_filter", "sig_R", "jaccard"]
    print(real[[*cols, "filtered_pydeseq2", "filtered_R"]])


if __name__ == "__main__":
    main()
