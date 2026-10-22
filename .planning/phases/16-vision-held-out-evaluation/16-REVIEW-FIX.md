---
phase: 16-vision-held-out-evaluation
fixed_at: 2026-10-21T00:00:00Z
review_path: .planning/phases/16-vision-held-out-evaluation/16-REVIEW.md
iteration: 1
findings_in_scope: 8
fixed: 8
skipped: 0
status: all_fixed
---

# Phase 16: Code Review Fix Report

**Fixed at:** 2026-10-21
**Source review:** .planning/phases/16-vision-held-out-evaluation/16-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 8 (CR-01, CR-02, WR-01 to WR-06; Info findings out of scope)
- Fixed: 8
- Skipped: 0

**Verification ran in the isolated worktree** (`.claude/worktrees/rf-16-...`, branch `gsd-reviewfix/16-740607`), with
`PYTHONPATH` pointing at the worktree's `src/ai` and the main checkout's `src/backend/.venv`. The real `data/` tree is absent
there, so the real-state tests skip (for example `test_real_heldout_plan_is_pinned`); the real plan was checked by hand
instead (`plan_protocol_problems(real plan, real protocol) == []`). The two `-I` subprocess torch-free tests
(`test_update_model_card_is_torch_free`, `test_report_is_torch_free`) import the editable install of the MAIN checkout in an
isolated subprocess and therefore fail inside the worktree until the commits are on the main branch; the same property was
checked by hand with the worktree's `src/ai` on `sys.path` (both modules import no torch, no cv_common, no h5py).

Test results at the end: `experiments/tests/test_evaluate_test.py` 76 passed, 1 skipped (the real-plan test, no `data/`);
`test_update_model_card.py` and `test_heldout_report.py` 30 passed plus the two torch-free subprocess tests described above;
`test_heldout_world.py` and `test_paper_reference_values.py` 12 passed; `src/ai/tests` `test_test_lock.py`, `test_heldout_eval.py`,
`test_model_card.py` and `test_evaluation_wording.py` 179 passed. The full experiments and `src/ai` suites were not rerun (about
38 minutes for experiments alone).

## Fixed Issues

### CR-01: A repeated `--stage preflight --run-dir <spent run>` overwrites the passing `preflight.json`

**Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
**Commit:** 380b255
**Status:** fixed: requires human verification (logic change)
**Applied fix:** Two parts as in the review. `run_preflight_stage` now refuses (exit 2 `config_invalid`) a `--run-dir` that already
holds `test/test_access_set.json`, `test/metrics.json` or `test/test_access.json` (`_refuse_spent_run_dir`). It is placed in the
preflight stage only, not in the shared `_check_reusable`, because `_open_stage` (rerun, attention) legitimately reuses such
directories. `_record_failure` never replaces an existing passing `preflight.json`: the failure is written beside it as
`preflight.failed.<time>.json` (an existing failing record is still replaced by the next record, so repeated failures in a fresh
directory do not accumulate files). Two regression tests: a repeated preflight on a spent lock keeps `preflight.json`
byte-identical and writes the failure beside it; a run directory with a frozen access set is refused.

### CR-02: A failure between `acquire` and publish spends the single access and discards every score

**Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`, `experiments/README.md`
**Commits:** 73e5426 (code and tests), 7c89956 (README runbook and exit table)
**Status:** fixed: requires human verification (logic change; the largest change of this round)
**Applied fix:**
1. `_post_unlock_dry_run` runs before `acquire` in both `_unlock` and `_rerun`: `compute_artifacts` (QC CSV, deployed card, every
   `heldout.*` aggregation) and `publish_outputs` (strict JSON, absolute-path check, identifier scan) on label-derived rows
   (`_dry_run_rows`, never a model output) into a throw-away directory. Any failure is a refusal before the lock: tabled errors pass
   through, any other exception becomes exit 2 `config_invalid` naming only the exception type (and a file basename for `OSError`),
   never the exception text. Cost: `compute_artifacts` runs one extra time per unlock (a bootstrap pass over all members).
2. `_publish_scored` writes the raw rows to `<target>/.scored.jsonl` first, removes it after a successful publish.
3. A restart (`grant.is_new` false in `_unlock`, which can only mean "subject already accessed, no `metrics.json`") adds an
   `unlock_restarted` entry to `run_manifest.deviations` (decision D-02, reason `incomplete_publish`, code commit, time and the
   sha256 of the first attempt's `.scored.jsonl`). I chose `deviations[]` over the review's `reruns[]` entry with `n: 0`:
   `rerun_count` and the report's rerun table are derived from `reruns[]` and read `n` as a real rerun directory number, so a
   restart entry there would inflate "recomputed N time(s)" and break the rerun table.
4. `run_run_stage` converts an unexpected exception after the lock recorded the access (`session["access_recorded"]`, set in
   `_acquire_access`) into exit 3 `post_unlock_failed` (message: the exception type, the access stays spent, how to restart),
   records `last_failure` in the manifest and still prints the closing "Held-out test accessed N time(s)" line. `LockBusyError` is
   caught in `_acquire_access` as exit 4 `test_lock_busy`. Both reason codes are in the module docstring table and in
   `experiments/README.md`.
Tests changed: `test_run_restart_after_crash_is_idempotent` now injects the failure into `write_test_access_record` (the old
injection into `compute_artifacts` would now be caught by the dry run, which is the point) and asserts exit 3, the surviving raw
rows, the disclosed restart and the unchanged count; `test_run_outputs_pseudonymous_and_scanned_before_lock` now asserts that the
leak is refused before the lock (count 0) and the corrected run is the first access. New tests: unreadable QC CSV is refused
before the lock; `LockBusyError` is exit 4 `test_lock_busy`.
Not done, as the review notes it as optional: the preflight's "sanitisation dry run" was not extended; the pre-lock dry run
covers the same ground at the unlock itself.

### WR-01: The card and the report take the access count from the run manifest, never from the lock

**Files modified:** `src/ai/wsi_ai/evaluation/test_lock.py`, `experiments/update_model_card.py`, `experiments/heldout_report.py`,
`src/ai/tests/test_test_lock.py`, `experiments/tests/test_update_model_card.py`, `experiments/tests/test_heldout_report.py`
**Commit:** d333932
**Status:** fixed: requires human verification (logic change)
**Applied fix:** New read-only helper `test_lock.recorded_access_count(manifest)` finds the lock through the manifest's
`test_lock` block (`task_id`, `test_set_sha256`). The card writer and the report use the larger of the manifest's count and the
lock's. I chose the review's `max()` option over "refuse when they differ": writing the card of run A after run B is a legitimate
action, and the honest label is the lock's count. The report's "This run is test access N; reason recorded" line now uses the
run's own access index (`own_access_index`, the manifest count), so run A is not called access 2. `build_card` refuses (exit 7
`model_card_invalid`) to replace an evaluated block that has a higher `test_access_count` or a later `evaluated_at`; the same
evaluation applied again is allowed. The lock dir is copied privately in the new tests so the module-scoped worlds keep count 1.

### WR-02: The report and the card readers mix files of different reruns

**Files modified:** `experiments/heldout_report.py`, `experiments/update_model_card.py`, `experiments/tests/test_heldout_report.py`
**Commit:** 873d130
**Applied fix:** Both readers take the six result files from the completed reruns only (those with `metrics.json`) and use one
rerun number for all of them; `attention_checks.json` keeps its own marker (it is a single atomic file) and is chosen across all
rerun directories. Test: a copy of the trained run gets an unfinished `rerun_3/` (calibration, strata and cv_vs_test only, with a
marker count 99); both readers still report rerun 1 for the result files and rerun 2 for the attention file.

### WR-03: The published copy suppresses small strata levels but still prints their class counts

**Files modified:** `experiments/heldout_report.py`, `experiments/tests/test_heldout_report.py`
**Commit:** d403ee3
**Applied fix:** In published mode a level under 5 slides shows `< 5` for n and `suppressed` for the class counts, and the note
under the table says so. The test now asserts `J2K | < 5 | suppressed |` and the absence of `J2K | 4 |` in the published copy
(the full report keeps both).
**Follow-up for the orchestrator or the user:** `docs/vision-heldout-report.md` (the already published copy) was generated before
this fix and still prints the sizes and class counts of its small levels. Regenerating it needs the real run directory and the
real lock (git-ignored, absent in the worktree): `experiments/heldout_report.py --run-dir <real run> --publish` from the main
checkout after the merge. I did not regenerate it.

### WR-04: After the unlock, `_frozen_members` re-enumerates the whole registry and refuses any model registered later

**Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
**Commit:** 6b9163f
**Applied fix:** The alias scan in `enumerate_members` skips registry models whose contract `task_id` differs from the plan's task
(the review's second option, which keeps the protection against a model of this task registered after the freeze). Because freeze,
preflight and the live check all use the same function, the frozen subject and the live subject stay comparable. Test: a model of
another task registered later no longer changes the member list; the same model under this task is refused again.

### WR-05: The access record is overwritten on a restart, and written non-atomically

**Files modified:** `src/ai/wsi_ai/evaluation/test_lock.py`, `src/ai/tests/test_test_lock.py`
**Commit:** 31fb0cc
**Status:** fixed: requires human verification (logic change)
**Applied fix:** `write_test_access_record` keeps an existing record of the same `access_index` and `subject_sha256` and appends the
new grant to its `evaluations` list (`acquired_at`, `is_new`, `lock_file_sha256_after`), so `evaluated_at` (read from
`acquired_at`) stays that of the first access. The write goes through a temporary file and `os.replace`. A record of another access
at the same path is still replaced. Limit: if the first attempt died before the record was written (as in the restart test), the
restart's record is the first one on disk and says `is_new: false`; the lock file remains the authority for the first grant.
The manifest's `lock_file_sha256_after` follows the latest grant, so it can differ from the kept record's value after a restart.

### WR-06: `shortcut_review_trigger` is a required plan key that nothing reads

**Files modified:** `experiments/evaluate_test.py`, `experiments/tests/test_evaluate_test.py`
**Commit:** bffd436
**Applied fix:** `plan_protocol_problems` reports `shortcut_review_trigger.test_roc_auc_gt` when the plan's value is not
`heldout.SHORTCUT_ROC_AUC_THRESHOLD` (the review's first option: assert agreement, rather than threading the plan value through
`cv_vs_test` and `update_model_card`, which would change the pre-registered numeric path). A disagreement exits 3
`plan_protocol_mismatch` with `keys`. The real plan agrees (0.95), checked by hand.

---

_Fixed: 2026-10-21_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
