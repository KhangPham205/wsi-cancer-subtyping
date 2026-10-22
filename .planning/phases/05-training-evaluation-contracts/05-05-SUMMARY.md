---
phase: 05-training-evaluation-contracts
plan: 05
subsystem: tasks
tags: [labels, site-id, fold, patient-key, task-config, privacy, cv-02]

requires:
  - phase: 03-ai-analysis
    provides: wsi_ai.tasks TaskConfig / load_labeled_dataset / make_split
provides:
  - "LabeledSample.site_id / fold as first-class label columns with D-05 validation"
  - "GroupingStrategy.SITE; LabeledDataset.group_id() / patient_group_id() / patient_key(); summary() num_patients and num_sites"
  - "wsi_ai.tasks.labels.patient_key(task_id, patient_id): the only patient identifier allowed in outputs"
  - "TaskConfig.to_dict() emits a JSON-safe extra; from_dict() merges nested extra; public_task_dict() path-free view"
  - "test_make_split_assignments_pinned (make_split regression pin, written before any tasks edit)"
affects: [05-01, 05-03, 05-15, phase-06, phase-07]

actuals:
  tokens: 5600        # chars/4 over the added lines of non-.planning files (22480 chars)
  tasks: 3
  commits: 6          # MEASURED rev-list 9686f01..HEAD: pin + 2 per TDD task + tracer
plan_head_before: 9686f01
plan_head_after: be8ad69f43669913e4f1bf8e6658156cd1e6a0a1

tech-stack:
  added: []
  patterns:
    - "accumulated-errors validation extended in place (one LabelValidationError at the end)"
    - "every patient-naming message goes through patient_key(); raw ids never leave wsi_ai.tasks"
    - "wsi_ai.tasks.labels and task_config stay stdlib-only (no numpy / torch), asserted by an import check"

key-files:
  created:
    - src/ai/tests/test_cv_splits.py
    - src/ai/tests/test_labels_sites_folds.py
  modified:
    - src/ai/wsi_ai/tasks/labels.py
    - src/ai/wsi_ai/tasks/task_config.py

key-decisions:
  - "make_split pin recorded as sha256 7642a14911e09730c8650c4074f75c623d2f8a0f39384eb47c29fea17fc20534 under numpy 2.5.2 (40-patient synthetic cohort, SplitConfig(seed=5)); the failure message prints numpy.__version__"
  - "fold is parsed with an ASCII-only regex (-?[0-9]+) and range 0..99; '+5', '1.5', Unicode digits are rejected"
  - "patient_group_id falls back to slide_id only under grouping: slide; any other grouping without a patient_id raises ValueError"
  - "public_task_dict basename helper normalises backslashes itself so Windows-style paths are reduced the same on every host"

patterns-established:
  - "Edits to CRLF source files preserve CRLF; new files are written CRLF to match neighbours"

requirements-completed: [CV-02]

coverage:
  - id: D1
    description: "make_split assignments are pinned (sha256 of train/val/test lists) before any wsi_ai.tasks edit and still hold afterwards"
    requirement: CV-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_splits.py#test_make_split_assignments_pinned"
        status: pass
    human_judgment: false
  - id: D2
    description: "site_id and fold are first-class LabeledSample fields (not in extra), validated per D-05, with GroupingStrategy.SITE grouping, patient_group_id and num_patients / num_sites in summary()"
    requirement: CV-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_site_and_fold_first_class_columns_not_in_extra"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_one_site_per_patient_enforced"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_fold_integer_range_and_empty_on_test_rows"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_patient_group_id_and_summary_counts"
        status: pass
    human_judgment: false
  - id: D3
    description: "patient_key is a stable pseudonymous key (literal pinned, UTF-8 bytes, no normalisation) and no raw patient id appears in warnings, errors or summary()"
    requirement: CV-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_patient_key_literal_and_pattern"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_label_conflict_warning_lists_patient_keys_not_ids"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_patient_key_utf8_bytes"
        status: pass
    human_judgment: false
  - id: D4
    description: "TaskConfig carries JSON-safe extra through to_dict()/from_dict() and public_task_dict() strips paths to basenames, including nested *_manifest/_path/_dir/_file/_csv keys"
    requirement: CV-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_task_to_dict_emits_extra_json_safe"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_task_from_dict_roundtrip_and_duplicate_key_rejected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_labels_sites_folds.py#test_public_task_dict_strips_nested_paths"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-07
status: complete
---

# Phase 5 Plan 05: Site and fold label columns, patient keys and path-free task provenance Summary

**Sites and folds are first-class, validated label columns with `GroupingStrategy.SITE`, a torch-free `patient_key()` (`pat_` + 16 hex of sha256 over `task_id|patient_id`) is the only patient identifier the tasks package emits, and `TaskConfig` now carries JSON-safe `extra` provenance with a path-free `public_task_dict()`.**

## Performance

- **Duration:** about 25 min
- **Completed:** 2026-10-07
- **Tasks:** 3 of 3
- **Files:** 2 created, 2 modified (all inside the plan's `files_modified` list; no Phase 4-owned file touched)

## Accomplishments

- Pin first (`6d88100`): `test_make_split_assignments_pinned` was written and run green on the unmodified tasks package (digest checked on three consecutive runs) and committed alone; it still passes after every later commit. The commit touches only `src/ai/tests/test_cv_splits.py`. Recorded under numpy 2.5.2.
- Tracer (`1c884ba`): CSV `site_id` / `fold` -> `LabeledSample.site_id` (str | None) / `.fold` (int | None), neither in `extra` (`fold_r1` stays a string there); `GroupingStrategy.SITE` with `group_id()` returning the site; `patient_key()` and `LabeledDataset.patient_key()`. Tracer verify re-run end to end: 37 passed (1 pin, 3 new, `test_tasks_and_splits.py` 27, `test_training.py` 6, unchanged counts).
- Validation (RED `abfc142`, GREEN `758ad6b`): site_id pattern (ASCII, 1..64 chars, no leading `-` or `.`), fold integer 0..99, no fold on `split == test`, one site and one fold per patient, `grouping: site` requires `patient_id` + non-empty `site_id`, `patient_group_id()`, `summary()` gains `num_patients` / `num_sites`, and the label-conflict warning lists up to five patient keys instead of raw ids. Every message naming a patient uses `patient_key()`.
- Task provenance (RED `6972b66`, GREEN `be8ad69`): `to_dict()` emits `extra` through a private `_json_safe` (dates -> ISO, tuples -> lists, anything else -> `TaskConfigError`), `from_dict()` merges a nested `extra` with unknown top-level keys and rejects duplicates, `PATH_SUFFIXES` and `public_task_dict()` reduce `dataset_manifest` and nested path-like values to basenames.

## Task Commits

1. **Pin (Task 1, part 1):** `6d88100` (test) - only `src/ai/tests/test_cv_splits.py`
2. **Task 1 tracer:** `1c884ba` (feat)
3. **Task 2 RED / GREEN:** `abfc142` (test), `758ad6b` (feat)
4. **Task 3 RED / GREEN:** `6972b66` (test), `be8ad69` (feat)

**Plan metadata:** committed separately (docs: complete plan).

## Verification

| Check | Result |
|-------|--------|
| `tests/test_labels_sites_folds.py` | 16 tests collected and passing |
| `tests/test_labels_sites_folds.py tests/test_cv_splits.py tests/test_tasks_and_splits.py tests/test_training.py` | 50 passed |
| `src/ai` full suite | 261 passed, 3 skipped (prior 244 + 17 new) |
| Import check (`wsi_ai.tasks.task_config`, `.labels`) | neither torch nor numpy in `sys.modules` |
| `src/backend` `test_analysis_api.py -k does_not_import_torch` | 1 passed |
| `grep "conflicting\[:5\]"` in labels.py | no match (raw-id listing removed) |

The backend suite and `experiments` were not re-run in full (no change to either); the plan's verification list only needs the `does_not_import_torch` backend test.

## Deviations from Plan

None - plan executed exactly as written.

One execution note, not a deviation: `fold` parsing was first a permissive stub in the tracer commit (invalid text became `None`) and was replaced by strict parsing with errors in Task 2, as the plan's Task 2 specifies.

## Issues Encountered

None. The single pytest warning (`torch.load` pickle protocol in `test_arbitrary_pickled_objects_are_not_loaded`) is pre-existing and unrelated.

## Known Stubs

None.

## Threat Flags

None. T-05-14 (raw ids in messages) and T-05-15 (paths in task provenance) are mitigated and covered by `test_label_conflict_warning_lists_patient_keys_not_ids`, `test_one_site_per_patient_enforced`, `test_fold_consistent_within_patient` and `test_public_task_dict_strips_nested_paths`. The pin digest and numpy version are recorded above; CV values (bootstrap, CI) are intentionally not pinned (P11).

## Next Phase Readiness

Ready for 05-01 (site-grouped CV reads `site_id` / `fold` and extends `test_cv_splits.py`) and 05-03 (reports use `public_task_dict`). Linux-only behaviour is not touched by this plan.

## Self-Check: PASSED

- FOUND: src/ai/tests/test_cv_splits.py, src/ai/tests/test_labels_sites_folds.py, src/ai/wsi_ai/tasks/labels.py, src/ai/wsi_ai/tasks/task_config.py
- FOUND commits: 6d88100, 1c884ba, abfc142, 758ad6b, 6972b66, be8ad69
- Acceptance greps: `pat_bcd9635319a29fa3` (1 line in test file), `SITE = "site"` (1 line), `def patient_group_id` (1), `num_sites` (present), `^def public_task_dict|^PATH_SUFFIXES` (2 lines)
