---
phase: 16-vision-held-out-evaluation
plan: 11
subsystem: evaluation
tags: [evaluate-test-cli, frozen-plan, preflight, test-identity, lock-read-only, exit-codes, d-03, d-07, d-09, d-10, d-27, d-29, d-38, d-40, xr-01, xr-12]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: heldout_world, write_heldout_plan, commit_world_repo, real_dirs_unchanged (16-08); wording and the held-out label (16-03)
  - phase: 09-fusion-ablation
    provides: refit/frozen_set.json (refit-set/1.0) with its sidecar, the ablation run manifest and the cohort-extraction registry it records
  - phase: 07-cv-training
    provides: the frozen split (cv_split_v1.json) and its test_set_sha256 TestLock key, protocol v3
provides:
  - experiments/evaluate_test.py with RUN_KIND, PLAN_KIND, STAGES, STAGE_FLAGS, REASON_EXIT, build_parser, main, _fail, load_heldout_plan, plan_ref, plan_protocol_problems, HeldoutInputs, load_heldout_inputs, check_lock_state, check_fixture_dirs, real_data_gates, _write_stage_manifest, run_preflight_stage
  - experiments/configs/heldout_eval.yaml (kind vision_heldout) with the real pins; test_real_heldout_plan_is_pinned proves them
  - preflight run files preflight.json, config.yaml, eval_protocol.yaml and a heldout run_manifest.json (stage ledger)
affects: [16-13 preflight part B, 16-15 seed-refits and freeze, 16-17 run, 16-21 attention, 16-24, 16-26 real preflight, 16-27 report]

actuals:
  tokens: 20600
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Stage-ledger manifest: every stage rewrites run_manifest.json through write_run_manifest with deviations, test_access and stage seconds carried forward"
    - "Read-only lock state: TestLock.from_cv_split_dict(split).access_count() only; a spy on acquire proves the preflight never writes"
    - "Failure ledger: a failing preflight records the failing item and exit code in preflight.json before leaving through _fail"
    - "STAGE_FLAGS table: each stage lists the flags it takes; any other flag exits 2, so --confirm-unlock can never reach a stage that ignores it"

key-files:
  created:
    - experiments/evaluate_test.py
    - experiments/configs/heldout_eval.yaml
    - experiments/tests/test_evaluate_test.py
  modified: []

key-decisions:
  - "The split is loaded through load_cv_split, but the label-CSV checks (test rows, sites, one slide per patient) run first on the label side, because an edited label CSV changes the dataset sha and load_cv_split would otherwise turn every such leak into a generic split_sha_mismatch; a load_cv_split failure after them is split_sha_mismatch"
  - "The extraction registry is located through the ablation run manifest (inputs.cohort_extractions path via resolve_recorded_path and sha) and checked against the split's extra.cohort_extractions_sha256 and extra.extraction_ids, because the D-10 plan names no registry"
  - "The protocol chain compares the plan pin, the current protocol file sha and frozen_set.eval_protocol_sha256 (three-way); check_protocol_chain is not called because it needs the CV run's byte copies of v1 and v2, and Phase 9's preflight already verified the chain for the same pinned sha"
  - "qc_csv resolves against raw_data_dir() (as the plan says), so tests override the helper's plan-relative qc_csv; preflight part 1 records the path but does not require the file (coverage is 16-13)"
  - "Run dir is created before the git check so a failing preflight leaves preflight.json with the failing item; --run-dir repeats a preflight in its own held-out run and is refused (exit 2) for another plan or a non-heldout directory"
  - "stdout always ends with access_count_line: the count read by the stage, else a best-effort read-only peek at the lock after a failure (skipped for usage errors); the line is omitted rather than guessed when the count is unknown"

patterns-established:
  - "Tests that write a run manifest inside the tmp repo need a byte copy of the protocol at <repo root>/experiments/configs/eval_protocol.yaml (write_run_manifest reads it there); test_evaluate_test.prepare() does this and commits only the plan"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "CLI contract: every D-27 flag, the D-40 reason/exit table for 2..6, stage-flag refusal (exit 2 before anything is read), config_invalid on a plan with a missing key"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_reason_exit_table_is_the_d40_table"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_unused_stage_flags_and_bad_config_exit_2"
        status: pass
    human_judgment: false
  - id: D2
    description: "A preflight on the synthetic world passes, creating <stamp>_heldout_<plan-sha8> with preflight.json, config.yaml, eval_protocol.yaml and a heldout manifest (test_access_count 0, stage ledger), ending stdout with the access count line and touching no lock"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_passes_on_heldout_world"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_repeating_a_preflight_in_a_run_dir_keeps_the_ledger"
        status: pass
    human_judgment: false
  - id: D3
    description: "Preflight blocks an untracked or edited plan (plan_uncommitted) and any plan/protocol disagreement or protocol pin (plan_protocol_mismatch), also in fixture mode"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_plan_uncommitted_or_protocol_mismatch_exit_3"
        status: pass
    human_judgment: false
  - id: D4
    description: "Test identity: split bytes vs sidecar and pins (split_sha_mismatch), test-set pin (test_set_sha_mismatch), label CSV test rows, site disjointness and one slide per patient (leakage_detected), frozen set vs sidecar, plan pin and deployed_model_id (frozen_set_mismatch)"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_split_sha_mismatch_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_test_identity_labels_sites_and_one_slide_per_patient_exit_3"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_frozen_set_mismatch_exit_3"
        status: pass
    human_judgment: false
  - id: D5
    description: "The lock is read only: a lock at count 1 exits 4 with its bytes unchanged, a split-sha-named lock exits 3, a spy proves acquire is never called and no lock file is ever created"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_lock_nonzero_before_first_unlock_exit_4"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_preflight_never_creates_the_lock_file"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_legacy_split_keyed_lock_refused_exit_3"
        status: pass
    human_judgment: false
  - id: D6
    description: "Directory safety: run dirs outside experiments/runs exit 2 run_dir_outside_runs; --allow-synthetic-fixture exits 2 before any write when the lock or runs dir lies in the real checkout, and for a real cohort"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_run_dir_outside_experiments_runs_refused_exit_2"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_allow_synthetic_fixture_refuses_real_dirs"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_allow_synthetic_fixture_refuses_a_real_cohort"
        status: pass
    human_judgment: false
  - id: D7
    description: "The committed heldout_eval.yaml carries the real pins (protocol v3 sha, split sha, TestLock key test_set_sha256, ablation run id, frozen-set sha, deployed model id, attention levels) and agrees with the real protocol"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_evaluate_test.py#test_real_heldout_plan_is_pinned"
        status: pass
    human_judgment: true
    rationale: "The tests prove the pins equal the current files; the user still re-confirms every pin before the real preflight (16-26, plan text of Task 3)."

duration: 29min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 11: evaluate_test preflight part 1 Summary

**`evaluate_test.py --stage preflight` with the D-27 CLI contract and D-40 exit table, a committed `heldout_eval.yaml` carrying the real pins, and a read-only preflight that blocks every plan, protocol, split, test-set, frozen-set, leakage and lock inconsistency without ever calling `TestLock.acquire`**

## Performance

- **Duration:** 29 min
- **Started:** 2026-10-20T18:57:10Z
- **Completed:** 2026-10-20T19:26:32Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 3 (all created)

## Accomplishments

- A held-out CLI with the shared exit contract: every failure is one stderr JSON line `{error, reason, message, exit_code}` from the D-40 table, flags a stage does not take exit 2, and stdout ends with `Held-out test accessed N time(s)`.
- A preflight that runs in this order: plan git check, plan/protocol mapping (RESEARCH C10) with the three-way protocol sha chain (C11), split provenance, test-set identity, label-CSV leakage checks, frozen-set integrity, read-only lock state and the four D-38 real-data gates. Each failure is written into `preflight.json` before it leaves through `_fail`.
- `experiments/configs/heldout_eval.yaml` committed with the D-10 structure and the real pins (comments say which pin is the TestLock key and which is provenance only); `test_real_heldout_plan_is_pinned` proves them against the real protocol, split, frozen set and the real protocol mapping, reading metadata files only.
- A stage-ledger manifest (`kind: heldout`) that later stages rewrite with `deviations`, `test_access` and stage seconds carried forward.
- Verified end to end on the synthetic world: 15 tests in `test_evaluate_test.py`, experiments suite 710 passed (695 after wave 1 plus these 15), `data/eval_locks/` still absent and `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): CLI skeleton, plan and inputs, a passing preflight** - `c6b60ef` (feat). The tracer feedback gate re-ran `-k preflight_passes` (pass) before the expansion tasks.
2. **Task 2 (TDD): plan, protocol, split, test-set and frozen-set refusals** - RED `7cc8348` (test, 5 failed: the preflight passed where it had to refuse), GREEN `94c0db6` (feat)
3. **Task 3 (TDD): read-only lock state, run-dir and fixture-mode refusals, committed real plan** - RED `08c554f` (test, 6 failed), GREEN `1eb5370` (feat)

**Plan metadata:** the docs(16-11) commit that holds this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - the CLI: parser, `_fail`, plan loader, `plan_protocol_problems`, `load_heldout_inputs`, `check_lock_state`, `check_fixture_dirs`, `real_data_gates`, `_write_stage_manifest`, `run_preflight_stage`
- `experiments/configs/heldout_eval.yaml` - the frozen plan with the real pins
- `experiments/tests/test_evaluate_test.py` - 15 tests on the synthetic held-out world and the real plan

## Decisions Made

See `key-decisions`. In short: label-side leakage checks precede `load_cv_split`; the registry comes from the ablation run manifest; the protocol chain is the three-way sha equality; failures are ledgered in `preflight.json`; the closing stdout line is never guessed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Real-cohort guard for fixture mode**
- **Found during:** Task 3
- **Issue:** `--allow-synthetic-fixture` forces `SYNTHETIC-TESTED`; pointed at a real cohort (a real task with the `WSI_*` directories moved to tmp) it would label real data as synthetic. The plan only refuses the real directories.
- **Fix:** fixture mode with `is_real_cohort(task)` exits 2 `synthetic_run_refused` (a D-40 code); test `test_allow_synthetic_fixture_refuses_a_real_cohort`.
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Committed in:** `1eb5370`, `08c554f`

**2. [Rule 2 - Missing critical] A repeated preflight must not overwrite another run**
- **Found during:** Task 1
- **Issue:** `--run-dir` pointing at an existing directory (an ablation run, or a held-out run of another plan) would have overwritten its `run_manifest.json`.
- **Fix:** `_check_reusable` accepts only an empty directory or a `heldout` run made from the same plan bytes (exit 2 `config_invalid` otherwise); a fresh run id that already exists exits 2 with the instruction to pass `--run-dir`. Test `test_repeating_a_preflight_in_a_run_dir_keeps_the_ledger`.
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Committed in:** `c6b60ef`

**3. [Rule 3 - Blocking] The tmp repo has no protocol where `write_run_manifest` looks for it**
- **Found during:** Task 1
- **Issue:** `write_run_manifest` reads `<repo root>/experiments/configs/eval_protocol.yaml`; with `WSI_REPO_ROOT` pointing at the tmp repo (needed for the plan git check) that file does not exist, and `heldout_world.py` (16-08, outside this plan's files) does not provide it.
- **Fix:** the test helper `prepare()` copies the world's protocol bytes there (untracked) and commits only the plan. Later held-out CLI tests in the same tmp repo need the same step (recorded under patterns-established).
- **Files modified:** `experiments/tests/test_evaluate_test.py`
- **Committed in:** `c6b60ef`

**4. [Process note - TDD staging] Task 1 shipped without the refusals**
- Task 1 contains the loaders and the passing preflight only; the refusals and the lock/fixture guards arrive in the GREEN commits of Tasks 2 and 3 so the RED commits could fail for the right reason. `test_run_dir_outside_experiments_runs_refused_exit_2`, `test_preflight_never_creates_the_lock_file` and `test_repeating_a_preflight_in_a_run_dir_keeps_the_ledger` passed already in the Task 3 RED run: they pin behaviour that `resolve_run_dir` and the read-only lock state already provided.

---

**Total deviations:** 3 auto-fixed (2 Rule 2, 1 Rule 3) plus 1 process note
**Impact on plan:** Both Rule 2 items close real overwrite and mislabel paths in the single-unlock tooling; the Rule 3 item is a test-side helper only. No scope creep: `heldout_world.py`, `cv_common.py` and every `src/ai` file are untouched.

## Issues Encountered

- A first draft of the full CLI was written before the TDD split, so it was validated against the 15 tests once (all pass) and then reduced to the Task 1 and Task 2 states for the RED commits; each RED run failed on the expected assertions and each GREEN run passed.
- `check_protocol_chain` (listed in the plan's interfaces) is not called; see key-decisions.

## Known Stubs

None. `preflight.json.real_data_gates` is `not_checked` only on a failed preflight; the Phase 8 test-cache gate and member leakage belong to 16-13.

## Hand-offs

- 16-13: without `--allow-synthetic-fixture` the preflight labels the run `TRAINED-ON-REAL` even for the synthetic world (spec literal); its `synthetic_member_in_real_run` check (exit 4) must be the guard.
- 16-15 and later: extend `STAGES`, `STAGE_FLAGS` and the `--stage` choices of `build_parser`; reuse `_write_stage_manifest` and `prepare()`-style protocol copy in tests.
- 16-26: the user re-confirms every pin of `heldout_eval.yaml` before the real preflight. This plan did not run any stage against the real `data/` or `experiments/runs/`.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-12 and 16-13 (preflight part B builds on `HeldoutInputs`, `load_heldout_inputs`, `run_preflight_stage`, `_fail`).
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 15 passed.
- Full experiments suite: 710 passed in 13 min 22 s (695 after wave 1 plus 15). The `src/ai` suite was not run: no `src/ai` file was touched.

## Self-Check: PASSED

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
