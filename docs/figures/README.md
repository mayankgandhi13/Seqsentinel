# Figures: what we built, how it works, and what the first run showed

Regenerate with `python scripts/make_figures.py` (needs `benchmarks/bulk_de_v2`, built with
`seqsentinel bench build benchmarks/bulk_de_v2 --execute --seed 0`, and
`results/rules_v2.jsonl`). All data figures use **simulated** bulk RNA-seq data.

## Explaining the project

| Figure | What it shows |
|---|---|
| `01_project_mindmap.png` | The whole project on one page: the problem, the 3 checking layers, the benchmark, the baselines it is compared with, first results, and why it is new. |
| `02_how_it_works.png` | Flow diagram. **A**: how one analysis is checked (code checks + data checks → rule engine → findings; the LLM agent uses the same checks as tools). **B**: the benchmark loop (simulate → clean analysis → plant a bug → run both versions → hidden labels → run systems → score). |
| `03_prior_work_gap.png` | What the closest prior work covers vs this project. The gap: bugs visible only in the data, in whole analyses, with measured harm. |

## Understanding the data

| Figure | What it shows | Why it matters |
|---|---|---|
| `04_bug_consequences.png` | For each type of planted bug: overlap with the correct result, false discovery rate, recall of truly DE genes, and whether fold-change directions agree. One dot per analysis. | Shows **why we execute every bug**. Raw p-values (FDR ~7% → ~37%) and confounded batches (→ ~48%) inflate false discoveries. Swaps and a dropped pairing term lose many true hits. A flipped contrast finds exactly the right genes but reverses every direction. Rounded DESeq2-normalized counts are harmless. A benchmark that scores every deviation as equally bad would reward flagging harmless ones. |
| `05_detection_results.png` | Rules-only system on the 148-case v2 benchmark: share of planted bugs found, and share of correct analyses wrongly flagged, at two confidence cut-offs. | Rules catch raw p-values, normalized counts, genes→dates, batch problems and dropped pairing. **They miss every flipped contrast**, because only the README says which direction is wanted: that is where an LLM has to prove itself. The weak swap signal still flags 15% of correct analyses (all unpaired). It used to misfire in paired designs; fixed by leaving same-donor samples out of the comparison. |
| `06_why_normalized_detection_works.png` | Each count matrix plotted by spread of library sizes vs spread of DESeq2 size factors. | Explains the data check: normalized matrices sit in the flagged zones (equal library sizes, or size factors ≈ 1). Raw counts with nearly equal libraries (the hard negatives) still fall outside. |
| `07_how_swap_detection_works.png` | Per-sample expressed sex (chrY genes minus XIST) vs what the sample sheet says. | A female/male swap shows up as two dots on the wrong side; a same-sex swap is invisible to this check, which is why it needs other evidence (genotypes or stronger expression signals). |
| `08_depth_experiment.png` | Recall and overlap with the correct result when rounded CPM or rounded DESeq2-normalized counts go into DESeq2, at ~1M to ~37M reads per sample (`scripts/depth_experiment.py`). | Tests a prediction made in docs/01. **Rounded CPM loses about half the true hits from ~4M reads on, and more depth does not help. Rounded DESeq2-normalized counts are harmless at every depth.** It also exposed a flaw in the v0/v1 simulation (CPM over 1,500 genes instead of a real transcriptome), now fixed. |
