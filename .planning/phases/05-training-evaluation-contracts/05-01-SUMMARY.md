---
phase: 05-training-evaluation-contracts
plan: 01
subsystem: tasks
tags: [cross-validation, site-grouping, leakage, cv-split-json, xr-02, tdd]

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-05: LabeledSample.site_id / fold, patient_group_id, patient_key, make_split pin"
provides:
  - "CVConfig (D-10 fields, validation, to_dict/from_dict, from_protocol_cv) and the R-41 constants SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3"
  - "make_cv_split: one call -> predefined/carved/none test set, 5x3 outer folds, inner patient-grouped splits, one refit split"
  - "site_preserved_kfold (CV-03) plus fold-column reading for any repeat, SF-1 site greedy, D-14 leakage asserts, D-15 class coverage and SF-2 tolerances"
  - "cv-split/1.0: cv_split_canonical_bytes / write_cv_split / load_cv_split, the only serialiser, writer and reader"
  - "test_set_sha256 as the single held-out identity"
affects: [05-03, 05-08, 05-15, phase-06, phase-07, phase-09, phase-16]

actuals:
  tokens: 20067       # chars/4 over the added lines of non-.planning files (80268 chars)
  tasks: 3
  commits: 5          # MEASURED rev-list 4f022a6..HEAD: tracer + RED/GREEN for tasks 2 and 3
plan_head_before: 4f022a62529b521f096112d1a93678f1bcf68ce4
plan_head_after: 066d3f0233459bf861e6fc7604865b5176aecf24

tech-stack:
  added: []
  patterns:
    - "NumPy-only seeded assignment (default_rng(seed + r)); no scikit-learn"
    - "every message naming a patient uses pat_ keys; raw patient ids never reach split files or errors"
    - "one serialiser for a frozen on-disk contract; consumers compare against its bytes instead of calling json.dumps"
    - "inclusive tolerance boundaries: violation only when value > tolerance + 1e-12"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/tasks/splits.py
    - src/ai/wsi_ai/tasks/__init__.py
    - src/ai/tests/test_cv_splits.py

key-decisions:
  - "SF-1 site greedy scores each candidate fold by the total squared deviation over all folds after tentative placement (round 9, ties: smaller fold, lower index; sites by (-size, seeded rank)); observed sorted fold sizes 12 equal sites [20,20,20,30,30], 15 -> [30]*5, 23 -> [40,40,50,50,50]"
  - "Tolerances are inclusive (SF-2): the R-41 fixture sits exactly on fold_size_tolerance 0.25 and passes, 0.24 raises"
  - "CVFold.train is disjoint from inner_val (outer train = train + inner_val), so D-14's {train, inner_val, val, test} disjointness is literal"
  - "_read_fold_column checks patient-spans-two-folds before site-spans-two-folds: with one site per patient a patient spanning folds always also spans a site, so only this order lets the patient key be named"
  - "the raw-patient-id scan lives in cv_split_canonical_bytes (not only write_cv_split), so a consumer freeze/verify path is covered too; the fixed schema string is exempt"
  - "rows with split == test under test_strategy other than predefined are treated as development data and a warning says so"
  - "tdd-red-evidence (gsd_run check) only parses node:test TAP/Surefire output, so RED for pytest was evidenced by the failing-test list in the RED commit messages and below"

patterns-established:
  - "lazy module access (import wsi_ai.tasks.splits as cv_splits) in RED tests for symbols that do not exist yet, so RED fails per test instead of at collection"
  - "working-tree LF while editing, converted to the repo's CRLF working-copy convention at the end (index stays LF under autocrlf)"

requirements-completed: [CV-01, CV-03]

coverage:
  - id: D1
    description: "make_cv_split returns the test set, 15 outer folds ordered (repeat, fold), an inner patient-grouped split per fold and one refit split from a single call, with seeds seed+r / seed+100r+k / seed"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_patient_grouped_5x3_every_dev_slide_val_once"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_seeds_repeat_and_unit_rule"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_r41_call_shape_15_outer_folds_one_refit_one_test_hash"
        status: pass
    human_judgment: false
  - id: D2
    description: "Leakage (slide, patient, site, inner_val subset, val-exactly-once, refit vs test) is always asserted and a manual patient leak names the patient key"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_site_grouped_no_site_or_patient_leakage"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_manual_patient_leak_detected_under_site_grouping"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_inner_split_patient_grouped_subset_of_outer_train"
        status: pass
    human_judgment: false
  - id: D3
    description: "Site folds never empty and balanced (SF-1), tolerances inclusive at the boundary (SF-2), class coverage fails by default and warns on request, balance tolerance raises"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_site_assignment_never_empty_and_balanced"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_size_tolerance_boundary_inclusive"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_missing_class_fails_by_default_and_warns_when_configured"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_balance_tolerances_raise"
        status: pass
    human_judgment: false
  - id: D4
    description: "Test-set strategies: predefined (missing rows raise), stratified_group carve-out disjoint at the CV grouping level, none (empty + warning), plus empty-fold and missing-site guards"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_predefined_without_test_rows_raises"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_stratified_group_test_carveout_disjoint"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_test_strategy_none_empty_test_and_warning"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_fewer_groups_than_folds_and_missing_site_id_raise"
        status: pass
    human_judgment: false
  - id: D5
    description: "site_preserved_kfold reads fold or extra[fold_column], refuses empty/out-of-range folds and a site or patient (named by key) spanning two folds; fold_columns mixes read and assigned repeats"
    requirement: CV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_site_preserved_kfold_reads_fold_and_rejects_split_site"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_site_preserved_kfold_extra_column_fold_r1"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_site_preserved_kfold_rejects_empty_and_out_of_range"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_mixed_fold_columns_and_assigned_repeats"
        status: pass
    human_judgment: false
  - id: D6
    description: "cv-split/1.0 is canonical (sorted keys, ASCII, LF, no timestamps), atomic with a sha256 sidecar, patient-key-only, refuses overwrite, and load re-derives the held-out ids; byte-identical across PYTHONHASHSEED"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_cv_split_json_canonical_and_test_identity"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_write_refuses_overwrite_and_load_verifies_dataset_sha"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_cv_split_bytes_have_no_crlf_and_end_with_newline"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_freeze_verify_byte_identical"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_extra_roundtrip_through_owner_schema"
        status: pass
    human_judgment: false
  - id: D7
    description: "R-41 consumer contract: SITE_CV_5X3 / PATIENT_SENSITIVITY_CV_5X3 equal the literals, legacy field names refused, from_protocol_cv maps the D-37 cv block, no class-level MappingProxyType defaults"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_patient_sensitivity_config_explicit_same_test_ids"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_legacy_cvconfig_field_names_rejected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_from_protocol_cv_maps_template_keys"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_no_mappingproxy_class_level_defaults"
        status: pass
    human_judgment: false
  - id: D8
    description: "No raw patient identifier appears in cv_split.json, its sidecar, or a CVSplitError / PatientLeakageError message (privacy prohibition); held-out membership cannot be silently redefined by an edited file"
    requirement: CV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_cv_split_json_canonical_and_test_identity"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_write_refuses_overwrite_and_load_verifies_dataset_sha"
        status: pass
    human_judgment: true
    rationale: "Prohibitions are authored for judgment review; the tests back them mechanically for the paths exercised but do not prove absence of every possible leak path"

duration: 12min
completed: 2026-10-07
status: complete
---

# Phase 5 Plan 01: Leakage-safe repeated CV splits and the cv-split/1.0 contract Summary

**One `make_cv_split(dataset, SITE_CV_5X3)` call yields the held-out test set, 15 site- or patient-grouped outer folds, patient-grouped inner splits and the refit split, asserted leakage-free and serialised only through the canonical, patient-key-only `cv-split/1.0` reader/writer.**

## Performance

- **Duration:** about 12 min
- **Started:** 2026-10-06T18:11:08Z
- **Completed:** 2026-10-06T18:23:06Z
- **Tasks:** 3 of 3
- **Files:** 3 modified (`splits.py`, `tasks/__init__.py` docstring, `test_cv_splits.py`), all inside the plan's `files_modified`; no Phase 4-owned file touched

## Accomplishments

- Tracer (Task 1, `5cd1f82`): `CVConfig` (D-10 fields and validation), the D-12 types, patient-grouped `make_cv_split`, `assert_partitions_disjoint` / `assert_cv_leakage_free`, `cv_split_canonical_bytes` / `write_cv_split` / `load_cv_split`, `test_set_sha256`. Tracer verify re-run end to end before expanding: 43 passed (`test_cv_splits.py` 10, `test_tasks_and_splits.py` 27, `test_training.py` 6).
- Site grouping (Task 2, RED `a9a8904`, GREEN `0e11da6`): SF-1 greedy, `site_preserved_kfold` and fold-column reading for any repeat, `stratified_group` test carve-out at the CV grouping level, D-15 class coverage (`fail` / `warn`), strict SF-2 tolerances, and `assert_no_group_leakage` delegating to `assert_partitions_disjoint` (its messages now carry patient keys, not raw ids; `make_split` assignments unchanged, pin green).
- R-41 contract (Task 3, RED `e88a49a`, GREEN `066d3f0`): `SITE_CV_5X3`, `PATIENT_SENSITIVITY_CV_5X3`, `CVConfig.from_protocol_cv`, the byte-identical freeze/verify subprocess test, legacy-name rejection, extras through the owner schema.
- Observed fold sizes (sorted val-fold slide counts, one repeat, 10 slides per site): 12 equal dev sites `[20, 20, 20, 30, 30]`; 15 sites `[30, 30, 30, 30, 30]`; 23 sites `[40, 40, 50, 50, 50]`; per-fold LUAD == LUSC in all three. On the Phase 6-shaped fixture (12 dev + 2 test sites, `fold = site_index % 5`) repeat 0 reads `[30, 30, 20, 20, 20]` and passes `fold_size_tolerance=0.25` exactly on the boundary.
- `test_cv_splits.py` collects 30 tests (pin + 29). `src/ai` full suite: 405 passed, 4 skipped (was 376 / 4 after Wave 1, +29 new). Backend `test_analysis_api -k does_not_import_torch`: 1 passed. `experiments`: 4 passed. Importing `wsi_ai.tasks.splits` / `labels` leaves torch out of `sys.modules`; `import wsi_ai.tasks` leaves numpy out.

## Task Commits

1. **Task 1 (tracer):** `5cd1f82` (feat)
2. **Task 2 RED / GREEN:** `a9a8904` (test), `0e11da6` (feat)
3. **Task 3 RED / GREEN:** `e88a49a` (test), `066d3f0` (feat)

**Plan metadata:** committed separately (docs: complete plan).

## TDD Gate Compliance

Tasks 2 and 3 are `tdd="true"`; Task 1 is the tracer (committed as a single feat, as in 05-05).

- Task 2 RED (`a9a8904`): 12 failed, 11 passed. Failing (all on the planned behaviour, each reaching the missing site/fold-column/carve-out code, none a collection error): `test_site_grouped_no_site_or_patient_leakage`, `test_site_assignment_never_empty_and_balanced`, `test_size_tolerance_boundary_inclusive`, `test_missing_class_fails_by_default_and_warns_when_configured`, `test_balance_tolerances_raise`, `test_stratified_group_test_carveout_disjoint`, `test_site_preserved_kfold_reads_fold_and_rejects_split_site`, `test_site_preserved_kfold_extra_column_fold_r1`, `test_site_preserved_kfold_rejects_empty_and_out_of_range`, `test_mixed_fold_columns_and_assigned_repeats`, `test_manual_patient_leak_detected_under_site_grouping`, `test_fewer_groups_than_folds_and_missing_site_id_raise`. GREEN (`0e11da6`): 50 passed (`test_cv_splits.py` 23 + `test_tasks_and_splits.py` 27).
- Task 3 RED (`e88a49a`): 4 failed, 26 passed. Failing: `test_r41_call_shape_15_outer_folds_one_refit_one_test_hash`, `test_patient_sensitivity_config_explicit_same_test_ids`, `test_freeze_verify_byte_identical`, `test_from_protocol_cv_maps_template_keys` (missing constants / classmethod). GREEN (`066d3f0`): 30 passed in `test_cv_splits.py`.
- `gsd_run check tdd-red-evidence` was not usable: the classifier parses node:test TAP / Surefire XML only and would report `zero_tests_discovered` for any pytest run. The RED evidence is the command and failing-test list above (`pytest -q -o addopts="" tests/test_cv_splits.py`, nonzero exit, per-test assertion/AttributeError/CVSplitError failures). Several behaviours already passed at RED time (legacy names, extras roundtrip, validation, `test_strategy="none"`, empty-fold guard) because Task 1 implemented them; they are regression tests, not RED targets.
- No REFACTOR commits.

## Files Created/Modified

- `src/ai/wsi_ai/tasks/splits.py` - CV layer on top of the unchanged `make_split` code (about 800 added lines, torch-free, NumPy only)
- `src/ai/wsi_ai/tasks/__init__.py` - docstring mentions repeated CV splits; still no imports
- `src/ai/tests/test_cv_splits.py` - pin first and unchanged, then 29 CV tests with synthetic ids only

## Decisions Made

See `key-decisions`. In short: SF-1 total-deviation greedy, inclusive SF-2 tolerances, `CVFold.train` disjoint from `inner_val`, patient-before-site check order in the fold-column reader, the raw-id scan inside the canonical serialiser, and a warning (not an error) when `split == test` rows exist under a non-predefined test strategy.

## Deviations from Plan

None - plan executed exactly as written.

Execution notes, not deviations: (1) the `test_freeze_verify_byte_identical` subprocess builds its `TaskConfig` in code rather than from a task YAML (same object, one fewer file); (2) four extra tests beyond the plan list (`test_site_preserved_kfold_rejects_empty_and_out_of_range`, `test_test_strategy_none_empty_test_and_warning`, `test_fewer_groups_than_folds_and_missing_site_id_raise`, `test_cvconfig_validation_and_dict_roundtrip`; 30 = pin + 25 plan tests + 4) cover the plan's "[edge CV-01 empty]" truths; (3) Task 1 deliberately raised `CVSplitError` for site grouping, fold columns and `stratified_group` until Task 2 (the plan's task split), so Task 2's RED was real.

## Issues Encountered

- `ruff check` reports `RUF046` on two pre-existing lines of `splits.py` (`int(round(...))` in `_stratified_group_split`) and two findings in `labels.py`; none were introduced here and the scope boundary leaves them alone.
- The working tree holds uncommitted changes to `src/ai/wsi_ai/evaluation/stats.py` and `src/ai/tests/test_stats.py` (another plan's area) and orchestrator artifacts; none were staged.

## Known Stubs

None.

## Threat Flags

None. T-05-01 (raw ids in split outputs), T-05-02 (tampered split file) and T-05-03 (held-out identity) are mitigated: patient keys only, a delimited-token scan of every key and string before bytes are produced (`test_cv_split_json_canonical_and_test_identity`), schema + dataset sha + re-derived held-out ids on load (`test_write_refuses_overwrite_and_load_verifies_dataset_sha`), and `test_set_sha256` independent of folds, seeds and serialisation (`test_patient_sensitivity_config_explicit_same_test_ids`). Limitation: a purely numeric raw patient id (for example `7`) also matches fixed strings such as class names with a digit in a warning; such ids make `write_cv_split` fail loudly rather than leak. Path handling in `write_cv_split(path)` is left to callers (`/gsd-secure-phase`). Linux-only behaviour is not involved; no fcntl or /proc use here. `os.replace` atomic write was exercised on Windows only.

## Next Phase Readiness

Ready for 05-03 (runner consumes `CVConfig`/`make_cv_split` shape), 05-08 (`test_template_cv_block_equals_r41_configs` against the committed template via `from_protocol_cv`) and 05-15 (`test_set_sha256` as the test-lock key). The Phase 4 boundary was respected. No blockers.

## Self-Check: PASSED

- FOUND: src/ai/wsi_ai/tasks/splits.py, src/ai/wsi_ai/tasks/__init__.py, src/ai/tests/test_cv_splits.py
- FOUND commits: 5cd1f82, a9a8904, 0e11da6, e88a49a, 066d3f0
- Acceptance greps: 13 definition lines in `splits.py`; `test_set_sha256.__test__ = False` (1 line); no `MappingProxyType({})` ending a field default; `site_preserved_kfold` def (1 line); `1e-12` (2 lines); `SITE_CV_5X3 = ` / `PATIENT_SENSITIVITY_CV_5X3 = ` (2 lines); `__init__.py` has 0 import lines
- Plan verification: `tests/test_labels_sites_folds.py tests/test_cv_splits.py tests/test_tasks_and_splits.py tests/test_training.py` 79 passed; `src/ai` full suite 405 passed, 4 skipped

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-07*
