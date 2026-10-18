---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 13
subsystem: evaluation
tags: [sensitivity-split, patient-grouped, xr-02, dr-05, one-split-call, phase5-io]

requires:
  - phase: 07-baseline-mil-cv
    provides: cv_freeze.build_frozen_split / verify_frozen_split, freeze_cv_split.py, the frozen primary split
  - phase: 05-splits
    provides: PATIENT_SENSITIVITY_CV_5X3, CVConfig.from_protocol_cv(sensitivity=True), load_cv_split / write_cv_split
provides:
  - build_frozen_split(..., extra_fields=) and verify_frozen_split(..., extra_fields=) (additive extra keys, existing keys refused)
  - freeze_cv_split.py --grouping {site,patient}, --purpose {primary,sensitivity}, --primary-split PATH
  - patient-grouped sensitivity split cv_split_patient_v1.json with run id tcga_nsclc_cv_split_patient_v1
  - split extra keys purpose and primary_split_sha256; error codes primary_split_mismatch, split_config_drift, test_set_mismatch
affects: [09-23, 09-24, 09-25, 09-26, run_ablation, FUS-05]

actuals:
  tokens: 5100
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "The sensitivity split is derived from the primary split on disk: config equals dataclasses.replace(primary.config, grouping/test_strategy/fold_columns) and the held-out hash is asserted equal BEFORE anything is written"
    - "Mode-dependent constants (split name, run id, sensitivity flag, extra fields) are derived per invocation into the inputs namespace, never by mutating module globals"

key-files:
  created:
    - experiments/tests/test_freeze_sensitivity.py
  modified:
    - src/ai/wsi_ai/tasks/cv_freeze.py
    - experiments/freeze_cv_split.py
    - src/ai/tests/test_cv_freeze.py

key-decisions:
  - "Site (primary) mode refuses --purpose sensitivity and --primary-split with exit 2, symmetric to patient mode requiring both; the plan only specified the patient-side refusals"
  - "A sensitivity split passed as --primary-split, or any non-site primary, is refused with primary_split_mismatch (exit 3), so sensitivity splits cannot be chained"
  - "--verify in sensitivity mode also re-asserts config equality and held-out hash equality against the primary, not only the byte comparison"
  - "The XR-02 test lives in experiments/tests/test_freeze_sensitivity.py (name unchanged) so the plan stays in wave 1"

patterns-established:
  - "Freeze CLI error JSON keeps the shape {error, message, exit_code} for every new refusal"

requirements-completed: [FUS-05]

coverage:
  - id: D1
    description: "A patient-grouped sensitivity split is frozen and byte-verified through the one Phase 5 call (CLI freeze then --verify, own file, sidecar and run manifest)"
    requirement: "FUS-05"
    verification:
      - kind: integration
        ref: "experiments/tests/test_freeze_sensitivity.py#test_patient_freeze_then_verify_tracer"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_freeze_sensitivity.py#test_sensitivity_split_single_phase5_call_and_byte_identical"
        status: pass
    human_judgment: false
  - id: D2
    description: "The sensitivity split cannot change the held-out set or the configuration: primary sidecar check, config-drift and test-set-equality assertions, no overwrite, flag consistency"
    requirement: "FUS-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_freeze_sensitivity.py#test_patient_freeze_requires_primary_split"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_freeze_sensitivity.py#test_patient_freeze_refuses_primary_sha_mismatch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_freeze_sensitivity.py#test_patient_freeze_never_overwrites"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_freeze_sensitivity.py#test_sensitivity_assertions_refuse_config_drift_and_another_test_set"
        status: pass
    human_judgment: false
  - id: D3
    description: "build_frozen_split / verify_frozen_split extra_fields: merged, existing keys refused, None changes no byte (DR-05)"
    requirement: "FUS-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_build_frozen_split_extra_fields_merged_and_conflicts_refused"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 13: Patient-grouped sensitivity split freeze Summary

**freeze_cv_split.py now freezes and byte-verifies the patient-grouped sensitivity split (cv_split_patient_v1.json) through the one Phase 5 call with Phase 5's own config, inheriting the primary split's held-out set and refusing any config or test-set drift before writing.**

## Performance

- **Duration:** 17 min (about 14 min of that was the two full-suite regression runs)
- **Started:** 2026-10-18T03:37:24Z
- **Completed:** 2026-10-18T03:54:07Z
- **Tasks:** 2
- **Files modified:** 4 (1 created, 3 modified)

## Accomplishments

- `cv_freeze.build_frozen_split` and `verify_frozen_split` take keyword-only `extra_fields`; keys merge into the split's `extra` after the Phase 7 keys, an existing key raises `FrozenSplitConfigError`, and `None` leaves every byte as before (DR-05).
- `freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split PATH` loads the primary through `load_cv_split` with its `.sha256` sidecar verified, builds through `build_frozen_split(sensitivity=True)` (config from `CVConfig.from_protocol_cv`, no hand-built `CVConfig`), asserts `split.config == dataclasses.replace(primary.config, grouping="patient", test_strategy="predefined", fold_columns=None)` and equal `test.slide_ids_sha256`, then writes with `write_cv_split(..., extra=)` adding `purpose` and `primary_split_sha256`. Default site mode is byte-identical and keeps run id `tcga_nsclc_cv_split_v1`.
- XR-02 holds for the sensitivity split on the 5x3 synthetic sited cohort: one `make_cv_split` call with the patient config (equal to `PATIENT_SENSITIVITY_CV_5X3`), 15 folds, one refit split, unit seeds `1337 + 100 r + k`, the primary's test hash, `load_cv_split` -> `write_cv_split` reproduces identical bytes and `--verify` exits 0.
- The run manifest of the sensitivity freeze is its own (`tcga_nsclc_cv_split_patient_v1`) with `provenance.purpose` and `provenance.primary_split_sha256`; the primary's manifest and split stay untouched.

Tracer gate auto-approved (user policy: auto-approve if green). The tracer `<verify>` (freeze_sensitivity + run_cv freeze tests, then test_cv_freeze.py) was green after the tracer commit, before Task 2 started.

## Task Commits

1. **Task 1: Freeze and verify a patient-grouped sensitivity split end to end (tracer)** - `7d73fb1` (feat)
2. **Task 2: XR-02 acceptance and the refusal cases** - `794906e` (test)

**Plan metadata:** committed separately as `docs(09-13)` (SUMMARY), then STATE/ROADMAP/REQUIREMENTS.

## Files Created/Modified

- `src/ai/wsi_ai/tasks/cv_freeze.py` - `extra_fields` on build and verify.
- `experiments/freeze_cv_split.py` - three flags, per-mode split name / run id / sensitivity flag, primary loader, drift and test-set assertions (also on `--verify`), provenance fields.
- `experiments/tests/test_freeze_sensitivity.py` - tracer test, XR-02 acceptance test and the refusal cases (6 tests).
- `src/ai/tests/test_cv_freeze.py` - `test_build_frozen_split_extra_fields_merged_and_conflicts_refused`.

## Decisions Made

- Site mode refuses `--purpose sensitivity` and `--primary-split` (exit 2); a sensitivity split or non-site split passed as primary is `primary_split_mismatch` (exit 3). Both are small strictness additions to what the plan listed.
- `--verify` in sensitivity mode re-runs the config and test-set assertions against the primary in addition to the byte comparison, so a replaced primary is noticed at verify time.
- The sensitivity split and run id names are module constants (`SENSITIVITY_SPLIT_NAME`, `SENSITIVITY_RUN_ID`); site mode constants `SPLIT_NAME` and `RUN_ID` are unchanged.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Flag-consistency and primary-kind refusals beyond the plan text**
- **Found during:** Task 1 (CLI design)
- **Issue:** The plan required exit 2 only for patient mode without `--purpose sensitivity` / `--primary-split`. Leaving `--purpose sensitivity` or `--primary-split` valid in site mode would silently ignore them, and a sensitivity split could be used as the base of another one (T-09-45 spirit: the held-out set and pins must come from the primary).
- **Fix:** Site mode refuses both flags (exit 2); `_load_primary` refuses a split whose `extra.purpose` is `sensitivity` or whose grouping is not `site` (exit 3 `primary_split_mismatch`); `_verify` re-asserts config and test-set equality against the primary.
- **Files modified:** experiments/freeze_cv_split.py, experiments/tests/test_freeze_sensitivity.py
- **Verification:** `test_patient_freeze_requires_primary_split`, `test_patient_freeze_never_overwrites`
- **Committed in:** 7d73fb1, 794906e

---

**Total deviations:** 1 auto-fixed (1 missing critical)
**Impact on plan:** Strictly tightening, no scope creep; default site mode behavior and bytes are unchanged (existing Phase 7 freeze tests pass unchanged).

## TDD note

Task 2 is marked `tdd="true"`, but its behavior (CLI paths, assertions, `extra_fields`) was implemented in the tracer task as the plan structured it, so the Task 2 tests passed on first run and there was no separate RED commit. They are acceptance tests over the tracer's implementation, not a failing-first cycle.

## Issues Encountered

- `ruff check` from the repository root flags the import order of `import freeze_cv_split` in the new test (the repo's lint convention is run from `experiments/`, where `test_run_cv.py` and the new file both pass). No change made.

## Verification

- `experiments`: `tests/test_freeze_sensitivity.py tests/test_run_cv.py -k "freeze or sensitivity"` 2 passed; `tests/test_freeze_sensitivity.py` 6 passed; full suite 493 passed.
- `src/ai`: `tests/test_cv_freeze.py` 14 passed; full suite 1640 passed, 1 skipped (test_filelock.py:133).
- Acceptance greps: `"--primary-split"` count 1, `extra_fields` count 10 in cv_freeze.py, `CVConfig(` count 0 in freeze_cv_split.py, XR-02 test name count 1.
- Real frozen Phase 7 split files and sidecars under `data/splits/` are byte-identical before and after the suites (md5 compared).

## Known Stubs

None.

## Threat Flags

None - the surface added (reading a primary split, writing one more file under the splits dir) is covered by T-09-44..T-09-47.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The real cohort's `cv_split_patient_v1.json` has not been frozen here: freezing it is a real-data step for a later plan (09-23..09-26 family); this plan delivered the tool and its XR-02 acceptance on synthetic data only. Nothing in this summary is a performance claim.

## Self-Check: PASSED

- FOUND: experiments/tests/test_freeze_sensitivity.py, experiments/freeze_cv_split.py, src/ai/wsi_ai/tasks/cv_freeze.py, src/ai/tests/test_cv_freeze.py
- FOUND commits: 7d73fb1, 794906e

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
