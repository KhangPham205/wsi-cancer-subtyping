---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 09
subsystem: experiments
tags: [batch-prepare, gpu-lease, failure-codes, pilot, extraction-pins, preflight, c-03, r-25, r-26, privacy]

requires:
  - phase: 05-evaluation-protocol-and-cv-splits
    provides: gpu_session (lease, Ollama unload, headroom), wsi_ai.runtime.paths, write_run_manifest, validate_lease_mode
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-04 cohort_batch (classify_failure, redact_error, select_pilot, build_pilot_benchmark, check_prepare_report, write_cohort_extractions), 07-05 privacy hardening, 07-06 cv_analysis.scan_run_dir, 07-19 WSI_* suite isolation"
provides:
  - "experiments/prepare_features.py reworked into the D-05..D-10 batch CLI: CWD-independent path defaults, per-slide D-07 failure codes, prepare-report/1.0, --pilot, --benchmark-out, --worker-trial-of, --extractions-out, --allow-cpu, --preflight, prepare run manifest"
  - "experiments/tests/test_prepare_features_batch.py: 16 tests on synthetic tiled TIFFs (the 9 CONTEXT 07-01 script tests plus 7 supporting)"
  - "experiments/tests/test_benchmark_json_hygiene.py: MEASUREMENT_SCHEMAS, _check_benchmark and the PHASE7_PILOT key-tree rule (C-03)"
affects: [07-10, 07-11, 07-12, 07-14, 07-01, phase-08, phase-09, phase-14, phase-16]

actuals:
  tokens: 22942
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "One GPU session per invocation (_extract_rows) shared by the cohort run and the worker trial; every failure is a coded report row, never an exception"
    - "The written report holds repo-relative paths only; the absolute resolved paths go to the last stdout JSON line"
    - "Output paths are vetted before any work: synthetic runs cannot reach experiments/benchmarks, the registry must lie in the splits dir, a worker trial needs an empty explicit processed dir"
    - "cohort_batch reads report rows as rows; the file keeps the legacy slides key and a thin _cohort_view adapter bridges them"

key-files:
  created:
    - experiments/tests/test_prepare_features_batch.py
  modified:
    - experiments/prepare_features.py
    - experiments/tests/test_benchmark_json_hygiene.py
    - experiments/tests/test_gpu_lease_cli.py

key-decisions:
  - "The written report keeps the legacy slides[] key (test_experiment_scripts reads it); cohort_batch's rows view is built on the fly by _cohort_view, so the file is not duplicated"
  - "The report keeps the Phase 5 gpu_session block next to the D-05 lease and ollama_unload blocks (test_gpu_lease_cli reads gpu_session)"
  - "The report patch_config carries the nine PHASE7_PILOT keys plus resolution_mode and native_level: they identify an extraction and therefore belong in the pin; the committed benchmark selects only the nine"
  - "--extractions-out must lie inside splits_dir() (registry carries internal ids and stays git-ignored, R-43)"
  - "A worker trial that produced a failed slide leaves the benchmark unchanged and exits 1; the trial block gains num_workers_tried and a note about the OS page cache"
  - "Preflight holder line is informational (PASS even when held): a held lock surfaces as gpu_busy exit 5 at run time, not as a preflight failure"

patterns-established:
  - "Preflight prints PASS|FAIL <item> per line and exits 0 or 2; it never initialises CUDA and never creates a directory"
  - "Run manifest kind prepare is written only when the report's directory lies strictly inside experiments_runs_dir(); the label-free scan decides exit 4"

requirements-completed: [BAS-01]

coverage:
  - id: D1
    description: "Batch prepare reports every slide with a D-07 code and runtime numbers, keyed by slide_id, repo-relative paths only, legacy keys kept, no slide_ref or file name on stdout or in the report"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_report_rows_have_runtime_fields_keep_legacy_keys_no_slide_ref"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_missing_slide_reported_per_slide_not_fatal"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_too_few_patches_reported_with_code"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_partition_dev_excludes_test_rows"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_experiment_scripts.py#test_prepare_features_on_synthetic_slides"
        status: pass
    human_judgment: false
  - id: D2
    description: "Lease then Ollama unload then headroom precede resolve_device and load_encoder; --allow-cpu refuses a silent CPU fallback; --gpu-lease off needs cpu; paths independent of the CWD; --preflight prints the absolute gpu lock path and holder; prepare run manifest with a clean label-free scan"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_lease_and_unload_precede_device_resolution"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_refuses_silent_cpu_fallback"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_gpu_lease_off_requires_device_cpu"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_paths_independent_of_cwd_and_preflight_lock_path"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_preflight_real_cohort_items"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_prepare_run_manifest_and_scan"
        status: pass
    human_judgment: false
  - id: D3
    description: "Pilot benchmark JSON is public (assert_committed_json_clean, PHASE7_PILOT key tree, role labels only, sources = artifact_ref of the written pilot report); synthetic runs may not write into experiments/benchmarks; the worker trial rewrites the benchmark; cohort_extractions_v1.json is written only when every slide is ok"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_pilot_benchmark_json_public"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_benchmark_out_refuses_committed_dir_for_synthetic"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_worker_trial_rewrites_benchmark"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_prepare_features_batch.py#test_extractions_out_written_only_when_all_ok"
        status: pass
    human_judgment: false
  - id: D4
    description: "Benchmark hygiene guard accepts bench-tcga-prepare/1.0, phase8_multi_encoder_benchmark/1.0 and phase8-benchmark-ids/1.0, requires the PHASE7_PILOT key tree and a clean committed-JSON scan, and still rejects any other unknown schema"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py#test_benchmark_envelope_accepts_measurement_schemas"
        status: pass
    human_judgment: false
  - id: D5
    description: "The real preflight passes on this host (150 slides present, label sha, qc_final complete, weights, PATCH_DEFINITION with --min-patches 50, gpu lock path, holder none)"
    requirement: BAS-01
    verification:
      - kind: other
        ref: "python experiments/prepare_features.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-patches 50 --partition all --device cuda --preflight"
        status: pass
    human_judgment: false

duration: 23min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 09: Batch prepare CLI Summary

**`prepare_features.py` is now the D-05..D-10 batch CLI: CWD-independent paths, a coded report row per slide (D-07 taxonomy, redacted errors, runtime numbers), one `gpu_session` before CUDA with a refused silent CPU fallback, a read-only `--preflight`, a public `--pilot` benchmark with a worker trial, and pinned `--extractions-out` written only when every slide is ok; the hygiene guard accepts the committed measurement schemas.**

## Performance

- **Duration:** 23 min (start stamp not captured at spawn; taken from the first tool call)
- **Started:** 2026-10-15T11:33:00Z (approximate)
- **Completed:** 2026-10-15T11:58:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 (1 new test file, 3 edited)

## Accomplishments

- **Batch preparation:** `--data-dir`, `--processed-dir` and `--weights-dir` default to `raw_data_dir()`, `processed_dir()` and `encoder_weights_dir()`; a relative value resolves against `repo_root()`. The dataset loads with `data_dir=None, require_files=False`, so a missing file or id mismatch is a per-slide row (`slide_missing`, `slide_id_mismatch`), followed by the MPP pre-check (`no_mpp`, `mpp_out_of_tolerance`) and `--min-patches` (default 1; exactly the minimum is ok, one more fails `too_few_patches`). Every row carries `classify_failure` and `redact_error` text, the runtime block of the cache manifest, `partition`, `patient_key`, `grid_candidates`, `from_cache` and, in a pilot run, `pilot_role`. Stdout prints `[i/n] <slide_id>: ok (N patches)` or `failed (<code>)`, never the slide reference.
- **Lease and device:** one `gpu_session(... purpose="batch_features")` per invocation; `--device auto` resolving to CPU exits 2 (`cpu_fallback_refused`) unless `--allow-cpu`; `--gpu-lease off` with a non-cpu device exits 2; `gpu_busy` exits 5. The order acquire, unload, headroom, `resolve_device`, `load_encoder` is asserted with recording fakes.
- **Preflight:** `--preflight` prints `PASS|FAIL <item>` lines (task config, dataset, label sha, qc_final status, slides present, encoder weights, patch definition and `--min-patches 50` for a real cohort, processed dir writable, absolute `gpu_lock`, `holder`) and exits 0 or 2 without CUDA or writes.
- **Pilot and pinned extractions:** `--pilot N` uses `select_pilot` over `slides_qc.csv`; `--benchmark-out` writes `bench-tcga-prepare/1.0` (key tree equal to `PHASE7_PILOT`, role labels only, one `artifact_ref` to the written pilot report, honesty from `is_real_cohort`); synthetic runs cannot write into `experiments/benchmarks/`. `--worker-trial-of` re-extracts the two slowest ok pilot slides in a fresh process and rewrites the benchmark (`num_workers_trial`, projected hours at the adopted rate). `--extractions-out` writes the canonical registry plus sidecar only when every slide is ok (exit 1 otherwise, exit 3 on different pins).
- **Run manifest:** a report strictly inside `experiments_runs_dir()` gets `run_manifest.json` (kind `prepare`, REAL-VERIFIED for a real cohort else SYNTHETIC-TESTED) and the label-free `scan_run_dir` must be clean (exit 4 otherwise).
- **Hygiene (C-03):** `MEASUREMENT_SCHEMAS`, `_check_benchmark` and `test_benchmark_envelope_accepts_measurement_schemas`.

### Real preflight on this host (main checkout, read-only)

```
PASS task config: tcga_nsclc_luad_lusc
PASS dataset load: 150 slides
PASS label sha matches task yaml
PASS qc_final_v1.json status complete
PASS slides present 150/150 (partition all)
PASS encoder weights installed (resnet50_trunc_imagenet)
PASS patch config equals PATCH_DEFINITION and --min-patches 50
PASS processed dir writable
PASS gpu_lock: <repo>/data/jobs/gpu.lock
PASS holder: none
```

Exit 0. The same command from `/tmp` (relative `--task-config`) printed the same lines, so the CLI is CWD independent on the real cohort too. Nothing was prepared or extracted; no GPU or real-data batch run was started.

## Task Commits

1. **Task 1: tracer, one synthetic slide end to end** - `6f6dd13` (feat)
2. **Task 2: lease order, allow-cpu, preflight, CWD independence, run manifest** - `10d55fc` (test, RED), `e8ee7d7` (feat, GREEN)
3. **Task 3: pilot, benchmark, worker trial, extractions, hygiene envelope** - `c5f2600` (test, hygiene guard), `cc4b414` (test, RED), `9286580` (feat, GREEN)

**Plan metadata:** recorded in the `docs(07-09)` commits that follow.

The tracer gate ran in auto-chain mode: the tracer `<verify>` set was re-run after the commit and passed before the expansion tasks (`Tracer verified end-to-end — expanding`).

## Files Created/Modified

- `experiments/prepare_features.py` - the D-05..D-10 batch CLI (about 1000 lines; `prepare_manifest` and the per-slide loop shape are kept, Phase 14 inserts its yield hook at the marked point)
- `experiments/tests/test_prepare_features_batch.py` - 16 tests on synthetic tiled TIFFs (resnet weights from the MAIN checkout, skipped without them)
- `experiments/tests/test_benchmark_json_hygiene.py` - measurement-schema envelope
- `experiments/tests/test_gpu_lease_cli.py` - the summary test follows the path-free report (see deviation 1)

## Decisions Made

See `key-decisions` above. In short: the file keeps `slides[]` and a thin adapter feeds `cohort_batch`; `gpu_session` stays next to the D-05 blocks; extraction identity keys stay in the pin; the registry is confined to the splits dir; a failed worker trial never touches the benchmark.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Existing test asserted the absolute `resolved_paths` inside the written report**
- **Found during:** Task 1 (regression run of `test_gpu_lease_cli.py`)
- **Issue:** `test_prepare_features_summary_has_gpu_session_and_paths` read `report["resolved_paths"]["gpu_lock"]`. D-05 and R-25 require the written report to hold repo-relative paths only, with the absolute block on stdout, so the old assertion encoded the behaviour this plan removes. The file is not in the plan's `files_modified`.
- **Fix:** the test now asserts there is no `resolved_paths` key in the report, that `paths.lock` exists, and that the last stdout JSON line holds `resolved_paths.gpu_lock`. `gpu_session.required` is still asserted.
- **Files modified:** `experiments/tests/test_gpu_lease_cli.py`
- **Verification:** `tests/test_gpu_lease_cli.py` 10 passed
- **Committed in:** `6f6dd13`

**2. [Rule 2 - Missing critical] `--extractions-out` confined to the splits directory**
- **Found during:** Task 3
- **Issue:** the registry carries internal ids and is only git-ignored under `splits_dir()`; a path elsewhere (for example `experiments/benchmarks/`) would put ids into a committable location (R-43, T-07-34). The plan only required `--report` and `--partition all`.
- **Fix:** the path must lie strictly inside `splits_dir()` (exit 2 otherwise); also required: a split column for every selected slide.
- **Files modified:** `experiments/prepare_features.py`
- **Verification:** `test_extractions_out_written_only_when_all_ok`
- **Committed in:** `9286580`

**3. [Rule 2 - Missing critical] Worker-trial guards so a trial cannot become a false measurement**
- **Found during:** Task 3
- **Issue:** a trial into a processed dir that already holds caches would measure cache hits, a trial with a different patch configuration is not comparable, and a failed trial slide would yield meaningless numbers.
- **Fix:** refuse a non-empty or default processed dir, a pilot report of another task or dataset, patch configuration drift, and `--report`; a trial with a failed slide leaves the benchmark unchanged and exits 1. The trial block also records `num_workers_tried` (the adopted `num_workers` alone does not say what was tried).
- **Files modified:** `experiments/prepare_features.py`
- **Verification:** `test_worker_trial_rewrites_benchmark`
- **Committed in:** `9286580`

---

**Total deviations:** 3 auto-fixed (1 bug, 2 missing critical)
**Impact on plan:** all three are correctness or privacy requirements; no scope creep beyond the CLI and its tests.

## Issues Encountered

- `GpuLease.read_holder` named in the plan is the module-level `wsi_ai.runtime.gpu_lease.read_holder`; used that.
- `phase8-benchmark-ids/1.0` is listed in `MEASUREMENT_SCHEMAS` as the plan states, but its sidecar fixture carries internal ids by design (git-ignored, registry profile) and would not pass `assert_committed_json_clean`; the test therefore only asserts the name is documented and exercises the guard with the committed Phase 8 benchmark fixture. Phase 8 decides whether that schema ever appears in `experiments/benchmarks/`.
- Verification runs: `experiments` suite 347 passed (before the final comment-only edit of the trial block key; the two affected tests were re-run green), `src/ai` suite exit 0 (1 skipped, unchanged), `experiments/benchmarks/` untouched after the test run.

## Known Stubs

None.

## Threat Flags

None. The only new process invocation is a fixed-argv `nvidia-smi` query with a 10 s timeout (the idle snapshot, taken before the lease); the new write targets (`--benchmark-out`, `--extractions-out`, run manifest) are covered by T-07-31, T-07-33 and T-07-34 and vetted before any work.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The real pilot (07-14) and the full cohort run (07-01) are single commands of this CLI; the real preflight already passes on this host. The pilot needs `--qc-csv` only if it is not the default `<raw>/tcga_nsclc/qc/slides_qc.csv`, and `--min-patches 50` explicitly.
- `prepare-report/1.0` rows live under `slides`; `cohort_extractions_v1.json` is consumed by `freeze_cv_split.py` (07-08) exactly as written here.
- The worker trial (`--worker-trial-of`) is manual by design: the operator passes an explicit `--processed-dir` under `<repo>/data/cache/` and deletes it afterwards (D-08).

## Self-Check: PASSED

- Files exist: `experiments/prepare_features.py`, `experiments/tests/test_prepare_features_batch.py`, `experiments/tests/test_benchmark_json_hygiene.py`, `experiments/tests/test_gpu_lease_cli.py`.
- Commits found: `6f6dd13`, `10d55fc`, `e8ee7d7`, `c5f2600`, `cc4b414`, `9286580`.
- Acceptance greps: 9 of 9 named CONTEXT tests present, `MEASUREMENT_SCHEMAS` present, `--allow-cpu` and `--preflight` present, `git status --porcelain experiments/benchmarks/` empty.
- TDD gates: RED commits `10d55fc` and `cc4b414` precede GREEN `e8ee7d7` and `9286580`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
