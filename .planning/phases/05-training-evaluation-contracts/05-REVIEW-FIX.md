---
phase: 05-training-evaluation-contracts
fixed_at: 2026-10-11T00:00:00Z
review_path: .planning/phases/05-training-evaluation-contracts/05-REVIEW.md
iteration: 1
findings_in_scope: 17
fixed: 15
skipped: 2
status: partial
---

# Phase 05: Code Review Fix Report

**Fixed at:** 2026-10-11
**Source review:** .planning/phases/05-training-evaluation-contracts/05-REVIEW.md
**Iteration:** 1

**Summary:**
- Findings in scope: 17 (CR-01..03, WR-01..14; Info out of scope)
- Fixed: 15 (3 already fixed before this run in `7532e61` and `3e01979`: CR-01, CR-02, WR-02; 12 fixed in this run: CR-03, WR-03, WR-04, WR-05, WR-06, WR-08, WR-09 (partial), WR-10, WR-11 (reduced), WR-12, WR-13, WR-14)
- Skipped: 2 (WR-01, WR-07), plus the frozen-protocol half of WR-09 (listed under Skipped Issues)

Verification ran in the main checkout (no worktree): a hand-rolled worktree has no venv or node_modules, so the project test gates cannot run there. All commits use an explicit pathspec, so the user's staged `.claude/settings.local.json` and the unrelated unstaged edits were not touched.

Final test runs (all exit 0):
- `src/ai`: 537 passed, 14 skipped (baseline 523 / 14; +14 new regression tests)
- `experiments`: 27 passed, 3 skipped (unchanged)
- `src/backend`: exit 0, no backend files changed (baseline 97 passed / 17 skipped; the pytest summary line was suppressed, so the count is by progress characters)

## Fixed Issues

### CR-01: `class_weighting: inverse_frequency` has no effect (batch size 1 cancels the weights)
**Files modified:** `src/ai/wsi_ai/training/trainer.py`, `src/ai/tests/test_class_weighting.py`, `src/ai/tests/test_trainer_scheduler.py`
**Commit:** 7532e61
**Applied fix:** `bag_loss` applies w_y·CE per bag; validation loss is the weighted mean sum(w·l)/sum(w). Fixed before this fixer run.

### CR-02: `run_training` lets an `eval_sets` key silently replace the train or val set
**Files modified:** `src/ai/wsi_ai/training/runner.py`, `src/ai/tests/test_training_runner.py`
**Commit:** 3e01979
**Applied fix:** `_check_sets` requires eval_sets['train'|'val'] to equal train_ids/val_ids. Fixed before this fixer run.

### WR-02: `run_training` does not check train, val and eval id disjointness
**Files modified:** `src/ai/wsi_ai/training/runner.py`, `src/ai/tests/test_training_runner.py`
**Commit:** 3e01979
**Applied fix:** `_check_sets` refuses train∩val and eval sets that partially overlap train/val (exact copies allowed). Fixed before this fixer run.

### CR-03: Run manifest can leak absolute paths and user names through `argv`
**Files modified:** `src/ai/wsi_ai/evaluation/run_manifest.py`, `src/ai/tests/test_run_manifest.py`
**Commit:** a8039e9
**Applied fix:** New `_scrub_arg` also reduces the value of `--flag=/abs/path` arguments to a repo-relative or basename label. The shared `is_absolute_path_string` predicate and `assert_no_absolute_paths` guard were left unchanged to avoid false positives elsewhere. Test added for `--config=<abs>` and `--out=/home/alice/x`.

### WR-03: Name-validation regexes use `.match` with `$`, so a trailing newline is accepted
**Files modified:** `tasks/task_config.py`, `models/checkpoint.py`, `evaluation/test_lock.py`, `tasks/labels.py`, `features/feature_store.py`, `inference/results.py` (all under `src/ai/wsi_ai/`), `src/ai/tests/test_cv_splits.py`
**Commit:** 0f567c2
**Applied fix:** `.match` replaced by `.fullmatch` on the TASK/MODEL/FEATURE/INFERENCE/SITE id and sha patterns at the listed call sites. Regression test added. `models/model_registry.py` and `imaging/patch_manifest.py` have the same pattern but were outside the reviewed files and were left alone.

### WR-04: `classification_metrics` silently returns numbers for non-finite probabilities
**Files modified:** `src/ai/wsi_ai/evaluation/metrics.py`, `src/ai/tests/test_eval_metrics_ext.py`
**Commit:** 12348a2
**Applied fix:** A non-finite `y_prob` now raises `ValueError` up front (fail-closed, consistent with the other input-shape errors) instead of producing meaningless accuracy/AUROC values. Note: this changes the earlier behaviour of returning `brier=None, nll=None` with a reason for NaN input. No existing test or caller relied on it.

### WR-05: `resolve_bags` only tolerates `FeatureCacheError`, but `open_feature_cache` raises other exceptions
**Files modified:** `src/ai/wsi_ai/training/bag_dataset.py`, `src/ai/tests/test_training.py`
**Commit:** 4446d1d
**Applied fix:** `open_feature_cache` failures of type `FeatureCacheError`, `OSError`, `KeyError`, `TypeError` and `ValueError` are now recorded as a note and the slide reported missing. A slide id absent from the dataset raises a clear `ValueError` up front. Two regression tests added.

### WR-06: `GpuLease.acquire` leaks the held lock if the sidecar write fails
**Files modified:** `src/ai/wsi_ai/runtime/gpu_lease.py`, `src/ai/tests/test_gpu_lease.py`
**Commit:** b73d50c
**Applied fix:** The sidecar write is wrapped; on any exception the lock is released and the exception re-raised. Test simulates `OSError` and then re-acquires through another lease object.

### WR-08: `update_run_manifest` can rewrite core provenance fields without validation or locking
**Files modified:** `src/ai/wsi_ai/evaluation/run_manifest.py`, `src/ai/tests/test_run_manifest.py`
**Commit:** 383cc89
**Applied fix:** Among core keys only `status` and `finished_at` may be updated; others raise `RunManifestError`. The read-modify-write is serialised with a `FileLock` on `run_manifest.json.lock` (30 s timeout, mapped to `RunManifestError`). Extra non-core keys remain allowed.
**Note:** the lock leaves a `run_manifest.json.lock` file in the run dir, as `TestLock` does for its lock files.

### WR-09: Protocol validation can raise `TypeError`, and a real run may be stamped against a template protocol
**Files modified:** `src/ai/wsi_ai/evaluation/protocol.py`, `src/ai/wsi_ai/evaluation/run_manifest.py`, `src/ai/tests/test_eval_protocol_template.py`
**Commit:** eb77a95
**Applied fix:** Unhashable or non-string family entries are now reported as problems rather than raising. `write_run_manifest` also maps `TypeError` from protocol loading to `RunManifestError`. The second half (see Skipped Issues) was not applied.

### WR-10: `CheckpointContract.validate()` can raise on malformed JSON instead of returning errors
**Files modified:** `src/ai/wsi_ai/models/checkpoint.py`, `src/ai/tests/test_checkpoint_v11.py`
**Commit:** 92091cf
**Applied fix:** `validate()` first checks that `task`, `model_config`, `encoder`, `patch_extraction` and `training` are mappings, then runs the original body (now `_validate_core`) inside a guard that converts `TypeError`, `ValueError` and `AttributeError` to error strings. `read_contract` converts the same exceptions to `CheckpointError`.

### WR-11: Calibration provenance is not constrained, so "never fit on test" is not enforced
**Files modified:** `src/ai/wsi_ai/models/checkpoint.py`, `src/ai/tests/test_checkpoint_v11.py`
**Commit:** 3baed4e
**Applied fix:** `_validate_calibration` now rejects any `fitted_on` that names a test set (case-insensitive substring "test"). The reviewer's suggested allowlist (`pooled_oof_logits`, `inner_val`, `val`) was not adopted. `inner_val` is not a value used anywhere in the planning documents, which only use `pooled_oof_logits`, while existing tests use `val`. Choosing the allowlist is a policy decision, so this is a minimal fail-closed denylist for the stated violation. **Requires human verification** that a denylist is acceptable, or that Phase 7 wants a strict allowlist.

### WR-12: `write_test_access_record` writes to an unvalidated directory
**Files modified:** `src/ai/wsi_ai/evaluation/test_lock.py`, `src/ai/tests/test_test_lock.py`
**Commit:** 39697e4
**Applied fix:** `run_dir` goes through `assert_run_dir_allowed` first. Test asserts `RunDirError` for a disallowed directory.

### WR-13: Labels CSV loading breaks quoted multi-line fields
**Files modified:** `src/ai/wsi_ai/tasks/labels.py`, `src/ai/tests/test_labels_sites_folds.py`
**Commit:** 0a5433b
**Applied fix:** `csv.DictReader(io.StringIO(text, newline=""))` replaces `splitlines()`. Test covers a quoted field with `\n` and U+2028.
**Note:** the `line N` numbers in validation messages count CSV records, not physical lines, when fields contain newlines.

### WR-14: Browser global setup leaks the Vite process and the temp data directory
**Files modified:** `src/frontend/tests/browser/global.setup.ts`
**Commit:** 7171d2c
**Applied fix:** Vite is spawned directly from `node_modules/.bin/vite` without `shell: true`, so `kill()` signals vite itself. The `dataDir` temp directory is removed in teardown and on the failure path.
**Verification limits:** `@types/node` is not installed and `tests/browser` is outside `tsconfig.json`, so `tsc` on the file gives only the same missing-`node:` module errors before and after the edit (no new diagnostics). The spawn/kill/rm sequence was exercised in a standalone script, but the full Playwright run (needs a built `dist`, browsers and the backend) was not run. **Requires human verification** with `npx playwright test`.

## Skipped Issues

### WR-01: Test lock honesty level is self-declared, so the first-access gate is bypassable and burns the slot
**File:** `src/ai/wsi_ai/evaluation/test_lock.py:201-205`
**Reason:** skipped: robust fix needs a design decision. The review's options (require confirmation for any new subject on a real sha, or add a `--dry-run` that records no access) change the lock's contract and the consumers' call shapes (Phase 7/9/16), and `tests/test_test_lock.py` pins the current honesty-keyed behaviour. A policy for what counts as a "real" test set is needed first.
**Original issue:** The first-access confirmation applies only when the caller passes `honesty_level == "TRAINED-ON-REAL"`, so another label at count 0 is granted without confirmation and burns access #1.

### WR-07: Same-process re-entry of the GPU lease self-deadlocks
**File:** `src/ai/wsi_ai/runtime/gpu_lease.py:179-193`, `runtime/gpu_session.py:472-479`
**Reason:** skipped: the suggested immediate `lease_reentrant` error contradicts a pinned contract. `test_second_lease_same_process_times_out_with_holder` deliberately uses two same-process leases as a stand-in for contention and asserts `reason == "lease_timeout"` with the holder details. Making `gpu_session` reuse a process-level lease is a design change. It should be decided together with the Phase 7+ consumers.
**Original issue:** A nested `gpu_session`/`GpuLease` in the same process polls for up to `wait_s` (default 1800 s) and then raises `GpuBusyError` against itself.

#### WR-09 (second half): Real runs may be stamped against a template protocol
**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:243`
**Reason:** skipped: requiring `require_frozen=True` for `TRAINED-ON-REAL` would make `experiments/train_mil.py` (which writes `TRAINED-ON-REAL` manifests) fail until the protocol is frozen in Phase 7. That is a policy and sequencing decision. The TypeError half of WR-09 is fixed (see above).
**Original issue:** `write_run_manifest` loads the protocol with `require_frozen=False` and records `TRAINED-ON-REAL` under a `status: template` protocol.

---

_Fixed: 2026-10-11_
_Fixer: Claude (gsd-code-fixer)_
_Iteration: 1_
