# SeqSentinel

Detects **silent scientific errors** in genomics analyses: code that runs and produces
plausible output while the conclusions are wrong. Examples: normalized counts passed to
DESeq2, swapped samples, significance called on raw p-values, gene names turned into dates
by a spreadsheet, a contrast that answers the opposite question to the stated goal, and batch
effects that the design ignores. SeqSentinel combines static
analysis of the code, checks on the input data, and an optional LLM agent. It ships with a
**planted-bug benchmark**: each bug is executed next to its clean twin to confirm that it is
silent and to measure how much it changes the results.

Status: research prototype (v0.4). First end-to-end slice: bulk RNA-seq DE, 6 error types,
184 planted-bug cases. 148 are simulated (known truth) and 36 are built on real data
(pasilla). Results are in [`results/slice_v3_rules.md`](results/slice_v3_rules.md).
The DESeq2 pipeline (pydeseq2) is cross-checked against R DESeq2 in
[`results/r_crosscheck.md`](results/r_crosscheck.md); how much the labels depend on that
choice is in [`results/r_label_sensitivity.md`](results/r_label_sensitivity.md).
LLM baselines are pre-registered in [`docs/04-preregistration.md`](docs/04-preregistration.md),
frozen on 2027-01-01; the test-split runs are in progress.
See `docs/` for the literature review, scope and design, and `results/` for numbers.
**Start with the figures in [`docs/figures/`](docs/figures/README.md)**: a mind map, a flow
diagram of how it works, and plots of the first benchmark run.

![How SeqSentinel works](docs/figures/02_how_it_works.png)

## Install

```bash
uv venv && uv pip install -e ".[llm,bench]" pytest ruff mypy pandas-stubs
```

`llm` = Anthropic SDK (only for LLM systems). `bench` = pydeseq2 (only to *execute* benchmark
analyses; detection never runs user code).

## Check an analysis

```bash
seqsentinel check path/to/analysis_dir            # rules + data checks, no API calls
seqsentinel check path/to/analysis_dir --llm hybrid   # Claude agent with data tools
```

By default, LLM modes use Claude and need Anthropic credentials (`ant auth login`, or set
`ANTHROPIC_API_KEY`).

### Free option: a local model with Ollama (no key, no cost)

Any OpenAI-compatible endpoint works through `--provider openai-compat`. With no
`--base-url`, that means [Ollama](https://ollama.com) on your own machine:

```bash
ollama pull qwen2.5-coder:7b
```

```bash
seqsentinel check path/to/analysis_dir --llm hybrid --provider openai-compat --model qwen2.5-coder:7b
```

* Pick a model that supports tool calling. The tag above is an example: check Ollama's
  library for current models.
* A 7B model at 4-bit needs about 5–6 GB of RAM. It is slow on CPU, so start with
  `--limit 5`.
* Hosted endpoints work the same way: pass `--base-url` and
  `--api-key-env VAR_NAME`, the name of the environment variable that holds the key.
  The key itself never goes on the command line.
* Free hosted tiers ration **requests per day**, and every model turn is one request
  (recorded per case as `llm_calls`). A `plain` review is 1 request; agent modes take
  several per case. When a daily quota runs out, `bench run` stops and does not record
  the unfinished case. Rerun the same command after the reset and it resumes there.
  Use `--rpm` to stay under a per-minute limit. The settings pre-registered for the test
  split (docs/04), on Gemini's free tier through its OpenAI-compatible endpoint:
  `--provider openai-compat --base-url https://generativelanguage.googleapis.com/v1beta/openai --api-key-env GEMINI_API_KEY --model gemini-3.5-flash-lite --rpm 12 --temperature 1.0 --reasoning-effort high --max-tokens 32768`.
  Gemini 3 models do no thinking unless `--reasoning-effort` is set, and Google recommends
  temperature 1.0 for them.
* `bench run --transcripts DIR` saves each LLM case's conversation (model text, tool calls,
  tool results) as JSON, for error analysis. `--cases a,b` runs only the named cases.
* Results describe the model that ran (recorded per case in `served_models`). A small local
  model is a different baseline from a frontier model, so don't compare them as if they
  were the same system.

## Benchmark

```bash
python scripts/fetch_real_data.py     # pasilla counts, pinned commit, sha256-checked, into data/real
```

```bash
seqsentinel bench build benchmarks/bulk_de_v3 --execute --seed 0 --real-data data/real   # ~20 min
```

```bash
seqsentinel bench run benchmarks/bulk_de_v3 --system rules --out results/rules_v3.jsonl
```

```bash
seqsentinel bench score benchmarks/bulk_de_v3 results/rules_v3.jsonl --split test --min-confidence 0.5
```

```bash
seqsentinel bench run benchmarks/bulk_de_v3 --system llm-plain --out results/plain_v3.jsonl --limit 5
```

`--tag real:pasilla` scores only the real-data cases, and `--tag '!real:pasilla'` scores
only the simulated ones. Without `--real-data`, the build makes the 148 simulated cases
only.

Systems: `rules`, `llm-plain` (code only, no tools), `llm-code_agent` (browses code),
`llm-hybrid` (code + data + checks as tools). Runs are resumable; every LLM run records
tokens, cost and the model that served it.

## Layout
```
src/seqsentinel/{models,taxonomy,bundle}.py
src/seqsentinel/checks/   code provenance + rules, data checks, engine
src/seqsentinel/llm/      provider-neutral interface, Claude adapter, tools, reviewers
src/seqsentinel/bench/    simulator, templates, injectors, build, execute, systems, score
tests/                    pytest (fast by default; `-m slow` executes pydeseq2)
docs/                     01 literature & gap · 02 scope/taxonomy/injection · 03 architecture
                          04 pre-registration (frozen)
scripts/                  fetch_real_data.py · run_test_split.sh · make_figures.py
                          depth_experiment.py · null_calibration.py · real_null_check.py
                          r_deseq2_crosscheck.py · r_label_sensitivity.py
                          (both use deseq2_r.R and need R with DESeq2)
```

## Development
```bash
.venv/bin/pytest -q && .venv/bin/pytest -q -m slow
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests && .venv/bin/mypy src
```
