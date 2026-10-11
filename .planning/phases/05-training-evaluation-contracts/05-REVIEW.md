---
phase: 05-training-evaluation-contracts
reviewed: 2026-10-11T00:00:00Z
depth: standard
files_reviewed: 61
files_reviewed_list:
  - experiments/configs/eval_protocol.yaml
  - experiments/configs/train_paper_defaults.yaml
  - experiments/conftest.py
  - experiments/pytest.ini
  - .gitignore
  - src/ai/pyproject.toml
  - src/ai/tests/conftest.py
  - src/ai/tests/fake_ollama.py
  - src/ai/tests/test_calibration.py
  - src/ai/tests/test_checkpoint_v11.py
  - src/ai/tests/test_contract_regression_pins.py
  - src/ai/tests/test_cv_splits.py
  - src/ai/tests/test_device_headroom.py
  - src/ai/tests/test_eval_metrics_ext.py
  - src/ai/tests/test_eval_protocol_template.py
  - src/ai/tests/test_filelock.py
  - src/ai/tests/test_gpu_lease.py
  - src/ai/tests/test_gpu_session.py
  - src/ai/tests/test_inference.py
  - src/ai/tests/test_labels_sites_folds.py
  - src/ai/tests/test_run_manifest.py
  - src/ai/tests/test_runtime_paths.py
  - src/ai/tests/test_stats.py
  - src/ai/tests/test_test_lock.py
  - src/ai/tests/test_trainer_scheduler.py
  - src/ai/tests/test_training_runner.py
  - src/ai/tests/test_uncertainty.py
  - src/ai/tests/test_worker_gpu_arbitration.py
  - src/ai/wsi_ai/evaluation/calibration.py
  - src/ai/wsi_ai/evaluation/__init__.py
  - src/ai/wsi_ai/evaluation/metrics.py
  - src/ai/wsi_ai/evaluation/protocol.py
  - src/ai/wsi_ai/evaluation/run_manifest.py
  - src/ai/wsi_ai/evaluation/stats.py
  - src/ai/wsi_ai/evaluation/test_lock.py
  - src/ai/wsi_ai/evaluation/uncertainty.py
  - src/ai/wsi_ai/features/feature_store.py
  - src/ai/wsi_ai/inference/pipeline.py
  - src/ai/wsi_ai/inference/results.py
  - src/ai/wsi_ai/models/checkpoint.py
  - src/ai/wsi_ai/models/factory.py
  - src/ai/wsi_ai/models/__init__.py
  - src/ai/wsi_ai/runtime/device.py
  - src/ai/wsi_ai/runtime/filelock.py
  - src/ai/wsi_ai/runtime/gpu_lease.py
  - src/ai/wsi_ai/runtime/gpu_session.py
  - src/ai/wsi_ai/runtime/__init__.py
  - src/ai/wsi_ai/runtime/paths.py
  - src/ai/wsi_ai/tasks/__init__.py
  - src/ai/wsi_ai/tasks/labels.py
  - src/ai/wsi_ai/tasks/splits.py
  - src/ai/wsi_ai/tasks/task_config.py
  - src/ai/wsi_ai/training/bag_dataset.py
  - src/ai/wsi_ai/training/__init__.py
  - src/ai/wsi_ai/training/runner.py
  - src/ai/wsi_ai/training/trainer.py
  - src/ai/wsi_ai/workers/analysis_worker.py
  - src/backend/tests/conftest.py
  - src/backend/tests/test_paths_parity.py
  - src/backend/tests/test_repo_hygiene_runtime_state.py
  - src/frontend/tests/browser/global.setup.ts
findings:
  critical: 3
  warning: 14
  info: 4
  total: 21
status: issues_found
---

# Phase 05: Code Review Report

**Reviewed:** 2026-10-11
**Depth:** standard
**Files Reviewed:** 61
**Status:** issues_found

## Summary

Production modules under `src/ai/wsi_ai` were read in full; test files were only spot-checked for reliability (not audited line by line). Plans 05-03, 05-11, 05-16 and 05-17 are not merged and their absence was not flagged.

The splitting, stats, calibration and path-policy code is largely careful and consistent with its documented contracts. The significant defects are:

- The headline training recipe option `class_weighting: inverse_frequency` is silently a no-op (verified with torch).
- `run_training` lets an eval-set name overwrite the train or val set.
- The run manifest can leak absolute paths despite its D-02 guard.

There are also several fail-open and robustness gaps in the locking, test-lock and loader code.

No structural (fallow) findings were provided.

## Critical Issues

### CR-01: `class_weighting: inverse_frequency` has no effect (batch size 1 cancels the weights)

**Status:** fixed 2026-10-11 in `7532e61`.

**File:** `src/ai/wsi_ai/training/trainer.py:176,221-229` (also `experiments/configs/train_paper_defaults.yaml`, `runner.py:264`)
**Issue:** Each optimisation step feeds exactly one bag: `criterion(out.logits.unsqueeze(0), target)`. `nn.CrossEntropyLoss(weight=w)` with the default `reduction="mean"` divides by the sum of the target weights in the batch. For a batch of one this is `w_y * nll / w_y = nll`, so the class weights cancel. The same holds for the grad-accum path, where each loss is a single sample before `/ group_size`, and for the validation loss in `evaluate_bags`. Verified: with `weight=[0.5, 3.0]`, the weighted and unweighted losses are identical (1.24115 vs 1.24115 for class 0; 0.34115 vs 0.34115 for class 1).

The paper-default recipe, the checkpoint `training.class_weights` and `report["class_weights"]` all claim inverse-frequency weighting was applied. Imbalanced training is therefore unweighted while the artifacts say otherwise, which is a provenance falsehood in every checkpoint and run manifest.

**Fix:** Use `reduction="none"` and apply the weight manually.
```python
criterion = nn.CrossEntropyLoss(weight=w, reduction="none")  # w on dev, or None
...
loss = criterion(out.logits.unsqueeze(0), target).squeeze(0)   # = w_y * nll
```
For grad-accum, normalise by the accumulated weights (or just `/ group_size`) rather than relying on `mean`. Keep an unweighted CE for `val_loss` if that is the intended selection metric. Add a regression test asserting that the gradient scale differs across classes when weights differ.

### CR-02: `run_training` lets an `eval_sets` key silently replace the train or val set

**Status:** fixed 2026-10-11 in `3e01979`.

**File:** `src/ai/wsi_ai/training/runner.py:190`
**Issue:** `sets = {"train": train_ids, "val": val_ids, **dict(eval_sets)}`. An `eval_sets` entry named `"train"` or `"val"` overwrites the real training or validation ids. If a caller passes `eval_sets={"val": heldout_ids}` or `{"train": ...}`, model selection and early stopping then run on the held-out ids, and `metrics["val"]` is reported on them. There is no error, no log, and no test-set isolation, which violates the stated invariant that the runner "evaluates exactly the sets it was given" and that selection never sees held-out data. A related gap is covered in WR-02.

**Fix:**
```python
reserved = {"train", "val"} & set(eval_sets)
if reserved:
    raise ValueError(f"eval_sets must not use reserved names {sorted(reserved)}.")
```

### CR-03: Run manifest can leak absolute paths and user names through `argv`

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:190-196` (guard at `runtime/paths.py:255-263`)
**Issue:** `_command_block` only rewrites arguments for which `is_absolute_path_string(a)` is true, i.e. those that *start* with `/`, `~/`, a drive letter or a UNC prefix. Typical forms like `--out=/home/alice/x`, `--config=/data/foo.yaml` or `--root=C:\Users\bob` are stored verbatim. `assert_no_absolute_paths` uses the same start-anchored predicate, so the final guard does not catch them either. The manifest's D-02 promise ("no absolute path, host name or user name ever lands in the file") is therefore violated, and the same leak reaches `update_run_manifest`.

**Fix:** Make the detector token-aware (split on `=`, and search for `/` or drive-letter tokens inside the value), apply it in both `_command_block` and `is_absolute_path_string` or a new `contains_absolute_path`, and add a test with `--out=/abs/path`.
```python
def _scrub(arg: str) -> str:
    head, sep, tail = arg.partition("=")
    if sep and is_absolute_path_string(tail):
        return f"{head}={relative_to_repo(Path(tail))}"
    return relative_to_repo(Path(arg)) if is_absolute_path_string(arg) else arg
```

## Warnings

### WR-01: Test lock honesty level is self-declared, so the first-access gate is bypassable and burns the slot

**File:** `src/ai/wsi_ai/evaluation/test_lock.py:201-205`
**Issue:** The "first access needs confirmation" rule applies only when the caller passes `honesty_level == "TRAINED-ON-REAL"`. Any other level (`IMPLEMENTED`, `SYNTHETIC-TESTED`, `BLOCKED`) at `count == 0` is granted without confirmation and records access #1 on the real test-set sha. A real evaluation can then be run under a different label, skipping the gate. Later honest runs are then pushed into the "reason required" path, so the counter is inflated by dry runs.

**Fix:** Key the gate on the lock content, not the caller's label. Require confirmation for any new subject on a real `test_set_sha256`, or refuse non-real honesty levels against a real set without a `--dry-run` flag that does not record an access.

### WR-02: `run_training` does not check train, val and eval id disjointness

**Status:** fixed 2026-10-11 in `3e01979`.

**File:** `src/ai/wsi_ai/training/runner.py:190-204`
**Issue:** There is no check that `train_ids`, `val_ids` and the `eval_sets` are pairwise disjoint (slide or patient level). The splits module has `assert_partitions_disjoint`, but the runner, the "single path every consumer uses", does not call it. A caller bug leaks test slides into training silently.

**Fix:** Call `assert_partitions_disjoint({name: ids for name, ids in sets.items()}, ctx.dataset, check_sites=False)` (or an equivalent id-level check) before resolving bags.

### WR-03: Name-validation regexes use `.match` with `$`, so a trailing newline is accepted

**File:** `src/ai/wsi_ai/tasks/task_config.py:31,217`; `models/checkpoint.py:41,163`; `evaluation/test_lock.py:42,105`; `tasks/labels.py:303,462`; `features/feature_store.py:54,180,244`; `inference/results.py:242,246,279`
**Issue:** `re.compile(r"^...$").match("abc\n")` succeeds (verified for `TASK_ID_PATTERN`). A `task_id`, `model_id`, `test_set_sha256`, `site_id` or feature/inference id with a trailing `\n` passes validation and then becomes a path component (for example `<eval_locks>/<task_id>/<sha>\n.json`). `paths.py` already uses `fullmatch` for `RUN_ID_PATTERN`, so the codebase is inconsistent.

**Fix:** Use `.fullmatch(...)` (or `\Z`) at every call site listed.

### WR-04: `classification_metrics` silently returns numbers for non-finite probabilities

**File:** `src/ai/wsi_ai/evaluation/metrics.py:42-90`
**Issue:** Only Brier and NLL are guarded by `np.isfinite`. `accuracy`, `macro_f1`, `confusion_matrix`, AUROC and AP are computed from `argmax` and ranks on NaN probabilities. `_average_ranks` never ties NaNs, so it returns a plausible but meaningless AUROC. The docstring promises undefined values are reported as `None`.

**Fix:** Check `np.isfinite(y_prob).all()` once at the top and return `None` metrics (with a reason) or raise `ValueError`, consistently for all metrics.

### WR-05: `resolve_bags` only tolerates `FeatureCacheError`, but `open_feature_cache` raises other exceptions

**File:** `src/ai/wsi_ai/training/bag_dataset.py:209-214`, `features/feature_store.py:186-211`
**Issue:** A corrupted `feature_manifest.json` raises `json.JSONDecodeError`. An identity dict with unexpected keys raises `TypeError` from `FeatureCacheIdentity(**identity)`. A missing manifest field raises `KeyError`, and a corrupt HDF5 raises `OSError`. These bypass the `except FeatureCacheError` and abort the whole training run, even in `missing_features: skip` mode. `find_feature_cache` already catches this wider set, which shows the intent. In addition, `by_id[sid].label_index` (line 219) raises a bare `KeyError` for a slide id absent from the dataset.

**Fix:** Wrap `open_feature_cache` calls in `except (FeatureCacheError, OSError, KeyError, TypeError, ValueError)`, and validate `sid in by_id` up front with a clear error.

### WR-06: `GpuLease.acquire` leaks the held lock if the sidecar write fails

**File:** `src/ai/wsi_ai/runtime/gpu_lease.py:194-197`
**Issue:** After `self._lock.try_acquire()` succeeds, `_write_sidecar` (`write_text`, `os.replace`) can raise `OSError` (disk full, permissions). The exception propagates out of `acquire` while the flock fd stays open. `gpu_session` has not yet entered its `try`, so `lease.release()` never runs, and the lease is held until the object is garbage collected. Other processes are blocked behind a lease whose owner has failed.

**Fix:**
```python
self._acquired_at = _utc_now()
try:
    self._write_sidecar(progress=None)
except BaseException:
    self._lock.release()
    raise
```

### WR-07: Same-process re-entry of the GPU lease self-deadlocks

**File:** `src/ai/wsi_ai/runtime/gpu_lease.py:179-193`, `runtime/gpu_session.py:472-479`
**Issue:** `flock` on a second fd in the same process conflicts with the first. A nested `gpu_session` or `GpuLease` (for example an evaluation or refit helper called inside a training session) polls for `wait_s`. The default is 1800 s, after which it raises `GpuBusyError` against itself, and `read_holder` reports the process's own pid. Nothing detects or documents the re-entrant case.

**Fix:** In `acquire`, when the sidecar holder pid and `proc_start_ticks` equal the current process, raise an immediate `GpuBusyError(reason="lease_reentrant")` or make `gpu_session` reuse an already-held process-level lease.

### WR-08: `update_run_manifest` can rewrite core provenance fields without validation or locking

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:297-302`
**Issue:** `payload.update(changes)` accepts any keys, including `honesty_level`, `test_access`, `test_access_count`, `schema` and `eval_protocol`. `write_run_manifest` rejects `extra` keys colliding with `_CORE_KEYS` and validates `honesty_level`, but the updater bypasses both. The read-modify-write is not locked, so concurrent updaters lose updates.

**Fix:** Enforce the same `HONESTY_LEVELS` check and core-key policy, for example allow only `status`, `finished_at` and `extra` keys. Take a `FileLock` on `run_manifest.json.lock` around the read-modify-write.

### WR-09: Protocol validation can raise `TypeError`, and a real run may be stamped against a template protocol

**File:** `src/ai/wsi_ai/evaluation/protocol.py:120-121`; `run_manifest.py:243`
**Issue:** `f not in known` builds membership on a `set`, so an unhashable family entry (for example a nested list in YAML) raises `TypeError` instead of reporting a problem. `write_run_manifest` catches only `OSError` and `ValueError`, so the error escapes. Separately, `write_run_manifest` loads the protocol with `require_frozen=False` and will record `honesty_level="TRAINED-ON-REAL"` under a `status: template` protocol. The module docstring says a real run must never claim pre-registered hypotheses that were not frozen.

**Fix:** Use `[f for f in family if not (isinstance(f, str) and f in known)]`. For `TRAINED-ON-REAL` (and ideally `REAL-VERIFIED`), call `load_protocol(..., require_frozen=True)`.

### WR-10: `CheckpointContract.validate()` can raise on malformed JSON instead of returning errors

**File:** `src/ai/wsi_ai/models/checkpoint.py:172-176,159-165`
**Issue:** `int(self.task.get("num_classes", -1))`, `int(self.model_config.get(...))`, `self.encoder.get(...)` and `self.task.get` raise `ValueError`, `TypeError` or `AttributeError` when `checkpoint.json` holds non-numeric or non-dict values. `read_contract` and the API registry then see an unexpected exception type rather than `CheckpointError`. `_validate_v11` is explicitly "never raises", but the 1.0 section is not.

**Fix:** Type-check (`isinstance(self.task, dict)`, `isinstance(self.encoder, dict)`) and wrap the `int(...)` conversions, appending to `errors`. In `read_contract`, convert `(TypeError, ValueError, AttributeError)` into `CheckpointError`.

### WR-11: Calibration provenance is not constrained, so "never fit on test" is not enforced

**File:** `src/ai/wsi_ai/models/checkpoint.py:479-481`
**Issue:** `_validate_calibration` accepts any non-empty `fitted_on` string. A contract with `fitted_on: "test"` validates. The protocol demands `pooled_oof_logits`, and `calibration.py` repeatedly states that T is never fitted on the test set. The checkpoint contract is the right place to enforce this.

**Fix:** Allow only an enumerated set (for example `{"pooled_oof_logits", "inner_val", "val"}`) and reject `"test"` and unknown values.

### WR-12: `write_test_access_record` writes to an unvalidated directory

**File:** `src/ai/wsi_ai/evaluation/test_lock.py:243-250`
**Issue:** `run_dir` is used directly (`Path(run_dir) / "test" / ...`) without `assert_run_dir_allowed`, unlike `run_manifest`. A caller error or crafted path writes the access record anywhere writable.

**Fix:** `run_dir = assert_run_dir_allowed(Path(run_dir))` first.

### WR-13: Labels CSV loading breaks quoted multi-line fields

**File:** `src/ai/wsi_ai/tasks/labels.py:151`
**Issue:** `csv.DictReader(raw.decode("utf-8-sig").splitlines())` splits on every line boundary (including `\x0b`, `\x1c` and `\u2028`), so a quoted field containing a newline is corrupted. It either mis-parses silently or produces bogus per-line errors. The sha256 is computed over the raw bytes, but parsing is over a different token stream.

**Fix:** `csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))`.

### WR-14: Browser global setup leaks the Vite process and the temp data directory

**File:** `src/frontend/tests/browser/global.setup.ts:57-82`
**Issue:** `vite` is spawned with `shell: true`, so `p.kill("SIGTERM")` signals the shell, not the `npx`/`vite` grandchild, which is left running on port 4173. The next run then fails with `--strictPort`. The `mkdtempSync` data directory is never removed. The `catch` path uses `SIGKILL` with the same problem.

**Fix:** Spawn with `detached: true` and kill the process group (`process.kill(-p.pid, "SIGTERM")`), or avoid `shell: true` by invoking the local `vite` binary directly. Remove `dataDir` in teardown (`rmSync(..., { recursive: true, force: true })`).

## Info

### IN-01: `LOCK_TIMEOUT_S` is defined but unused

**File:** `src/ai/wsi_ai/evaluation/test_lock.py:40,180`
**Issue:** The constant `LOCK_TIMEOUT_S = 30` is never referenced; `acquire` hard-codes `timeout_s=30`.
**Fix:** `lock.acquire(timeout_s=LOCK_TIMEOUT_S)`.

### IN-02: Every Ollama model is logged as "not owned by this app"

**File:** `src/ai/wsi_ai/runtime/gpu_session.py:486`, `runtime/gpu_lease.py:317-321`
**Issue:** `gpu_session` calls `unload_ollama_models(ollama_host)` without `known_models`, so `foreign` always equals `loaded` and a warning is emitted each time, including for the app's own models. `GpuSession.summary()["unload"]["foreign"]` is correspondingly meaningless.
**Fix:** Pass the app's known model names, or drop the warning when `known_models` is empty.

### IN-03: Module documentation claims stdlib-only but imports YAML transitively

**File:** `src/ai/wsi_ai/evaluation/test_lock.py:10-12` (imports `run_manifest`, which imports `protocol`, which imports `yaml`)
**Issue:** The docstring says "Standard library plus ... only". PyYAML is a core dependency, so there is no functional issue, but the claim and the CLI's import cost drift. There are also duplicated helpers (`_test_set_sha256` vs `splits.test_set_sha256`, and `_FOLD_TEXT` in both `labels.py` and `splits.py`).
**Fix:** Update the docstring, and consider importing `HONESTY_LEVELS`/`git_state` from a lighter module.

### IN-04: Minor input-hardening gaps

**File:** `src/ai/wsi_ai/runtime/gpu_lease.py:403,487`; `runtime/device.py:621-633`; `training/trainer.py:102-111`
**Issue:**
- `device[5:].isdigit()` accepts Unicode digits that `int()` may reject.
- `resolve_device("cuda:-1")` passes `index < device_count()` for a negative index.
- `TrainingConfig` does not validate `learning_rate > 0`, `weight_decay >= 0` or `max_instances_train >= 1`.
**Fix:** Use `str.isascii() and isdigit()` or a regex, require `index >= 0`, and add the three config range checks in `__post_init__`.

---

_Reviewed: 2026-10-11_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
