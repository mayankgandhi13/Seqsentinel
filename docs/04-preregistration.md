# 4. Pre-registration: LLM baselines on the bulk DE slice (DRAFT)

**Status: DRAFT, not frozen.** Freeze this file by committing it unchanged *before* the first
LLM run on the test split. Record that commit hash in `results/`. After the freeze, any
change is a dated amendment at the bottom, with the reason. Results on the test split must
not influence prompts, tools, thresholds or the scoring rules below.

## 4.1 What is fixed

| Item | Value |
|---|---|
| Benchmark | `benchmarks/bulk_de_v3`, built with `python scripts/fetch_real_data.py` then `seqsentinel bench build benchmarks/bulk_de_v3 --execute --seed 0 --real-data data/real` (code at the freeze commit; pasilla files checked by sha256) |
| Development split | `dev` (template A). Prompt, tool and threshold work happens here only. |
| Confirmatory split | `test` (template B, held out). Each system is run on it once per run seed. |
| Systems | `rules`, `llm-plain`, `llm-code_agent`, `llm-hybrid`, plus the ablation `rules ∪ llm-plain` (union of predictions, no new calls) |
| Model and settings | **To decide before the freeze.** Option 1 (paid): `claude-opus-5-5`, adaptive thinking, effort `high`. Option 2 (free): a local open-weight model through `--provider openai-compat` (Ollama), recorded by exact tag and quantization, temperature 0. Either way: `max_turns=20`, the same system prompt and taxonomy text for every LLM system (`seqsentinel/llm/reviewers.py` at the freeze commit). Claims are about the named model only. The hypothesis thresholds below stay as written whichever model is chosen: a smaller model failing them is a valid result, not a reason to lower them. |
| Runs | 3 runs per LLM system on the test split (to estimate run-to-run variance) |
| Primary alarm threshold | finding confidence ≥ 0.5, severity ≥ warning (also reported: confidence ≥ 0) |
| Cost cap | stop and report if total API spend exceeds the amount agreed before the run |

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

## 4.4 Exclusions and failures

* Cases where the planted bug crashes the analysis (non-silent) are excluded from the main
  metrics and counted separately.
* API failures are retried up to 3 times. A case that still fails counts as "no findings"
  for that system. The number of such cases is reported.
* No case is removed after seeing system outputs.

## Amendments

*(none yet)*
