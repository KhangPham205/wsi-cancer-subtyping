---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 13
subsystem: cv-runner-cli
tags: [run-cv, site-preserved-cv, oof, test-lock, xr-01, xr-12, gpu-lease, pre-registration-guards, resume]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-06 cv_analysis.scan_run_dir, 07-08 frozen split + site_cohort_fixtures.run_cv_world, 07-10 run_cv_unit / CVContext / protocol functions, 07-16 TrainingDivergedError"
provides:
  - "experiments/run_cv.py: CV mode, --preflight, --check-protocol, --resume, --repeats, --folds, lease flags; one gpu_session per invocation"
  - "experiments/cv_common.py: exit constants, CliError, config/inputs loaders, build_cv_context, unit_specs, write_cv_manifest, check_preregistration, lock_status, Report, check_protocol (shared with refit_model.py, analyze_cv.py, Phase 9)"
  - "experiments/configs/tcga_nsclc_v0_cv.yaml (D-14 V0 config, split pin null until 07-02)"
  - "site_cohort_fixtures.make_v2_protocol / write_v0_config"
affects: [07-02, 07-14, 07-15, 07-17, 07-18, 07-20, 07-21, phase-09, phase-16]

actuals:
  tokens: 26500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One gpu_session per CLI invocation; the lease reaches units through ctx.lease and units never acquire"
    - "Held-out lock read only through TestLock.from_cv_split_dict(<loaded split mapping>), keyed by test.slide_ids_sha256; the split-file sha is provenance"
    - "Typed runtime failures (GpuBusyError, MissingFeaturesError, TestAccessRefused, ...) mapped to the shared D-05 exit table by one context manager"
    - "Per-unit oof.jsonl so --resume rebuilds cv/oof_predictions.jsonl without retraining"

key-files:
  created:
    - experiments/run_cv.py
    - experiments/cv_common.py
    - experiments/configs/tcga_nsclc_v0_cv.yaml
  modified:
    - src/ai/tests/site_cohort_fixtures.py
    - experiments/tests/test_run_cv.py

key-decisions:
  - "Synthetic provenance builds FeatureSelectors from encoder id and patch signature only; trained provenance pins the installed weights sha and the encoder's preprocessing fingerprint (synthetic caches carry placeholder identities)"
  - "Honesty is TRAINED-ON-REAL only for trained provenance on a real cohort; every other combination is SYNTHETIC-TESTED, and a real cohort with synthetic provenance exits 2"
  - "--check-protocol is structural (frozen validity, training-defaults pin, cv mapping, v2 amendment and shared hparams when v2); the mode-specific requirement (v1 for pilot G, v2 for CV) lives in --preflight and the run"
  - "--preflight exits 4 when the held-out lock count is not 0 (shared table meaning), 3 on an integrity failure or a legacy lock key, else 2"
  - "Unit training logs go to stderr so stdout stays one JSON summary; a diverged run prints its summary and then exits 1 with {error: training_diverged, n_failed, units}"
  - "Manifest status is units_failed when a unit diverged; test_ids_absent is always set by update_run_manifest after the scan"

patterns-established:
  - "Checks are small functions that raise CliError(code) (2 state, 3 integrity, 4 test access); preflight and --check-protocol collect them as PASS/FAIL lines through Report"
  - "A feature preflight over every development slide at its pinned extraction runs before the lease and before a run directory exists"

requirements-completed: [BAS-02]

coverage:
  - id: D1
    description: "run_cv.py trains every unit of the frozen split through run_cv_unit in ONE gpu_session (acquire once, update_holder after each unit, release once); units never acquire"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_run_cv_holds_one_lease_per_invocation"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_run_cv_cv_mode_writes_units_oof_manifest"
        status: pass
    human_judgment: false
  - id: D2
    description: "Run directory layout and manifest keys (units, OOF, byte copies, no split copy, inputs, test_lock, units, test_ids_absent) with dev-only pinned features and a run-dir leak scan"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_run_cv_cv_mode_writes_units_oof_manifest"
        status: pass
    human_judgment: false
  - id: D3
    description: "Held-out lock keyed by test_set_sha256 (XR-01): path and count independent of the split file sha, legacy split-sha lock exits 3, non-zero count exits 4"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_preflight_lock_key_is_test_set_sha256"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_run_cv_refuses_test_in_eval_sets"
        status: pass
    human_judgment: false
  - id: D4
    description: "Pre-registration guards: v2 + amendment against the pilot copy, training-defaults sha, shared hparams, split pin; real cohorts also recipe equality and git tracked/clean; pilot-G mode implemented in the same check"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_cv_refuses_v1_protocol_or_bad_amendment"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_real_cohort_requires_recipe_and_committed_files"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_real_run_with_null_split_pin_exits_2"
        status: pass
    human_judgment: false
  - id: D5
    description: "Exit-code table: 5 gpu_busy never trains on the CPU and is distinct from 6 missing/non-pinned features; 2 for lease off with cuda, a --resume path outside the runs dir; 1 for a diverged unit"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_run_cv_gpu_busy_exit_5_distinct_from_missing_features_exit_6"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_missing_features_exit_6"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_lease_off_requires_cpu_device"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_run_dir_outside_runs_root_refused"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_run_cv_diverged_unit_exit_1"
        status: pass
    human_judgment: false
  - id: D6
    description: "--resume skips complete units, retries failed ones, refuses another config sha (3); the V0 config equals the paper defaults and has no learning rate"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_resume_skips_completed_units"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_run_cv.py#test_v0_config_training_matches_paper_defaults"
        status: pass
    human_judgment: false
  - id: D7
    description: "A real V0 cross-validation on the frozen 150-slide cohort (GPU, pinned real features, committed v2 protocol) has not been run"
    requirement: BAS-02
    verification: []
    human_judgment: true
    rationale: "This plan builds the CLI and proves it on SYNTHETIC-TESTED fixtures only; the real freeze, pilot G and the real CV run are 07-02, 07-17 and 07-21."

duration: 28min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 13: run_cv CLI Summary

**`experiments/run_cv.py` runs the frozen site-preserved V0 cross-validation through `run_cv_unit` inside one GPU session per invocation, behind pre-registration checks, a test lock read by `test_set_sha256`, the D-05 exit table, resume, and an end-of-run leak scan.**

## Performance

- **Duration:** about 28 min
- **Started:** 2026-10-15T12:34:00Z (approximate)
- **Completed:** 2026-10-15T13:02:00Z
- **Tasks:** 3 (1 tracer, 2 TDD-style)
- **Files modified:** 5 (3 created)

## Accomplishments

- **CV mode end to end (tracer).** On the synthetic 8-site world: v2 protocol, frozen split, pinned features, 6 units (3 folds x 2 repeats) in one session, per-unit `report.json` + `oof.jsonl` + 1.1 checkpoint, `cv/oof_predictions.jsonl` (n_dev x 2 rows, `patient_key`, no `patient_id`, each dev slide once per repeat), a manifest with `inputs`, `test_lock`, `units`, `test_ids_absent: true`, honesty `SYNTHETIC-TESTED`, no copy of `cv_split_v1.json`, and no test id or test patient key anywhere in the run dir. The newer decoy cache of two slides is provably not used (pins win).
- **Guards before training.** `check_preregistration` (v2, amendment against the pilot run's byte copy and the split / held-out shas it recorded, training-defaults sha, shared hparams, cv mapping; real cohorts also recipe equality with the paper defaults and git tracked-and-clean files); `lock_status` (legacy split-sha lock exits 3, count != 0 exits 4); a development-only feature preflight at the pinned extractions (exit 6) before the lease or a run dir exists; units carrying a test id are refused (exit 4) before anything trains.
- **Exit table.** 0/1/2/3/4/5/6 with stderr JSON payloads; 5 (`gpu_busy`) never trains on the CPU and is tested to be distinct from 6 (XR-12); lease `off` with a cuda device and a `--resume` outside the runs dir exit 2.
- **Resilience.** A diverged unit writes `failure.json` and the run continues, then exits 1 after the manifest; `--resume` skips units whose report (same config sha), OOF rows and checkpoint exist, retries failed units and refuses another config sha (exit 3).
- **Preflight and protocol check.** `--preflight` prints PASS/FAIL per item (config, inputs, split pin, protocol state for the mode, legacy lock, `test_lock: <rel> key=test_set_sha256 access_count=<n>`, gpu lock path and holder, features, `slides_qc.csv` columns for real cohorts) without touching CUDA; `--check-protocol` validates the protocol, its training-defaults pin and the cv mapping.

## Real `--check-protocol` output (live protocol is still the template)

```
$ python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --check-protocol
FAIL protocol: cohort_id: must be non-null in a frozen protocol; label_csv_sha256: must be a 64-hex sha256 in a frozen protocol; status: must be frozen; task_id: must be non-null in a frozen protocol
exit=2
```

`--preflight` on the same config exits 2 with `FAIL inputs: The frozen CV split does not exist; run freeze_cv_split.py first.` (no split exists yet). 07-02 re-runs both after the freeze.

## Task Commits

1. **Task 1 (tracer): CV mode end to end on the synthetic site world** - `3a3b08e` (feat). Tracer gate: auto mode, `<verify>` re-run after the commit and passed ("Tracer verified end-to-end - expanding").
2. **Task 2: pre-registration checks, lock key, preflight / check-protocol, exit-code table** - `d203aa6` (feat)
3. **Task 3: one lease per invocation, divergence recording, resume, paper-default config check** - `4602b6a` (feat)

**Plan metadata:** recorded in the docs(07-13) commits that follow this file.

## Files Created/Modified

- `experiments/run_cv.py` - the CLI (main flow, `--preflight`, `--check-protocol`, `--resume`, error mapping)
- `experiments/cv_common.py` - shared helpers (config, inputs, context, unit specs, manifest, pre-registration, lock, reports)
- `experiments/configs/tcga_nsclc_v0_cv.yaml` - D-14 V0 config, `cv.split_sha256: null` until 07-02
- `src/ai/tests/site_cohort_fixtures.py` - `make_v2_protocol`, `write_v0_config`, `PATCH_EXTRACTION`
- `experiments/tests/test_run_cv.py` - 18 new tests (tracer, 10 CONTEXT names, `test_check_protocol_reports_shas`, `test_run_cv_diverged_unit_exit_1`, and extra guard tests)

## Decisions Made

See `key-decisions` above. The plan's own decisions (run ids `cv_v0`, manifest written once at the end, per-unit `oof.jsonl`, shared helpers in `cv_common.py`, exit constants) were followed as written.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Feature-preflight `MissingFeaturesError` escaped the exit-code mapping**
- **Found during:** Task 2 (`test_missing_features_exit_6`)
- **Issue:** The development-slide preflight ran outside the `try` that mapped runtime errors, so a missing pinned cache raised a traceback instead of exit 6.
- **Fix:** One `_runtime_errors()` context manager maps `GpuBusyError`, `TestAccessRefused`, `MissingFeaturesError`, `FeatureIdentityError`, `GpuLeaseConfigError`, `ValueError` and wraps both the preflight and the GPU session.
- **Files modified:** `experiments/run_cv.py`
- **Committed in:** `d203aa6`

**2. [Rule 2 - Missing critical] Extra integrity checks in `check_preregistration` / `load_cv_inputs`**
- **Found during:** Task 2
- **Issue:** The plan lists the amendment, defaults, shared-hparams and git checks, but a run could still start from a split frozen under another protocol, a registry other than the one the split pinned, or a recipe edited in the config.
- **Fix:** Added: split `extra.cohort_extractions_sha256` and `extra.extraction_ids` equal the registry (3); the amendment's `cv_split_sha256` / `test_set_sha256` equal the loaded split's (3); the split's `extra.eval_protocol_sha256` equals the amendment's `from_sha256` (v1 file sha for pilot G) (3); the protocol `cv` block equals the split's config (3); the protocol `task_id` equals the task's (3); for real cohorts the training and model keys equal `train_paper_defaults.yaml` (device excluded) (2). All covered by tests.
- **Files modified:** `experiments/cv_common.py`, `experiments/tests/test_run_cv.py`
- **Committed in:** `d203aa6`

**3. [Plan note] Synthetic selectors do not pin weights or preprocessing**
- **Found during:** Task 1
- **Issue:** `resnet50_trunc_imagenet` is a known encoder, so `train_mil._build_selector` would pin its real preprocessing fingerprint, which the synthetic caches (`fp-...` placeholders) never match.
- **Fix:** For synthetic provenance the selector matches on encoder id and patch signature only; trained provenance still pins weights sha and fingerprint.
- **Files modified:** `experiments/cv_common.py`

**4. [Plan note] Preflight and `--check-protocol` semantics**
- The plan says preflight exits 0 / 2 / 3. A non-zero held-out lock count prints `access_count=<n>` and exits 4 (the table's "test access refused"), which the XR-01 test reads on a second run. `--check-protocol` is mode independent (v1 reports "pilot-G amendment is still pending" and passes; v2 additionally checks amendment and shared hparams); the v1/v2 requirement per mode lives in `--preflight` and the run. `--pilot-g` is accepted only to select the preflight mode; the pilot run itself and `--record-pilot-g` stay with 07-17.

**5. [Plan note] Unit training logs go to stderr**
- Per-epoch lines from `run_training` would otherwise precede the stdout JSON summary; they go to stderr so stdout is exactly one JSON object.

---

**Total deviations:** 5 (1 Rule 1 bug found by a test, 1 Rule 2 addition, 3 plan notes)
**Impact on plan:** No scope creep; every locked decision and acceptance criterion holds.

## Issues Encountered

- A frozen split cannot be created twice in one test world (the isolated `WSI_SPLITS_DIR` is per test), so the "v1 pending" and "v2" `--check-protocol` cases are separate tests.
- The XR-01 variants (other repeat-1 seed, re-serialised key order) change the split file sha, so their preflight exits 3 on the amendment / protocol items while the printed lock line stays identical, which is what the test asserts.

## Verification

- `experiments/tests/test_run_cv.py` + `test_train_mil_contracts.py`: 38 passed; full experiments suite 365 passed; `src/ai` suite green (progress output ends at 100 percent with no failure; 1 skip, `tests/test_filelock.py:133`).
- Acceptance greps: `gpu_session(` count in `run_cv.py` is 1; `test_policy: locked` and `split_sha256: null` print one line each in the V0 config; `from_cv_split_dict` is in `cv_common.py`; no `shell=True` in either module; all CONTEXT test names exist and pass.

## Known Stubs

None. The only deliberately unfilled value is `cv.split_sha256: null` in the V0 config, pinned by 07-02 after the real freeze; a real run with a null pin exits 2 (tested).

## Threat Flags

None. T-07-46 (dev filter, unit guard, lock count 0, legacy lock 3, run-dir scan), T-07-47 (pre-registration before training), T-07-48 (split pin, no split copy), T-07-49 (one session, exit 5, no CPU fallback), T-07-50 (`--resume` via `resolve_run_dir`, exit 2) and T-07-51 (scan, `data.source: cohort`) are implemented and tested. The CLI reads local config, split, registry and feature caches and writes only below the runs directory.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-17 adds `--pilot-g` / `--record-pilot-g`, the amendment recorder, `cv/summary.json` (must refuse an incomplete run: `manifest.units.total` vs `completed`) and the analysis call; 07-15 / 07-18 import `cv_common`.
- 07-02 pins `cv.split_sha256` after the real freeze and re-runs `--check-protocol` / `--preflight` (both currently exit 2 on the real files, as expected).

## Self-Check: PASSED

- Files exist: `experiments/run_cv.py`, `experiments/cv_common.py`, `experiments/configs/tcga_nsclc_v0_cv.yaml`, `src/ai/tests/site_cohort_fixtures.py`, `experiments/tests/test_run_cv.py`.
- Commits found in `git log`: 3a3b08e, d203aa6, 4602b6a.
- Plan-level verification re-run: experiments suite (365 passed) and src/ai suite green; real `--check-protocol` output recorded above.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
