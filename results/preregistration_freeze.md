# Pre-registration freeze record

| | |
|---|---|
| Frozen document | `docs/04-preregistration.md` |
| Freeze commit | `c739ac135fd3c45fd063285fe22d58864dd0484c` |
| Frozen at | 2027-01-01 20:16 UTC |
| sha256 of docs/04 at the freeze commit | `9cde6d6926c9ebef6583815cfb6bad860b9dfae4f24e0ee28c2ace9c3a63f5e2` |
| LLM runs on the test split before the freeze | none |

The test runs use the code at the freeze commit. Later commits that only add results,
transcripts or this record do not change code; any code change after the freeze is a dated
amendment in docs/04.

## Benchmark as built for the test runs

The benchmark is rebuilt, not committed (README). These hashes let a rebuild be checked
against the copy the test runs used.

* `results/bulk_de_v3_files.sha256`: sha256 of each of its 975 files (cases, labels,
  truth, manifest).
* sha256 of that file list: `eec3538a86ad9d15d26cfb031331d0bd95e491359c60c792a2b4ec14881e65e8`
* sha256 of the `cases/` lines only (what the systems see): `a62793e3ba051c8c832e7cb7a63c03f938e1e1010058841e458f85a90d35ade2`
* Test-split cases: 92.

Built with Python 3.13.18; seqsentinel 0.1.0, numpy 2.5.5, pandas 3.1.2, pydeseq2 0.7.0.

## Running the pre-registered test runs

```bash
GEMINI_API_KEY=... scripts/run_test_split.sh
```

Rerun the same command after a daily-quota stop; finished cases are skipped. Then:

```bash
M=gemini-3.5-flash-lite
seqsentinel bench analyze benchmarks/bulk_de_v3 --rules results/rules_v3.jsonl \
  --plain results/test_${M}_plain_run1.jsonl,results/test_${M}_plain_run2.jsonl,results/test_${M}_plain_run3.jsonl \
  --code-agent results/test_${M}_code_agent_run1.jsonl,results/test_${M}_code_agent_run2.jsonl,results/test_${M}_code_agent_run3.jsonl \
  --hybrid results/test_${M}_hybrid_run1.jsonl,results/test_${M}_hybrid_run2.jsonl,results/test_${M}_hybrid_run3.jsonl \
  --split test --out results/test_analysis.md
```
