"""Sensitivity of the consequence labels to the DESeq2 implementation: R instead of pydeseq2.

Every case of benchmarks/bulk_de_v3 is executed exactly as `bench build --execute` executes it:
the same `attach_effects` (clean twin, DE truth, gene universe, `run_analysis`, `effect_of`). The
only difference is that the analysis scripts' `import pydeseq2` resolves to a small stand-in
that runs R DESeq2 (scripts/deseq2_r.R) on the inputs the script passes to pydeseq2. The
pre-registered consequence criteria (docs/04 4.2) are then applied to the R effects and
compared with the stored pydeseq2 labels.

This is a sensitivity analysis, added by the docs/04 amendment of 2027-01-02; the primary
population stays the pydeseq2 one. Only the rules' predictions are read, no LLM predictions.

Needs R with DESeq2 (Ubuntu 24.04: apt-get install r-base-core r-bioc-deseq2) and the benchmark
(README). Writes results/r_label_sensitivity.csv.

    python scripts/r_label_sensitivity.py
"""

from __future__ import annotations

import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd

from seqsentinel.bench.analysis import (
    _scored,
    consequential_view,
    hit_rate,
    is_consequential,
    positives,
)
from seqsentinel.bench.build import attach_effects
from seqsentinel.bench.score import load_labels, load_predictions
from seqsentinel.models import CaseLabel, Effect

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks" / "bulk_de_v3"
R_SCRIPT = ROOT / "scripts" / "deseq2_r.R"

# The stand-in package. DeseqDataSet keeps its inputs; DeseqStats.summary() runs R DESeq2 with
# pydeseq2's defaults where they differ from R's (alpha 0.05 for independent filtering).
SHIM = {
    "__init__.py": '"""Stand-in for pydeseq2 that runs R DESeq2."""\n',
    "dds.py": """
class DeseqDataSet:
    def __init__(self, *, counts, metadata, design, **_):
        self.counts, self.metadata, self.design = counts, metadata, design

    def deseq2(self):
        return None
""",
    "ds.py": """
import os
import subprocess
import tempfile
from pathlib import Path

import pandas as pd


class DeseqStats:
    def __init__(self, dds, *, contrast, alpha=0.05, **_):
        self.dds, self.contrast, self.alpha = dds, list(contrast), float(alpha)
        self.results_df = None

    def summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, m, o = (Path(tmp) / n for n in ("counts.csv", "coldata.csv", "res.csv"))
            self.dds.counts.to_csv(c)
            self.dds.metadata.to_csv(m)
            cmd = ["Rscript", os.environ["SEQSENTINEL_DESEQ2_R"], str(c), str(m),
                   self.dds.design, *self.contrast, str(self.alpha), str(o)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                # one line, so that the benchmark's error_message (last stderr line) shows it
                err = " ".join(proc.stderr.split())
                raise RuntimeError("R DESeq2: " + err[max(err.find("Error"), 0):][:300])
            self.results_df = pd.read_csv(o, index_col=0)
""",
}

VARIANTS = [
    ("raw p-values (MTC)", "missing_multiple_testing"),
    ("normalized counts", "normalized_input_to_count_model"),
    ("gene IDs corrupted", "identifier_corruption"),
    ("batch confounded", "batch_confounded_or_unmodeled:confounded"),
    ("batch unmodelled", "batch_confounded_or_unmodeled:unmodeled"),
    ("batch term dropped (real)", "batch_confounded_or_unmodeled:drop_batch_term"),
    ("pairing dropped", "design_mismatches_stated_goal:drop_donor_term"),
    ("contrast flipped", "design_mismatches_stated_goal:swap_levels"),
    ("swap, sex-discordant", "sample_label_mismatch:sex_discordant"),
    ("swap, same sex", "sample_label_mismatch:sex_concordant"),
]


def r_labels(labels: dict[str, CaseLabel], workers: int = 4) -> dict[str, CaseLabel]:
    """Copies of the labels with effects measured under R DESeq2."""
    copies = {cid: lab.model_copy(deep=True) for cid, lab in labels.items()}
    by_ds: dict[str, list[CaseLabel]] = {}
    for lab in copies.values():
        by_ds.setdefault(lab.dataset_id, []).append(lab)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "pydeseq2"
        pkg.mkdir()
        for name, src in SHIM.items():
            (pkg / name).write_text(src)
        # Subprocesses started by run_analysis inherit this environment.
        old = {k: os.environ.get(k) for k in ("PYTHONPATH", "SEQSENTINEL_DESEQ2_R")}
        os.environ["PYTHONPATH"] = tmp
        os.environ["SEQSENTINEL_DESEQ2_R"] = str(R_SCRIPT)
        try:
            with ThreadPoolExecutor(workers) as pool:
                runs = pool.map(lambda labs: attach_effects(BENCH, labs), by_ds.values())
                for i, (ds_id, _) in enumerate(zip(by_ds, runs, strict=True), 1):
                    print(f"[{i}/{len(by_ds)}] {ds_id}", flush=True)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    return copies


def _variant(lab: CaseLabel) -> str:
    return f"{lab.injected[0].error_type.value}:{lab.injected[0].variant}" if lab.injected else ""


def criteria(e: Effect | None, clean: Effect | None) -> str:
    """Which pre-registered criteria hold (docs/04 4.2; `is_consequential`), for reading flips."""
    if e is None or not e.ran_ok:
        return "not silent" if e is not None else ""
    out = []
    if e.jaccard_vs_clean is not None and e.jaccard_vs_clean < 0.8:
        out.append("jaccard")
    if (
        e.empirical_fdr is not None
        and e.clean_empirical_fdr is not None
        and e.empirical_fdr - e.clean_empirical_fdr > 0.05
    ):
        out.append("fdr")
    if (
        e.recall_of_true_de is not None
        and clean is not None
        and clean.recall_of_true_de is not None
        and clean.recall_of_true_de - e.recall_of_true_de > 0.10
    ):
        out.append("recall")
    if e.lfc_sign_agreement_vs_clean is not None and e.lfc_sign_agreement_vs_clean < 0.5:
        out.append("sign")
    if (e.n_significant_unrecognized_ids or 0) >= 1:
        out.append("ids")
    return ",".join(out)


def compare(py: dict[str, CaseLabel], r: dict[str, CaseLabel]) -> pd.DataFrame:
    clean_py = {lab.dataset_id: lab.effect for lab in py.values() if lab.is_control}
    clean_r = {lab.dataset_id: lab.effect for lab in r.values() if lab.is_control}
    rows = []
    fields = ["ran_ok", "n_significant", "jaccard_vs_clean", "empirical_fdr"]
    fields += ["clean_empirical_fdr", "recall_of_true_de", "lfc_sign_agreement_vs_clean"]
    fields += ["n_significant_unrecognized_ids"]
    for cid in sorted(py):
        a, b = py[cid], r[cid]
        row: dict[str, Any] = {
            "case_id": cid,
            "dataset": a.dataset_id,
            "split": a.split,
            "seed": "real" if "real:pasilla" in (a.tags or []) else "simulated",
            "control": a.is_control,
            "variant": _variant(a),
        }
        for f in fields:
            row[f"{f}_pydeseq2"] = getattr(a.effect, f) if a.effect else None
            row[f"{f}_R"] = getattr(b.effect, f) if b.effect else None
        row["error_R"] = b.effect.error_message if b.effect else None
        if not a.is_control:
            for name, lab, clean in (("pydeseq2", a, clean_py), ("R", b, clean_r)):
                cons = is_consequential(lab.effect, clean[a.dataset_id])
                crit = criteria(lab.effect, clean[a.dataset_id])
                assert cons == (crit not in ("", "not silent")), cid
                row[f"consequential_{name}"], row[f"criteria_{name}"] = cons, crit
        rows.append(row)
    return pd.DataFrame(rows)


def rules_table(labels: dict[str, CaseLabel], split: str) -> list[tuple[str, int, int]]:
    """Rules' hits / positives per variant on the consequential subset, confidence >= 0.5."""
    rules = [load_predictions(ROOT / "results" / "rules_v3.jsonl")]
    cases = _scored(consequential_view(labels), split)
    out = []
    for name, sel in VARIANTS:
        pairs = positives(cases, [sel])
        out.append((name, int(sum(hit_rate(rules, c, t, 0.5) for c, t in pairs)), len(pairs)))
    return out


def main() -> None:
    py = load_labels(BENCH)
    r = r_labels(py)
    df = compare(py, r)
    df.to_csv(ROOT / "results" / "r_label_sensitivity.csv", index=False)

    # The R clean controls must match the independent cross-check (results/r_crosscheck.md).
    xc = pd.read_csv(ROOT / "results" / "r_crosscheck_cases.csv").set_index("case_id")
    ctrl = df[df.control].set_index("case_id")
    assert (ctrl["n_significant_R"] == xc.loc[ctrl.index, "sig_R"]).all(), "controls differ"

    bugs = df[~df.control]
    silent = bugs.ran_ok_pydeseq2 & bugs.ran_ok_R
    flips = bugs[bugs.consequential_pydeseq2 != bugs.consequential_R]
    print(f"\nplanted bugs: {len(bugs)}; silent under both tools: {int(silent.sum())}")
    for _, row in bugs[bugs.ran_ok_pydeseq2 != bugs.ran_ok_R].iterrows():
        print(f"  runs in one tool only: {row.case_id} {row.variant}: {row.error_R}")
    n_py, n_r = int(bugs.consequential_pydeseq2.sum()), int(bugs.consequential_R.sum())
    print(f"consequential: pydeseq2 {n_py}, R {n_r}; labels that flip: {len(flips)}")
    cols = ["case_id", "split", "variant", "criteria_pydeseq2", "criteria_R"]
    print(flips[cols].to_string(index=False))

    for split in ("test", "dev"):
        a, b = rules_table(py, split), rules_table(r, split)
        print(f"\nrules, consequential subset, split={split} (pydeseq2 labels | R labels)")
        for ta, tb in zip(a, b, strict=True):
            print(f"  {ta[0]:28s} {ta[1]:>3d}/{ta[2]:<3d} | {tb[1]:>3d}/{tb[2]:<3d}")
        print(f"  {'all':28s} {sum(t[1] for t in a)}/{sum(t[2] for t in a)} | ", end="")
        print(f"{sum(t[1] for t in b)}/{sum(t[2] for t in b)}")


if __name__ == "__main__":
    main()
