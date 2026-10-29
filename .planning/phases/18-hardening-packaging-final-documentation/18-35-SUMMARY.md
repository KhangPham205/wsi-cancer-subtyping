---
phase: 18-hardening-packaging-final-documentation
plan: 35
subsystem: testing
tags: [gap-closure, doc-04, split-pins, adr-73, c5cb694, d-03, d-05a, d-36, verification-gap-1]

requires:
  - phase: 18-34
    provides: the Phase 18 documentation state that verification gap 1 was recorded against
provides:
  - "experiments/tests/split_rederivation_staging.py: resolve_split_pin and stage_real_split_rederivations test helpers"
  - "test_real_heldout_plan_is_pinned passes through the recomputed re-derivation proof"
  - "test_real_ablation_config_is_pinned_and_materialises follows the committed config; new proof test test_real_ablation_split_pins_are_proven_rederivations"
  - "ADR-73 in docs/DECISIONS.md"
affects: [18-36, 18-37, 18-38, DOC-04]

actuals:
  tokens: 14000
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "A pin that differs from the on-disk sha is accepted only through cv_common.rederived_original_split_sha; no record resolves to None, a failing proof raises CliError"
    - "Real git-ignored records are staged read-only into the tmp WSI_SPLITS_DIR of the isolation fixture; the helper refuses a destination inside the data tree"

key-files:
  created:
    - experiments/tests/split_rederivation_staging.py
  modified:
    - experiments/tests/test_split_rederivation.py
    - experiments/tests/test_evaluate_test.py
    - experiments/tests/test_ablation.py
    - docs/DECISIONS.md

key-decisions:
  - "ADR-73: Re-derived CV split files accepted through the recomputed equivalence proof; test pins follow the run configs (Phase 18 gap closure)"

requirements-completed: []

metrics:
  duration: about 2h 10m (58 min of it one test file)
  completed: 2026-10-29

status: complete
---

# Phase 18 Plan 35: Re-pin the experiments split-pin tests through the c5cb694 proof, ADR-73 Summary

The two experiments tests that still compared against the original CV split shas now accept the re-derived split files only through `cv_common.rederived_original_split_sha`; ADR-73 records the user decision and the proof, and no frozen file, Phase 16 record or data file changed.

## Commits

| Task | Commit | Files |
| ---- | ------ | ----- |
| 1 (tracer) | 84e6e61 | `experiments/tests/split_rederivation_staging.py` (new), `test_split_rederivation.py`, `test_evaluate_test.py` |
| 2 | 75ee63f | `experiments/tests/test_ablation.py` |
| 3 | fee8bf2 | `docs/DECISIONS.md` |

## What changed

**Task 1 (Failure B).**
- RED: the 7 new tests in `test_split_rederivation.py` failed at collection with `ModuleNotFoundError: No module named 'split_rederivation_staging'`. GREEN after the helper: 14 passed.
- The helper has no `test_` functions. `resolve_split_pin` returns the pin when the on-disk sha equals it (no record read), otherwise the proof result. `stage_real_split_rederivations` copies the record and the bare-named split files it lists into `$WSI_SPLITS_DIR/<task_id>`; it reads the source only and refuses a destination inside `<repo>/data` before copying.
- `test_real_heldout_plan_is_pinned` now asserts `plan pin == resolved == frozen pin` in place of the raw sha three-way equality; every other assertion is unchanged.
- Negative cases (all in `test_split_rederivation.py`): equal pin needs no record; a differing split with no record resolves to None (also with an unrelated record staged); a membership change (folds reversed) raises `CliError` "does not reproduce"; staging an empty source returns False and stages nothing; staging into the data tree raises `RuntimeError` and creates nothing.

**Task 2 (Failure A).**
- RED: `test_real_ablation_config_is_pinned_and_materialises` failed at the patient-grouped pin (`bf709b0b...` vs the old `8e5c5a44...`).
- GREEN: four constants (`REDERIVED_CV_SPLIT_SHA256`, `REDERIVED_PATIENT_SPLIT_SHA256`, `ORIGINAL_CV_SPLIT_SHA256`, `ORIGINAL_PATIENT_SPLIT_SHA256`); the config-literal test uses the re-derived constants and needs no data. The new `test_real_ablation_split_pins_are_proven_rederivations` proves both mappings, that the original cv sha equals `eval_protocol.yaml` `amendments[0].cv_split_sha256`, and that `"0" * 64` resolves to None. It is the only test with a skip (absent record, explicit reason with no path or extension token); acceptance grep for added skip or xfail lines returns 1.

**Task 3.** ADR-73 sits directly after ADR-72 and before "Previously undecided": the user decision, both mappings, the proof, why it is not making a red test green, and the consequence that `evaluate_test.check_split_provenance` still refuses the re-derived split (no held-out access is planned).

## Verification

| Check | Result |
| ----- | ------ |
| `tests/test_split_rederivation.py` | 14 passed, 0 failed, 0 skipped |
| `tests/test_benchmark_json_hygiene.py` | 10 passed |
| `tests/test_evaluate_test.py` (full file, 58 min) | 89 passed, 0 failed, 0 skipped |
| `tests/test_ablation.py` (full file) | 70 passed, 0 failed, 0 skipped |
| `src/backend/tests/test_docs_consistency.py` | 21 passed, 0 failed, 0 skipped |
| `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | exit 0, `ok: true`, `issues: []`, frozen tree 8cfad94a... |
| `git diff --name-only` over `experiments/configs`, `src/ai/wsi_ai`, `knowledge`, `evaluate_test.py`, `cv_common.py` against BASE (d6627a9) | empty |
| `sha256sum data/splits/tcga_nsclc_luad_lusc/*` before vs after | identical (10 files) |

## Numbers for 18-37

- New experiments tests added by this plan (N35): 8 (7 in `test_split_rederivation.py`, 1 in `test_ablation.py`; `test_evaluate_test.py` adds none).
- `pytest --collect-only -q tests` in `experiments`: 1129 tests collected after this plan (1121 before).
- The two former failures now pass; no new skip was added except the proof test's absent-record skip, which does not trigger on this host.

## Deviations from Plan

None. The tracer stop was waived by the user; each task's verify ran before its commit. Import ordering was kept in each file's existing style (ruff with no project config would have reordered the whole block, which was reverted by hand).

## Auth gates

None.

## Known Stubs

None.

## Threat Flags

None. The staging helper writes only into the tmp splits directory and refuses the data tree.

## Requirements

`requirements-completed: []`. DOC-04 is not complete until 18-37 and 18-38 re-record the test counts and run the final check.

## Self-Check: PASSED

Files found: split_rederivation_staging.py, the three edited test files, docs/DECISIONS.md (ADR-73 at its heading); commits 84e6e61, 75ee63f and fee8bf2 exist.
