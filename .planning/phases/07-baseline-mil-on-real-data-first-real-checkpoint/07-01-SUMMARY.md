---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 01
subsystem: experiments
tags: [real-data, full-cohort, extraction-pins, gpu, resnet, prepare, bas-01]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-09 prepare_features.py batch CLI (--preflight, --extractions-out); 07-04 cohort_batch (route_failure, check_prepare_report, write_cohort_extractions); 07-14 pilot (adopted num_workers 4)"
provides:
  - "Git-ignored experiments/runs/tcga_nsclc_prepare_resnet_v1/{prepare_report.json, run_manifest.json}: 150/150 cohort slides ok on pinned extractions, REAL-VERIFIED, label-free scan clean"
  - "Git-ignored data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json (+ .sha256): cohort-extractions/1.0 registry carrying the final dataset and label sha, input of the split freeze (07-02) and Phases 8, 9, 16"
  - "Measured full-cohort extraction numbers (wall clock, patches, rates) from a real 150-slide run under one GPU lease"
affects: [07-02, 07-10, 07-11, 07-12, phase-08, phase-09, phase-14, phase-16]

estimate_ref: "plan estimate tokens 50000 (low confidence)"
actuals:
  tokens: 1900
  tasks: 3
  commits: 0

tech-stack:
  added: []
  patterns:
    - "Multi-hour real run launched detached (nohup) and watched with bounded polls; only counts and slide_ids reach the log read"
    - "No replacement needed: cohort yaml and SHA256SUMS.v1 left untouched, no tracked file changed by the run"

key-files:
  created: []
  modified: []

key-decisions:
  - "Task 1 reply approve-run-only was honoured literally: the run had zero failures, so the stop-before-replacement branch was never reached and the Phase 6 loop was not started"
  - "Full run used --num-workers 4 as adopted by the 07-14 worker trial"

requirements-completed: [BAS-01]

coverage:
  - id: D1
    description: "Every one of the 150 cohort slides (120 dev, 30 test, label-free) has a Phase 2 manifest and a resnet50 feature cache on a pinned extraction: prepare_report.json status ok x150, extraction_id and feature_id on every row, passes check_prepare_report, REAL-VERIFIED run manifest, clean label-free scan"
    requirement: BAS-01
    verification:
      - kind: other
        ref: "plan Task 3 automated verify (report 150/0/150, registry sha256 sidecar, label sha equals task yaml, qc_final complete, build_selection.py verify exit 0, registry git-ignored)"
        status: pass
      - kind: other
        ref: "wsi_ai.datasets.cohort_batch.check_prepare_report(report) returned None (accepted); wsi_ai.evaluation.cv_analysis.scan_run_dir(run dir, check_test_ids=False) clean, 2 files, 0 hits"
        status: pass
    human_judgment: false
  - id: D2
    description: "cohort_extractions_v1.json and sidecar written with the final dataset_sha256 and label_csv_sha256 (same 12-hex prefix as the task yaml), git-ignored; the cohort was not changed so no replacement, yaml or checksum commit was needed"
    requirement: BAS-01
    verification:
      - kind: other
        ref: "git check-ignore on the registry exit 0; git status shows no tracked change under data/ or experiments/configs"
        status: pass
    human_judgment: false
  - id: D3
    description: "The BAS-01 full-cohort part is REAL-VERIFIED for the resnet50 ImageNet engineering encoder only; whether 7656.9 s against the 1.39 h / 2.48 h projections is acceptable for later multi-encoder phases is a planning judgment"
    requirement: BAS-01
    verification: []
    human_judgment: true
    rationale: "Throughput planning for Phase 8/14 reads these measured numbers; no test asserts them"

duration: 2h 16m
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 01: Full 150-slide TCGA-NSCLC preparation Summary

**All 150 cohort slides (120 dev, 30 test) were prepared on pinned extractions under one GPU lease in 7656.9 s (2.13 h, 4 workers): 150 ok, 0 failed, 1,534,322 patches, so the pinned registry `cohort_extractions_v1.json` exists with the final dataset sha and no replacement loop was needed.**

## Performance

- **Duration:** 2h 16m (preflight, 7656.9 s run, post-run checks, both test suites)
- **Started:** 2026-10-15T13:38:57Z
- **Completed:** 2026-10-15T15:55:00Z (approximate)
- **Tasks:** 3 (1 decision checkpoint, 1 tracer, 1 auto)
- **Files modified:** 0 tracked (all outputs are git-ignored by design)

## Task 1 - user decision (recorded verbatim)

The decision checkpoint ("Approve the full 150-slide preparation and the replacement policy", `gate="blocking-human"`) was presented by the orchestrator before dispatch. The user's reply, verbatim:

> approve-run-only

Meaning, as handed over: run the full D-10 preparation; if any replaceable failure occurs, do not start the Phase 6 replacement loop, stop and return a blocking-human checkpoint. No failure occurred, so that branch was not triggered. No commit belongs to Task 1.

## Accomplishments

- **Precondition (read-only):** main checkout (`git-dir` equals `git-common-dir`), `experiments/benchmarks/tcga_resnet_pilot.json` tracked, GPU 336 MiB used of 4096 MiB, 8 GiB RAM available, no `prepare_features` process, no lock holder.
- **Preflight (exit 0), all ten lines PASS:** task config, dataset load (150 slides), label sha, `qc_final_v1.json` status complete, slides present 150/150 (partition all), encoder weights, patch config equals `PATCH_DEFINITION` with `--min-patches 50`, processed dir writable, `gpu_lock` path, holder none.
- **Full run (Task 2):** the D-10 command with `--num-workers 4`, `--partition all`, `--device cuda`, `--report` into the git-ignored run dir and `--extractions-out` into `data/splits/tcga_nsclc_luad_lusc/`. Result `Done: 150 ok, 0 failed in 7656.9 s` (2.127 h); the registry was written (the CLI writes it only when every slide is ok, so the run exited 0). Lease acquired with wait 0.0 s and held 7656.848 s; Ollama had nothing loaded (`loaded_before` empty, nothing unloaded).
- **Report content (counts only):** statuses ok 150; partitions dev 120 and test 30; 150 distinct slide_ids; `extraction_id` and `feature_id` on 150 rows; `error_code` set on 0 rows; mag class 40x 142 and 20x 8; compression J2K 81 and JPEG 69; report `patch_config.num_workers` 4.
- **Cache hits:** `from_cache` true on 10 rows (the ten pilot slides, whose pilot caches were reused with `feature_cache_hit` and `manifest_reused` both 10), so 140 slides were extracted in this run.
- **Measured numbers (from the report rows):**
  - patches: total 1,534,322; per slide median 10,434.5, min 663, max 28,345
  - patches/s over the 140 newly extracted slides: median 159.09, min 107.24, max 526.39
  - read_wait_share over the 140 new slides: median 0.7018, max 0.7994
  - peak process RSS (max) 1,875,697,664 B; peak GPU memory allocated (max) 294,634,496 B
  - wall clock 7656.9 s against the pilot projections 1.39 h (adopted-rate upper bound) and 2.48 h (2 workers): the measured 2.13 h lies between them, closer to the conservative bound.
- **Honesty and hygiene:** the run manifest (`run-manifest/1.0`, kind `prepare`) has `honesty_level` REAL-VERIFIED; `check_prepare_report` accepts the report; `scan_run_dir(..., check_test_ids=False)` over the run dir is clean (2 files, 0 identifier hits); the report and registry are git-ignored (`git check-ignore` exit 0).
- **Registry (Task 3):** schema `cohort-extractions/1.0`, 150 slides; sidecar sha256 equals the file sha256; registry sha prefix `831e48e831df` (12 hex); `prepare_report_sha256` recorded; final `cohort_id` `coh_753356f030c51ef1`, label sha prefix `753356f030c5`, and the registry `dataset_sha256` and `label_csv_sha256` both equal the task yaml's (same prefix); `qc_final_v1.json` status complete; `build_selection.py verify` exits 0.
- **Failures by code and route (Task 2/3 acceptance):** none. Counts per D-07 code: all zero; replace route 0, refetch route 0, fix_and_rerun route 0.
- **Fixes applied:** none. **Replacement iterations:** none (the cohort yaml and `SHA256SUMS.v1` were not touched).
- **BAS-01:** full-cohort part at R (REAL-VERIFIED, resnet50 ImageNet engineering encoder).

## Task Commits

1. **Task 1: approval decision** - no commit (recorded above)
2. **Task 2: full cohort run** - no commit (outputs git-ignored; task yaml untouched)
3. **Task 3: failure routing and registry verification** - no commit (no failure, no replacement)

**Plan metadata:** the `docs(07-01)` close-out commit that follows this file.

## Files Created/Modified

- None tracked. Git-ignored outputs: `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`, `experiments/runs/tcga_nsclc_prepare_resnet_v1/run_manifest.json`, `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` and `.sha256`, and the 140 new slide manifests and feature caches under `data/processed`.
- `git status --porcelain` after the run shows only the two orchestrator-owned files (`.planning/config.json`, `.planning/milestone.lock`), which were not staged.

## Decisions Made

- `approve-run-only` meant no replacement loop even on failure; the situation did not arise, so the cohort id and checksums are unchanged and no user decision on replacements is pending.
- The full run reused the 07-14 adopted `--num-workers 4` and finished at 2.13 h, within the 1.39 to 2.48 h bounds of the pilot projection.

## Deviations from Plan

None - plan executed exactly as written. (The 07-14 note that the worker-trial command rejects `--report` did not apply: this run is the cohort command, which takes `--report`.)

## Issues Encountered

- None. The background run's own exit status was not read directly because it ran in a separate shell; it is established by the last stdout line (`150 ok, 0 failed`), the existence of the registry (written only when every slide is ok) and the preceding verification.

## Verification runs

- Task 3 automated verify: `150 0 150`, `ok`, `build_selection.py verify` exit 0, registry git-ignored.
- `experiments` suite after the run: 365 passed. `src/ai` suite after the run: exit 0 with 1 skipped (the Linux `/proc` test), unchanged. No test ran in parallel with the GPU run. `git status` shows no tracked change under `data/` or `experiments/`.

## Known Stubs

None.

## Threat Flags

None. T-07-58 (silent cohort change) not triggered: no replacement happened, cohort id and checksums unchanged. T-07-59: this SUMMARY and every command output read carry counts, codes and the registry/label sha prefixes only (the per-slide log lines show slide_ids; none are reproduced here). T-07-60: user approval, lease with exit 5 on contention (not hit), GPU free again afterwards (325 MiB used) and no background process left running.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- `cohort_extractions_v1.json` is in place for the split freeze (07-02) and `freeze_cv_split.py`; the sha256 sidecar and the dataset sha agree with the committed task yaml.
- Phases 8, 9 and 16 can pin extractions from the same registry; resnet caches for all 150 slides are in `data/processed`.
- Measured full-run rate (median 159.09 patches/s, read-wait median 0.7018) is the input for planning multi-encoder passes in Phases 8 and 14: the extraction is dominated by slide reads (J2K 81 slides), not by the GPU.

## Self-Check: PASSED

- Files exist: registry, sidecar, `prepare_report.json`, `run_manifest.json`; this SUMMARY.
- No commits belong to this plan's tasks (nothing tracked changed); `git status` confirms.
- Task 3 verify, `build_selection.py verify`, `check_prepare_report`, label-free scan, both suites: pass.
- No background process left running (`ps` shows none for prepare_features or pytest).

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
