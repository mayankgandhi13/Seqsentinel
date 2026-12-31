# Dev-split notes: Gemini 3.5 Flash Lite (free tier), `llm-hybrid`

Engineering run on the **dev split only** (template A), done before the pre-registration
freeze. This is not a confirmatory result; the test split has not been touched by any LLM.

* Model: `gemini-3.5-flash-lite`, through Google's OpenAI-compatible endpoint, temperature 0.
* Pacing: `--rpm 12` (free-tier limit 15 RPM, 500 RPD).
* Cases: the first 25 dev cases by ID (`--split dev --limit 25`).
* Predictions: `results/dev_gemini-3.5-flash-lite_hybrid.jsonl`. The 5-case smoke run is
  `results/smoke_gemini-3.5-flash-lite_hybrid_dev5.jsonl`.
* Requests: 7–10 per case (mean ≈ 9).

## Detection at confidence ≥ 0.5 (same 25 cases)

| type (variant) | Gemini hybrid | rules |
|---|---|---|
| raw p-value threshold | 2/2 | 2/2 |
| normalized counts into DESeq2 | 3/3 | 3/3 |
| gene names → dates | 3/3 | 3/3 |
| batch confounded | 2/2 | 2/2 |
| batch term dropped (real data) | 1/1 | 1/1 |
| batch effect not modelled | **0/3** | 3/3 |
| pairing dropped | 1/1 | 1/1 |
| **contrast flipped vs README** | **2/3** | 0/3 |
| one sample pair swapped, same sex | 0/3 | 0/3 (3/3 only at confidence 0.3) |
| false alarms on clean controls | 0/4, one of them ambiguous (see below) | 0/4 (1/4 at confidence ≥ 0) |

## Observations

* The two flipped contrasts that were caught had the right reason and location: the README
  sentence and `analysis.py` line 22 were both quoted.
* On the third flipped contrast (case_0043), the model's message reasons about the reversed
  contrast but files it as `batch_confounded_or_unmodeled`. Under the fixed scoring rules
  this is a miss plus a false positive. The message also contains unedited reasoning
  ("Wait, let's check…"), a quality issue of this small model.
* The data-statistical batch check (D-BAT-002) finds unmodelled batch effects that the model
  does not look for (0/3). In this sample the two are complementary, which is what H5 in
  docs/04 tests.
* **Parsing fix found on dev.**
  * On clean control case_0035, the first attempt submitted 2 findings with `file` at the
    top level instead of inside `locations`.
  * Google's endpoint does not enforce the tool schema, so validation rejected both and
    their content was lost. The raw record is kept in
    `results/dev_gemini-3.5-flash-lite_hybrid_parse_failures.jsonl`.
  * The parser now moves stray location keys into `locations`, drops unknown keys, and notes
    every repair in the report's `error` field.
  * The re-run of case_0035 submitted no findings. Because the first attempt may have been a
    false alarm, this control is counted as **ambiguous**, not clean.

## Caveats

* n is tiny (25 cases; 3–4 per type) and from one split. These counts are for engineering
  decisions only.
* A free-tier lite model is a much weaker baseline than a frontier model. Results describe
  this model only.
