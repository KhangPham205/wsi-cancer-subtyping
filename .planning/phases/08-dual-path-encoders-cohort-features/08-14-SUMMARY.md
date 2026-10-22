---
phase: 08-dual-path-encoders-cohort-features
plan: 14
subsystem: benchmark-cli
tags: [benchmark, multi-encoder, cmu1, xr-09, xr-12, gpu-order, memory, privacy, honesty]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "extract_features_multi + effective_precision (08-07), cohort_batch + ProcessTreeMemorySampler (08-11), multi_encoder_benchmark.write_benchmark_artifacts / build_ids_sidecar / BenchmarkArtifactError and the PHASE8_BENCH_CMU1 / PHASE8_BENCH_IDS_SIDECAR shape fixtures (08-12)"
provides:
  - "benchmark_feature_extraction.py --multi: the CMU-1 style read-once multi-encoder benchmark of an explicit --slide/--manifest, written only through write_benchmark_artifacts (role labels + aggregates in the committed JSON, ids in the git-ignored sidecar)"
  - "Flags --multi, repeatable --encoder-id, --batch-sizes, --num-workers-list, --read-workers, --expect-feature-id, --compare-cache, --thermal-minutes (0 only until 08-15), --precision-rows; holder id benchmark_feature_extraction:<pid>; stderr error codes feature_id_mismatch, missing_features, cpu_fallback_refused, encoder_unavailable"
  - "Public helpers in the script reusable by 08-15: gpu_idle_snapshot, gpu_memory_used_mib, host_block, slide_block, measure_read_throughput, config_groups, measure_config, measure_precision_parity, honesty_level, check_identity_expectations, BenchmarkExit"
  - "experiments/tests/test_benchmark_multi.py: XR-09 and XR-12 acceptance tests for the benchmark CLI"
affects: [08-15, 08-16, 08-17, 08-03]

actuals:
  tokens: 16000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Designed stops are a BenchmarkExit(code, error, message, reason) caught once in main and rendered as one stderr JSON {error, reason, message}"
    - "The GPU session wraps only measurement; the payload, sidecar and privacy-checked write happen after the lease is released"
    - "Identity expectations (--expect-feature-id, --compare-cache) are checked right after the encoder loads, before minutes of measurement"

key-files:
  created:
    - experiments/tests/test_benchmark_multi.py
  modified:
    - experiments/benchmarks/benchmark_feature_extraction.py

key-decisions:
  - "gpu_idle_snapshot is taken inside gpu_session (after lease, Ollama unload and headroom check) and before resolve_device: D-47 step 3 and the plan truth say so, the task action text listed it before the session; the inside placement also gives a genuinely idle reading and is still context-free"
  - "The sidecar resnet_parity block is present whenever the resnet encoder is requested ({expected_feature_id: null|id, feature_id}); the committed feature_id_equal is true only when --expect-feature-id was given (a mismatch already exited 3) and null otherwise"
  - "--compare-cache that holds no valid resnet cache for the slide identity exits 6 missing_features (fail loudly instead of reporting null parity); --compare-cache without the resnet encoder is a usage error (exit 2)"
  - "The cold extraction passes force=True so it is cold even in a user-supplied --processed-dir; the default is a temp dir that is removed"
  - "--device auto that would resolve to the CPU exits 2 cpu_fallback_refused: the benchmark never silently benchmarks the CPU (--device cpu is the explicit way)"
  - "Precision labels are the resolve_precision labels (fp32, fp16-autocast, bf16-autocast), the same strings the extraction manifests carry"

patterns-established:
  - "Phase 8 benchmark exit table implemented as constants EXIT_USAGE=2, EXIT_INTEGRITY=3, EXIT_MISSING_FEATURES=6, GPU_BUSY_EXIT_CODE=5; 4, 7 and 8 never occur"

requirements-completed: [ENC-05, ENC-02]

coverage:
  - id: D1
    description: "--multi measures raw read throughput, each single encoder, the dual pair and the full set per batch size / worker count, a cold multi extraction plus cache hit, precision parity and resnet parity, every read and config entry with the D-49 memory summary"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_memory_in_every_entry"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_full_extraction_and_cache_hit"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_precision_parity_rows"
        status: pass
    human_judgment: false
  - id: D2
    description: "Committed JSON holds role labels and aggregates only; ids go to the git-ignored sidecar referenced by artifact_ref; an injected id exits 3 and writes neither file (XR-09)"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_committed_json_role_labels_and_sidecar_ref"
        status: pass
    human_judgment: false
  - id: D3
    description: "honesty_level REAL-VERIFIED only for catalogue encoders with matching weights pins; synthetic runs refused in experiments/benchmarks"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_honesty_level_needs_catalogue_pins_and_available_weights"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_synthetic_run_refused_in_committed_benchmarks_dir"
        status: pass
    human_judgment: false
  - id: D4
    description: "--expect-feature-id mismatch exits 3 (feature_id_mismatch); --compare-cache reports min/mean resnet cosine; a missing compare cache exits 6"
    requirement: "ENC-02"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_expect_feature_id_mismatch_exits_3"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_compare_cache_cosine"
        status: pass
    human_judgment: false
  - id: D5
    description: "GPU order and shared exit table: held lease exits 5 with no encoder load and no CPU run, lease off with cuda and slide-flag guards exit 2, lock path independent of the CWD (XR-12)"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_phase8_benchmark_exit_codes_follow_shared_table"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_slide_flags_guard"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_lock_path_independent_of_cwd"
        status: pass
    human_judgment: false
  - id: D6
    description: "The legacy single-encoder mode keeps its Phase 3 report and perf_results default output"
    verification:
      - kind: unit
        ref: "experiments/tests/test_gpu_lease_cli.py#test_benchmark_defaults_repo_rooted_and_lease_on"
        status: pass
    human_judgment: false
  - id: D7
    description: "A real GPU / real-weights CMU-1 run of the --multi mode (produced by plan 08-16)"
    requirement: "ENC-05"
    verification: []
    human_judgment: true
    rationale: "This plan builds the machinery and proves it on synthetic data only; the committed real benchmark JSON is produced by 08-16."

duration: 18min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 14: Multi-encoder CMU-1 benchmark mode Summary

**`benchmark_feature_extraction.py --multi` now measures a read-once resnet/ConvNeXtV2/Swin pass of an explicit slide through production `wsi_ai` code, under the single GPU order and the D-49 memory sampler, and writes it only as role-label JSON plus a git-ignored id sidecar.**

## Performance

- **Duration:** 18 min
- **Started:** 2026-10-17T08:40:48Z
- **Completed:** 2026-10-17T08:58:28Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (1 modified, 1 created)

## Accomplishments

- `--multi` flow: lease mode validated before any CUDA call, manifest loaded torch-free, `gpu_session` (lease, Ollama unload, headroom), `gpu_idle_snapshot` (nvidia-smi, numbers only incl. temperature), then `resolve_device`, host block and the encoder loads. Measurements: raw read throughput per `--read-workers` (0,2,4), `configs[]` for each single encoder, the dual pair and the full set per batch size and worker count, the cold `extract_features_multi` into a temp `--processed-dir` and its cache-hit time, `precision_parity` on seeded rows, `resnet_parity`. Every `read_throughput[]` and `configs[]` entry carries the six D-49 memory keys.
- XR-09: the committed file and the sidecar are written only by `write_benchmark_artifacts`; the deep key trees equal `PHASE8_BENCH_CMU1` / `PHASE8_BENCH_IDS_SIDECAR`, `inputs[0]` is the `artifact_ref` of the sidecar bytes, and an injected `slide_id` exits 3 with neither file written.
- Honesty: `REAL-VERIFIED` only when every loaded encoder's `weights_sha256` starts with its catalogue pin and the weights are available; tiny/synthetic runs are `SYNTHETIC-TESTED` and refused under `experiments/benchmarks/` (exit 2).
- XR-12 for the benchmark: held lease exits 5 `gpu_busy` with no encoder load or device resolution, `--gpu-lease off --device cuda` exits 2 before CUDA is touched, `feature_id_mismatch` exits 3, a missing compare cache exits 6, the lock is `gpu_lock_path()` from any CWD.
- Legacy mode (no `--multi`) keeps its report and `perf_results/` default; `test_gpu_lease_cli.py` is unchanged and green.

## Task Commits

1. **Task 1: CMU-1 mode end to end (tracer)** - `8d92ca4` (feat)
2. **Task 2: Parity and measurement edge cases** - `96e8b28` (test, RED: 4 failing) then `ce2921f` (feat, GREEN)
3. **Task 3: CLI guards, gpu_busy exit 5, CWD-independent lock** - `2dd44b6` (test) then `c8cd95f` (fix)

**Plan metadata:** recorded in the follow-up docs commits.

## Files Created/Modified

- `experiments/benchmarks/benchmark_feature_extraction.py` - the `--multi` mode (measurement helpers, argument handling, payload and sidecar wiring, exit table); the legacy path is kept
- `experiments/tests/test_benchmark_multi.py` - 17 synthetic tests (tiny encoders under the catalogue ids, `load_encoder` monkeypatched, CPU, lease off, all outputs in tmp)

## Decisions Made

See `key-decisions` above. The notable one: the idle snapshot sits inside the GPU session, after the lease, Ollama unload and headroom check, but before `resolve_device` (D-47 step 3).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `--manifest` without `--slide` reported the wrong reason code**
- **Found during:** Task 3 (`test_benchmark_slide_flags_guard`)
- **Issue:** both partial slide-mode cases returned `slide_without_manifest`.
- **Fix:** separate `slide_without_manifest` and `manifest_without_slide` reasons.
- **Files modified:** `experiments/benchmarks/benchmark_feature_extraction.py`
- **Verification:** the guard test passes; full experiments suite green.
- **Committed in:** `c8cd95f`

### Plan-text reconciliation (not code deviations)

- The Task 1 action listed `gpu_idle_snapshot` before `gpu_session`, while the plan truth and D-47 put it after the lease/unload/headroom and before `resolve_device`; the D-47 order was implemented (see decisions).
- Task 2 and Task 3 test sets were mostly characterization tests: the tracer already had to emit the full payload shape, so the precision, full-extraction, memory, guard and exit-table behaviours existed when their tests were written and passed on arrival. Genuine RED existed for `--expect-feature-id` mismatch, its recorded `feature_id_equal`, `--compare-cache` cosines and the missing-compare-cache exit 6 (4 failing tests, commit `96e8b28`), and for the partial slide-flag reason codes (1 failing test, fixed in `c8cd95f`).

**Total deviations:** 1 auto-fixed (1 bug). **Impact:** none beyond the reason-code split; no scope creep.

## TDD Gate Compliance

Task 2: `test(08-14)` commit `96e8b28` precedes the `feat(08-14)` commit `ce2921f`. Task 3: `test(08-14)` `2dd44b6` precedes `fix(08-14)` `c8cd95f`. Both gate sequences hold; see the reconciliation note above for which tests were RED.

## Tracer Feedback Gate

Task 1 is a tracer. Its automated verify (`pytest tests/test_benchmark_multi.py tests/test_gpu_lease_cli.py tests/test_benchmark_json_hygiene.py`, 16 passed) was re-run after the commit and passed; per the user's standing Phase 8 decision the human-verify gate was pre-approved and execution continued to the expansion tasks.

## Issues Encountered

- A first draft of the explicit-`--processed-dir` test counted lock files in the features directory as caches; the test now filters on the `feat_` prefix (test-side fix, same commit as the test).
- GPU: no real-GPU step in this plan, so no `gpu_busy` workaround was needed; nothing added to `deferred-items.md`. The two known intermittent `src/ai` flakes were not exercised (only `experiments` was run).

## Known Stubs

None. `thermal`, `cohort_projection`, `selection` and `j2k` are intentionally `null` in the CMU-1 file by D-41 (null for CMU-1); `--thermal-minutes` other than 0 exits 2 until plan 08-15.

## Threat Flags

None beyond the plan's threat model (T-08-47..51): the committed-file leak (writer + XR-09 test), synthetic-as-real (honesty from pins), nvidia-smi (fixed argv, no shell, numeric parse with `None` on failure), GPU contention (lease first, exit 5) and cache writes (temp `--processed-dir`, test asserts `WSI_PROCESSED_DIR` untouched) are all mitigated and tested.

## User Setup Required

None - no external service configuration required. (`.env.example` needs no new `WSI_*` setting for this plan.)

## Next Phase Readiness

- 08-15 can add `--auto-select`, the J2K block, the thermal loop and `cohort_projection` on top of the helpers exported here.
- 08-16 produces the real CMU-1 committed JSON with the documented command (real weights, `--device cuda --gpu-lease on`); this plan committed no real benchmark output.
- Verification: `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` gave 460 passed (443 before this plan + 17 new).

## Self-Check: PASSED

- FOUND: `experiments/benchmarks/benchmark_feature_extraction.py`, `experiments/tests/test_benchmark_multi.py`
- FOUND commits: `8d92ca4`, `96e8b28`, `ce2921f`, `2dd44b6`, `c8cd95f`
- Acceptance greps: `"--multi"` count 1, `write_benchmark_artifacts` count 3, `benchmark_feature_extraction:{` count 2
- Plan verification: experiments suite 460 passed

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
