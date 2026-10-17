---
phase: 08-dual-path-encoders-cohort-features
plan: 15
subsystem: benchmark-cli
tags: [benchmark, tcga-40x, j2k, thermal, cold-reads, cohort-projection, xr-17, privacy]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "select_benchmark_slide with strict J2K allow_relax=False (08-11); write_benchmark_artifacts, build_ids_sidecar, cohort_parameters, J2K_ROLE and the PHASE8_BENCH_TCGA40X shape fixture (08-12); the registry/split pinning and exit-code conventions of the cohort CLI (08-13); the --multi measurement functions (08-14)"
provides:
  - "benchmark_feature_extraction.py --auto-select 40x: upstream gate (06-03 QC, 07-01 registry, 07-02 split freeze, sidecars) before any lease, D-42 JPEG pick plus the required strict J2K pick, slide resolution through load_labeled_dataset(data_dir=...), JPEG full measurement set, J2K read throughput and every config at 2 and 4 workers, cohort_projection filled by cohort_parameters, two id sidecars and cv_split_v1 / cohort_extractions_v1 refs"
  - "Flags --auto-select, --task-config, --extractions-in, --split-file, --qc-csv, --data-dir, --manifests-root, --thermal-interval-s; --thermal-minutes is now live in TCGA mode"
  - "Reusable functions: parse_thermal_sample, query_thermal_sample, thermal_loop, drift_pct, power_state, drop_page_cache, measure_thermal, measure_j2k, measure_config_grid, measure_reads"
  - "Committed TCGA JSON blocks thermal, j2k, cohort_projection, selection for role tcga_40x_bench_a; second sidecar phase8_bench_ids_tcga_j2k_bench_b.json (git-ignored)"
affects: [08-16, 08-17, 08-03]

actuals:
  tokens: 19500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Every artefact gate runs torch-free before the GPU session; a refusal prints one stderr JSON line and takes no lease, loads no encoder and drops no page cache (tested with forbidden-call stubs)"
    - "Messages name roles (JPEG / J2K development slide), never a slide id, file name, barcode or path; the slide path exists only in memory"
    - "thermal_loop takes injectable step/clock/query/power callables so the window and drift arithmetic is tested with a deterministic clock"

key-files:
  created: []
  modified:
    - experiments/benchmarks/benchmark_feature_extraction.py
    - experiments/tests/test_benchmark_multi.py

key-decisions:
  - "--auto-select implies --multi (the documented command also passes --multi); --expect-feature-id is refused in this mode because the expected resnet id is the registry row's feature_id; --compare-cache defaults to --manifests-root"
  - "Gate order is upstream-first: QC (06-03), registry (07-01), split (07-02) existence, then task config and dataset, then sidecars and content (exit 3), then the picks, then manifests (exit 6 absent / exit 3 mismatched); a vocabulary drift or QC/registry disagreement in select_benchmark_slide exits 3 qc_inconsistent"
  - "The J2K block's configs hold every config group (singles, dual, full set) at workers 2 and 4, not only the dual pair: the PHASE8_BENCH_TCGA40X shape pins the first configs[] element to a resnet single, and the dual configs cohort_parameters reads are all present"
  - "In TCGA mode every config entry is a cold pass (page cache dropped after the warm-up batch) and every read worker count gets a cold pass then a warm repeat: the D-43 worker rule reads read_wait_share, and the overnight run reads cold (Pitfall 5); the shape fixture's configs[] entries are cold: true. CMU-1 mode stays warm and unlabelled-cold as in 08-14"
  - "The cold full extraction drops the page cache in both modes (its cold_wall_seconds name is the label: the committed full_extraction shape has no cold key, so none was added)"
  - "cohort_projection.by_compression is summed over the whole registry (all partitions) joined to the QC compression; a registry slide missing from the QC table or neither JPEG nor J2K exits 3 projection_compression before the lease, because the projection would silently be incomplete"
  - "thermal samples record clocks_event_reasons_active as the raw hex mask string and the thermal loop runs at 2 workers (overnight baseline); a window closes at the first batch boundary at or after the interval and the GPU query time is excluded from the next window"

patterns-established:
  - "TCGA-mode benchmark preparation returns the same plan shape as CMU-1 mode plus plan.auto (J2K slide, pins, cohort counts), so measurement code is shared"

requirements-completed: [ENC-05]

coverage:
  - id: D1
    description: "--auto-select 40x end to end on a synthetic cohort: preconditions, JPEG and strict J2K picks, JPEG measurement set, J2K block at 2 and 4 workers, cohort projection through cohort_parameters, two sidecars and refs in the committed order"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_auto_select_tcga_payload_shape"
        status: pass
    human_judgment: false
  - id: D2
    description: "Thermal sampling with throttling attribution (parse, fixed-argv query, window loop, drift_pct) and host power state"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_parse_thermal_sample"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_drift_pct_rounding_and_zero"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_thermal_loop_records_windows"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_power_state_absent_is_none"
        status: pass
    human_judgment: false
  - id: D3
    description: "Cold measurements drop the page cache first and are labelled cold: true; warm runs and platforms without posix_fadvise are labelled false"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_cold_measurements_drop_page_cache"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_drop_page_cache_advises_dontneed"
        status: pass
    human_judgment: false
  - id: D4
    description: "The TCGA benchmark starts only on a frozen split, a pinned registry and real QC, never on a held-out slide, and prints/writes no slide path, file name, barcode or UUID (XR-17, DATA-06)"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_cli_guards"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_refuses_missing_upstream_artifacts"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_blocked_without_j2k_or_dev_candidate"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_missing_manifest_exits_6"
        status: pass
    human_judgment: false
  - id: D5
    description: "Real-cohort numbers (thermal drift, D-43 worker choice, projected hours) on the actual GPU and TCGA data"
    requirement: "ENC-05"
    verification: []
    human_judgment: true
    rationale: "Produced by plan 08-16 (checkpointed real run on the laptop); this plan only ships and synthetic-tests the tool"

duration: 25min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 15: TCGA 40x Benchmark Mode Summary

**`--auto-select 40x` benchmark: artefact-gated D-42 JPEG + strict J2K development-slide picks, cold/warm read labelling via posix_fadvise, a 30-minute thermal loop with throttling attribution and a per-compression cohort projection that feeds the D-43 worker rule**

## Performance

- **Duration:** about 25 min of edits and commits, plus an 8.5 min full experiments run
- **Started:** 2026-10-17T09:20Z
- **Completed:** 2026-10-17T09:50Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2

## Accomplishments

- TCGA mode end to end: gate (QC 06-03, registry 07-01, split 07-02, `.sha256` sidecars) before the lease, JPEG pick (relaxable) and strict J2K pick (`allow_relax=False`) with `BLOCKED` exit 2, slide paths resolved in memory through `load_labeled_dataset(..., data_dir=)`, manifests read-only from `--manifests-root` (exit 6 absent, exit 3 mismatched), registry `feature_id` as the expected resnet id.
- JPEG slide gets the full 08-14 measurement set; the J2K slide gets cold+warm read throughput and every config group at 2 and 4 workers; `cohort_projection` is summed from the registry joined to QC compression and completed with `cohort_parameters` (stdout also prints the rule inputs `read_wait_share_w2`, `memory_ok_w4`).
- Thermal loop (`thermal_loop`, `measure_thermal`) with `parse_thermal_sample` (9 nvidia-smi fields incl. `clocks_event_reasons.*`), `drift_pct`, `power_state` (mains online + `powerprofilesctl get`); `drop_page_cache` before every cold measurement.
- Two sidecars (JPEG and J2K roles) plus `cv_split_v1` and `cohort_extractions_v1` refs, in the committed order; the committed file passes the deep key tree of `PHASE8_BENCH_TCGA40X` and `assert_committed_json_clean`.
- Experiments suite: 475 passed (460 before; 15 new tests).

## Task Commits

1. **Task 1 (tracer): TCGA mode end to end** - `3173898` (feat)
2. **Task 2 RED: failing tests for cold labels, page-cache drop, power state** - `e9a72a7` (test)
3. **Task 2 GREEN: cold-read labelling and power state** - `bf86f33` (feat)
4. **Task 3: guards, XR-17 refusal, BLOCKED, missing-manifest tests** - `252fcb2` (test; the script needed no change)

**Plan metadata:** recorded in the docs commit that follows this file.

**Tracer feedback gate:** the tracer's automated verify (`pytest tests/test_benchmark_multi.py`) was re-run after the commit and passed (18 passed); the user's standing Phase 8 pre-approval of tracer gates was applied and execution continued.

## Files Created/Modified

- `experiments/benchmarks/benchmark_feature_extraction.py` - TCGA mode, thermal/power/cold helpers, shared `_validated_options`, `measure_config_grid`, `_EncodePass`
- `experiments/tests/test_benchmark_multi.py` - synthetic cohort fixture (tiny slides, labels + task, manifests and resnet caches, QC with barcodes/UUID, pinned registry, frozen split) and 15 new tests

## Decisions Made

See `key-decisions` above. The most consequential: TCGA-mode configs are cold passes (so the D-43 `read_wait_share` reflects the cold overnight read), and the J2K block carries every config group so it matches the shape fixture while still holding the dual configs the rule needs.

## Deviations from Plan

### Auto-fixed / interpretation issues

**1. [Rule 3 - Blocking] Thermal loop built in the tracer, not in Task 2**
- **Found during:** Task 1
- **Issue:** the tracer test requires a positive `--thermal-minutes` and the deep key tree of the TCGA fixture (which contains `thermal`), so the loop, `parse_thermal_sample` and `drift_pct` had to exist before Task 2.
- **Fix:** they landed with the tracer (`power_state` as a None-valued placeholder). Task 2's RED therefore failed only for `drop_page_cache`, cold labelling, the CMU-1 warm check and `power_state`; the parse/drift/loop tests passed at once (noted in the RED commit message, not skipped).
- **Committed in:** `3173898`, `e9a72a7`, `bf86f33`

**2. [Rule 1 - Shape conflict] J2K block configs hold all config groups, not only the dual pair**
- **Found during:** Task 1
- **Issue:** the plan text says "dual config at 2 and 4 workers" but `PHASE8_BENCH_TCGA40X`'s `j2k.configs[0]` is a resnet single config (per-encoder dict keys differ), so a dual-only block fails the deep key tree.
- **Fix:** `measure_config_grid` runs singles, dual pair and full set at workers 2 and 4 for the J2K slide; the dual configs `cohort_parameters` needs are included.
- **Verification:** `test_benchmark_auto_select_tcga_payload_shape`.
- **Committed in:** `3173898`

**3. [Rule 2 - Correctness] Config passes are cold in TCGA mode; cold label not added to full_extraction**
- **Found during:** Task 2
- **Issue:** the plan labels only the first read pass and the cold extraction `cold: true`, but the D-43 rule reads `read_wait_share` from the configs, and warm configs would understate it (Pitfall 5); the committed shape also has no `cold` key under `full_extraction`.
- **Fix:** TCGA-mode config entries drop the page cache first and carry `cold: true` (the shape fixture's configs are cold: true); read passes are cold then warm per worker count; the cold extraction drops the cache in both modes with `cold_wall_seconds` as its label.
- **Verification:** `test_cold_measurements_drop_page_cache`, `test_cmu1_mode_is_warm_and_only_the_cold_extraction_drops_the_cache`.
- **Committed in:** `bf86f33`

**4. [Rule 2 - Correctness] Extra refusals beyond the listed ones**
- A registry slide missing from the QC table or neither JPEG nor J2K exits 3 `projection_compression`; QC vocabulary drift or a QC/registry split disagreement exits 3 `qc_inconsistent`; `--expect-feature-id`, `--auto-select` inputs missing, dual encoders absent, stray auto-only flags in CMU-1 mode and `--thermal-interval-s` outside (0, 60] exit 2 with distinct reasons. All pre-lease and tested.
- **Committed in:** `3173898`, `252fcb2`

---

**Total deviations:** 4 (1 blocking-order, 1 shape conflict, 2 correctness additions). **Impact:** no scope creep beyond the TCGA benchmark; the CMU-1 mode output is unchanged except that its cold full extraction now drops the slide's page cache first.

## Issues Encountered

None. The full `src/ai` suite was not re-run (no `src/` file changed); the two known intermittent `src/ai` failures in `deferred-items.md` were not touched. The remaining ruff findings in the two files (RUF059 unused `out`, S110 in `slide_block`) pre-date this plan and were left alone.

## User Setup Required

None - no external service configuration required. (No `WSI_*` setting was added.)

## Known Stubs

None. `power_state` was a placeholder only between the tracer and `bf86f33`.

## Threat Flags

None. T-08-52 (output disclosure), T-08-53 (test partition), T-08-54 (upstream tampering) and T-08-55 (subprocess calls: fixed argv, 10 s / 5 s timeouts, no shell) are mitigated and covered by `test_benchmark_auto_select_tcga_payload_shape`, `test_benchmark_blocked_without_j2k_or_dev_candidate`, `test_benchmark_refuses_missing_upstream_artifacts` and `test_query_thermal_sample_uses_fixed_argv_and_survives_a_missing_binary`.

## Next Phase Readiness

- Ready for 08-16 (the checkpointed real run). Command shape is in the script docstring; the real run needs `--num-workers-list 2,4`, all three `--encoder-id`s, `--device cuda --gpu-lease on` and a free GPU; `--thermal-minutes 30` takes the longest. The written file lands in `experiments/benchmarks/phase8_multi_encoder_tcga40x.json` and must be REAL-VERIFIED (a synthetic run is refused there).
- Notes for the 08-16 operator: TCGA-mode `configs[]` are cold passes (slower than CMU-1's), the thermal loop uses 2 workers, and the trailing partial thermal window is kept only if it spans at least half an interval.
- No GPU step ran in this plan (all tests CPU, tmp dirs); no `gpu_busy` occurred.

## Self-Check: PASSED

- Files exist: `experiments/benchmarks/benchmark_feature_extraction.py`, `experiments/tests/test_benchmark_multi.py`.
- Commits exist: `3173898`, `e9a72a7`, `bf86f33`, `252fcb2`.
- Acceptance greps: `"--auto-select"` count 1, `allow_relax=False` count 1, `cohort_parameters` count 5, `shell=True` count 0, `POSIX_FADV_DONTNEED` count 1.
- `cd experiments && pytest tests -q`: 475 passed.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
