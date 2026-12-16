"""Execute a benchmark analysis to measure whether an injected bug is silent and consequential."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from seqsentinel.models import Effect


def run_analysis(case_dir: Path, code_file: str, timeout: int = 600) -> tuple[bool, set[str], str]:
    """Run the analysis on a private copy. Returns (ok, significant genes, stderr tail)."""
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
            return False, set(), proc.stderr[-800:]
        genes = {g.strip() for g in sig_path.read_text().splitlines() if g.strip()}
        return True, genes, ""


def effect_of(
    ok: bool,
    sig: set[str],
    err: str,
    clean_sig: set[str] | None,
    truth: set[str],
    universe: set[str] | None = None,
) -> Effect:
    if not ok:
        return Effect(ran_ok=False, error_message=err.strip().splitlines()[-1] if err else None)

    def fdr(s: set[str]) -> float:
        return len(s - truth) / len(s) if s else 0.0

    jac = None
    if clean_sig is not None:
        union = sig | clean_sig
        jac = len(sig & clean_sig) / len(union) if union else 1.0
    return Effect(
        ran_ok=True,
        n_significant=len(sig),
        jaccard_vs_clean=None if jac is None else round(jac, 4),
        empirical_fdr=round(fdr(sig), 4),
        clean_empirical_fdr=None if clean_sig is None else round(fdr(clean_sig), 4),
        recall_of_true_de=round(len(sig & truth) / len(truth), 4) if truth else None,
        n_significant_unrecognized_ids=None if universe is None else len(sig - universe),
    )
