# Dev-split notes: Gemini 3.5 Flash Lite (free tier)

Engineering runs on the **dev split only** (template A), done before the pre-registration
freeze. They are not confirmatory results. No LLM system has run on the test split.

* Model: `gemini-3.5-flash-lite`, through Google's OpenAI-compatible endpoint, free tier
  (15 requests per minute, 500 per day), paced with `--rpm 12`.
* Pass 1: temperature 0, no thinking. Pass 2: temperature 1.0 and `reasoning_effort=high`
  (the settings fixed in docs/04). Cases are the first dev cases by ID.

| Pass | System | Cases | Predictions | Requests per case |
|---|---|---|---|---|
| smoke | hybrid | 5 | `smoke_gemini-3.5-flash-lite_hybrid_dev5.jsonl` | ≈ 9 |
| 1 | hybrid | 25 | `dev_gemini-3.5-flash-lite_hybrid.jsonl` | 7–10 (mean ≈ 9) |
| 1 | plain | 25 | `dev_gemini-3.5-flash-lite_plain.jsonl` | 1 |
| 1 | code_agent | 10 | `dev_gemini-3.5-flash-lite_code_agent.jsonl` | 6–9 (mean 6.9) |
| 2 | plain | 10 | `dev_gemini-3.5-flash-lite_think_plain.jsonl` | 1 |
| 2 | code_agent | 5 | `dev_gemini-3.5-flash-lite_think_code_agent.jsonl` | 5–6 (mean 5.4) |
| 2 | hybrid | 6 | `dev_gemini-3.5-flash-lite_think_hybrid.jsonl` | 8–19 (mean 11.5) |

## Pass 1: detection at confidence ≥ 0.5 (temperature 0, no thinking)

Counts are on the cases each system ran; rules on the same cases in brackets.

| type (variant) | hybrid (25) | plain (25) | code_agent (10) |
|---|---|---|---|
| raw p-value threshold | 2/2 [2/2] | 2/2 [2/2] | 0/1 [1/1] |
| normalized counts into DESeq2 | 3/3 [3/3] | 0/3 [3/3] | 0/1 [1/1] |
| gene names → dates | 3/3 [3/3] | 0/3 [3/3] | 0/1 [1/1] |
| batch confounded | 2/2 [2/2] | 2/2 [2/2] | 1/1 [1/1] |
| batch term dropped (real data) | 1/1 [1/1] | 1/1 [1/1] | 1/1 [1/1] |
| batch effect not modelled | **0/3** [3/3] | 3/3 [3/3] | 0/1 [1/1] |
| pairing dropped | 1/1 [1/1] | 1/1 [1/1] | 1/1 [1/1] |
| **contrast flipped vs README** | **2/3** [0/3] | **3/3** [0/3] | **1/1** [0/1] |
| one sample pair swapped, same sex | 0/3 [0/3] | 0/3 [0/3] | 0/1 [0/1] |
| false alarms on clean controls | 0/4, one ambiguous | **2/4** | **1/1** |

## Pass 2: final settings (temperature 1.0, thinking on)

| | hits | cases with a wrong-type alarm | control alarms |
|---|---|---|---|
| plain (10) | 5/9 (6/9 with the later parser repair) | 1/9 (2/9 with the repair) | 1/1 |
| code_agent (5) | 3/5 | 1/5 | – |
| hybrid (6) | 5/6 | 0/6 | – |

Changes from pass 1 on the same cases: code_agent now finds the raw-p bug it missed; hybrid
finds the unmodelled batch effect on case_0016 (pass 1: missed). Plain raises two alarms
on control case_0028 (pass 1: none).

## Observations

* **The model did no thinking in pass 1.** Transcripts showed about 24 output tokens per
  tool call and no reasoning. Without `reasoning_effort`, this model does not think. Google
  recommends temperature 1.0 for Gemini 3 models (lower values can cause looping), so pass 2
  and the test runs use temperature 1.0 and `reasoning_effort=high`.
* **Single runs are noisy, even at temperature 0.** Re-running code_agent on case_0008
  (raw p-values) with the same settings found the bug that the first run missed. This is
  why the test split gets 3 runs.
* **Plain sees flipped contrasts best.** It reads the README and the code together in one
  request, and the README states the intended direction. It caught 3/3 flipped contrasts in
  pass 1, where rules can't catch any.
* **Code-only reviewers can't tell an unmodelled batch effect from a clean control.** In
  both, the README mentions a balanced sequencing batch and the design leaves it out. The
  difference is only in the data: the bug adds a strong batch effect, and clean data has
  none. Plain's 3/3 "hits" on this type come with batch alarms on clean controls
  (case_0035, case_0051). It flags the pattern, not the bug.
* **Model errors, not harness errors.** On control case_0028, code_agent claimed that
  `~donor + condition` is wrong for a paired design. That is the standard paired design. In
  one re-run with the final settings, it instead claimed that the (balanced, effect-free)
  batch must be modelled.
* On flipped contrast case_0043 (pass 1), hybrid reasoned about the reversed contrast but
  filed it as `batch_confounded_or_unmodeled`. Under the fixed scoring rules this is a miss
  plus a false positive. The message also contains unedited reasoning ("Wait, let's
  check…").
* **Shape slips.** Google's endpoint does not enforce the tool schema. Findings arrived with
  `file` at the top level (case_0035, pass 1), with locations written as text (case_0042),
  and with location objects inside `evidence` (pass 2, two plain cases). The parser now
  repairs all three and notes every repair in the report's `error` field. The original
  case_0035 record is kept in `dev_gemini-3.5-flash-lite_hybrid_parse_failures.jsonl`. Its
  re-run submitted no findings, so that control is counted as **ambiguous**, not clean.
* **Turn limit.** One hybrid case in pass 2 used 19 of its 20 turns (13 reads of data files
  in 30-line pages). The harness now asks for `submit_findings` with the results sent
  before the last turn. A loop bug that sent one extra, uncounted request after the last
  turn is fixed.

## Caveats

* n is tiny (5–25 cases; 1–3 per type) and comes from one split. These counts are for
  engineering decisions only.
* A free-tier lite model is a much weaker baseline than a frontier model. Results describe
  this model only.
