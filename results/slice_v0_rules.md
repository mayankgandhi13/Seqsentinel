# Slice v0 results: rules-only system

Benchmark: `benchmarks/bulk_de_v0` (seed 0, 80 cases, 20 controls; rebuild with `seqsentinel bench build benchmarks/bulk_de_v0 --execute --seed 0`).

## split=dev, min confidence=0.0

#### rules (rules_v0.jsonl)

cases=40 (excluded non-silent: 0), controls=10, control false-alarm rate=0.20 [0.00, 0.50], mean cost=$0.0000, mean wall=0.01s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 8 | 0.56 [0.31, 0.78] | 1.00 [1.00, 1.00] | 0.71 | 1.00 |

Recall by injection variant: missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00

## split=dev, min confidence=0.5

#### rules (rules_v0.jsonl)

cases=40 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.01s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00

## split=test, min confidence=0.0

#### rules (rules_v0.jsonl)

cases=40 (excluded non-silent: 0), controls=10, control false-alarm rate=0.30 [0.00, 0.60], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 10 | 0 | 10 | 0.50 [0.28, 0.73] | 1.00 [1.00, 1.00] | 0.67 | 1.00 |

Recall by injection variant: missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=1.00, sample_label_mismatch:sex_discordant=1.00

## split=test, min confidence=0.5

#### rules (rules_v0.jsonl)

cases=40 (excluded non-silent: 0), controls=10, control false-alarm rate=0.00 [0.00, 0.00], mean cost=$0.0000, mean wall=0.03s

| error type | n+ | TP | FN | FP | precision [95% CI] | recall [95% CI] | F1 | localization |
|---|---|---|---|---|---|---|---|---|
| missing_multiple_testing | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| normalized_input_to_count_model | 10 | 10 | 0 | 0 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 | 1.00 |
| sample_label_mismatch | 10 | 4 | 6 | 0 | 1.00 [1.00, 1.00] | 0.40 [0.10, 0.70] | 0.57 | 1.00 |

Recall by injection variant: missing_multiple_testing:padj_to_pvalue=1.00, normalized_input_to_count_model:cpm_rounded=1.00, normalized_input_to_count_model:log2cpm_rounded=1.00, normalized_input_to_count_model:mor_rounded=1.00, sample_label_mismatch:sex_concordant=0.00, sample_label_mismatch:sex_discordant=1.00

## Measured consequence of each injection (medians over cases)

```
case type                              n  n_sig jaccard_vs_clean emp_FDR clean_FDR recall_true_DE
clean                                  20   105              nan   0.067       nan           0.64
normalized_counts:cpm_rounded           7   106             0.95   0.077     0.071           0.64
normalized_counts:log2cpm_rounded       6     0             0.00   0.000     0.071           0.00
normalized_counts:mor_rounded           7    77             0.98   0.054     0.055           0.47
raw_pvalue_threshold:padj_to_pvalue    20   190             0.55   0.366     0.067           0.80
sample_swap:sex_concordant             12    15             0.14   0.042     0.062           0.09
sample_swap:sex_discordant              8    12             0.08   0.014     0.068           0.07
```
