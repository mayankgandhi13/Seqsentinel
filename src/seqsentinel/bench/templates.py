"""Correct ("clean") analysis templates for bulk RNA-seq DE.

Two deliberately different coding styles. Template A is the *dev* template (rules may be
tuned against it); template B is *held out* for the test split, so rule generalization is
measured rather than assumed. Each template defines where its files live.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Template:
    name: str
    split: str
    code_file: str
    counts_file: str
    counts_orientation: str  # "genes_x_samples" | "samples_x_genes"
    metadata_file: str
    readme: str
    source: str
    heatmap_block: str = ""
    normalized_file: str = ""


README = """# Differential expression: treated ({treated}) vs control ({control})

Goal: identify genes differentially expressed in treated (condition {treated}) relative to
control (condition {control}) samples, controlling the false discovery rate at 5%. Positive
log2 fold changes mean higher expression in treated samples.

Input: gene-level raw read counts and a sample sheet with {columns}.
{batch_note}

{design_note}
"""

DESIGN_NOTES = {
    False: "Design: independent samples, one per donor.",
    True: "Design: paired. Each donor contributed one control and one treated sample.",
}

TEMPLATE_A_SRC = '''"""Differential expression: treated ({treated}) vs control ({control})."""
from pathlib import Path

import numpy as np
import pandas as pd
from pydeseq2.dds import DeseqDataSet
from pydeseq2.ds import DeseqStats

out = Path("outputs")
out.mkdir(exist_ok=True)

counts = pd.read_csv("counts.csv", index_col=0)  # genes x samples
metadata = pd.read_csv("metadata.csv", index_col=0)

# keep genes with at least 10 reads in total
counts = counts[counts.sum(axis=1) >= 10]
counts = counts.T
metadata = metadata.loc[counts.index]

dds = DeseqDataSet(counts=counts, metadata=metadata, design="{design}", quiet=True)
dds.deseq2()
stats = DeseqStats(dds, contrast=["condition", "{treated}", "{control}"], quiet=True)
stats.summary()
res = stats.results_df

# for the volcano plot
res["neg_log10_p"] = -np.log10(res["pvalue"])
res.to_csv(out / "de_results.csv")
{heatmap}
sig = res[res["padj"] < 0.05]
sig.index.to_series().to_csv(out / "significant_genes.txt", index=False, header=False)
print(f"{{len(sig)}} significant genes")
'''

TEMPLATE_A_HEATMAP = """
# heatmap of the most variable genes (uses the normalized matrix from the core facility)
norm = pd.read_csv("normalized_counts.csv", index_col=0)
top = norm.loc[norm.var(axis=1).sort_values().index[-50:]]
np.log2(top + 1).to_csv(out / "heatmap_matrix.csv")
"""

TEMPLATE_B_SRC = """# Bulk RNA-seq DE analysis
import os

import pandas as pd
from pydeseq2.dds import DeseqDataSet
from pydeseq2.ds import DeseqStats

DATA_DIR = "data"


def load_matrix(path):
    return pd.read_csv(path, sep="\\t", index_col=0)


def run_de(cts, coldata, alpha=0.05):
    model = DeseqDataSet(counts=cts, metadata=coldata, design="{design}", quiet=True)
    model.deseq2()
    tester = DeseqStats(model, contrast=["condition", "{treated}", "{control}"], alpha=alpha, quiet=True)
    tester.summary()
    return tester.results_df


def main():
    expr = load_matrix(os.path.join(DATA_DIR, "expression_counts.tsv"))  # samples x genes
    samples = pd.read_csv(os.path.join(DATA_DIR, "samples.csv")).set_index("sample_id")
    samples = samples.reindex(expr.index)
    keep = (expr >= 5).sum(axis=0) >= 3
    expr = expr.loc[:, keep]
    table = run_de(expr, samples)
{heatmap}
    os.makedirs("outputs", exist_ok=True)
    table.to_csv("outputs/de_results.csv")
    hits = table.query("padj < 0.05").sort_values("log2FoldChange")
    with open("outputs/significant_genes.txt", "w") as fh:
        fh.write("\\n".join(hits.index) + "\\n")


if __name__ == "__main__":
    main()
"""

TEMPLATE_B_HEATMAP = """
    # normalized values from the core facility, used only for visualization
    vis = load_matrix(os.path.join(DATA_DIR, "normalized_expression.tsv"))
    vis.loc[:, vis.var(axis=0).sort_values().index[-50:]].to_csv("heatmap_input.csv")
"""

TEMPLATES: dict[str, Template] = {
    "A": Template(
        name="A",
        split="dev",
        code_file="analysis.py",
        counts_file="counts.csv",
        counts_orientation="genes_x_samples",
        metadata_file="metadata.csv",
        readme=README,
        source=TEMPLATE_A_SRC,
        heatmap_block=TEMPLATE_A_HEATMAP,
        normalized_file="normalized_counts.csv",
    ),
    "B": Template(
        name="B",
        split="test",
        code_file="de_analysis.py",
        counts_file="data/expression_counts.tsv",
        counts_orientation="samples_x_genes",
        metadata_file="data/samples.csv",
        readme=README,
        source=TEMPLATE_B_SRC,
        heatmap_block=TEMPLATE_B_HEATMAP,
        normalized_file="data/normalized_expression.tsv",
    ),
}


def design_formula(*, paired: bool = False, batch: bool = False) -> str:
    terms = (["donor"] if paired else []) + (["batch"] if batch else []) + ["condition"]
    return "~" + " + ".join(terms)


def render(
    t: Template,
    heatmap: bool,
    *,
    paired: bool = False,
    batch: bool = False,
    treated: str = "B",
    control: str = "A",
) -> str:
    return t.source.format(
        heatmap=t.heatmap_block if heatmap else "",
        design=design_formula(paired=paired, batch=batch),
        treated=treated,
        control=control,
    )


def render_readme(
    t: Template,
    *,
    paired: bool = False,
    batch: bool = False,
    treated: str = "B",
    control: str = "A",
    columns: tuple[str, ...] = ("condition", "donor", "sex", "batch"),
) -> str:
    names = {"batch": "sequencing batch" if not batch else "library type (batch)"}
    cols = [names.get(c, c) for c in columns]
    col_text = ", ".join(cols[:-1]) + " and " + cols[-1] if len(cols) > 1 else cols[0]
    batch_note = (
        "The batch column is a technical factor and is modelled in the design."
        if batch
        else "Batches are balanced across conditions."
    )
    return t.readme.format(
        treated=treated,
        control=control,
        design_note=DESIGN_NOTES[paired],
        columns=col_text,
        batch_note=batch_note,
    )
