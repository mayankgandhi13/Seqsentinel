# Consequence labels recomputed with R DESeq2 (sensitivity analysis)

This analysis was not pre-registered. It was added by the docs/04 amendment of 2027-01-02,
before any LLM result on the test split was read. The primary population stays the one
defined by the pydeseq2 labels.

```bash
python scripts/r_label_sensitivity.py    # needs R with DESeq2; ~10 min on 4 cores
```

One row per case, with effects and labels under both tools: `results/r_label_sensitivity.csv`.
Two full runs gave identical results.

**Bottom line**

* **151 of 158 planted-bug labels stay the same** when every case runs with R DESeq2 1.42.0
  instead of pydeseq2 0.7.0.
* **All 7 changes are normalized-count bugs.** Their input is not count data, and the two
  implementations handle it differently.
  * 5 of the 8 log2-CPM bugs stop with an error in R, so in R they are not silent.
    pydeseq2 runs them without error and reports no significant genes.
  * 2 of the 9 rounded-CPM labels flip, one in each direction. Both are in the dev split.
* **The 6 borderline labels flagged in `results/r_crosscheck.md` all keep their label.**
* **Test split:** consequential bugs go from 70 to 67. The rules' recall on that subset goes
  from 47/70 to 44/67. The 3 bugs that leave are log2-CPM cases that the rules had caught.

## How it works

* Each case runs exactly as `seqsentinel bench build --execute` runs it. The code path is the
  same (`attach_effects`), with the same clean twin, DE truth and gene universe.
* The only change is the DE engine. The analysis script's `import pydeseq2` loads a small
  stand-in, which hands the script's inputs to R DESeq2 (`scripts/deseq2_r.R`).
* R runs with its defaults, except one: independent filtering uses alpha = 0.05, which is
  pydeseq2's default.
* The pre-registered consequence criteria (docs/04 4.2) are applied to the new effects.
* **Check:** all 26 clean controls give the same significant-gene counts in R as in the
  independent cross-check (`results/r_crosscheck_cases.csv`).

## The 7 labels that change

| case | split | bug | pydeseq2 | R |
|---|---|---|---|---|
| case_0001 | test | log2-CPM counts (simulated) | consequential: 0 significant genes; Jaccard 0, recall drop 0.34 | stops with an error (not silent) |
| case_0137 | test | log2-CPM counts (simulated) | consequential: 0 genes; Jaccard 0, recall drop 0.61 | stops with an error |
| case_0153 | test | log2-CPM counts (pasilla BR0) | consequential: 0 genes; Jaccard 0 | stops with an error |
| case_0010 | dev | log2-CPM counts (pasilla AR0) | consequential: 0 genes; Jaccard 0 | stops with an error |
| case_0039 | dev | log2-CPM counts (simulated) | consequential: 0 genes; Jaccard 0, recall drop 0.77 | stops with an error |
| case_0083 | dev | rounded CPM (simulated) | consequential: Jaccard 0.787, recall drop 0.107 | not consequential: Jaccard 0.831, recall drop 0.087 |
| case_0116 | dev | rounded CPM (simulated) | not consequential: Jaccard 0.877, recall drop 0.060 | consequential: recall drop 0.107 (Jaccard 0.843) |

**Why R stops on log2-CPM input.** R's error is: "all gene-wise dispersion estimates are
within 2 orders of magnitude from the minimum value, and so the standard curve fitting
techniques will not work."

* log2(CPM + 1), rounded, turns every gene into small integers: 0 to 14 here, median 4.
* These values vary between samples less than real counts would. The dispersion estimates of
  all genes therefore pile up at the minimum, and R refuses to fit its trend.
* The other 3 log2-CPM cases run in R and, as in pydeseq2, give 0 significant genes.

## How much the effects move

These numbers cover the 153 planted bugs that run in both tools.

* **Jaccard against the clean twin.** The median difference is 0.000.
  * Rounded CPM is the exception: differences reach 0.22 (case_0047: 0.458 vs 0.678).
  * Every other bug type stays within 0.025.
* **Recall of true DE genes (simulated data).** Differences are at most 0.014, except
  rounded CPM, which reaches 0.18.
* **Empirical FDR (simulated data).** Differences are at most 0.03, except one sample-swap
  case with very few significant genes. There, pydeseq2 reports 0 false of 2 genes and R
  reports 1 false of 4, an FDR of 0.25. The label is consequential in both.
* **Fold-change sign agreement** moves by at most 0.0002.
* **The unrecognized-ID criterion** never changes.

## Rules on the consequential subset, under both label sets

Confidence ≥ 0.5. The rules' predictions are the same in both columns; only the population
changes.

| bug type | test, pydeseq2 labels | test, R labels | dev, pydeseq2 labels | dev, R labels |
|---|---|---|---|---|
| raw p-values (multiple testing skipped) | 13/13 | 13/13 | 13/13 | 13/13 |
| normalized counts | 8/8 | **5/5** | 7/7 | **5/5** |
| gene IDs corrupted | 9/9 | 9/9 | 8/8 | 8/8 |
| batch confounded | 5/5 | 5/5 | 5/5 | 5/5 |
| batch unmodelled | 1/2 | 1/2 | 2/2 | 2/2 |
| batch term dropped (pasilla) | 3/3 | 3/3 | 3/3 | 3/3 |
| pairing dropped | 4/4 | 4/4 | 4/4 | 4/4 |
| contrast flipped | 0/13 | 0/13 | 0/13 | 0/13 |
| sample swap, different sexes | 4/4 | 4/4 | 4/4 | 4/4 |
| sample swap, same sex | 0/9 | 0/9 | 0/9 | 0/9 |
| **all** | **47/70** | **44/67** | **46/68** | **44/66** |

The clean controls are the same under both label sets: 13 per split, and the rules raise no
alarm on any test control.

## What this means

* **The labels are robust to the DESeq2 implementation**, except on normalized-count input.
  That is exactly the input DESeq2 is not built for.
* **Whether a bug is silent can depend on the tool.** R stops on 5 of the 8 log2-CPM bugs
  that pydeseq2 runs without error. The benchmark's analyses are Python scripts, so their
  labels stay the pydeseq2 ones.
* **The headline is unchanged.** Under both label sets, the rules miss all flipped contrasts
  and all same-sex swaps and find almost everything else.
* **For the LLM results:** per the amendment, the recall tables and hypotheses will be
  reported on both populations. The R population is the `consequential_R` column of the CSV.
