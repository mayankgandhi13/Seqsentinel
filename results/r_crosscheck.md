# pydeseq2 vs R DESeq2: cross-check

Every consequence in the benchmark is computed with pydeseq2, a Python port of DESeq2. This
note checks pydeseq2 against the R original on identical inputs.

* Tools: pydeseq2 0.7.0; R 4.3.3 with DESeq2 1.42.0 (Ubuntu 24.04 packages `r-base-core`,
  `r-bioc-deseq2`).
* Script: `scripts/r_deseq2_crosscheck.py`, which calls `scripts/deseq2_r.R`. Raw numbers are
  in `results/r_crosscheck_cases.csv` and `results/r_crosscheck_null.csv`. Runtime is about
  10 min.

```bash
sudo apt-get install -y --no-install-recommends r-base-core r-bioc-deseq2
python scripts/r_deseq2_crosscheck.py
```

**Bottom line**

1. **pydeseq2 reproduces R DESeq2 closely.**
   * Simulated clean controls: 16 of 20 give the identical significant-gene set. The other 4
     overlap at Jaccard ≥ 0.975.
   * Pasilla clean controls: overlap is 0.93–0.99.
   * Fold changes agree at Pearson r ≥ 0.9999 everywhere.
2. **The above-nominal FDR of the clean simulated pipeline is not caused by pydeseq2.**
   * On the same data, R gives the same FDR (median 0.069 for both tools).
   * R also gives the same excess of small null p-values: 1.83× the expected rate at
     p < 0.001 for both tools, at ~5M reads.
   * This answers half of the open question in docs/01 §1.5. The cause is either the
     simulator or DESeq2's own method at small n, not the Python port.

## How the check works

* **Clean controls (26: 20 simulated, 6 pasilla).**
  * Each clean analysis script runs exactly as the benchmark runs it.
  * The inputs it hands to pydeseq2 are captured: filtered counts, sample sheet, design,
    contrast and alpha. They go unchanged to R's `DESeq()` and `results()`.
  * Both tools run with their defaults: Cook's-distance filtering, independent filtering and
    no fold-change shrinkage.
  * Sanity check: for all 26 controls, the script's significant-gene count equals the count
    recorded in the benchmark labels.
* **Simulated null.** These are the datasets of `scripts/null_calibration.py`: 10 seeds × 2
  depths, 4 vs 4 samples, no true DE, sex genes removed. Both tools run on the same counts.
* **Pasilla null.** This follows `scripts/real_null_check.py`. The 4 untreated samples are
  split 2 vs 2, using both splits that balance library type. The design is `~batch + fake`.

## 1. Clean controls

| | simulated (20) | pasilla (6) |
|---|---|---|
| identical significant-gene sets | 16 / 20 | 0 / 6 |
| Jaccard of significant sets | 0.975–1.000 | 0.932–0.991 |
| fold-change correlation (Pearson r) | ≥ 0.9999 | ≥ 0.9999 |
| median absolute log2 fold-change difference | < 0.0001 | ≤ 0.0002 |
| p-value rank correlation (Spearman) | ≥ 0.9998 | ≥ 0.9993 |
| empirical FDR, median (range) | pydeseq2 0.069 (0–0.182); R 0.069 (0–0.179) | no truth |
| largest FDR difference on one dataset | 0.006 | – |
| largest recall difference on one dataset | 0.013 | – |

Significant genes (padj < 0.05) on the pasilla controls, design `~batch + condition`:

| seed (case) | samples | pydeseq2 | R | Jaccard | pydeseq2 p-values with R's filter |
|---|---|---|---|---|---|
| AR0 (case_0107), full data | 7 | 1,115 | 1,086 | 0.967 | 1,115 |
| AR1 (case_0046), S01 left out | 6 | 1,551 | 1,517 | 0.970 | 1,551 |
| AR2 (case_0086), reads thinned to 25% | 7 | 581 | 569 | 0.976 | 581 |
| BR0 (case_0147), reads thinned to 25% | 7 | 586 | 583 | 0.991 | 586 |
| BR1 (case_0122), S04 left out | 6 | 813 | 847 | 0.932 | 818 |
| BR2 (case_0074), reads thinned to 50% | 7 | 837 | 822 | 0.982 | 828 |

**Where the pasilla differences come from.**

* **Independent filtering** removes genes with low counts before the p-value adjustment.
  * On 4 of 6 seeds, both tools remove exactly the same genes.
  * It differs on BR2 (pydeseq2 removes 319 genes, R none) and on BR1 (680 vs 850).
* **The filter is not the main cause.** Applying R's filter to pydeseq2's p-values leaves the
  gap almost unchanged (last column). So the gap comes from slightly different p-values for
  borderline genes.
* **Direction of the gap.** With the same filter, pydeseq2 calls 0.5–2.7% more genes than R
  on 5 seeds and 3.4% fewer on BR1.
* **Not traced further.** The two tools' dispersion estimates were not compared.

## 2. Is the extra FDR a pydeseq2 problem? No.

Each value is the observed share of null p-values below the threshold divided by the
expected share, so 1× means calibrated. "High-expression genes" means the top third by mean
count for simulated data and the top half for pasilla. The pydeseq2 rows reproduce the
earlier numbers in docs/01 §1.5.

| null check | tool | p < 0.05 | p < 0.01 | p < 0.001 | p < 0.001, high-expression genes | padj < 0.05 |
|---|---|---|---|---|---|---|
| simulated 4 vs 4, ~5M reads (14,785 null genes) | pydeseq2 | 1.03× | 1.08× | 1.83× | 3.04× | – |
| | R | 1.04× | 1.09× | 1.83× | 3.04× | – |
| simulated 4 vs 4, ~47M reads (14,919 null genes) | pydeseq2 | 1.25× | 1.71× | 2.68× | 2.41× | – |
| | R | 1.26× | 1.75× | 2.75× | 2.82× | – |
| pasilla 2 vs 2, S01+S03 vs rest (11,886 genes) | pydeseq2 | 0.06× | 0.01× | 0× | 0× | 0 genes |
| | R | 0.06× | 0.01× | 0× | 0× | 0 genes |
| pasilla 2 vs 2, S01+S04 vs rest (11,886 genes) | pydeseq2 | 0.59× | 1.08× | 2.69× | 4.54× | 6 genes |
| | R | 0.54× | 1.03× | 2.36× | 4.54× | 22 genes |

**Reading.**

* **Simulated data: not a pydeseq2 bug.**
  * The two tools show the same excess of small p-values on the simulated null, at both
    depths.
  * They also give the same above-nominal FDR on the clean controls (section 1).
* **Two explanations remain, and this check cannot tell them apart.**
  1. **The simulator.** Its true dispersions lie exactly on the mean-dispersion trend
     (`disp = 0.04 + 1.5 / mean`, in `bench/simulate.py`), with no gene-to-gene scatter.
     Real data have scatter.
     * One possible mechanism, **untested**: DESeq2 floors its estimate of that scatter
       (the dispersion prior variance) at 0.25. This floor is in `estimateDispersionsPriorVar`,
       DESeq2 1.42.0.
     * On data with no scatter, the floor would make DESeq2 shrink gene-wise dispersions
       toward the trend less than it should. Some dispersions would then be underestimated.
       That would hit highly expressed genes most, because for them the variance is mostly
       dispersion rather than counting noise.
  2. **DESeq2 itself at 4 vs 4.** The Wald test treats each estimated dispersion as if it
     were known exactly. With few samples, that can make p-values too small.
* **Pasilla null: still inconclusive, now equally for both tools.**
  * One split gives no small p-values at all; the other gives 2.4–2.7× the expected rate.
  * With 2 vs 2 and a batch term there is only 1 residual degree of freedom.
  * On the second split, R calls 22 genes at padj < 0.05 and pydeseq2 calls 6. None are
    truly DE.
* **Next step to separate 1 from 2.** Add realistic dispersion scatter to the simulated null
  and re-run the null calibration. If the excess disappears, the simulator is the cause. This
  can be done in a script, without changing `src/`.

## What this changes

* **docs/01 §1.5.** The open FDR question is narrowed: the cause is not pydeseq2. Simulator
  versus DESeq2 is still open. FDR effects are still reported relative to the clean twin,
  not as absolute calibration.
* **`results/slice_v3_rules.md`, caveat 4.** The caveat is replaced by this result. Its
  figure of "1,551 genes on the full data" was wrong. 1,551 is AR1, with S01 left out; the
  full data give 1,115.

## Limits of this check

* Only one version of each tool was tested, with default settings: Wald test, no fold-change
  shrinkage. The benchmark uses no shrinkage.
* **Only clean analyses were compared.** The consequence labels of the planted bugs were
  computed with pydeseq2 alone and were not re-run with R.
  * 6 labels hang on a single pre-registered criterion that sits close to its cut-off:
    Jaccard within 0.025 of 0.8 (5 cases), or a recall drop within 0.02 of 0.10 (1 case).
  * On clean analyses the tools' significant sets differ by 1–7% (pasilla) and their recall
    by up to 0.013 (simulated). These 6 labels could therefore change under R.
  * The 6 are case_0021, case_0037, case_0041, case_0060, case_0076 and case_0096: 5 batch
    cases and 1 rounded-CPM case. Three are in the test split: case_0021 (not
    consequential), case_0037 and case_0060 (both consequential).
* Pasilla is one small dataset (7 samples), and its 6 seeds share samples.
