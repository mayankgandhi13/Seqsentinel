# Slice v1 results: rules-only system

Benchmark: `benchmarks/bulk_de_v1` (seed 0, 100 cases, 20 controls; rebuild with `seqsentinel bench build benchmarks/bulk_de_v1 --execute --seed 0`).
v1 adds a fourth injected type, `identifier_corruption` (gene symbols such as SEPT2/MARCH1 converted to dates, as a spreadsheet does). The v0 results in `slice_v0_rules.md` come from the earlier three-type build and are kept for reference.

## split=dev, min confidence=0.0

### rules (rules_v1.jsonl)

cases=50 (excluded non-silent: 0), controls=10, control false-alarm rate=0.20 [0.00, 0.50], mean cost=$0.0000, mean wall=0.02s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 10 | 0.50 [0.28, 0.71] | 1.00 [1.00, 1.00] | 0.67 | 1.00 |

Recall by injection variant: identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00


## split=dev, min confidence=0.5

### rules (rules_v1.jsonl)

cases=50 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.02s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00


## split=test, min confidence=0.0

### rules (rules_v1.jsonl)

cases=50 (excluded non-silent: 0), controls=10, control false-alarm rate=0.30 [0.00, 0.60], mean cost=$0.0000, mean wall=0.07s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 13 | 0.43 [0.23, 0.64] | 1.00 [1.00, 1.00] | 0.61 | 1.00 |

Recall by injection variant: identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00


## split=test, min confidence=0.5

### rules (rules_v1.jsonl)

cases=50 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.07s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| identifier_corruption | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: identifier_corruption:excel_display=1.00, identifier_corruption:iso_date=1.00, missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00


## Measured consequences of the new type (from executing every case)

Each date-conversion case renames 25 legacy symbols (13 SEPT, 11 MARCH, DEC1) in the counts file.
The statistics stay the same: the number of significant genes is identical to the clean
twin. Only the names change.

| variant | cases | median significant genes with an unrecognizable name (max) | cases with at least one | median Jaccard vs clean |
|---|---|---|---|---|
| excel_display (`2-Sep`) | 10 | 2 (4) | 16 of 20 across both variants | 0.97 |
| iso_date (`2026-09-02`) | 10 | 1.5 (4) | (see left) | 0.96 |

Interpretation (read before citing):

* **Detection is trivial for rules.** One regex on the gene-ID axis catches 20/20 with zero
  false alarms. This includes the hard negative: clean data contains the legacy symbols
  themselves (SEPT2, MARCH1), and they are not flagged. Like `missing_multiple_testing`, this
  type cannot show the value of an LLM. It is here for coverage and for the realistic mix.
* **The consequence is small per case but it is real.** About 2% of the significant-gene
  list loses its real name, so those genes fall out of enrichment analysis, annotation joins
  and cross-study comparison. Lower empirical FDR and recall in these cases come only from
  the renaming, not from any change in the statistics.
* 4 of 20 cases renamed no significant gene at all. Those are still labelled positive,
  because the file is corrupted, but a consequence-weighted score should treat them as
  low-impact.
