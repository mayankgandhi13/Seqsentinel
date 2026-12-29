# Slice v2 results: rules-only system

Benchmark: `benchmarks/bulk_de_v2` (seed 0, 148 cases, 20 controls, 0 crashed; rebuild with `seqsentinel bench build benchmarks/bulk_de_v2 --execute --seed 0`, ~20 min).

New in v2:
* `design_mismatches_stated_goal`: flipped contrast and pairing dropped.
* `batch_confounded_or_unmodeled`: confounded and unmodelled batch.
* Paired datasets.
* Hard negatives where the README calls condition A the treated group.
* Realistic depth: ~5M, ~20M and ~40M reads per sample, with transcriptome-scale CPM.

Earlier results (`slice_v0_rules.md`, `slice_v1_rules.md`) came from builds with fewer types and the old CPM scale. They are not comparable number for number.

## Headline (confidence ≥ 0.5; dev = template A, test = held-out template B)

| error type | dev recall | test recall | false positives (dev/test) |
|---|---|---|---|
| missing_multiple_testing | 1.00 | 1.00 | 0 / 0 |
| normalized_input_to_count_model | 1.00 | 1.00 | 0 / 0 |
| identifier_corruption | 1.00 | 1.00 | 0 / 0 |
| batch_confounded_or_unmodeled | 1.00 | 0.90 (unmodelled 0.80) | 0 / 0 |
| design_mismatches_stated_goal | 0.29 (pairing 4/4, flipped 0/10) | 0.29 (pairing 4/4, flipped 0/10) | 0 / 0 |
| sample_label_mismatch | 0.40 (sex-discordant only) | 0.40 | 0 / 0 |

Control false-alarm rate: **0.00** on both splits at confidence ≥ 0.5. At confidence ≥ 0
it is 0.30 (dev) and 0.00 (test). All of those alarms come from the weak correlation
heuristic D-GRP-001.

## Measured consequences (each case against its own clean twin)

A case counts as *consequential* under the pre-registered definition (docs/04) if any of the
following holds: Jaccard < 0.8; FDR rises > 0.05; recall drops > 0.10; fold-change sign
agreement < 0.5; ≥ 1 significant gene renamed.

| injected bug | n | median recall drop | median FDR rise | consequential |
|---|---|---|---|---|
| raw p-value threshold | 20 | −0.114 (more calls) | +0.292 | 20/20 |
| batch confounded with condition | 10 | −0.003 | **+0.382** | 10/10 |
| batch effect not modelled (balanced) | 10 | +0.070 | −0.035 | 4/10 |
| contrast flipped vs README | 20 | 0 | 0 | 20/20 (**every fold change reversed**) |
| pairing dropped from the design | 8 | **+0.322** | −0.039 | 8/8 |
| rounded CPM into DESeq2 | 7 | +0.121 | −0.076 | 5/7 |
| rounded log2-CPM into DESeq2 | 6 | +0.688 (nothing significant) | | 6/6 |
| rounded median-of-ratios into DESeq2 | 7 | −0.007 | 0 | **0/7** (harmless here) |
| one sample pair swapped, same sex | 12 | +0.456 | +0.007 | 12/12 |
| one sample pair swapped, different sex | 8 | +0.312 | +0.157 | 8/8 |
| gene names → dates (2-Sep) | 10 | +0.010 | +0.016 | 7/10 |
| gene names → dates (ISO) | 10 | +0.007 | +0.010 | 10/10 |

110 of 128 planted bugs are consequential. Rounded median-of-ratios is consistently
harmless (see the depth experiment, figure 08). Under the pre-registered scoring it moves
to the "methodologically wrong but harmless here" column.

## What this means

* **The benchmark can now separate systems.** Rules have a structural blind spot: flipped
  contrasts, 0/20. That type has the largest *qualitative* consequence (every reported
  direction is wrong), and the only evidence is the README against the code. This is the
  type where the LLM layer has to prove its value (H3 in docs/04).
* **Design checks that use data and code together work without tuning on the test split.**
  Pairing omission is caught 8/8 and is never raised on unpaired datasets that also have a
  donor column. Confounded batches are caught 20/20.
* **The unmodelled-batch detector generalizes imperfectly** (dev 1.00 → test 0.80). This
  variant is also the least consequential (4/10).

## Problems found (not yet fixed)

1. **Fixed: the swap heuristic D-GRP-001 misfired in paired designs.** It alarmed on 6 of 8
   paired clean analyses, against 3 of 12 unpaired, because each sample correlates with its
   own donor's sample in the other condition. Same-donor samples are now left out of the
   comparison. Paired controls flagged: 6/8 → 0/8. Control false alarms at confidence ≥ 0:
   dev 0.50 → 0.30, test 0.30 → 0.00. Swap recall at confidence ≥ 0 on test: 1.00 → 0.90 (one
   same-sex swap no longer caught). No change at confidence ≥ 0.5. *Disclosure: the problem
   was found by inspecting clean controls in both splits, the test split included. The fix
   is structural (donor-aware comparison), not a tuned threshold, but test results for
   D-GRP-001 are no longer fully blind.*
2. **The clean pipeline's FDR is above nominal** (median 0.069, higher at depth). Cause
   located: pydeseq2 null p-values are anti-conservative in the tail in this simulator
   (`scripts/null_calibration.py`; 1.8–2.7× at p < 0.001). Still unknown: simulator artefact
   or pydeseq2. See docs/01 §1.5.
3. **The unmodelled-batch consequence is measured against a clean twin without a batch
   effect.** A fixed twin on the same data (`~batch + condition`) would isolate the design
   error.

## Full score tables (after the D-GRP-001 fix)

### split=dev, min confidence=0.0

#### rules (rules_v2.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.30 [0.00, 0.60], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.57] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 21 | 0.32 [0.17, 0.50] | 1.00 [1.00, 1.00] | 0.49 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=1.00, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00


### split=dev, min confidence=0.5

#### rules (rules_v2.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.57] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=1.00, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00


### split=test, min confidence=0.0

#### rules (rules_v2.jsonl)

cases=74 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.07s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| batch_confounded_or_unmodeled | 10 | 9 | 1 | 0 | 1.00 [1.00, 1.00] | 0.90 [0.70, 1.00] | 0.95 | 1.00 |
| design_mismatches_stated_goal | 14 | 4 | 10 | 0 | 1.00 [1.00, 1.00] | 0.29 [0.07, 0.50] | 0.44 | 1.00 |
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 9 | 1 | 4 | 0.69 [0.43, 0.92] | 0.90 [0.70, 1.00] | 0.78 | 1.00 |

Recall by injection variant: batch_confounded_or_unmodeled:confounded=1.00, batch_confounded_or_unmodeled:unmodeled=0.80, design_mismatches_stated_goal:drop_donor_term=1.00, design_mismatches_stated_goal:swap_levels=0.00, identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.83, sample_label_mismatch:sex_discordant=1.00


### split=test, min confidence=0.5

#### rules (rules_v2.jsonl)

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

