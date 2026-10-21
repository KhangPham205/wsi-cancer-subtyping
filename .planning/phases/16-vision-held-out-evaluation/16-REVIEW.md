---
phase: 16-vision-held-out-evaluation
reviewed: 2026-10-21T00:00:00Z
depth: standard
files_reviewed: 55
files_reviewed_list:
  - experiments/configs/heldout_eval.yaml
  - experiments/configs/paper_reference_values.yaml
  - experiments/evaluate_test.py
  - experiments/heldout_report.py
  - experiments/refit_model.py
  - experiments/run_ablation.py
  - experiments/stats_compare.py
  - experiments/tests/conftest.py
  - experiments/tests/heldout_world.py
  - experiments/tests/test_ablation.py
  - experiments/tests/test_evaluate_test.py
  - experiments/tests/test_heldout_real_dev_rehearsal.py
  - experiments/tests/test_heldout_report.py
  - experiments/tests/test_heldout_world.py
  - experiments/tests/test_paper_reference_values.py
  - experiments/tests/test_refit_register.py
  - experiments/tests/test_update_model_card.py
  - experiments/update_model_card.py
  - src/ai/tests/test_attention_checks.py
  - src/ai/tests/test_evaluation_wording.py
  - src/ai/tests/test_heldout_attention.py
  - src/ai/tests/test_heldout_eval.py
  - src/ai/tests/test_inference.py
  - src/ai/tests/test_model_card.py
  - src/ai/tests/test_test_lock.py
  - src/ai/wsi_ai/evaluation/attention_checks.py
  - src/ai/wsi_ai/evaluation/heldout.py
  - src/ai/wsi_ai/evaluation/test_lock.py
  - src/ai/wsi_ai/evaluation/wording.py
  - src/ai/wsi_ai/inference/attention_probes.py
  - src/ai/wsi_ai/inference/batch_predict.py
  - src/ai/wsi_ai/models/model_card.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/schemas/explainability.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/screening_service.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_phase10_real_heatmap.py
  - src/backend/tests/test_phase16_heldout_card.py
  - src/backend/tests/test_phase7_real_tcga.py
  - src/backend/tests/test_screening_api.py
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/features/screening/HeldOutBlock.tsx
  - src/frontend/src/features/screening/heldOut.test.ts
  - src/frontend/src/features/screening/heldOut.ts
  - src/frontend/src/features/screening/ModelCard.test.tsx
  - src/frontend/src/features/screening/ModelCard.tsx
  - src/frontend/src/i18n/en.ts
  - src/frontend/src/i18n/i18n.test.tsx
  - src/frontend/src/i18n/vi.ts
  - src/frontend/src/services/api.test.ts
  - src/frontend/src/services/api.ts
  - src/frontend/src/styles/screening.css
  - src/frontend/tests/browser/screening.spec.ts
findings:
  critical: 2
  warning: 6
  info: 6
  total: 14
status: issues_found
---

# Phase 16: Code Review Report

**Reviewed:** 2026-10-21
**Depth:** standard
**Files Reviewed:** 55
**Status:** issues_found

## Summary

The phase-16 source (the held-out CLI, the lock, the aggregation library, the report and card writers, the backend
projection and the UI) was read in full. The test files were read for reliability only (the real-state guards, the
opt-in rehearsal, the real-state backend test), not line by line.

The core invariants hold in the code as written:

- `TestLock.acquire` has exactly one production caller family (`_acquire_access` in `evaluate_test.py`). Every route into
  it is preceded by a read-only check. The attention stage and the rerun stage pass `new_access=False` and
  `confirm_first_access=False`. The same subject can never become a second access, because rule 1 in `acquire` runs before
  the count rules.
- `preflight`, `seed-refits` and `freeze` only read the lock (`access_count()`). The lock file is created only inside
  `acquire`.
- `heldout.py`, `wording.py`, `test_lock.py`, `update_model_card.py` and `heldout_report.py` import no torch. I checked
  this in a subprocess. The synthetic-fixture path is also fenced by `is_real_cohort`, so a synthetic flag cannot reach a
  real cohort.
- The API projection builds the held-out view by named keys, cuts digests to prefixes and carries no slide, patient or
  inference identifiers.

Two defects break the single-access and honesty goals and should be fixed before the evaluation is relied on (CR-01,
CR-02). The warnings are mostly stale-state and partial-state readers (report and card) and one privacy-intent mismatch
in the published report. They are not reachable through the CLI today, because the known gap (preflight refuses a spent
lock) blocks the second-access flow. They become reachable once that gap plan lands, so they should be fixed together
with it.

Nothing below repeats the two items already recorded for the gap plan.

## Critical Issues

### CR-01: A repeated `--stage preflight --run-dir <spent run>` overwrites the passing `preflight.json` and permanently blocks `attention` and `--rerun`

**File:** `experiments/evaluate_test.py:1679-1681, 1738-1740, 1776-1789` (also `1518-1534`, `1550-1574`, `1808-1820`)

**Issue:** `run_preflight_stage` accepts an existing run directory. `_check_reusable` only checks that the directory is a
held-out run made from the same plan, so a run directory that already holds the unlock outputs passes it. The stage then
runs `check_lock_state(inputs)` with `allow_spent=False`. On a spent lock this raises `test_lock_count_nonzero`, and the
`except CliError` handler calls `_record_failure`. That function calls `_write_preflight(status="fail", gates=None, ...)`,
which atomically replaces the existing `preflight.json` of the run. It also writes `last_failure` into `run_manifest.json`.

`_open_stage`, which every later stage uses (`run --rerun`, `attention`), calls `_read_passing_preflight`. That function
raises `config_invalid` ("The preflight of this run did not pass") for any `status != "pass"`. Re-creating a passing
preflight is impossible, because preflight refuses a spent lock. This is the known-gap behaviour, but here its effect is
to destroy evidence of a passing preflight in a run that has already spent its one access, and to lock out the attention
stage and the code-only rerun for that run directory for good. One mistyped or repeated command is enough. The tests only
cover a failing preflight in a fresh directory (`test_lock_nonzero_before_first_unlock_exit_4`, `test_evaluate_test.py:403`).

**Fix:** Refuse to touch a run directory that has a lock-affecting history, and never downgrade an existing pass record:

```python
def _check_reusable(run_dir: Path, plan_bytes: bytes) -> None:
    ...
    if (run_dir / "test" / "test_access_set.json").exists() or (run_dir / "test" / "metrics.json").exists():
        raise _config_error("--run-dir already holds a frozen access set or unlock outputs; a preflight is not repeated in it.")

def _record_failure(...):
    target = run_dir / PREFLIGHT_FILE
    if target.exists():  # keep the last passing record; write the failure beside it
        target = run_dir / f"preflight.failed.{_now_iso().replace(':', '')}.json"
    ...
```

Add a test that runs preflight in a run directory after `plant_lock` and asserts `preflight.json` is byte-identical
afterwards.

### CR-02: A failure between `acquire` and publish spends the single access and discards every score

**File:** `experiments/evaluate_test.py:2979-2998, 2578-2580, 2617, 3803-3820` (and `2813-2815`)

**Issue:** `_unlock` acquires the lock, scores all members (`score_members`) and only then calls `_publish_scored`. That
function runs `compute_artifacts`, `write_test_access_record` and `publish_outputs`. Nothing is persisted between scoring
and the artifact computation. Several inputs are first read inside `compute_artifacts`, after the access is spent, and
the preflight never validates them:

- `bias.load_acquisition_metadata(inputs.dataset, inputs.qc_csv_path)` at line 2580 opens the QC CSV with `open(...)`.
  A missing file or a renamed column raises `FileNotFoundError` or an error from `strata_metrics`.
- `load_model_card(models_dir() / deployed model_id)` at line 2617.
- The `ValueError`s of `heldout.*` (for example `_require_pseudonymous`, `_prepare`, `strata_metrics`: "level sizes
  disagree").

None of these are `CliError`. `main()` (lines 3803-3820) only catches `CliError`, `RunDirError`, `PathConfigError` and
`RunManifestError`. The result is a bare traceback, no `_record_stage_failure`, no `test accessed N time(s)` line, and a
manifest stuck at `status: running`. The lock says the access is spent and no result file exists. `predictions.jsonl`
is also gone, because it is only written at publish.

The documented restart (same command, same subject, `is_new` false) then re-scores the test after whatever code or data
fix was needed. That is a re-evaluation of the test that is not disclosed: no `reruns[]` entry, no reason, no code commit.
It also undermines "access counted and disclosed". The same applies to a `sanitisation_failed` raised by
`publish_outputs`. `LockBusyError` from `FileLock.acquire(timeout_s=30)` inside `acquire` is likewise uncaught
(`_acquire_access` only catches `TestAccessRefused`).

**Fix:** Two parts.

1. Validate every post-unlock input before `acquire`. At minimum read the QC CSV and call `load_acquisition_metadata` for
   the test slides, load the deployed card, and dry-run `compute_artifacts` on synthetic rows or on the development rehearsal.
   The preflight already has a "sanitisation dry run", and this extends it.
2. Persist the raw rows immediately after scoring, and make a restart visible. For example:

```python
scored = score_members(members, inputs.test_ids, inputs, resolved)
_write_jsonl_strict_atomic(run_dir / TEST_DIR / ".scored.jsonl", scored.rows)   # raw rows, before anything can fail
...
# on restart with an existing access of this subject and no metrics.json:
reruns.append({"n": 0, "stage": "run", "reason": "restart after incomplete publish", "code_commit": git_state()["commit"], ...})
```

Also add a catch-all in `main()` for `Exception` after the lock is acquired: print one JSON line with the reason, print
`access_count_line(session["count"])`, and call `_record_stage_failure`.

## Warnings

### WR-01: The card and the report take the access count from the run manifest, never from the lock, and nothing stops a card regressing to a lower count

**File:** `experiments/update_model_card.py:193-195, 422-429`; `experiments/heldout_report.py:224-225, 432`; `src/ai/wsi_ai/models/model_card.py:939-958`

**Issue:** `access_count` comes from `manifest["test_access_count"]` of the one run directory being read. That value is
written when a stage of that run last ran. After a counted second access in another run directory (`--new-test-access`)
the manifest of run A still says 1. `update_model_card.py --run-dir A` then writes `test accessed 1 time(s)` into a card
and `heldout_report.py --run-dir A --publish` writes the same line into `docs/vision-heldout-report.md`, although the lock
says 2. `apply_held_out_results` replaces `held_out_test` unconditionally, so a card that already says "accessed 2" is
silently rewritten with a lower count and an older run id. The label is the honesty guarantee of this phase, and it
should not depend on which run directory happens to be named.

**Fix:** Read the lock read-only in both tools (`TestLock.from_cv_split_dict(split).access_count()`, using the split pinned
in the manifest) and refuse when it differs from the manifest value, or use `max()` and say so. In `build_card`, refuse
to replace an existing evaluated block whose `test_access_count` or `evaluated_at` is newer than the run being applied.

### WR-02: The report and the card readers mix files of different reruns, because they ignore the "metrics.json last" completeness marker

**File:** `experiments/heldout_report.py:283-300`; `experiments/update_model_card.py:240-259`; compare `experiments/evaluate_test.py:2852-2863`

**Issue:** `publish_outputs` moves `metrics.json` last on purpose, so that a directory without it is an unfinished
publish, and `_completed_reruns` uses exactly that marker. Both readers instead pick, per file, the highest-numbered
`rerun_<n>/<name>` that exists. After a crash in the middle of a rerun publish, `rerun_2/` can hold `calibration.json`,
`strata.json` and others but no `metrics.json`. The report and the card then combine `metrics.json` of rerun 1 (or
access 1) with `calibration.json` of the unfinished rerun 2. That gives a card block whose ROC-AUC and Brier come from
two different evaluations, and a "latest recompute" claim that is not true.

**Fix:** Build the candidate list from completed reruns only (those with `metrics.json`; attention reruns with
`attention_checks.json` for that single file) and pick one rerun number for all six result files:

```python
done = [n for n in reruns if (test_dir / f"rerun_{n}" / "metrics.json").is_file()]
number = max(done, default=0)
payload = _read_json(test_dir / (f"rerun_{number}" if number else "") / name, ...)
```

### WR-03: The published copy suppresses small strata levels but still prints their class counts

**File:** `experiments/heldout_report.py:722-740`; test `experiments/tests/test_heldout_report.py:503`

**Issue:** In `published` mode a level with fewer than 5 slides gets "suppressed" in the accuracy, Brier and AUC cells,
and the report states that "a smaller level would be a per-slide row". The row still prints `n` and `counts`
(`LUAD a, LUSC b`). For a level of one slide the class counts are that slide's label, and for 2 to 4 slides they bound
it tightly. Strata include `site_id` and `scanner_id`, so a level is a single institution or scanner. The test asserts
`J2K | 4 |` is still present. That contradicts the stated intent that the published file holds no per-slide row.

**Fix:** In published mode, replace `n` and `counts` for small levels as well (`"< 5"`, `"suppressed"`), or drop the
level from the published table and keep only a count of suppressed levels. Update `test_heldout_report.py:503` to assert
the counts are absent.

### WR-04: After the unlock, `_frozen_members` re-enumerates the whole registry and refuses any model registered later, which blocks `attention` and `--rerun`

**File:** `experiments/evaluate_test.py:1081-1095, 2411-2425`

**Issue:** `enumerate_members` raises `frozen_set_mismatch` for every available registry model whose weights are not a
frozen member ("The registered model ... is not a frozen member"). It does not filter by task. `_frozen_members` runs
this before every `--rerun` and every `attention` stage, so registering any unrelated model (another task, a Phase 17
model, an experiment) after the unlock makes the attention stage and any code-only rerun of this already-spent access
fail with exit 3. The check protects the first unlock (a model registered after the freeze), but for a re-evaluation of
the already-recorded subject it only creates a failure mode. The error blocks work on a spent access without any
correctness benefit, because the subject on disk is what is used.

**Fix:** When the lock already holds the subject (rerun and attention), compare only the frozen members' aliases and
checkpoints, and ignore registry models of other tasks. Or restrict the alias scan to models whose contract `task_id`
equals the plan's.

### WR-05: The access record is overwritten on a restart, and written non-atomically

**File:** `experiments/evaluate_test.py:2938-2940`; `src/ai/wsi_ai/evaluation/test_lock.py:260-280`; `experiments/update_model_card.py:425`

**Issue:** `write_test_access_record` is called from `_publish_scored` with a fresh grant on every run of the stage. After
a restart (see CR-02) the grant has `is_new: false` and a new `acquired_at` and `lock_file_sha256_after`.
`test/test_access.json`, the evidence of the first access, is silently replaced, and the card's `evaluated_at` is taken
from it. It is written with `write_text`, not through a temp file and `os.replace` like every other record, so a crash
mid-write leaves a truncated file that `update_model_card` and `heldout_report` then read (exit 2).

**Fix:** In `write_test_access_record`, if the target exists and its `access_index` and `subject_sha256` match, keep the
original record and append an `evaluations` list (or write a `restart_n` sibling). Write through a temp file plus
`os.replace`.

### WR-06: `shortcut_review_trigger` is a required plan key that nothing reads, and the 0.95 threshold is hard-coded

**File:** `experiments/evaluate_test.py:256, 313-353`; `src/ai/wsi_ai/evaluation/heldout.py:83`; `experiments/configs/heldout_eval.yaml:79`

**Issue:** The pre-registered plan pins `shortcut_review_trigger: {test_roc_auc_gt: 0.95}` and `_validate_plan` demands the
key, but no code reads its value. `heldout.SHORTCUT_ROC_AUC_THRESHOLD = 0.95` is the only threshold in effect. Editing the
plan (committed and hashed) would change nothing, and a disagreement between plan and code would never be detected.
That undermines "the plan is the pre-registration".

**Fix:** In `plan_protocol_problems` (or `_validate_plan`) assert `plan["shortcut_review_trigger"]["test_roc_auc_gt"] ==
heldout.SHORTCUT_ROC_AUC_THRESHOLD`, or pass the plan value into `cv_vs_test` and `update_model_card`.

## Info

### IN-01: Dead constant and a magic number in the lock

**File:** `src/ai/wsi_ai/evaluation/test_lock.py:41, 181`
**Issue:** `LOCK_TIMEOUT_S = 30` is defined and never used, while `acquire` hard-codes `timeout_s=30`.
**Fix:** `lock.acquire(timeout_s=LOCK_TIMEOUT_S)`.

### IN-02: `positive_class_for_auc` is honoured in some artifacts and ignored in others

**File:** `experiments/evaluate_test.py:2562, 2600-2602, 2619`; `src/ai/wsi_ai/evaluation/heldout.py:502, 915`
**Issue:** `compute_artifacts` passes the plan's `positive_class_for_auc` to `heldout_metrics`, `strata_metrics`,
`build_comparisons` and `aux_metrics`. `calibration_on_test` and `selective_prediction` use `names[-1]`. They agree for the
shipped plan (`LUSC` is last). Changing the plan key would make the artifacts disagree silently.
**Fix:** Take `positive_class` as a parameter in those two functions, or validate in `_validate_plan` that it equals the last
class.

### IN-03: The attention bootstrap seed for deletion is the deletion RNG seed

**File:** `experiments/evaluate_test.py:3339-3341`
**Issue:** `summarize_deletion(..., seed=settings.deletion_seed)` uses the plan's `deletion.seed` (the random-removal RNG)
as the bootstrap seed, while randomisation and stability use `boot_seed`. Both are 1337 today, so there is no numeric
effect, but the two are different pre-registered quantities.
**Fix:** `seed=settings.boot_seed`.

### IN-04: `model_config` is dereferenced without a guard in the channel-gate summary

**File:** `experiments/evaluate_test.py:3461`
**Issue:** `read_contract(...).model_config.get("branch_roles")` raises `AttributeError` when `model_config` is `None`.
`batch_predict.py:227` uses `(contract.model_config or {})`.
**Fix:** `(read_contract(...).model_config or {}).get("branch_roles")`.

### IN-05: The client guard is looser than the card validator, and one real-state test hard-codes the count

**File:** `src/frontend/src/features/screening/heldOut.ts:72-78`; `src/backend/tests/test_phase16_heldout_card.py:119`
**Issue:** The server rule (`model_card._evaluated_block_errors`) requires `member_weights_sha256_prefix` to equal the card
prefix. The client twin skips rule 5 when either prefix is missing, so a block without the prefix passes the guard. This
is not exploitable through the validated card path, but the "client twin" comment overstates it. The backend real-state
test asserts `held_out_test_access_count == 1`, which fails for a legitimate second counted access.
**Fix:** Fail rule 5 when the block has no prefix and a card prefix exists. Compare the test against
`real_test_lock_access_count()`.

### IN-06: The synthetic banner is duplicated, and `held_out_roc_auc` is loosely typed

**File:** `src/ai/wsi_ai/evaluation/cv_analysis.py:66`; `src/backend/app/schemas/analysis.py:92`
**Issue:** `wording.SYNTHETIC_FIXTURE_BANNER` is now the single source for `stats_compare.py` and the held-out code, but
`cv_analysis.py` keeps its own copy of the same string. `ModelInfo.held_out_roc_auc` is `dict[str, Any]` although its
shape is fixed (`value`, `ci95`, `n_patients`, `n_institutions`, `label`).
**Fix:** Import the banner in `cv_analysis`, and type the field with a small `_Strict` model.

---

_Reviewed: 2026-10-21_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
