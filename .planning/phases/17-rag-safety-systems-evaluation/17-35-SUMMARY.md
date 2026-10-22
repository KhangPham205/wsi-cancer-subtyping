---
phase: 17-rag-safety-systems-evaluation
plan: 35
subsystem: evaluation
tags: [systems-benchmarks, resource-sampler, ttft, tok-per-s, p1, p2, p3, p8, p9, d-44, d-45, f-04]

requires:
  - phase: 05-evaluation-harness
    provides: "gpu_lease (GpuLease, unload_ollama_models), run_manifest.HONESTY_LEVELS, runtime.paths"
  - phase: 12-retrieval
    provides: "GraphRAGRetriever, open_rag_index, RetrievalSettings (R-46), EvidencePack.timings_ms, retrieval/testing/synthetic.py"
  - phase: 13-generation
    provides: "run_generation with on_stage, ChatResult ms fields, FakeProvider, FixtureRetriever, AuditStore, suggested questions"
provides:
  - "experiments/benchmarks/resource_sampler.py: ResourceSampler (200 ms), parse_meminfo, parse_nvidia_smi_line, start_snapshot, ollama_runner_pids, summarize, build_systems_record, SYSTEMS_SCHEMA, write_systems_json, eval_systems_lease"
  - "experiments/benchmarks/llm_latency.py: P1, P2, P3, optional P9 (--run, --dry-run-fake), llm_latency.json plus resource_trace_<scenario>.csv"
  - "experiments/benchmarks/retrieval_latency.py: P8 on dev-only queries, cold and warm, retrieval_latency.json"
  - "experiments/tests/test_benchmarks_smoke.py: 21 smoke tests on FakeProvider, a fake /proc tree and a fake nvidia-smi"
affects: [17-39, 17-44, 17-36, 17-37, 17-38]

actuals:
  tokens: 30800
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Sampler driven through a fake /proc root and a fake nvidia-smi executable: every parser and the runner-pid walk are tested on captured text"
    - "RecordingProvider wrapper captures every ChatResult ms field instead of reading raw_final (which does not exist)"
    - "Held-out check runs before the index is opened or the lease is taken, so a refusal retrieves nothing"

key-files:
  created:
    - experiments/benchmarks/resource_sampler.py
    - experiments/benchmarks/llm_latency.py
    - experiments/benchmarks/retrieval_latency.py
    - experiments/tests/test_benchmarks_smoke.py
  modified: []

key-decisions:
  - "Ollama runner RSS is the sum over the descendants of the 'ollama serve' process (ppid links of /proc/*/stat), never a runner command-line name (RESEARCH A3)"
  - "Tracer gate ran in the auto-mode branch by the user's choice 'Approved, no more stops' (recorded at 17-05): after the tracer commit its verify was re-run (8 passed) before the expansion tasks"
  - "Every record carries both the stage-based ttft_ms (D-44) and the audit first_chunk_ms with a 250 ms cross-check flag, because the current pipeline emits the generating stage after chat() returns"
  - "systems-benchmark/1.0 is not registered in the benchmark hygiene test here: no systems JSON is committed by this plan and 17-39 owns the registration in the same commit as systems_v1.json"
  - "A scenario never run in llm_latency.json stays an honest not_run record (n = 0, reason 'n = 0'), never an invented number"

patterns-established:
  - "Percentiles use sorted(values)[int(q * (n - 1))] on a sorted copy while repeats stay in measurement order; n = 0 gives nulls with reason 'n = 0'"
  - "Dry-run records are SYNTHETIC-TESTED plumbing; a real run (--run) is REAL-VERIFIED and belongs to 17-44 after the joint freeze"

requirements-completed: []

coverage:
  - id: D1
    description: "ResourceSampler(interval_ms=200) writes the exact D-44 trace CSV columns from nvidia-smi, /proc/meminfo and VmRSS of the runner and worker, with a start snapshot, background_load and an on_sample abort hook"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_sampler_writes_trace_csv_columns, #test_meminfo_parse, #test_nvidia_smi_csv_parse, #test_runner_is_found_among_the_descendants_of_ollama_serve, #test_start_snapshot_flags_high_background_load, #test_sampler_leaves_cells_empty_without_a_runner_or_a_gpu_tool"
        status: pass
    human_judgment: false
  - id: D2
    description: "systems-benchmark/1.0 records carry the D-44 keys and an honesty level; percentiles follow sorted(v)[int(q*(n-1))] and n = 0 is null with a reason"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_systems_record_schema_fields, #test_percentile_rule_and_empty_summary"
        status: pass
    human_judgment: false
  - id: D3
    description: "Decode and prefill tok/s come from eval_count/eval_ms and prompt_eval_count/prompt_eval_ms; TTFT comes from the on_stage timestamps with the first_chunk_ms cross-check (F-04)"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_tok_per_s_from_eval_count_and_ms, #test_ttft_first_nonempty_chunk"
        status: pass
    human_judgment: false
  - id: D4
    description: "llm_latency.py runs P1, P2, P3 and P9 on FakeProvider into llm_latency.json and a resource trace; P1 and P9 unload before every cold repeat; P3 uses suggested keys and dev gold questions only"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_llm_latency_dry_run_writes_systems_json, #test_p1_unloads_and_checks_cold_before_every_repeat, #test_p3_follow_ups_cover_suggested_keys_and_dev_gold_only, #test_dev_gold_questions_never_pick_a_test_or_unassigned_item, #test_p3_reads_the_dev_split_of_a_gold_dir, #test_p9_reloads_the_model_for_every_thread_count"
        status: pass
    human_judgment: false
  - id: D5
    description: "retrieval_latency.py (P8) refuses any held-out gold or safety item before retrieval and reports cold and warm hydrate/embed/search/kg/total p50 and p95 on 100 dev-only queries"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmarks_smoke.py#test_retrieval_latency_never_uses_test_items, #test_retrieval_latency_dry_run_reports_cold_and_warm_percentiles, #test_real_retriever_adapter_satisfies_the_generation_seam"
        status: pass
    human_judgment: false
  - id: D6
    description: "The real-run path (--run) of llm_latency.py and retrieval_latency.py against a real Ollama, real index and real gold set"
    requirement: "EVR-05"
    verification: []
    human_judgment: true
    rationale: "No real Ollama, GPU lease or index was touched in this plan; the real rig is code-reviewed and shares the dry-run path but is first exercised at 17-44 after the joint freeze"

duration: ~20 min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 35: Systems-benchmark foundation and P1-P3, P8, P9 scripts Summary

**A 200 ms resource sampler (nvidia-smi, /proc/meminfo, Ollama runner found through `ollama serve` descendants) with the systems-benchmark/1.0 record, plus llm_latency.py (P1, P2, P3, P9) and retrieval_latency.py (P8, dev-only queries, cold and warm), timing tok/s and TTFT from the Phase 13 ms fields and smoke-tested on FakeProvider, a fake /proc and a fake nvidia-smi.**

## Performance

- **Duration:** about 20 min
- **Completed:** 2026-10-22
- **Tasks:** 3 (Task 1 tracer, Task 2 TDD, Task 3 TDD-style)
- **Files:** 4 created (resource_sampler.py, llm_latency.py, retrieval_latency.py, test_benchmarks_smoke.py), 0 modified
- **Commits:** 5 task commits

## Accomplishments

- `resource_sampler.py`: `ResourceSampler` writes the D-44 columns exactly; the runner RSS is a sum over the descendants of `ollama serve` and stays empty (never 0) with no model loaded; start snapshot, `background_load: high` below 4 GiB MemAvailable, `on_sample` abort hook (a raising hook is itself an abort); no psutil; every subprocess takes an argument list.
- `systems-benchmark/1.0` builder and validator, `summarize` with the `sorted(v)[int(q*(n-1))]` rule and the `n = 0` reason, privacy-gated atomic writer, `eval_systems` lease helper over the Phase 5 `GpuLease`.
- `llm_latency.py`: P1 (unload, empty `/api/ps` check, first request, 3 repeats), P2 (warm insight per label x language, warm-up excluded), P3 (6 suggested keys plus dev gold questions per language, no question text stored), P9 (num_thread 4, 8, 12, each reloading), all through `run_generation` with no cache; merged `llm_latency.json` with honest `not_run` placeholders.
- `retrieval_latency.py`: 100 round-robin dev queries, held-out check against the gold and safety-suite splits before the index is opened or the lease is taken, cold (fresh open and hydrate each query) and warm passes from `EvidencePack.timings_ms`.
- 21 smoke tests, no real Ollama, GPU lease, index or committed benchmark record involved.

## Task Commits

1. **Task 1 (tracer): sampler, record and llm_latency P2 dry run** - `0d3dbff` (feat)
2. **Task 2 (TDD): timing sources, P1/P3/P9** - `8a222a7` (test, RED: 3 of 4 behaviour tests failing) then `094920f` (feat, GREEN)
3. **Task 3: P8 retrieval latency** - `fa2c99b` (feat)
4. **Review fix: `--indexes-dir` resolution in the real rig** - `fe03736` (fix)

**Tracer gate:** ran in the auto-mode branch by the user's choice ("Approved, no more stops", recorded at 17-05). After `0d3dbff` the tracer's verify was re-run (8 passed) before the expansion tasks started.

## Verification

- `pytest -q tests/test_benchmarks_smoke.py` (the plan verify): 21 passed.
- Task 3 verify, `tests/test_benchmarks_smoke.py tests/test_benchmark_json_hygiene.py`: 26 passed; no file appeared under `experiments/benchmarks/`.
- Also run: `test_experiment_scripts.py`, `test_eval_store_guard.py` (R-40 production-store guard active, no trip). The smoke file was run six times concurrently under load without a failure after the two timing-tolerance fixes below. The full experiments suite was not run.

## Decisions Made

See key-decisions. The plan's design was followed; the two points that needed a call were the TTFT source (below) and leaving the hygiene registration to 17-39.

## Deviations from Plan

None - plan executed exactly as written. Small in-plan corrections, none a deviation rule:

- `fe03736` fixed an own bug in the real rig (`--indexes-dir` was passed unresolved to `RetrievalSettings.from_env`, which requires an absolute path; it now goes through `resolve_dir_flag` like the knowledge dir).
- Two timing assumptions of the sampler test were relaxed after a concurrent-load run exposed them (first row `t_ms` is "near 0", not exactly 0; rows are awaited by count instead of a fixed sleep). The sampler itself was unchanged.
- Task 2's RED step: `test_percentile_rule_and_empty_summary` already passed at RED because Task 1's sampler module already held `summarize`; the other three behaviour tests failed as intended.

## Findings for later plans

- **TTFT source caveat (for 17-44).** `run_generation` calls `provider.chat(..., on_progress=None)` and emits the `generating` stage only after `chat()` returns (`pipeline.py` around line 917). The stage-based TTFT the plan asks for (D-44) is therefore, on the current pipeline, the whole chat duration, not the time to the first chunk. Every repeat records `ttft_ms` (stage-based), `first_chunk_ms` and `audit_first_chunk_ms` (provider-side), `ttft_delta_ms` and `ttft_crosscheck` (`ok` or `mismatch` above 250 ms); the record `options.ttft_source` states this. A real run is expected to flag `mismatch`; `first_chunk_ms` is then the honest time to first chunk. No Phase 13 code was edited.
- **Schema registration.** `systems-benchmark/1.0` must be added to `MEASUREMENT_SCHEMAS` in `test_benchmark_json_hygiene.py` in the same commit as the first committed systems JSON; 17-39 owns that (F-07). Nothing here writes under `experiments/benchmarks/`.
- **Retriever adapter.** `GraphRAGRetriever` has no `attribution_snapshot` and wraps its pack (F-03). `llm_latency.RealRetrieverAdapter` returns the pack mapping and the index registry snapshot and is tested against the synthetic index; Phase 14 owns the shipped adapter and may replace it.
- **Real-run path unexercised.** `--run` of both scripts (real Ollama, real index, real gold set, gold-freeze gate, production lease) was not run, by instruction. The code shares `run_scenario`, `run_once` and the measurement loops with the dry run; the first real exercise is 17-44.

## Issues Encountered

- Two manual dry runs of `llm_latency.py` were made for inspection; the first one let the sampler call the host's real `nvidia-smi` for read-only memory queries (no lease on the production lock, no Ollama contact, output in the scratchpad). Later runs passed `--nvidia-smi /nonexistent`.
- `requirements.ready-ids` held EVR-05 back (later Phase 17 plans declare it), so it is not marked complete (`requirements-completed: []`), as at 17-05.

## Known Stubs

None. The built-in dry-run questions in `llm_latency.py` and `retrieval_latency.py` are labelled `dry_run_builtin`, appear only with `--dry-run-fake` and never in a real run.

## Threat Flags

None beyond the plan's register. T-17-35-01 (argument lists only), T-17-35-02 (tok/s from eval_count and eval_ms only, tested), T-17-35-03 (dev-only check before any retrieval, tested) and T-17-35-04 (`eval_systems` lease held per scenario) are mitigated.

## User Setup Required

None.

## Next Phase Readiness

Wave 1 is done. 17-39 registers the schema and assembles `systems_v1.json`; 17-44 runs P1-P9 after the joint freeze with `--run`.

## Self-Check: PASSED

- Files exist: resource_sampler.py, llm_latency.py, retrieval_latency.py, test_benchmarks_smoke.py.
- Commits found in git log: 0d3dbff, 8a222a7, 094920f, fa2c99b, fe03736.
- Plan verify re-run: 21 passed; hygiene file 26 passed together with it.
