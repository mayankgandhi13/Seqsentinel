#!/usr/bin/env bash
# Pre-registered test-split runs (docs/04, section 4.1): 3 runs of llm-plain, llm-code_agent
# and llm-hybrid on gemini-3.5-flash-lite, in the pre-registered order and settings.
#
# Safe to rerun: finished cases are skipped. When the free tier's daily request limit is
# used up, the script stops with exit code 2; rerun it after the limit resets.
#
# Needs `seqsentinel` on PATH, the benchmark built (README), and GEMINI_API_KEY set: the key
# itself, or any placeholder where a proxy adds the key to requests.
set -uo pipefail
cd "$(dirname "$0")/.."
: "${GEMINI_API_KEY:?set GEMINI_API_KEY}"

MODEL=gemini-3.5-flash-lite
FLAGS=(
  --provider openai-compat
  --base-url https://generativelanguage.googleapis.com/v1beta/openai
  --api-key-env GEMINI_API_KEY
  --model "$MODEL"
  --rpm 12
  --temperature 1.0
  --reasoning-effort high
  --max-tokens 32768
  --split test
)

for k in 1 2 3; do
  for s in plain code_agent hybrid; do
    name="test_${MODEL}_${s}_run${k}"
    echo "== $name ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
    seqsentinel bench run benchmarks/bulk_de_v3 --system "llm-$s" "${FLAGS[@]}" \
      --out "results/${name}.jsonl" --transcripts "results/transcripts/${name}"
    rc=$?
    if [ "$rc" -eq 2 ]; then
      echo "daily quota used up: rerun this script after it resets"
      exit 2
    elif [ "$rc" -ne 0 ]; then
      echo "bench run failed with exit code $rc"
      exit "$rc"
    fi
  done
done
echo "all pre-registered test runs are complete"
