"""Execute a benchmark analysis to measure whether an injected bug is silent and consequential."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from seqsentinel.models import Effect


@dataclass
class RunResult:
    ok: bool
    significant: set[str] = field(default_factory=set)
    stderr_tail: str = ""
    lfc: dict[str, float] = field(default_factory=dict)  # log2FoldChange of significant genes


def run_analysis(case_dir: Path, code_file: str, timeout: int = 600) -> RunResult:
    """Run the analysis on a private copy and read its outputs."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "case"
        shutil.copytree(case_dir, work)
        proc = subprocess.run(
            [sys.executable, code_file],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        sig_path = work / "outputs" / "significant_genes.txt"
        if proc.returncode != 0 or not sig_path.exists():
            return RunResult(False, stderr_tail=proc.stderr[-800:])
        genes = {g.strip() for g in sig_path.read_text().splitlines() if g.strip()}
        lfc: dict[str, float] = {}
        res_path = work / "outputs" / "de_results.csv"
        if res_path.exists():
            res = pd.read_csv(res_path, index_col=0)
            if "log2FoldChange" in res.columns:
                col = res["log2FoldChange"]
                lfc = {str(g): float(col[g]) for g in col.index if str(g) in genes}
        return RunResult(True, genes, "", lfc)


def effect_of(
    run: RunResult,
    clean: RunResult | None,
    truth: set[str] | None,
    universe: set[str] | None = None,
) -> Effect:
    if not run.ok:
        err = run.stderr_tail
        return Effect(ran_ok=False, error_message=err.strip().splitlines()[-1] if err else None)
    sig = run.significant
    clean_sig = clean.significant if clean is not None else None

    def fdr(s: set[str]) -> float | None:
        if truth is None:
            return None
        return round(len(s - truth) / len(s), 4) if s else 0.0

    jac = None
    if clean_sig is not None:
        union = sig | clean_sig
        jac = len(sig & clean_sig) / len(union) if union else 1.0
    return Effect(
        ran_ok=True,
        n_significant=len(sig),
        jaccard_vs_clean=None if jac is None else round(jac, 4),
        empirical_fdr=fdr(sig),
        clean_empirical_fdr=None if clean_sig is None else fdr(clean_sig),
        recall_of_true_de=round(len(sig & truth) / len(truth), 4) if truth else None,
        n_significant_unrecognized_ids=None if universe is None else len(sig - universe),
        lfc_sign_agreement_vs_clean=_sign_agreement(run, clean),
    )


def _sign_agreement(run: RunResult, clean: RunResult | None) -> float | None:
    if clean is None or not run.lfc or not clean.lfc:
        return None
    shared = [g for g in run.lfc if g in clean.lfc]
    if not shared:
        return None
    same = sum((run.lfc[g] > 0) == (clean.lfc[g] > 0) for g in shared)
    return round(same / len(shared), 4)
