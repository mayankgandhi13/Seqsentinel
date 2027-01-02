# 4. Pre-registration: LLM baselines on the bulk DE slice

**Status: FROZEN on 2027-01-01 (UTC), before the first LLM run on the test split.** The
freeze commit's hash is recorded in `results/preregistration_freeze.md`. After the freeze,
any change is a dated amendment at the bottom, with the reason. Results on the test split
must not influence prompts, tools, thresholds or the scoring rules below.

## 4.1 What is fixed

| Item | Value |
|---|---|
| Benchmark | `benchmarks/bulk_de_v3`, built with `python scripts/fetch_real_data.py` then `seqsentinel bench build benchmarks/bulk_de_v3 --execute --seed 0 --real-data data/real` (code at the freeze commit; pasilla files checked by sha256) |
| Development split | `dev` (template A). Prompt, tool and threshold work happens here only. |
| Confirmatory split | `test` (template B, held out). Each LLM system runs on it 3 times (see Runs); rules run once. |
| Systems | `rules`, `llm-plain`, `llm-code_agent`, `llm-hybrid`, plus the ablation `rules ∪ llm-plain` (union of predictions, no new calls) |
| Model | `gemini-3.5-flash-lite` (Google), through the Gemini API's OpenAI-compatible endpoint (`--provider openai-compat --base-url https://generativelanguage.googleapis.com/v1beta/openai`), on the free tier: billing is not enabled on the Google project. A hosted model can change behind its name, so the model name the API reports is stored for every case (`served_models`) and the run dates are reported. |
| Settings | Temperature 1.0 and `reasoning_effort=high`. Google recommends temperature 1.0 for Gemini 3 models and warns that lower values can cause looping, and without `reasoning_effort` this model does no thinking at all. `max_tokens=32768` per request (thinking included), `max_turns=20` (at most 20 model responses per case; the tool results sent before the 20th carry a note asking for `submit_findings`), at most 12 requests per minute (`--rpm 12`). Every LLM system gets the same system prompt and taxonomy text (`seqsentinel/llm/reviewers.py` at the freeze commit). |
| Claims | About this model with these settings only. The hypothesis thresholds below stay as written: a small model failing them is a valid result, not a reason to lower them. |
| Runs | 3 runs per LLM system on the test split, one prediction file each (`results/test_gemini-3.5-flash-lite_<system>_run<k>.jsonl`). Order: run 1 of plain, code_agent and hybrid; then run 2; then run 3. `scripts/run_test_split.sh` runs them in this order with the settings above and can be rerun after a quota stop. The free tier allows 500 requests a day, so a run can take several days (4.5 covers quota stops). |
| Primary alarm threshold | finding confidence ≥ 0.5, severity ≥ warning (also reported: confidence ≥ 0) |
| Cost cap | $0: free tier only. If the free tier stops being available, stop and report. Continuing on a paid tier would need a dated amendment. |
| Transcripts | The conversation of every LLM case (model text, tool calls, tool results) is saved for error analysis, under `results/transcripts/test_gemini-3.5-flash-lite_<system>_run<k>/`. Transcripts are not used for scoring. |

## 4.2 Metrics

* **Per error type:** recall, precision and F1, with 95% bootstrap CIs (case-level
  resampling, 2,000 draws), and localization accuracy among detected cases.
* **Control false-alarm rate:** share of clean analyses with any alarm.
* **Cost:** mean USD and wall time per case, from recorded token usage.
* **Consequential subset (primary for detection claims).** A planted bug counts as
  consequential if its measured effect meets at least one of these:
  * Jaccard vs clean < 0.8;
  * empirical FDR rises by > 0.05;
  * recall of true DE genes drops by > 0.10;
  * fold-change sign agreement < 0.5;
  * ≥ 1 significant gene with an unrecognizable ID.

  Recall is reported on all positives and on the consequential subset. Real-seed cases
  (pasilla, no DE truth) can qualify only through the criteria that need no truth: Jaccard,
  sign agreement and renamed IDs.
* **Simulated vs real seeds:** every metric is also reported separately for simulated and
  real (pasilla) cases. The control false-alarm rate on real clean analyses is reported on its
  own, because it is the main test of whether detectors stay quiet on realistic data.
* **Pairwise comparisons:** paired bootstrap of recall differences on the same cases. A
  difference counts as supported if its 95% CI excludes 0.

## 4.3 Hypotheses (directional, stated before any LLM result)

* **H1 (code-visible tie).** On `missing_multiple_testing`, every LLM system reaches recall
  ≥ 0.9. No system beats `rules` by more than its CI. *Prior work (BioSciReview-Bench)
  predicts this.*
* **H2 (data access matters).** On data-visible types (`normalized_input_to_count_model`,
  sex-discordant swaps, `identifier_corruption`), `llm-hybrid` recall exceeds `llm-plain`
  recall by ≥ 0.3.
* **H3 (prose vs code: where an LLM should win).** On flipped contrasts, `rules` recall is 0
  by construction, and `llm-hybrid` and `llm-code_agent` reach recall ≥ 0.5.
* **H4 (precision cost).** `llm-hybrid`'s control false-alarm rate is at most `rules` + 0.10.
* **H5 (is the agent more than the union?).** Outside flipped contrasts, `llm-hybrid` recall
  is within CI of `rules ∪ llm-plain`. If true, the agent's value is limited to prose/goal
  reasoning. If false, it adds something the union does not.
* **H6 (hard ceiling).** Sex-concordant swaps stay below 0.5 recall for every system at
  confidence ≥ 0.5 (no strong evidence exists in expression data alone).

Each hypothesis is reported as supported, not supported or inconclusive (CI too wide),
whichever way it comes out.

## 4.4 How each hypothesis is decided

`seqsentinel bench analyze` (code at the freeze commit: `seqsentinel/bench/analysis.py`)
produces every verdict:

```
seqsentinel bench analyze benchmarks/bulk_de_v3 --rules results/rules_v3.jsonl \
  --plain P1,P2,P3 --code-agent C1,C2,C3 --hybrid H1,H2,H3 \
  --split test --out results/test_analysis.md
```

`Pk`, `Ck` and `Hk` are the run files named in 4.1.

* **Population.** Detection claims (H1, H2, H3, H5, H6) are decided on the consequential
  subset (4.2) plus all clean controls. All positives are reported as a secondary analysis.
  H4 uses the clean controls.
* **Case-level hit.** For a (case, planted error type) pair: the share of a system's runs with
  at least one alarm of that type (severity ≥ warning, confidence ≥ 0.5). Rules are
  deterministic and have one run. `rules ∪ llm-plain` is built once per plain run. For a
  clean control: the share of runs with any alarm.
* **Intervals.** A single rate (recall, false-alarm rate) gets a 95% Wilson score interval,
  with n = number of cases and the mean case-level hit as the proportion. The percentile
  bootstrap is not used for these verdicts because it collapses to a point when every case
  agrees: 13 of 13 would read as [1.00, 1.00], where the Wilson interval is [0.77, 1.00]. A
  difference between two systems on the same cases uses the paired bootstrap of 4.2 (2,000
  draws, seed 0).
* **Rules.** "≥ t" is supported if the interval's lower end is ≥ t, not supported if its
  upper end is < t, and inconclusive otherwise; "< t" and "≤ t" mirror this. A hypothesis
  with several parts is supported if every part is, not supported if any part is not, and
  inconclusive otherwise.

| | Decided as |
|---|---|
| H1 | For each LLM system: raw-p recall ≥ 0.9, and the paired difference (system − rules) does not have a lower end above 0. |
| H2 | Paired difference (hybrid − plain) on data-visible positives ≥ 0.3. |
| H3 | Rules recall on flipped contrasts is exactly 0, and hybrid and code_agent recall are each ≥ 0.5. |
| H4 | Hybrid false-alarm rate ≤ rules' observed false-alarm rate on the same controls + 0.10. Rules are deterministic, so their rate is the fixed reference. |
| H5 | Paired difference (hybrid − rules ∪ plain) on positives other than flipped contrasts. Not supported if its interval excludes 0 (a real difference, as in 4.2); supported if the interval lies within ±0.10; inconclusive otherwise. |
| H6 | For every system: same-sex swap recall < 0.5. |

**What the sample sizes allow**, worked out from the labels before any test run. The
test-split counts in the consequential subset are: raw-p 13; data-visible 21 (27 among all
positives); flipped contrasts 13; same-sex swaps 9; other positives 57 (66); clean controls
13. Hits are mean hits over runs.

* H1 cannot be supported: 13 of 13 gives [0.77, 1.00]. It is refuted for a system with 9.33
  or fewer hits out of 13.
* H4 cannot be supported: no alarms on 13 controls gives [0.00, 0.23]. With rules at 0, it
  is refuted at 3.67 or more alarms out of 13.
* H3 needs at least 10.33 of 13 hits for hybrid and for code_agent; 2.67 or fewer refutes it.
* H6 needs at most 1.33 of 9 hits for every system; 7.67 or more refutes it.

H1 and H4 stay as written, and their point estimates are reported. Confirming them would
take a larger benchmark: for a ≤ 0.10 false-alarm bound, at least 35 controls with no alarms.

## 4.5 Exclusions and failures

* Cases where the planted bug crashes the analysis (non-silent) are excluded from the main
  metrics and counted separately.
* Transient API errors (HTTP 429 per-minute limits, 5xx) are retried up to 6 times with
  exponential backoff, honouring Retry-After. A case that still fails counts as "no
  findings" for that system. The number of such cases is reported.
* When the free tier's daily request limit is reached, the run stops without recording that
  case and resumes at it once the limit resets. This is not a failure.
* A conversation that ends without a `submit_findings` call (including output cut off at
  `max_tokens`) counts as "no findings" and is reported.
* Harmless shape slips in findings are repaired: location fields at the top of a finding,
  locations written as text and location objects placed in `evidence` are moved into
  `locations`; other non-text evidence is turned into text; unknown keys are dropped; a
  list-valued `suggested_fix` is joined; severity and error type are lower-cased. A finding
  that still does not validate is dropped. Repairs and drops are counted and reported.
* Before the analysis, every run must contain every test case (`bench analyze` reports
  missing case-runs).
* No case is removed after seeing system outputs.

## 4.6 Development history (disclosed before the freeze)

Everything below happened on the dev split or before any LLM run. No LLM system has seen a
test case.

* **Rules.** Results on all of v3, both splits, were computed and seen before this freeze
  (`results/rules_v3.jsonl`, `results/slice_v3_rules.md`). No rule, taxonomy text or system
  prompt has changed since the v3 commit (73a8113).
* **Smoke tests (dev).** gemini-3.6-flash, hybrid, 1 case (then stopped by its 20 requests a
  day); gemini-3.5-flash-lite, hybrid, 5 cases.
* **Dev pass 1** (temperature 0, no thinking): hybrid 25 cases, plain 25, code_agent 10
  (`results/dev_gemini-3.5-flash-lite_{hybrid,plain,code_agent}.jsonl`; notes in
  `results/dev_gemini_notes.md`).
* **Changes made after seeing dev output.** All are engineering. No system prompt, tool
  definition, taxonomy text or threshold changed; the only new text the model can see is the
  last-turn note below:
  * the findings parser repairs shape slips instead of dropping findings (one control lost
    its findings to a misplaced `file` key, and one plain finding was lost to a location
    written as text);
  * the run stops on the daily quota, and requests are paced;
  * per-case transcripts;
  * a last-turn note asking for `submit_findings` (one hybrid case needed 19 of its 20
    turns), and a fix for a loop bug that sent one extra, uncounted request after the last
    turn;
  * temperature 1.0 and `reasoning_effort=high`: transcripts showed no thinking tokens at
    all, and Google recommends temperature 1.0 for Gemini 3 models.
* **Dev pass 2** (final settings): plain 10 cases, code_agent 5, hybrid 6
  (`results/dev_gemini-3.5-flash-lite_think_{plain,code_agent,hybrid}.jsonl`). Requests per
  case: plain 1, code_agent 5.4, hybrid 11.5 (8–19), so the test runs need about 4,900
  requests, about 10 days of the free tier. The location-in-evidence repair was added after
  this pass, so two of its plain findings were dropped.
* **Run-to-run noise.** Re-running code_agent on one dev case at temperature 0 changed its
  result: it missed a raw-p bug, then found it. Single runs are noisy, which is why there are
  3 runs.
* **Order of writing.** The rules in 4.4 (Wilson intervals, the H4 reference, the H5 order)
  were written after dev pass 1. They do not use its outcomes, but the order is stated here.

## Amendments

### 2027-01-01: the runner stops on repeated API errors

* **Change.** `scripts/run_test_split.sh` now stops (exit code 3) when the two most recent
  records of a run are both API errors, and refuses to continue a run that ends that way.
* **Reason.** Infrastructure safety. A systematic failure, such as a revoked key or a
  withdrawn model, would otherwise record every remaining case as an error within minutes,
  and 4.5 counts those as "no findings".
* **When.** After day 1 of the test runs (plain run 1 complete; code_agent run 1 at 65 of 92
  cases). Day 1 had no API errors. Only integrity figures had been looked at: errors, parse
  notes, request counts and model names. No detection result had been looked at.
* **What does not change.** The model, settings, prompts, tools, scoring and decision rules.
  A case recorded as an API error still counts as "no findings" (4.5).

### 2027-01-02: added a sensitivity analysis with labels recomputed in R DESeq2

* **Addition.** Every case is executed again with R DESeq2 1.42.0 in place of pydeseq2, and
  the consequence criteria of 4.2 are applied to the new effects
  (`scripts/r_label_sensitivity.py`). The recall tables and hypotheses will also be reported
  on the consequential subset that these R labels define.
* **Reason.** The cross-check of pydeseq2 against R (`results/r_crosscheck.md`) found 6
  labels that rest on a single criterion close to its cut-off.
* **What does not change.** The primary population remains the consequential subset defined
  by the pydeseq2 labels (4.2). The R-based population is secondary and exploratory.
* **When.** Decided on 2027-01-02, before any LLM detection result on the test split had been
  read. The R labels come from the benchmark files alone; no predictions are involved.
