---
phase: 16-vision-held-out-evaluation
plan: 07
subsystem: evaluation
tags: [owner-module-hooks, test-lock-relpath, refit-seed, seed-refits, d-07, d-08, c5, c9]

requires:
  - phase: 05-evaluation-libraries
    provides: "wsi_ai.evaluation.test_lock (TestLock, TestAccessGrant, write_test_access_record) and runtime.paths (assert_run_dir_allowed, assert_no_absolute_paths)"
  - phase: 07-real-training
    provides: "experiments/refit_model.refit_from_cv_run, the one protocol-v3 refit core"
  - phase: 09-dual-path-fusion
    provides: "run_ablation _build_variants, _refit_context_hook, variant_bytes and the analysed ablation run layout (variants/<V>, refit/<V>)"
provides:
  - "write_test_access_record(run_dir, grant, *, relpath='test/test_access.json'): the one access-record writer, now able to write test/rerun_<n>/test_access.json and test/attention_access.json, confined to <run_dir>/test/"
  - "refit_from_cv_run(..., seed=None) and refit_model.py --seed: an optional refit seed override, default behaviour and bytes unchanged"
  - "run_ablation.refit_variant_with_seed: public one-variant seed-refit helper for the two V4 aux seed refits (3337, 3338)"
affects: [16-01 unlock, 16-02 attention stage, 16-17 evaluate_test run/rerun/attention stages, 16-seed-refits stage]

actuals:
  tokens: 3300
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "additive keyword on an owner-module function with the default pinned by a byte-equality test (relpath, seed)"
    - "relpath validated with PurePosixPath first (relative, no '..', first part 'test', .json), then the resolved target must stay inside <run_dir>/test; ValueError before any mkdir"
    - "public helper beside the private stage code: same calls as run_refit_stage for one variant, device read from the ablation run manifest overrides"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/evaluation/test_lock.py
    - src/ai/tests/test_test_lock.py
    - experiments/refit_model.py
    - experiments/run_ablation.py
    - experiments/tests/test_refit_register.py
    - experiments/tests/test_ablation.py

key-decisions:
  - "relpath choice (RESEARCH C5): a keyword on the existing writer, default 'test/test_access.json'; accepted values are relative POSIX paths whose first part is 'test', with no '..' part, a second part or more, and suffix .json; a backslash or empty string is refused; the resolved target must also stay inside <run_dir>/test, so a symlinked test directory cannot escape"
  - "refit_variant_with_seed reads the device from the ablation run's manifest overrides (default cpu), exactly as run_refit_stage does, instead of taking a device argument; it also requires a completed, analysed run (variants/<V>/cv/summary.json and calibration/temperature.json) and runs _check_pins before any directory exists"
  - "the helper raises ValueError for V0 or a variant outside the refit set and TypeError for a non-integer seed (ruff TRY004); a non-analysed run raises CliError exit 2 incomplete_run in the D-45 shape"
  - "the helper does not open a GPU session of its own: held_lease/session_held pass straight to refit_from_cv_run, whose default opens the one session of that refit (callers that hold one lease for both seeds pass it in)"

patterns-established:
  - "seed changes only init and subsampling: the pinned test shows the same E and the same calibration temperature at seed 1337 and 3337, with different weights"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "write_test_access_record accepts a confined relpath (rerun and attention records), keeps the default path and bytes, and refuses '../x.json', '/abs.json', 'other/x.json', 'test/../x.json' with ValueError before any directory is created (D-07 amendment, T-16-14)"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_write_test_access_record_default_path_unchanged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_write_test_access_record_relpath_under_test_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_write_test_access_record_refuses_before_creating_any_directory"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every access record carries task_id and test_set_sha256 equal to the lock's, also at a rerun relpath (XR-01)"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_test_lock.py#test_write_test_access_record_carries_lock_key"
        status: pass
    human_judgment: false
  - id: D3
    description: "refit_from_cv_run(seed=None) and --seed: the default reproduces seed 1337 in the contract and manifest, an explicit seed sets training.refit.seed and seeds.refit with other weights and the same E and temperature (D-08, C9, T-16-16)"
    requirement: EVV-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_refit_seed_override_default_unchanged"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py (all 49 tests, Phase 7 refit behaviour unchanged)"
        status: pass
    human_judgment: false
  - id: D4
    description: "run_ablation.refit_variant_with_seed refits V4 with seed 3337 on the synthetic analysed ablation run into a separate run directory: completed refit, other weights than refit/V4, V4's CV temperature, V0 refused, refit/V4 untouched (D-08, T-16-15)"
    requirement: EVV-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_refit_variant_with_seed_produces_aux_checkpoint"
        status: pass
    human_judgment: false

duration: 29min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 07: Owner-module hooks Summary

**A confined `relpath` keyword on the single Phase 5 access-record writer and a seed override on the shared refit core with a public one-variant seed-refit helper, both additive with their defaults pinned by tests.**

## Performance

- **Duration:** 29 min
- **Started:** 2026-10-20T17:24:59Z
- **Completed:** 2026-10-20T17:54:49Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD: RED, GREEN)
- **Files modified:** 6

## Accomplishments

- `write_test_access_record(run_dir, grant, *, relpath="test/test_access.json")` writes rerun and attention records (`test/rerun_<n>/test_access.json`, `test/attention_access.json`) from the one writer. The default path and bytes are unchanged; a bad `relpath` raises `ValueError` before any directory is created.
- `refit_from_cv_run(..., seed=None)` keeps `split.refit.seed` (1337) and every existing output; `refit_model.py --seed` is optional and its absence reproduces today's behaviour.
- `run_ablation.refit_variant_with_seed(...)` refits one non-V0 variant of an analysed ablation run through the same refit core, the same variant context and the same protocol-v3 rule, with another seed, into a caller-chosen run directory under a caller-chosen model id.

## Task Commits

1. **Task 1: Confined relpath on the single access-record writer** - `f3d055a` (feat, tracer; its verify re-ran green as the gate before Task 2)
2. **Task 2: Seed override on the refit core and the public seed-refit helper** (TDD)
   - RED - `ec5c298` (test): both new tests failed (`unrecognized arguments: --seed 3337`; `no attribute 'refit_variant_with_seed'`)
   - GREEN - `a4d694e` (feat): both pass; no refactor commit needed

**Plan metadata:** docs commit follows this summary.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/test_lock.py` - `_validated_access_relpath` and the `relpath` keyword on `write_test_access_record`
- `src/ai/tests/test_test_lock.py` - four tests: default path unchanged, relpath confined, refusal before any mkdir, lock key at a rerun relpath
- `experiments/refit_model.py` - `seed` parameter, `--seed` flag, docstring
- `experiments/run_ablation.py` - public `refit_variant_with_seed`
- `experiments/tests/test_refit_register.py` - `test_refit_seed_override_default_unchanged`
- `experiments/tests/test_ablation.py` - `test_refit_variant_with_seed_produces_aux_checkpoint`

## Decisions Made

See `key-decisions` above. The relpath choice (RESEARCH C5) is a keyword on the existing writer, never a second writer; the confinement is both lexical (PurePosixPath rules) and physical (resolved target inside `<run_dir>/test`).

## Verification

| Check | Result |
|-------|--------|
| `src/ai/tests/test_test_lock.py` | 24 passed (20 existing + 4 new... all green) |
| `experiments/tests/test_refit_register.py` | 49 passed (48 existing + 1 new) |
| `test_ablation.py -k refit_variant_with_seed` | 1 passed |
| Acceptance greps | `relpath: str = "test/test_access.json"` 1; `def write_test_access_record` 1; `def refit_variant_with_seed` 1; `seed: int \| None = None` in refit_model.py 1 |
| Full `src/ai` suite | 4623 selected (7 deselected), 218 failed or errored, 1 skipped, 4404 passed; the failing set is byte-identical to 16-06's list (the Phase 11 knowledge tests and 3 `test_retrieval_linking` collection errors that need the `[rag-build]` extra) |
| Full experiments suite | 683 passed in 12 min 59 s (AGENTS.md: 667; the rest come from earlier Phase 16 plans and the two tests added here) |

## Deviations from Plan

None - plan executed exactly as written. Two small choices inside the plan's latitude: the helper raises `TypeError` for a non-integer seed (lint rule TRY004) and `ValueError` for V0, as the plan specifies; the test for default bytes compares the implicit and explicit default call.

## Issues Encountered

None. Pre-existing ruff findings remain in the touched files (import-order I001 in `test_test_lock.py`, `refit_model.py`, `run_ablation.py`; other RUF/E findings in `test_ablation.py` and `test_refit_register.py`); none is in lines added here and they are out of scope.

## Known Stubs

None.

## Threat Flags

None. T-16-14 (path traversal through relpath), T-16-15 (seed refit trained on test slides: the helper reuses `refit_from_cv_run`, which trains on `split.refit` only and scans its run directory, and V0 is refused) and T-16-16 (changed Phase 7 default: pinned by `test_refit_seed_override_default_unchanged` and the unchanged 48 Phase 7 refit tests) are mitigated as planned. The real held-out test was not touched: no lock acquired, `data/eval_locks/` still absent, all tests ran on synthetic fixtures in tmp dirs.

## Next Phase Readiness

- The evaluate_test stages can write `test/rerun_<n>/test_access.json` and `test/attention_access.json` through the one writer, and the seed-refits stage can call `refit_variant_with_seed(abl_cfg, cfg_path, ablation_run_dir, variant="V4", seed=3337|3338, model_id=..., run_dir=..., run_id=..., lease_cfg=...)`.
- The helper (like `refit_from_cv_run`) requires the lock count to be 0 at call time (`lock_status`, exit 4 otherwise), which fits D-09 where seed-refits run before the unlock.
- `experiments/README.md` does not yet mention `--seed`; that doc edit is outside this plan's files and is left to the docs plan of the phase.

## Self-Check: PASSED

- Files: all six listed files exist and are committed; commits `f3d055a`, `ec5c298`, `a4d694e` found in `git log`.
- Gate sequence: `test(16-07)` RED commit precedes `feat(16-07)` GREEN commit.
- `data/eval_locks/` absent.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
