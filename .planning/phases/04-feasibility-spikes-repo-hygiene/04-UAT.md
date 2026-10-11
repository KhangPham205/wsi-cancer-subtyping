---
status: testing
phase: 04-feasibility-spikes-repo-hygiene
source: [04-VERIFICATION.md]
started: 2026-10-11T16:35:05Z
updated: 2026-10-11T16:35:05Z
---

## Current Test

number: 1
name: Ollama RSS plausibility in experiments/benchmarks/llm_runtime.json
expected: |
  Peak Ollama RSS during the Qwen2.5-7B q4_K_M run at num_ctx 8192 should be on the order of the
  CPU-resident share of the model (about 3 GB: size 5378513303 minus size_vram 2242012773, plus KV
  cache and overhead). The JSON records VmRSS peak 241389568 B for the whole run and 66899968 B for
  the ctx8192 stage (anon 144220160 B, file 97169408 B). Decide: accept as recorded, or fold an
  RSS-instrument check into the ADR-29 re-measure scheduled before Phase 13 (annotate, never hand-edit the JSON).
awaiting: user response

## Tests

### 1. Ollama RSS plausibility in experiments/benchmarks/llm_runtime.json
expected: Peak Ollama RSS roughly the CPU-resident model share (~3 GB) plus KV cache; recorded value is 241 MB peak (66.9 MB ctx8192 stage). spikelib.ollama_process_rss() sums only /proc/*/comm entries starting with "ollama". Accept as recorded, or schedule an RSS-instrument check with the pre-Phase-13 ADR-29 re-measure.
result: [pending]

## Summary

total: 1
passed: 0
issues: 0
pending: 1
skipped: 0
blocked: 0

## Gaps
