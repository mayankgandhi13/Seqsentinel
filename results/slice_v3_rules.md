# Slice v3 results: rules-only system, simulated + real (pasilla) seeds

Benchmark: `benchmarks/bulk_de_v3` (seed 0, 184 cases, 26 controls, 0 crashed). Rebuild:

```bash
python scripts/fetch_real_data.py        # pasilla, pinned commit, sha256-checked
seqsentinel bench build benchmarks/bulk_de_v3 --execute --seed 0 --real-data data/real   # ~20 min
```

**New in v3: 36 cases built on real data.** The data are pasilla (Brooks et al. 2011, 7
*Drosophila* samples), split into 6 seeds × 6 analyses, with 6 clean controls among the 36.
See docs/02 "Seeds" for the conventions.

* The real clean analysis uses `~batch + condition`, where batch is the library type
  (single-read / paired-end).
* There is no DE truth for real data. Consequence on real seeds is therefore measured only
  against the clean twin: Jaccard, sign agreement and renamed IDs. FDR and recall are
  `None` for these cases.

**The 148 simulated cases are byte-for-byte the v2 cases.** Each one's significant-gene
count, Jaccard and FDR match v2. The simulated rows below therefore repeat
`slice_v2_rules.md`.

## Headline (confidence ≥ 0.5)

| error type | simulated dev / test recall | real recall (dev + test) | FP sim / real |
|---|---|---|---|
| missing_multiple_testing | 1.00 / 1.00 | **6/6** | 0 / 0 |
| normalized_input_to_count_model | 1.00 / 1.00 | **6/6** | 0 / 0 |
| identifier_corruption | 1.00 / 1.00 | not applicable (see below) | 0 / – |
| batch_confounded_or_unmodeled | 1.00 / 0.90 | **6/6** (batch term dropped) | 0 / 0 |
| design_mismatches_stated_goal | 0.29 / 0.29 (pairing 4/4, flipped 0/10) | 0/6 (flipped only) | 0 / 0 |
| sample_label_mismatch | 0.40 / 0.40 (sex-discordant only) | 0/6 (no sex column) | 0 / 0 |

**Control false alarms on real data: 0 of 6, at confidence ≥ 0.5 *and* at confidence ≥ 0.**
On simulated controls the rates are 0 of 20 at confidence ≥ 0.5 and 3 of 20 at confidence
≥ 0, all from D-GRP-001.

## Measured consequences on real seeds

| injected bug (real data) | n | Jaccard vs clean | other | consequential |
|---|---|---|---|---|
| raw p-value threshold | 6 | 0.45–0.65 | 1.5–2.2× more genes called | 6/6 |
| batch term dropped from `~batch + condition` | 6 | 0.54–0.80 | signs agree | 6/6 (two at 0.79–0.80, see below) |
| contrast flipped vs README | 6 | 1.00 | **sign agreement 0** | 6/6 |
| rounded CPM into DESeq2 | 2 | 0.18–0.24 | 149–366 genes vs 813–1,551 | 2/2 |
| rounded log2-CPM into DESeq2 | 2 | 0 | nothing significant | 2/2 |
| rounded median-of-ratios into DESeq2 | 2 | 0.96 | | **0/2** (harmless, as in simulation) |
| one sample pair swapped (no sex column) | 6 | 0–0.002 | **581–1,551 genes → 0–1** | 6/6 |

28 of 30 real planted bugs are consequential, and 138 of 158 overall.

## What this means

* **The deterministic detectors transfer to real data without retuning.**
  * R-MTC-001 and D-CNT-001 catch every real case.
  * D-BAT-002 was tuned on simulated dev data only. It catches all 6 dropped library-type
    terms and stays silent on all 6 real clean analyses.
  * This is the first evidence that the simulated benchmark does not simply flatter the
    rules.
* **Simulation findings replicate on real data.**
  * Rounded median-of-ratios counts are harmless (Jaccard 0.96).
  * Rounded CPM destroys most of the result.
* **A single swapped pair erases the real result.** Pasilla has 3–4 samples per group and a
  modest knock-down effect, so one cross-condition swap takes the analysis from 581–1,551
  significant genes to 0–1. Nothing crashes and nothing warns: this is the silent failure
  the project is about.
  * The rules catch these swaps only through D-GRP-001 at confidence 0.3, which is below the
    pre-registered threshold. It flagged 6/6 real swaps and 0/6 real controls.
  * That pattern suggests D-GRP-001 is under-confident on sex-less designs. With n = 6 + 6,
    and both splits already seen, this is **not** grounds to change the threshold now. Any
    change will be tuned on dev cases only and reported as such.
* **Flipped contrasts remain the clearest LLM test case**, on real data too: 0/6 for the
  rules, every fold change reversed.

## Caveats (read before citing these numbers)

1. **The real seeds are not independent.**
   * All 36 real cases come from one dataset of 7 samples. Seeds differ only by a dropped
     sample or read thinning.
   * Bootstrap CIs that resample cases treat them as independent and overstate precision.
     Report real-data results as counts (k/n), not as recall with a CI.
   * More real datasets (airway next) are the fix.
2. **Two batch-term cases are borderline**: Jaccard 0.799 and 0.788, against the
   pre-registered cut-off of 0.8. They are counted as consequential because the rule is
   fixed. On a less conservative reading, the effect of the dropped term is moderate for
   pasilla: 5 of 6 cases have Jaccard 0.73–0.80.
3. **`identifier_corruption` cannot be injected into pasilla** as built. Its genes are
   FlyBase IDs (`FBgn…`), which no spreadsheet turns into dates. Testing this type on real
   data needs a dataset with gene symbols.
4. **pydeseq2 agrees with R DESeq2 on pasilla** (`results/r_crosscheck.md`).
   * On the 6 real clean controls, the significant-gene sets of the two tools overlap at
     Jaccard 0.93–0.99, and fold changes correlate at r ≥ 0.9999.
   * The full-data clean analysis (AR0) calls 1,115 genes at padj < 0.05 with
     `~batch + condition` in pydeseq2, and 1,086 in R.
   * *Correction:* an earlier version of this caveat gave 1,551 genes for the full data.
     1,551 is AR1, with S01 left out.
5. Problems carried over from v2 are unchanged:
   * D-GRP-001's test results are not fully blind.
   * The simulated pipeline's FDR is above nominal. R DESeq2 gives the same FDR, so the cause
     is not pydeseq2.
   * The simulated unmodelled-batch twin lacks a batch effect. Real `batch_term_dropped`
     cases now provide the fixed twin.
6. **Labels depend a little on the DESeq2 implementation** (`results/r_label_sensitivity.md`).
   Executed with R DESeq2 instead of pydeseq2, 151 of 158 labels stay the same. The 7 that
   change are normalized-count bugs; 5 of them are log2-CPM inputs on which R stops with an
   error. On the test split's consequential subset, the rules' recall goes from 47/70 to
   44/67.

## Full score tables

### split=dev, seeds=simulated, min confidence=0.0

#### rules (rules_v3.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.30 [0.00, 0.60], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.50] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 21 | 0.32 [0.17, 0.49] | 1.00 [1.00, 1.00] | 0.49 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=1.00, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00


### split=dev, seeds=simulated, min confidence=0.5

#### rules (rules_v3.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.50] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=1.00, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00


### split=dev, seeds=real, min confidence=0.0

#### rules (rules_v3.jsonl)

cases=18 (excluded non-silent: 0), controls=3, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |
| missing_multiple_testing | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:drop_batch_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00


### split=dev, seeds=real, min confidence=0.5

#### rules (rules_v3.jsonl)

cases=18 (excluded non-silent: 0), controls=3, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |
| missing_multiple_testing | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |

Recall by injection variant: batch_confounded_or_unmodeled:drop_batch_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00


### split=test, seeds=simulated, min confidence=0.0

#### rules (rules_v3.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.07s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 9 | 1 | 0 | 1.00 [1.00, 1.00] | 0.90 [0.70, 1.00] | 0.95 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.50] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 9 | 1 | 4 | 0.69 [0.42, 0.92] | 0.90 [0.70, 1.00] | 0.78 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=0.80, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.83, sample_label_mismatch:sex_discordant=1.00


### split=test, seeds=simulated, min confidence=0.5

#### rules (rules_v3.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.07s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 9 | 1 | 0 | 1.00 [1.00, 1.00] | 0.90 [0.70, 1.00] | 0.95 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.50] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=0.80, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00


### split=test, seeds=real, min confidence=0.0

#### rules (rules_v3.jsonl)

cases=18 (excluded non-silent: 0), controls=3, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.41s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |
| missing_multiple_testing | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:drop_batch_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00


### split=test, seeds=real, min confidence=0.5

#### rules (rules_v3.jsonl)

cases=18 (excluded non-silent: 0), controls=3, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.41s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |
| missing_multiple_testing | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 3 | 3 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 3 | 0 | 3 | 0 | – | 0.00 [0.00, 0.00] | – | – |

Recall by injection variant: batch_confounded_or_unmodeled:drop_batch_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00

