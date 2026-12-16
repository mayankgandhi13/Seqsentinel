# 3. Architecture

```
src/seqsentinel/
  models.py        Pydantic: Finding, Location, CheckReport, ErrorType, ground-truth models
  taxonomy.py      error-type specs; renders identical definitions for every LLM system
  bundle.py        AnalysisBundle: code / data / docs files of one analysis directory
  checks/
    code.py        AST provenance (data file -> model call, code transforms) + pattern rules
    data.py        data-side inference (count state, sex concordance, group outliers)
    engine.py      joins code facts with data facts -> Findings (the "rules" system)
  llm/
    base.py        provider-neutral ChatSession/LLMClient protocols + FakeClient for tests
    anthropic_client.py   Claude adapter (Messages API, adaptive thinking, cost accounting)
    tools.py       Toolbox: tools per baseline (read files, run checks, submit_findings)
    reviewers.py   Reviewer(mode = plain | code_agent | hybrid): one shared agent loop
  bench/
    simulate.py    seeded NB simulator with known DE genes
    templates.py   clean analyses (A = dev style, B = held-out style)
    injectors.py   Injector protocol + 3 injectors
    build.py       materialize cases, inject, shuffle IDs, write hidden labels
    execute.py     run clean/buggy analyses, measure silence + consequence
    systems.py     run a system over cases -> predictions JSONL (resumable)
    score.py       per-type P/R/F1 + bootstrap CIs, localization, false alarms, cost
  cli.py           `seqsentinel check | bench build | bench run | bench score`
```

## Design decisions (and why)

* **Static analysis never executes user code.** Execution happens only in the benchmark
  builder, to measure ground-truth effects. A checker that runs untrusted notebooks is a
  security and reproducibility problem.
* **Provenance before data checks.** A normalized matrix is only a bug if it reaches a
  count-based model. The engine runs data checks on the files that provenance says reach a
  sink. This is what removes the "normalized file used for a heatmap" false positive.
* **Shallow, explicit provenance instead of full type inference.** Assignments, aliases,
  method chains and calls into same-file functions with argument binding. It covers both
  template styles; it will miss dynamic paths (f-strings built in loops, `glob`). Misses are
  measurable on the benchmark, so we add depth only where recall shows it is needed.
* **One agent loop, three information budgets.** Baselines differ only in tools/visibility;
  prompt, taxonomy text and output schema are shared. Differences then reflect information
  access rather than prompt engineering.
* **Provider-neutral LLM interface.** The loop sees `ChatSession.send_user/send_tool_results`.
  Each adapter owns its own message history, so provider-specific state (Claude thinking
  blocks, which must be returned unchanged) never leaks into the loop. Adding another
  provider means writing one ~100-line adapter.
* **Claude defaults.** `claude-opus-5-5`, adaptive thinking, effort `high`, strict tool
  schemas. The final answer comes through a `submit_findings` tool, because forced
  `tool_choice` is rejected on this model and structured findings are needed. Server-side
  refusal fallback is on by default; the served model is recorded per case, so any result
  produced by a fallback model can be filtered out of per-model tables. Prices are a cached
  table (verify before publishing costs).
* **Thresholds are parameters.** Every data-check threshold is an argument with a default.
  The benchmark measures them; they are not presented as settled biology.

## Extending
* New error type: add an `ErrorType` + `TAXONOMY` entry, an injector (with ≥1 hard negative),
  a detector (rule and/or data check exposed as an LLM tool), and tests.
* New analysis type: add templates and a simulator/real-data seed; the injector, execute and
  score layers are type-agnostic.
* MCP server: wrap `Toolbox.handlers()`; the tools are already JSON-in/JSON-out.
