# Figures: what we built, how it works, and what the first run showed

Regenerate with `python scripts/make_figures.py` (needs `benchmarks/bulk_de_v1`, built with
`seqsentinel bench build benchmarks/bulk_de_v1 --execute --seed 0`, and
`results/rules_v1.jsonl`). All data figures use **simulated** bulk RNA-seq data.

## Explaining the project

| Figure | What it shows |
|---|---|
| `01_project_mindmap.png` | The whole project on one page: the problem, the 3 checking layers, the benchmark, the baselines it is compared with, first results, and why it is new. |
| `02_how_it_works.png` | Flow diagram. **A**: how one analysis is checked (code checks + data checks → rule engine → findings; the LLM agent uses the same checks as tools). **B**: the benchmark loop (simulate → clean analysis → plant a bug → run both versions → hidden labels → run systems → score). |
| `03_prior_work_gap.png` | What the closest prior work covers vs this project. The gap: bugs visible only in the data, in whole analyses, with measured harm. |

## Understanding the data

| Figure | What it shows | Why it matters |
|---|---|---|
| `04_bug_consequences.png` | For each type of planted bug: how much the result changed vs the correct analysis, the false discovery rate, and how many truly DE genes were found. One dot per analysis. | Shows **why we execute every bug**: raw p-values push the FDR from ~7% to ~37%; one swapped sample pair loses most true hits; rounded normalized counts barely changed results at this simulated depth; gene names turned into dates leave the statistics untouched but rename ~2 of ~100 hits per analysis. A benchmark that counts every deviation as equally bad would reward flagging harmless ones. |
| `05_detection_results.png` | Rules-only system: share of planted bugs found, and share of correct analyses wrongly flagged, at two confidence cut-offs. | Three bug types (including genes→dates) are fully caught, so they are **too easy** to show what an LLM adds. Swaps involve a trade-off: the weak correlation signal finds all of them but flags 25% of correct analyses. |
| `06_why_normalized_detection_works.png` | Each count matrix plotted by spread of library sizes vs spread of DESeq2 size factors. | Explains the data check: normalized matrices sit in the flagged zones (equal library sizes, or size factors ≈ 1). Raw counts with nearly equal libraries (the hard negatives) still fall outside. |
| `07_how_swap_detection_works.png` | Per-sample expressed sex (chrY genes minus XIST) vs what the sample sheet says. | A female/male swap shows up as two dots on the wrong side; a same-sex swap is invisible to this check, which is why it needs other evidence (genotypes or stronger expression signals). |
