---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 08
subsystem: evaluation
tags: [frozen-split, cv-split-json, extraction-pins, xr-02, r-41, d-13, synthetic-fixtures]

requires:
  - phase: 05-evaluation-protocol-and-cv-splits
    provides: make_cv_split, CVConfig.from_protocol_cv, SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3, write_cv_split, load_cv_split, cv_split_canonical_bytes, load_protocol, write_run_manifest
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-04 cohort_batch (is_real_cohort, write_cohort_extractions), 07-06 cv_analysis.scan_run_dir, 07-19 eval protocol template fixture and WSI_* test isolation"
provides:
  - "wsi_ai.tasks.cv_freeze (torch-free): frozen_split_config, build_frozen_split, assert_frozen_split, verify_frozen_split, extraction_pins, FrozenSplitConfigError, FrozenSplitIntegrityError"
  - "experiments/freeze_cv_split.py: write once / refuse overwrite / --verify byte comparison, run manifest kind freeze_split, label-free scan"
  - "src/ai/tests/site_cohort_fixtures.py: phase6_shaped_rows, write_task, write_frozen_protocol, write_registry, build_freeze_inputs, run_freeze_cli, run_cv_world (shared by every later Phase 7 test)"
affects: [07-09, 07-10, 07-13, 07-17, phase-08, phase-09, phase-16]

actuals:
  tokens: 16903
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One Phase 5 split call per freeze; Phase 7 adds only extras under the owner schema's extra object"
    - "Split file written only by write_cv_split and verified only by byte comparison with cv_split_canonical_bytes (no serialiser in cv_freeze)"
    - "Integrity errors name a rule and counts, never slide ids, patient ids or Phase 5 messages"
    - "Test CLIs run in a fresh interpreter with WSI_REPO_ROOT of this checkout and the same wsi_ai tree on PYTHONPATH"

key-files:
  created:
    - src/ai/wsi_ai/tasks/cv_freeze.py
    - src/ai/tests/site_cohort_fixtures.py
    - src/ai/tests/test_cv_freeze.py
    - experiments/freeze_cv_split.py
    - experiments/tests/test_run_cv.py
  modified: []

key-decisions:
  - "build_frozen_split cross-checks protocol, registry and label table shas itself (FrozenSplitIntegrityError), so build and verify both refuse a registry or protocol of another cohort, not only the CLI"
  - "A real cohort must equal exactly the configuration the sensitivity flag selects (SITE_CV_5X3, or PATIENT_SENSITIVITY_CV_5X3 with sensitivity=True); synthetic fixtures may use the reduced shape"
  - "The CLI removes only the files it just wrote when the post-write re-assertion fails, so a rejected freeze never leaves an un-overwritable file"
  - "write_run_manifest merges extra keys at the top level: the freeze provenance is manifest['provenance'], not manifest['extra']"
  - "run_cv_world writes the feature caches before the registry, so the registry's feature_ids are the real cache ids"

patterns-established:
  - "Rule-named integrity errors: site-disjointness, patient-disjointness, test slides inside a fold, class balance, fold sizes, extraction pin, outer folds"
  - "Registry partition values dev/test must agree with the label table's split == test rows"

requirements-completed: [BAS-02]

coverage:
  - id: D1
    description: "build_frozen_split makes exactly one make_cv_split call (config == SITE_CV_5X3 for the real shape, test rows included) and yields 15 outer folds, one refit split (seed 1337), repeat seeds 1337/1338/1339, fold_source column:fold then assigned, one test hash"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_single_make_cv_split_call_r41_shape"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_refit_split_comes_from_the_same_call"
        status: pass
    human_judgment: false
  - id: D2
    description: "Phase 7 extensions live only under extra (cohort_id, label_csv_sha256, eval_protocol_sha256, cohort_extractions_sha256, repeat_index_base 0, extraction_ids for every slide); top-level keys equal cv-split/1.0; no created_at and no raw patient id"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_extensions_stored_under_extra_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_split_file_has_patient_keys_not_patient_ids"
        status: pass
    human_judgment: false
  - id: D3
    description: "assert_frozen_split re-asserts every D-13 rule (site/patient disjointness, test id in a fold, class balance, fold sizes, pins, fold count); a real cohort cannot drift from R-41; sensitivity=True yields the patient config with the same test hash"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_assertions_detect_site_leak_test_in_fold_and_imbalance"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_protocol_cv_drift_exit_2"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_freeze.py#test_sensitivity_hook_uses_patient_config_same_test_hash"
        status: pass
    human_judgment: false
  - id: D4
    description: "freeze_cv_split.py writes cv_split_v1.json plus sidecar once, refuses to overwrite (exit 3), --verify is byte-identical (exit 0) or exit 3 on any byte difference, run manifest with created_at/provenance, label-free scan of the run dir"
    requirement: BAS-02
    verification:
      - kind: integration
        ref: "src/ai/tests/test_cv_freeze.py#test_freeze_verify_byte_identical_via_phase5_bytes"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_run_cv.py#test_freeze_split_disjoint_pins_extractions_refuses_overwrite"
        status: pass
    human_judgment: false
  - id: D5
    description: "The frozen split on the REAL TCGA-NSCLC cohort (150 slides, 15 folds, test.slide_ids_sha256) has not been produced: it needs cohort_extractions_v1.json from the full prepare run (07-09/07-10)"
    requirement: BAS-02
    verification: []
    human_judgment: true
    rationale: "The real freeze runs after the batch prepare produces the registry; this plan proves the machinery on synthetic fixtures only (SYNTHETIC-TESTED)."

duration: 19min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 08: Frozen CV Split Summary

**Site-preserved 5x3 CV split frozen from one Phase 5 call with per-slide extraction pins under `extra`, plus `freeze_cv_split.py` (write once, refuse overwrite, byte-identical `--verify`) and the shared synthetic site-cohort fixtures**

## Performance

- **Duration:** 19 min
- **Started:** 2026-10-15T11:05:30Z
- **Completed:** 2026-10-15T11:24:32Z
- **Tasks:** 3
- **Files modified:** 5 (all new)

## Accomplishments

- `wsi_ai.tasks.cv_freeze` (torch-free, no serialiser of its own): `build_frozen_split` makes exactly one `make_cv_split(full_dataset, CVConfig.from_protocol_cv(protocol["cv"]))` over the whole dataset including the `split == test` rows. Repeat 0 comes from the CSV `fold` column, repeats 1-2 are seeded 1338/1339, inner and refit splits come from the same call. A real cohort must equal `SITE_CV_5X3` (`PATIENT_SENSITIVITY_CV_5X3` with `sensitivity=True`), else `FrozenSplitConfigError` (exit 2).
- `assert_frozen_split` re-asserts every D-13 rule on the loaded file and names the violated rule with counts only; `verify_frozen_split` rebuilds and byte-compares against Phase 5 `cv_split_canonical_bytes`.
- `experiments/freeze_cv_split.py`: writes `cv_split_v1.json` + `.sha256` via `write_cv_split` only, refuses to overwrite (exit 3), `--out` must lie inside `splits_dir()` (exit 2), writes the `freeze_split` run manifest (REAL-VERIFIED for a real cohort, SYNTHETIC-TESTED otherwise) holding `created_at` and provenance, runs the label-free `scan_run_dir` (exit 4 on a finding), `--verify` exits 0 on identical bytes and 3 on any difference, from any working directory.
- `site_cohort_fixtures.py`: Phase-6-shaped 5-fold rows, task/protocol/registry writers, `run_freeze_cli`, and the 8-site `run_cv_world` with pinned resnet-style caches (two dev slides also carry a newer decoy cache to prove pinning) for 07-13 and 07-17.

## Task Commits

1. **Task 1 (tracer): fixtures + one call + extras under `extra` + Phase 5 I/O round trip** - `0ae9c1e` (feat). Tracer gate: `<verify>` re-run in auto mode, passed ("Tracer verified end-to-end - expanding").
2. **Task 2: re-assertions, protocol drift, sensitivity hook** - `287eecc` (test)
3. **Task 3: `freeze_cv_split.py` CLI, byte-identical `--verify`, run manifest, label-free scan** - `3ccfb72` (feat)

**Plan metadata:** recorded in the docs commit that follows this summary.

## Files Created/Modified

- `src/ai/wsi_ai/tasks/cv_freeze.py` - build/assert/verify of the frozen split (torch-free)
- `experiments/freeze_cv_split.py` - thin CLI (`--task-config --protocol --extractions --out --verify`)
- `src/ai/tests/site_cohort_fixtures.py` - shared synthetic fixtures and the freeze-CLI runner
- `src/ai/tests/test_cv_freeze.py` - 13 tests (the eight D-13 names plus input-mismatch, verify-bytes and CLI-refusal tests)
- `experiments/tests/test_run_cv.py` - `test_freeze_split_disjoint_pins_extractions_refuses_overwrite` (07-13 and 07-17 append)

## Decisions Made

See `key-decisions` in the frontmatter. In short: the library (not only the CLI) cross-checks protocol, registry and label-table shas; a real cohort is pinned to the flag-selected R-41 config; a rejected freeze cleans up only its own files; the registry's feature ids are real because caches are written first.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Sha/identity cross-checks live in the library, not only the CLI**
- **Found during:** Task 1 (designing `build_frozen_split`)
- **Issue:** The plan placed the protocol/task/registry sha checks in the CLI. `verify_frozen_split` and Phase 9's `sensitivity=True` hook call the library directly and would otherwise pin a split to a registry of another cohort or a replaced label table (RESEARCH Pitfall 5, T-07-26).
- **Fix:** `_check_inputs` in `cv_freeze.py` (protocol task_id/label sha/cohort_id, task-declared label sha, registry dataset_sha256/label_csv_sha256, registry slides == label-table slides, partition dev/test agrees with `split == test`) runs inside `build_frozen_split`; the CLI maps `FrozenSplitIntegrityError` to exit 3.
- **Files modified:** `src/ai/wsi_ai/tasks/cv_freeze.py`
- **Verification:** `test_build_refuses_inputs_of_another_cohort`
- **Committed in:** `0ae9c1e`

**2. [Process - TDD ordering] Tasks 2 and 3 were not strictly RED-first**
- **Found during:** Tasks 2 and 3 (`tdd="true"`)
- **Issue:** `assert_frozen_split`, `verify_frozen_split` and the CLI were written while designing the module in Task 1, so the Task 2/3 tests passed on first run instead of failing first.
- **Fix:** The Task 2 tests were mutation-checked instead: loosening `MAX_CLASS_SPREAD` or `MAX_SIZE_DEVIATION` makes `test_assertions_detect_site_leak_test_in_fold_and_imbalance` fail. The plan is `type: execute`, so no plan-level TDD gate applies; per-task commits are `feat` / `test` / `feat`.
- **Files modified:** none
- **Verification:** mutation runs failed as expected (exit 1)

**3. [Plan note] `phase6_shaped_rows` is its own generator, not `_site_rows`**
- **Found during:** Task 1
- **Issue:** `test_cv_splits._site_rows` hard-codes `fold = i % 5` and carries no `mag_class`/`compression`; the reduced 3-fold world needs `n_folds` as a parameter.
- **Fix:** `phase6_shaped_rows` builds the same shape (sites x 3+3 patients, 2 whole test sites) with a parametrised fold column. `write_cache` is still imported from `test_training_runner` (lazily, so `site_cohort_fixtures` stays light for the src/ai freeze tests).
- **Files modified:** `src/ai/tests/site_cohort_fixtures.py`

---

**Total deviations:** 3 (1 Rule 2 addition, 1 TDD-ordering note, 1 fixture note)
**Impact on plan:** No scope creep; the extra checks tighten the pairing guarantee and every acceptance criterion holds.

## Issues Encountered

- The freeze provenance is `manifest["provenance"]`, not `manifest["extra"]` (`write_run_manifest` merges `extra` keys at the top level); the first draft of the experiments test read the wrong key and was corrected.
- A reduced 3-fold protocol over the default 5-fold rows is invalid (fold column out of range); the reduced-shape check uses `phase6_shaped_rows(n_dev_sites=6, n_folds=3)`.
- Not done here: the freeze on the real 150-slide cohort. It needs `cohort_extractions_v1.json` from the full prepare run (07-09/07-10); `data/splits/` is empty today.

## Threat Model

T-07-26 (tampering with `cv_split_v1.json`): Phase 5 canonical bytes plus sidecar, `--verify` byte comparison, refuse overwrite, dataset/registry/protocol sha checks - mitigated and tested. T-07-27 (held-out membership): one call over the full dataset, test ids derived from `split == test`, same test hash under `sensitivity=True` - mitigated and tested. T-07-28 (disclosure): only `pat_` keys in the file (no `SYNPAT-` in bytes), label-free `scan_run_dir` on the freeze run dir - mitigated and tested. T-07-29 (`--out`): must resolve inside `splits_dir()` (exit 2) - mitigated and tested.

## Threat Flags

None. The CLI reads the task, protocol and registry and writes only under `splits_dir()` and the `experiments_runs_dir()/tcga_nsclc_cv_split_v1` run directory.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 07-09/07-10: once the prepare run writes `cohort_extractions_v1.json`, run `experiments/freeze_cv_split.py --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml --protocol experiments/configs/eval_protocol.yaml --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` (needs the frozen protocol from 07-02); the real freeze must exit 0 with 15 folds and `--verify` exit 0.
- 07-13 and 07-17 append to `experiments/tests/test_run_cv.py` and reuse `run_cv_world`, `build_freeze_inputs` and `run_freeze_cli`.
- Suites after this plan: src/ai 1325 passed / 1 skipped, experiments 330 passed.

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/tasks/cv_freeze.py`, `src/ai/tests/site_cohort_fixtures.py`, `src/ai/tests/test_cv_freeze.py`, `experiments/freeze_cv_split.py`, `experiments/tests/test_run_cv.py` (all FOUND).
- Commits exist: `0ae9c1e`, `287eecc`, `3ccfb72` (all FOUND in `git log`).
- Acceptance: `grep -n "json.dump"` on `cv_freeze.py` prints nothing; `grep -c "make_cv_split("` prints 1; the eight CONTEXT test names count 8; `^def (assert_frozen_split|verify_frozen_split)\(` prints 2 lines; `cv_freeze` imports without torch.
- Verification: `tests/test_cv_freeze.py tests/test_cv_splits.py` green, `experiments/tests/test_run_cv.py` green, full src/ai (1325 passed, 1 skipped) and experiments (330 passed) suites green.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
