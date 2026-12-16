# SeqSentinel

Detects **silent scientific errors** in genomics analyses: code that runs and produces
plausible output while the conclusions are wrong. Examples: normalized counts passed to
DESeq2, swapped samples, significance called on raw p-values, gene names turned into dates
by a spreadsheet, a contrast that answers the opposite question to the stated goal, and batch
effects that the design ignores. SeqSentinel combines static
analysis of the code, checks on the input data, and an optional LLM agent. It ships with a
**planted-bug benchmark**: each bug is executed next to its clean twin to confirm that it is
silent and to measure how much it changes the results.

Status: research prototype (v0.3). First end-to-end slice: bulk RNA-seq DE, 6 error types
(results: [`results/slice_v2_rules.md`](results/slice_v2_rules.md)). LLM baselines are
pre-registered in [`docs/04-preregistration.md`](docs/04-preregistration.md) (draft) but not run yet.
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

LLM modes need Anthropic credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`).

## Benchmark

```bash
seqsentinel bench build benchmarks/bulk_de_v2 --execute --seed 0     # ~20 min on a laptop
seqsentinel bench run benchmarks/bulk_de_v2 --system rules --out results/rules_v2.jsonl
seqsentinel bench run benchmarks/bulk_de_v2 --system llm-plain --out results/plain_v2.jsonl --limit 5
seqsentinel bench score benchmarks/bulk_de_v2 results/rules_v2.jsonl --split test --min-confidence 0.5
```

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
                          04 pre-registration (draft)
scripts/                  make_figures.py · depth_experiment.py
```

## Development
```bash
.venv/bin/pytest -q && .venv/bin/pytest -q -m slow
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests && .venv/bin/mypy src
```
