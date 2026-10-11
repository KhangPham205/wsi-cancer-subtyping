---
phase: 05-training-evaluation-contracts
plan: 11
subsystem: gpu-arbitration
tags: [cli, gpu-lease, exit-codes, live-check, r-43, xr-12]
requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-09/05-10 GpuLease, gpu_session, add_gpu_lease_arguments, validate_lease_mode; 05-04 paths helpers"
provides:
  - "prepare_features.py and benchmark_feature_extraction.py hold the shared GPU lease (exit 5 on contention, exit 2 on invalid mode, never CPU)"
  - "experiments/benchmarks/gpu_lease_live_check.py: RUN-01 live script with closed-schema ID-free JSON writer"
affects: [05-16 live run, 05-17]
plan_head_before: ed028853bda0890c22b950def4390e4cdacef499
plan_head_after: 2d4bb63
actuals:
  tokens: 30000
  tasks: 3
  commits: 5
tech-stack:
  added: []
  patterns: ["lease -> unload -> headroom -> CUDA init via gpu_session in every batch CLI", "closed-key-set JSON writer with ID/path/URL refusal"]
key-files:
  created:
    - experiments/benchmarks/gpu_lease_live_check.py
    - experiments/tests/test_gpu_lease_cli.py
  modified:
    - experiments/prepare_features.py
    - experiments/benchmarks/benchmark_feature_extraction.py
key-decisions:
  - "Benchmark gets a --device flag (default auto) used only for the lease decision; it still measures cuda and cpu configurations itself"
  - "Live-check output confined to experiments/benchmarks via resolved-path check (T-05-31); spikelib.sanitize is an extra pass only when importable (absent on this branch)"
requirements-completed: [RUN-01]
coverage:
  - id: D1
    description: "prepare_features exits 5 with stderr gpu_busy JSON on a held lease, 2 for lease off with cuda, adds gpu_session/resolved_paths to its summary"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_prepare_features_gpu_busy_exit_5"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_prepare_features_lease_off_with_cuda_exit_2"
        status: pass
    human_judgment: false
  - id: D2
    description: "benchmark CLI has build_parser/main(argv), repo-rooted --output default, lease default on, exit 2 before any CUDA call"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_benchmark_defaults_repo_rooted_and_lease_on"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_benchmark_lease_off_with_cuda_exit_2"
        status: pass
    human_judgment: false
  - id: D3
    description: "Live-check closed-schema writer, pass rule and preconditions (offline)"
    requirement: RUN-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_gpu_lease_live_payload_closed_schema_no_internal_ids"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_live_check_pass_rule"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_live_check_preconditions_exit_2"
        status: pass
    human_judgment: false
  - id: D4
    description: "The live scenarios (worker and train_mil under a loaded Ollama model) actually behave per D-47 on real hardware"
    verification: []
    human_judgment: true
    rationale: "Not run here by design: needs Ollama and resnet weights; the live run is 05-16 (user-approved)."
duration: 35min
completed: 2026-10-10
status: complete
---

# Phase 5 Plan 11: GPU lease in batch CLIs and RUN-01 live-check script Summary

**prepare_features and the feature benchmark now follow lease -> unload -> headroom -> CUDA init with exit 5 / exit 2 and never fall back to CPU, and a closed-schema, ID-free RUN-01 live-check script is ready for the 05-16 run.**

## Accomplishments
- `prepare_features.py`: shared lease flags, `validate_lease_mode` before any CUDA call (exit 2), `gpu_session` spanning device resolution through the slide loop, per-slide `update_holder(progress=...)`, stderr `gpu_busy` JSON with exit 5, summary gains `gpu_session` and `resolved_paths`. `prepare_manifest` untouched (04-02 owns it).
- `benchmark_feature_extraction.py`: `build_parser()` / `main(argv=None)`, `--output` default `repo_root()/perf_results/phase3_feature_extraction.json`, `--gpu-lease` default `on`, lease wraps the whole measured run; stdout summary carries `gpu_session` and `resolved_paths`.
- `gpu_lease_live_check.py`: preconditions (`--check-preconditions`), worker and train_mil scenarios under a loaded model, D-47 pass rule, `validate_live_payload` / `write_live_payload` with exact key sets, enum checks and INTERNAL_ID/path/URL refusal.
- Observed gpu_busy stderr (last line, exit code 5): `{"error": "gpu_busy", "reason": "lease_timeout", "message": "GPU busy: held by cli 'p' (pid 100846) since 2026-10-10T09:07:18.593912Z; waited 0 s."}`

## Test results
- experiments suite: 11 passed, 3 skipped (weights not installed x2, `wsi_ai.privacy lands in 06-01`). `test_gpu_lease_cli.py` has 11 tests (2 skipped for the reasons above).
- Run from `<worktree>/experiments` with `-o pythonpath=../src/ai`; `wsi_ai.__file__` confirmed inside the worktree. Subprocess tests set PYTHONPATH to the same `wsi_ai` tree.
- `gpu_lease_live.json` is intentionally not committed (05-16).

## Task Commits
1. Task 1 (tracer): `3736428` feat (tests and implementation together; tracer `<verify>` re-run passed)
2. Task 2: `475347a` test (RED: `main()` took no argv) -> `1c952fd` feat
3. Task 3: `0bfc098` test (RED: script absent) -> `2d4bb63` feat

## Decisions Made
- Added `--device` (default `auto`) to the benchmark solely for the lease decision and the exit-2 validation.
- Scenario B leaves `WSI_JOBS_DIR` untouched so the production `gpu_lock_path()` is exercised (P18); scenario A sets an absolute temp `WSI_JOBS_DIR` (D-49).

## Deviations from Plan

None - plan executed exactly as written. (Minor: Task 1 as a `tracer` task was committed as one feat commit rather than RED/GREEN, per the tracer rules.)

## Issues Encountered
- The editable `wsi_ai` install resolves to the main checkout; solved with `-o pythonpath=../src/ai` and an explicit PYTHONPATH for subprocess tests.

## Known Stubs
None. Scenario B relies on `train_mil.py --gpu-lease/--ollama-host` flags added by the parallel 05-03; the live script only passes them in the live run (05-16), and its offline tests never invoke train_mil.

## Threat Flags
None.

## Next Phase Readiness
05-16 can run `gpu_lease_live_check.py --model <tag> --check-preconditions` then the full run once Ollama and resnet weights are installed.

## Self-Check: PASSED
