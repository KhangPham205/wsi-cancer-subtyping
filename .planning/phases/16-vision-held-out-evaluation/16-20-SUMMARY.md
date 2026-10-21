---
phase: 16-vision-held-out-evaluation
plan: 20
subsystem: evaluation
tags: [reruns, new-test-access, xr-01, lock-key-invariance, versioned-outputs, run-stage, d-02, d-07, t-16-64, t-16-65, t-16-66, t-16-67]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test --stage run with allow_spent, score_members, compute_artifacts, publish_outputs(target_rel), _acquire_access, _CARRIED_MANIFEST_KEYS (16-15, 16-17); write_test_access_record(relpath=) and the content-keyed TestLock (16-07); the synthetic held-out world and trained-provenance helper (16-08)"
  - phase: 05-evaluation-libraries
    provides: "TestLock.acquire (idempotent per subject, new_test_access_requires_reason, reason_too_short, refusals logged), MIN_REASON_CHARS"
provides:
  - "evaluate_test --stage run --rerun --reason: a code-only fix recomputed into test/rerun_<n>/ under the SAME access (count unchanged, is_new false, one more evaluation), access-1 files never touched, run_manifest.reruns[] = {n, stage, reason, code_commit, files_changed, created_at}"
  - "evaluate_test --stage run --new-test-access --reason: a different frozen set, in a run directory of its own, as a counted and reasoned access 2 (every label reads 'test accessed 2 time(s)')"
  - "evaluate_test._rerun, _check_run_modes, _check_reason, _completed_reruns, _code_changes, _access_mapping, _publish_scored; _acquire_access(new_access=, reason=); STAGE_FLAGS['run'] with rerun, new_test_access and reason; 'reruns' in _CARRIED_MANIFEST_KEYS"
  - "XR-01 acceptance tests: second access with reason, lock path and count invariant to development folds and split serialisation"
affects: [16-21 attention stage (extends _CARRIED_MANIFEST_KEYS; reads run_manifest.reruns), 16-22 report (reruns[], rerun_count, test/rerun_<n>/), 16-23 card update, 16-25 docs, 16-26 real preflight, 16-27 real run]

actuals:
  tokens: 11900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Every refusal before the lock: flag combinations (exit 2), reason length (exit 4, nothing logged), recorded-access check (exit 4 no_recorded_access), git diff basis, bags, then the GPU session, then one acquire"
    - "Disclosure at the moment of the evaluation: the reruns[] entry is written to the manifest right after the acquire (status running), then completed, so a crash leaves the evaluation in the lock AND the manifest; a restart replaces the entry with the same n"
    - "One writer for every access record: the rerun record goes through write_test_access_record(run_dir, grant, relpath='test/rerun_<n>/test_access.json')"
    - "Fixed-argv git: files_changed from git diff --name-only -z <access commit> <HEAD> --, both commits checked as full hex hashes first"

key-files:
  created: []
  modified:
    - experiments/evaluate_test.py
    - experiments/tests/test_evaluate_test.py

key-decisions:
  - "A rerun re-evaluates a RECORDED access only: its subject must already be an access of the lock (read-only check), else exit 4 no_recorded_access with nothing logged; this is what guarantees acquire returns is_new false and the count does not move, and a model change can only be a new access"
  - "--new-test-access needs a recorded first access to be new against (count 0 is exit 2 config_invalid: the first access is made without it, with --confirm-unlock on real data), so the flag can never be a way around the first-unlock confirmation"
  - "A rerun is never a first access (--rerun with --confirm-unlock is exit 2), --rerun and --new-test-access exclude each other, and --reason belongs to exactly those two"
  - "A reason below 10 non-space characters is checked for a rerun before the lock (exit 4 reason_too_short, nothing logged); for --new-test-access TestLock decides, so the refusal is logged in the lock"
  - "The files-changed basis is the git commit the lock recorded at the access of this run's subject (not a guess): an unusable commit or a failing git diff is exit 2 config_invalid, because the diff cannot be disclosed"
  - "--new-test-access in a run directory that already has test/metrics.json is exit 2 config_invalid; without it the same state stays exit 2 outputs_exist_without_rerun"
  - "The new-access XR-01 test runs in the relabelled trained-provenance tmp world so the label is the held-out label; the two run dirs differ by the V4 fold-model members (seed refits cannot run in real mode on the synthetic world)"

patterns-established:
  - "Tests that need a second frozen set prepare both run dirs (preflight and freeze) BEFORE the first unlock, because preflight, seed-refits and freeze refuse a spent lock (D-07); see Issues Encountered"
  - "Helpers commit_code_fix (fixed-argv commit in the tmp world repo), flat_shas, tree_shas, lock_document, run_manifest_of"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "--stage run --rerun --reason recomputes a code-only fix into test/rerun_<n>/ (n = 1, 2 in order) under the same access: lock count 1, is_new false, evaluations 2 then 3, no refusal, access-1 files byte-identical, frozen set and seed-refit checkpoints reused (the refit helper is never called), complete D-28 file set per rerun with rerun_count = n, the access record at test/rerun_<n>/test_access.json from the one writer, and run_manifest.reruns[] with exactly the six D-02 keys, code_commit equal to HEAD and files_changed from the git diff"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_unlock_single_access_and_rerun_versioned_same_access"
        status: pass
    human_judgment: false
  - id: D2
    description: "Rerun reason boundary and refusals: 9 non-space characters (spaces, padding and tabs do not count) exits 4 reason_too_short with the lock bytes unchanged and no rerun directory, 10 is accepted; --rerun without --reason, without access-1 outputs, with --new-test-access or --confirm-unlock, and a lone --reason exit 2 config_invalid; a subject with no recorded access exits 4 no_recorded_access with nothing logged"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_rerun_reason_boundary_9_vs_10_chars"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_rerun_usage_and_state_refusals_before_the_lock"
        status: pass
    human_judgment: false
  - id: D3
    description: "A new checkpoint set against the same test ids is refused on --stage run without the flag (exit 4 new_test_access_requires_reason), with a short reason or with none (exit 4 reason_too_short), each refusal logged and the count still 1; --new-test-access --reason grants access 2, records the reason in the lock and in that run's test/test_access.json and manifest, every JSON label reads 'test accessed 2 time(s)', access-1 outputs are untouched, the flag is refused (exit 2) in a run dir with outputs and as a first access"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_new_member_refused_then_second_access_with_reason"
        status: pass
    human_judgment: false
  - id: D4
    description: "XR-01 lock-key invariance: after an unlock, a split with other development folds and a whitespace re-serialisation give the same TestLock path and count 1; the preflight on either exits 3 split_sha_mismatch with the lock bytes unchanged; no lock file is named after a split-file sha; test_access.json, test_access_set.json and the manifest test_lock carry test_set_sha256 equal to the split's test.slide_ids_sha256"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds"
        status: pass
    human_judgment: false
  - id: D5
    description: "The manifest mirrors the lock across stages (0 after preflight and freeze, 1 after run, still 1 after a rerun with reruns[0]); the access-1 record test/test_access.json is untouched by the rerun and the manifest lock sha follows the lock"
    requirement: EVV-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_manifest_count_mirrors_lock_across_stages"
        status: pass
    human_judgment: false
  - id: D6
    description: "Behaviour on the real data: a real rerun or a real second access, the real git diff of a real code fix, and the real artifact values"
    requirement: EVV-01
    verification: []
    human_judgment: true
    rationale: "Every test runs on the synthetic world under tmp with a stubbed GPU session; the real unlock is the user-approved plan 16-01 (after 16-26 and 16-27), which this plan must not run. data/eval_locks/ is still absent."

duration: 54min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 20: reruns and new test access Summary

**`evaluate_test.py --stage run` now has its two disclosed after-the-unlock paths and no silent one: `--rerun --reason` recomputes a code-only fix into `test/rerun_<n>/` under the same access (count unchanged, `reruns[]` with reason, commit and files changed), `--new-test-access --reason` evaluates a different frozen set as a counted, reasoned access 2, and the XR-01 invariance of the lock key is pinned by tests**

## Performance

- **Duration:** 54 min (start from the end of 16-19 at 2026-10-20T23:56Z; this run did not read a clock at its start)
- **Started:** 2026-10-20T23:56:00Z
- **Completed:** 2026-10-21T00:55:00Z
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 2

## Accomplishments

- `--stage run --rerun --reason TEXT --run-dir RUN`: needs the access-1 outputs, a reason of at least 10 non-space characters (exit 4 `reason_too_short`, nothing logged) and a subject that is a recorded access of the lock (exit 4 `no_recorded_access` otherwise). It reuses the frozen access set and the seed-refit checkpoints on disk (nothing is frozen or trained), calls `acquire` once (`is_new` false, count unchanged, one more evaluation), scores through `score_members`, and writes everything through `compute_artifacts` and `publish_outputs` into `test/rerun_<n>/` with `rerun_count` = n in every JSON file and the access record from `write_test_access_record(..., relpath="test/rerun_<n>/test_access.json")`. Access-1 files are byte-identical afterwards.
- `run_manifest.reruns[]` gets `{n, stage, reason, code_commit, files_changed, created_at}`; `files_changed` is the fixed-argv `git diff --name-only -z <commit recorded at the access> <HEAD> --`. The entry is written right after the acquire and again at the end, so a crash cannot leave an undisclosed evaluation. The manifest count keeps mirroring the lock.
- `--new-test-access --reason TEXT` is passed through `_acquire_access` to `TestLock.acquire`: a different frozen set is refused without the flag, with a short reason or with none (each refusal logged by the lock, count unchanged); with a valid reason it becomes access 2, its reason is in the lock, in that run's `test/test_access.json` and in the manifest, and every label reads "test accessed 2 time(s)". The flag is refused in a run directory that already has outputs and as a first access.
- Verified on the synthetic and trained-provenance tmp worlds: 63 tests in `test_evaluate_test.py` (6 new), experiments suite 758 passed (752 + 6) in 27 min 52 s, `data/eval_locks/` still absent, `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): a versioned code-fix rerun under the same access** - `0d86f9e` (feat). The tracer feedback gate re-ran `-k "rerun or mirrors_lock"` after the final edit (5 passed, 7 min 39 s) before the expansion task.
2. **Task 2 (TDD): new access with a reason and lock-key invariance (XR-01)** - `3f77874` (test). The pass-through it tests was already part of `0d86f9e` (see Deviations, process note 5), so there is no RED/GREEN pair.

**Plan metadata:** this SUMMARY's commit and the docs(16-20) commit that holds STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - `_rerun`, `_check_run_modes`, `_check_reason`, `_completed_reruns`, `_code_changes`, `_access_mapping`, `_publish_scored`; `_unlock` shares the publish path and takes `--new-test-access`; `_acquire_access(new_access=, reason=)`; `STAGE_FLAGS["run"]`; `"reruns"` carried across stage rewrites; module docstring and `--rerun/--reason/--new-test-access/--confirm-unlock` help texts; `subprocess`, `git_state`, `MIN_REASON_CHARS`, `repo_root` imports
- `experiments/tests/test_evaluate_test.py` - 6 new tests (`test_unlock_single_access_and_rerun_versioned_same_access`, `test_rerun_reason_boundary_9_vs_10_chars`, `test_rerun_usage_and_state_refusals_before_the_lock`, `test_manifest_count_mirrors_lock_across_stages`, `test_new_member_refused_then_second_access_with_reason`, `test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds`), helpers `commit_code_fix`, `flat_shas`, `tree_shas`, `lock_document`, `run_manifest_of`, `fold_variants_plan`, and one 16-17 test updated

## Decisions Made

See `key-decisions`. In short: a rerun can only re-evaluate a recorded access (so it can never be a hidden second access), `--new-test-access` can never be the first access, every refusal that needs no lock comes before it, the rerun is disclosed in the manifest at the moment it is evaluated, and the files-changed basis is the commit the lock recorded.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] A rerun re-evaluates a recorded access only**
- **Found during:** Task 1
- **Issue:** the plan says a rerun reuses the frozen subject but does not say what happens when that subject has no access in the lock (a run dir copied or tampered). `acquire` would then treat it as a new subject and log a refusal, or, with a count of 0 on synthetic data, grant a first access from a "rerun" (T-16-65).
- **Fix:** a read-only check before the lock: the run's subject must be among `lock.accesses()`, else exit 4 `no_recorded_access` (a reason code already in the D-40 table) with nothing logged; `acquire` is then guaranteed `is_new` false, and a defensive guard refuses a grant that is new.
- **Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
- **Verification:** `test_rerun_usage_and_state_refusals_before_the_lock` (lock bytes unchanged, count 1, no rerun directory)
- **Committed in:** `0d86f9e`

**2. [Rule 2 - Missing critical] The flag combinations cannot open a back door to the first access**
- **Found during:** Task 1
- **Issue:** `TestLock.acquire` at count 0 grants a TRAINED-ON-REAL first access to `new_access=True` with a valid reason, without `confirm_first_access`; passing `--new-test-access` through would let the flag replace `--confirm-unlock`. A rerun with `--confirm-unlock`, a lone `--reason` or both modes together are meaningless and would be silently dropped.
- **Fix:** `_check_run_modes` (exit 2 before anything is read): `--rerun` with `--new-test-access` or `--confirm-unlock`, a lone `--reason` and `--rerun` without `--reason` are `config_invalid`; `--new-test-access` against a lock at count 0 is `config_invalid` ("the first access is made without it").
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_rerun_usage_and_state_refusals_before_the_lock`, `test_new_member_refused_then_second_access_with_reason` (first-access refusal, lock file absent)
- **Committed in:** `0d86f9e`

**3. [Rule 2 - Missing critical] The rerun is disclosed when it is evaluated, not only when it ends**
- **Found during:** Task 1
- **Issue:** appending `reruns[]` only at the end would leave a crash after the acquire with one more evaluation in the lock and nothing in the manifest.
- **Fix:** the entry is written (manifest status `running`) right after the acquire and again, unchanged, at completion; a restart of an incomplete rerun reuses the same `n` and replaces the entry.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** the manifest assertions of the tracer test; the crash-restart path itself is the 16-17 mechanism (`publish_outputs` leaves no `metrics.json`) and has no dedicated rerun test
- **Committed in:** `0d86f9e`

**4. [Rule 1 - Bug in an earlier test] The 16-17 test pinned the old rejection of the flags**
- **Found during:** Task 1
- **Issue:** `test_run_without_frozen_set_exit_2` asserted that `--rerun`, `--new-test-access` and `--reason` are all rejected as unused flags by the run stage, which is exactly what this plan changes (the 16-17 hand-off says so).
- **Fix:** it now asserts that a lone `--rerun` or `--reason` is a usage error and that `--new-test-access --reason ...` reaches `frozen_set_missing`.
- **Files modified:** `experiments/tests/test_evaluate_test.py`
- **Verification:** the test passes in the full module and suite run
- **Committed in:** `0d86f9e`

**5. [Process note - TDD gate]** Task 2 is `tdd="true"` but its production change (`new_access`/`reason` through `_acquire_access`, the `config_invalid` refusals for a run dir with outputs and for a first access, the `STAGE_FLAGS` entries) was needed by the tracer's flag validation and is in `0d86f9e`. Both Task 2 tests therefore passed at their first run (no RED). Their soundness was checked by a mutation: `new_access=False` in `_acquire_access` makes `test_new_member_refused_then_second_access_with_reason` fail (`new_test_access_requires_reason` where `reason_too_short` is expected). The XR-01 invariance test pins behaviour that lives in `test_lock.py` (16-07) and needs no `evaluate_test.py` change.

**6. [Process note - tests beyond the plan's five]** One more test, `test_rerun_usage_and_state_refusals_before_the_lock`, covers the refusals of deviations 1 and 2.

**7. [Process note - second frozen set in real mode]** The plan describes the new set as "one extra or retrained member". The seed refits cannot run in real (trained-label) mode on the synthetic world, so the two run dirs of the new-access test differ by the V4 fold-model members (plan A: V0 folds, plan B: V0 and V4 folds), which is a different member list and a different subject.

---

**Total deviations:** 4 auto-fixed (3 Rule 2, 1 Rule 1) plus 3 process notes
**Impact on plan:** All four protect the single, counted access or the D-01 labelling; no file outside the plan's two was touched and no `src/ai` change was needed.

## Issues Encountered

- **Open question for the user (not decided here): a run directory for a second access cannot be prepared after the first access.** `--stage preflight`, `seed-refits` and `freeze` all call `check_lock_state` without `allow_spent`, so once `data/eval_locks/.../<test_set_sha256>.json` is at count 1 they exit 4 `test_lock_count_nonzero` (that is D-07 and the 16-11 test `test_lock_nonzero_before_first_unlock_exit_4`). A new model evaluated after seeing the test therefore has no way to reach `--stage run --new-test-access` in real use; the new run dir's preflight and freeze would have to run BEFORE access 1, which defeats the point of a model change made after the unlock. The tests of this plan prepare both run dirs before the first unlock. The honest options are (a) leave it: after the unlock no second access is possible, which is stricter than D-07 intends, (b) let preflight, seed-refits and freeze accept a spent lock when `--new-test-access` is given (a small change, but it alters the pinned D-07/16-11 contract), or (c) a follow-up gap plan. I did not change preflight, seed-refits or freeze (outside this plan and a D-07 change); the orchestrator or user should decide before 16-25 documents the new-access workflow.
- Each test that builds a frozen world takes 20-100 s; the module takes about 12 minutes and the suite 27 min 52 s (the earlier 19 min figure was measured on a quieter host and without two concurrent test runs).
- Ruff reports the three RUF059 warnings of 16-11 tests only (found before this plan, left as they were); the new code is clean.
- `code_commit` is HEAD; whether the working tree was dirty is not recorded (the plan fixes the six keys). A code fix must be committed to be disclosed through `files_changed`.

## Known Stubs

None. Nothing in the rerun or new-access paths returns placeholder data.

## Threat Flags

None. T-16-64 (silent re-computation: versioned `test/rerun_<n>/`, `reruns[]` with reason, commit and files changed, access-1 outputs byte-identical, disclosure written at the evaluation), T-16-65 (a model change presented as a rerun: a rerun re-evaluates a recorded subject only, any other subject needs `--new-test-access` with a reason, exit 4 otherwise, refusals logged), T-16-66 (a second counter from split re-folding: lock keyed by `test_set_sha256`, XR-01 invariance test) and T-16-67 (git argument injection: fixed argv, no shell, commits checked as full hex hashes, `--` end marker) are mitigated as planned. The real held-out test was not touched: no lock acquired outside tmp worlds, `data/eval_locks/` absent, no real stage run, no `--confirm-unlock`, `--rerun` or `--new-test-access` outside a tmp world.

## Hand-offs

- 16-21 (attention): `reruns` is in `_CARRIED_MANIFEST_KEYS`; extend that tuple with the keys the attention stage adds. A rerun's access record is `test/rerun_<n>/test_access.json`; `test/attention_access.json` still needs its own `relpath=` call.
- 16-22/16-23 (report, card): read `run_manifest.reruns[]` and each `test/rerun_<n>/metrics.json` (`rerun_count` = n, `test_access_count` = the lock's count at that moment); the access-1 deployed ROC-AUC stays in `test/metrics.json`. A new-access run's files carry `test_access_count` 2 and `rerun_count` 0 and live in a different run directory.
- 16-25 (docs): document `--rerun --reason` and `--new-test-access --reason`, and settle the preparation question above first.
- 16-26/16-27 (real data): a real rerun is `--stage run --run-dir <the real run> --rerun --reason "..."` with the fix committed; do not use `--confirm-unlock` with it.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-21 and the report/card plans: both after-the-unlock paths exist, are counted and disclosed, and are tested on the synthetic world.
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.
- One decision is open (Issues Encountered): how a run dir for a second access is prepared after the first access.

## TDD Gate Compliance

Task 2 has a `test(16-20)` commit (`3f77874`) and no later `feat(16-20)` commit: its production change was part of the tracer commit `0d86f9e` (deviation, process note 5). This is a warning, not a failure of the plan's tests; a mutation shows the first test is sensitive to the behaviour.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 63 passed (57 before, 6 new); the three tracer tests plus `test_manifest_count_mirrors_lock_across_stages` and the 16-17 `test_run_without_frozen_set_exit_2` passed in 7 min 07 s, the two Task 2 tests in 3 min 11 s.
- Full experiments suite: 758 passed in 27 min 52 s (752 after 16-17 plus 6). The `src/ai` suite was not run: no `src/ai` file was touched and the XR-01 tests only call `TestLock` through `evaluate_test.py`.

## Self-Check: PASSED

- Files: `experiments/evaluate_test.py` and `experiments/tests/test_evaluate_test.py` exist; `grep -c "relpath="` 3, `grep -c "new_access="` 2, `grep -c "def _rerun"` 1.
- Commits: `0d86f9e` and `3f77874` are in `git log`.
- Acceptance: the three tracer tests and the two Task 2 tests pass together with every earlier test (63 in the module, 758 in the suite).
- Real state: `data/eval_locks/` absent; `git status --porcelain data/ experiments/runs/` empty.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
