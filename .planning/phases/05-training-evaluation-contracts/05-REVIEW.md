---
phase: 05-training-evaluation-contracts
reviewed: 2026-10-12T00:00:00Z
depth: standard
files_reviewed: 78
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/TODO.md
  - experiments/benchmarks/benchmark_feature_extraction.py
  - experiments/benchmarks/gpu_lease_live_check.py
  - experiments/benchmarks/gpu_lease_live.json
  - experiments/configs/eval_protocol.yaml
  - experiments/configs/train_abmil.yaml
  - experiments/configs/train_paper_defaults.yaml
  - experiments/conftest.py
  - experiments/prepare_features.py
  - experiments/pytest.ini
  - experiments/README.md
  - experiments/tests/test_gpu_lease_cli.py
  - experiments/tests/test_train_mil_contracts.py
  - experiments/train_mil.py
  - .gitignore
  - src/ai/pyproject.toml
  - src/ai/tests/conftest.py
  - src/ai/tests/fake_ollama.py
  - src/ai/tests/test_calibration.py
  - src/ai/tests/test_checkpoint_v11.py
  - src/ai/tests/test_class_weighting.py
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
  - src/ai/tests/test_multipart_bags.py
  - src/ai/tests/test_run_manifest.py
  - src/ai/tests/test_runtime_paths.py
  - src/ai/tests/test_stats.py
  - src/ai/tests/test_test_lock.py
  - src/ai/tests/test_trainer_scheduler.py
  - src/ai/tests/test_training.py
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
  critical: 0
  warning: 10
  info: 6
  total: 16
status: issues_found
---

# Phase 05: Code Review Report (re-review)

**Reviewed:** 2026-10-12
**Depth:** standard
**Files Reviewed:** 78
**Status:** issues_found

> **Supersedes** the 2026-10-11 review (commit `3217c32`, 21 findings). That file is replaced;
> its text stays in git history. Fix records for the old findings are in
> `05-REVIEW-FIX.md` (what was changed and how) and `05-REVIEW-DISPOSITION.md` (open design
> decisions and out-of-scope items). Finding IDs below are NEW and restart at CR-/WR-/IN-01;
> do not confuse them with the old IDs.

## Summary

This pass concentrated on code that changed after the 2026-10-11 review: the CR-01..03 and
WR-02..14 fix commits, `experiments/train_mil.py` (plan 05-03, now merged), the live-check
script and its JSON (05-16), and the 05-17 documentation. Both suites that exercise this code
were re-run: `src/ai` 577 passed / 1 skipped, `experiments` 237 passed / 1 skipped
(`src/backend` 153 passed in the orchestrator's run). The test counts quoted in `AGENTS.md`,
`docs/DEV_GUIDE.md` and `docs/TODO.md` are therefore accurate.

**Verification of the claimed fixes**

| Old item | Verdict |
|----------|---------|
| CR-01 class weights | Holds. `bag_loss` applies `w_y * CE`; the validation loss is the weighted mean. The tests pin both. |
| CR-02 eval-set shadowing | Holds (`_check_sets`). |
| WR-02 disjointness | Only partly holds: slide ids only, no patient level (new WR-05). |
| CR-03 argv leak | Only partly holds: `--flag=/abs` is scrubbed, other forms still leak, and a bare `~/x` now crashes the manifest write (new WR-01). |
| WR-03 `fullmatch` | Holds at the listed sites. Sibling sites outside the file list still use `.match` (new IN-05). |
| WR-04 non-finite probs | Holds as written, but it turns divergence into a crash with the wrong exit code (new WR-02). |
| WR-05, WR-06, WR-08, WR-10, WR-12, WR-13 | Hold. |
| WR-11 | Applied as a substring denylist. That introduces a false positive and the ADR now overstates it (new WR-07). |
| WR-14 | Only partly holds: the failure path before the servers start still leaks the temp dir, and spawn errors are unhandled (new WR-08). |

**Previously dispositioned (still open, not re-reported)**

- **WR-01 (old), honesty-keyed first-access gate.** Unchanged. It is now concretely reachable
  through `train_mil.py`: the honesty level comes from the config key `provenance`, so setting
  `provenance: synthetic_test_fixture` skips first-access confirmation. Not worse than the
  disposition described, but the bypass is a one-line config edit.
- **WR-07 (old), same-process lease re-entry.** `train_mil.py`, `prepare_features.py` and the
  benchmark each open exactly one `gpu_session`, so the live code has no nested use.
- **WR-09 (old), second half.** `train_mil.py` now writes `TRAINED-ON-REAL` manifests against the
  `status: template` protocol. The manifest records `eval_protocol.status`, so it is honest.
- **WR-11 (old), calibration policy.** Still a denylist. See WR-07 below for the new defect in it.
- **IN-01..IN-04 (old).** `LOCK_TIMEOUT_S` is still unused (`test_lock.py:41,181`). The
  `device[5:].isdigit()` pattern is still at `gpu_session.py:53` and `gpu_lease.py:477`. The other
  Info items are unchanged.

No structural (fallow) findings were provided.

## Critical Issues

None.

## Warnings

### WR-01: The CR-03 fix scrubs only `--flag=/abs`; other argv forms still leak, and a bare `~/x` crashes the manifest write

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:192-205` (backstop at `src/ai/wsi_ai/runtime/paths.py:255-290`)
**Issue:** `_scrub_arg` handles an argument that starts with an absolute prefix and the first `=` split. Verified by running it:

| argv element | Result |
|--------------|--------|
| `-o/home/carol/x` | stored unchanged |
| `--roots=data:/home/dave/y` | stored unchanged |
| `--x=/tmp/a,/home/bob/b` | becomes `--x=b` (first path lost, second reduced) |
| `~/cfg.yaml` | `relative_to_repo(Path("~/cfg.yaml"))` does not expand `~`, so the value stays `~/cfg.yaml` |

The last case is worse than a leak. The final guard `assert_no_absolute_paths` (start-anchored) then raises `PathLeakError` because the string starts with `~/`. In `train_mil.py` that happens after the checkpoint and `report.json` are written, so the run ends in a traceback with no `run_manifest.json`.

The D-02 promise ("no absolute path, user or host name ever lands in the file") is therefore still breakable, and the guard that should backstop it cannot see the remaining forms.

**Fix:** Make the scrub token-aware and total. It should never raise and never emit a guard-tripping string.
```python
_PATHISH = re.compile(r"(?:(?<=^)|(?<=[=:,]))(~?/[^\s,:=]*)")

def _scrub_arg(arg: str) -> str:
    def repl(m: re.Match[str]) -> str:
        p = m.group(1)
        p = os.path.expanduser(p) if p.startswith("~") else p
        return relative_to_repo(Path(p))
    return _PATHISH.sub(repl, arg)
```
Also add a `contains_absolute_path(s)` helper to `paths.py` and use it in `assert_no_absolute_paths`, so the backstop matches embedded paths too. Add tests for `-o/abs`, `--k=a:/abs`, and `~/x`.

### WR-02: A diverged model (NaN logits) now aborts training and is reported as a configuration error (exit 2)

**File:** `src/ai/wsi_ai/training/trainer.py:247,345` with `src/ai/wsi_ai/evaluation/metrics.py:42-43`; `experiments/train_mil.py:444-445`
**Issue:** The WR-04 fix makes `classification_metrics` raise `ValueError` on any non-finite probability. `evaluate_bags` calls it every epoch. A learning rate that is too high, or an fp16 overflow, produces NaN logits, so the whole run dies mid-training and the best checkpoint so far is lost. `train_mil.py` then catches `ValueError` and returns `EXIT_CONFIG` (2), so a numerical failure is reported as bad configuration. The scheduler guard `math.isfinite(val_loss)` (`trainer.py:258`) and the `value is None` branch (`trainer.py:267`) show the loop was designed to survive a non-finite epoch. That design is now unreachable.
**Fix:** Handle divergence in the trainer instead of leaking a generic `ValueError`. For example, in `evaluate_bags` return `metrics` with `None` values plus a reason when `probs` is non-finite. Alternatively, raise a dedicated `TrainingDivergedError(RuntimeError)` from `train_mil`, and have the CLI map it to its own message (exit 3 or 1), so it is not confused with a config error. If the trainer should keep the best-so-far state, break out of the epoch loop instead of raising.

### WR-03: The held-out access is recorded before the test evaluation runs; a failure after the grant burns an access and loses the run record

**File:** `experiments/train_mil.py:413-420` with `src/ai/wsi_ai/evaluation/test_lock.py:164-239`
**Issue:** `TestLock.acquire` increments `access_count` and writes the lock file as soon as it grants. `evaluate_ids` and `write_test_access_record` run afterwards. Any exception in between propagates out of `with gpu_session` as a raw traceback, with exit 1: CUDA OOM on a full test bag, a vanished feature cache, a `RunDirError`. Nothing writes `report.json` or `run_manifest.json`. The checkpoint stays on disk and the lock says the test set was accessed. Because a re-train, even with the same seed, produces a new weights sha (README, "Same-seed re-runs"), the retry needs `--new-test-access --reason`, so the count is inflated for an evaluation that never produced numbers. `acquire` itself can also raise `LockBusyError` (`RuntimeError`, 30 s timeout) or `json.JSONDecodeError` on a corrupt lock file. Neither is in the CLI's handler list. The second is a `ValueError`, so it would be mislabelled as exit 2.
**Fix:** Wrap the evaluation so a failure still produces the report and manifest.
```python
if grant is not None:
    try:
        test_metrics, test_preds = evaluate_ids(ctx, output.model, split.test, device=device)
        write_test_access_record(run_dir, grant)
    except Exception as exc:
        status, access["status"] = "granted_evaluation_failed", "granted_evaluation_failed"
        eval_error = type(exc).__name__
```
Record the failure in the report and manifest and return a tabled non-zero code. Catch `LockBusyError` in `_test_gate` and map it to `EXIT_INTEGRITY`.

### WR-04: Config and data errors in `train_mil.py` escape as tracebacks (exit 1), contradicting the documented exit-code table, and the run directory is created before most validation

**File:** `experiments/train_mil.py:326-356,364-376,387-445`
**Issue:** `README.md`, `DEV_GUIDE.md` and the config header promise "2 = usage or configuration error". Several user-data failures are outside any handler:
- `load_task_config` raises `TaskConfigError`.
- `load_labeled_dataset` raises `LabelValidationError`.
- `SplitConfig(**cfg.get("split", {}))` raises `TypeError` for an unknown key or `split:` left empty.
- `make_split` raises `SplitError` or `PatientLeakageError`.
- Inside the `try`, `CheckpointError`, `FeatureCacheError` (mixed embedding dims, row-count mismatch at `bag_dataset.py:274`) and `RunManifestError`/`PathLeakError` at manifest time are not handled either.

All of these exit 1 with a traceback. `run_dir.mkdir` (line 345) and the `config.yaml` / `split.json` writes happen before the split, selector and encoder validation. A bad `split` or `encoders` block therefore leaves a half-populated run directory with no manifest. The tests also pin an orphan run directory after exit 5 and exit 6 (`only_run_dir` in `test_train_mil_contracts.py`).
**Fix:**
- Catch `(TaskConfigError, LabelValidationError, SplitError, PathLeakError)` around the pre-training section and return `EXIT_CONFIG`.
- Catch `(CheckpointError, FeatureCacheError, RunManifestError)` around the training section and return `EXIT_INTEGRITY`.
- Move run-dir creation after the split, selector and preflight checks. Alternatively, delete the directory when no `report.json` was produced. Update the two tests that pin the orphan.

### WR-05: `_check_sets` checks slide ids only, so patient-level leakage between train, val and eval passes (the old WR-02 asked for patient level)

**File:** `src/ai/wsi_ai/training/runner.py:168-186`
**Issue:** The seam compares `set(ids)` objects. A patient with two slides, one in `train_ids` and one in an eval set, passes every check, because the two slides are different ids. The splits module already has `assert_partitions_disjoint(partitions, dataset, check_sites=False)`, which checks slide and patient overlap and is the project's single leakage check. `run_training` has `ctx.dataset`, so the data is available. The docstring claims the function refuses layouts that "train or select on evaluation data". The fix record marks the old WR-02 as fixed.
**Fix:** After the equality checks, build the distinct partitions (skip eval sets that are exact copies of train or val) and call the shared function.
```python
distinct = {"train": train_ids, "val": val_ids}
distinct |= {n: ids for n, ids in eval_sets.items() if set(ids) not in (train, val)}
assert_partitions_disjoint(distinct, ctx.dataset, check_sites=False)
```
Pass `ctx` into `_check_sets`. Add a test with two slides of one patient.

### WR-06: The committed live-check evidence has a field that is always null (`lease_waited_s`) because the reader looks for a key that does not exist

**File:** `experiments/benchmarks/gpu_lease_live_check.py:493-494` (also `run_scenario_worker`, lines 399-461; evidence in `experiments/benchmarks/gpu_lease_live.json`)
**Issue:** `run_scenario_train` reads `report.get("gpu_session")`. `train_mil.py` never writes that key into `report.json`: it passes the lease summary to `write_run_manifest(gpu_lease=...)`, so it lives in `run_manifest.json`. The lookup therefore always returns `None`. The worker scenario never sets the field at all. Both scenarios in the committed `gpu_lease_live.json` show `"lease_waited_s": null`, so a field the schema promises carries no information. The unit test (`test_gpu_lease_cli.py:143`) feeds a hand-made `0.1`, so it cannot catch this.
**Fix:** Read `run_dir/run_manifest.json` -> `["gpu_lease"]["waited_s"]` for the train scenario. For the worker, read the lease summary the worker stores, or drop the key from `SCENARIO_KEYS`. Re-run the live check, or note in the JSON that the field was not populated.

### WR-07: The WR-11 denylist is a substring test that rejects legitimate values, and ADR-32 states a rule the code does not enforce

**File:** `src/ai/wsi_ai/models/checkpoint.py:499-500` and `docs/DECISIONS.md:866-867`
**Issue:** `"test" in fitted_on.lower()` rejects `latest_pooled_oof_logits` (la-**test**), `contest_*`, `attestation` and similar. It accepts `heldout`, `holdout`, `outer`, `tst` and `eval`, which name a test set just as well. ADR-32 says `fitted_on` "must name a validation-side source, never the test set". The code only denies one substring, so the ADR reads as a stronger guarantee than the code gives. The policy question itself is the open WR-11 item, but the false positive and the documentation mismatch are new.
**Fix:** Tokenise instead of substring-matching, for example `re.split(r"[^a-z0-9]+", fitted_on.lower())` and deny the tokens `{"test", "heldout", "holdout", "outer"}`. Better, adopt the allowlist the ADR describes (`{"pooled_oof_logits", "val", ...}`) once Phase 7 fixes the vocabulary. Until then reword ADR-32 to "must not name a test set (denylist)".

### WR-08: The WR-14 fix leaves the failure path before the servers start leaking, and spawn errors are unhandled

**File:** `src/frontend/tests/browser/global.setup.ts:36-82`
**Issue:**
- If `make_synthetic_wsi.py` exits non-zero, the promise rejects at line 43-45 and `dataDir` is never removed. Only the `waitFor` failure path calls `rmSync`.
- `spawn` reports a missing executable (`ENOENT`) as an asynchronous `error` event. None of `make`, `uv` or `vite` has an `error` listener. If `node_modules/.bin/vite` is absent, for example when dependencies are not installed, the process crashes with an unhandled `error` event after `uvicorn` has already been spawned. `uvicorn` then stays bound to port 8000, and the next run fails.

**Fix:** Register `error` handlers on all three children that kill the others and remove `dataDir`. Put the whole setup after `mkdtempSync` in one `try/catch` that cleans up.
```ts
const fail = (e: Error) => { for (const p of procs) p.kill("SIGKILL"); rmSync(dataDir, {recursive: true, force: true}); throw e; };
```

### WR-09: `AGENTS.md` still says milestone v1.0 is "not started" and that Phases 4-18 are future work

**File:** `AGENTS.md:15-24`
**Issue:** The line reads "4-18. Milestone v1.0 ... (planned 2026-09-28, not started)". `docs/TODO.md` in the same change records Phase 4 and Phase 5 as complete. The repository contains the Phase 4 spikes and the Phase 5 code, and the same `AGENTS.md` lists 577 tests for them. `AGENTS.md` is the first file a session reads, so this contradicts the facts it points to.
**Fix:** Rewrite the roadmap lines: Phases 4-5 done (feasibility spikes; training and evaluation contracts), Phases 6-18 planned, with real-data training still blocked.

### WR-10: The exit-code documentation claims more than the code does

**File:** `docs/DEV_GUIDE.md:137-146`, `docs/DECISIONS.md:985-987`, `experiments/README.md:94-103`
**Issue:**
- "6 = missing or misaligned features": nothing in the code emits 6 for misalignment. The word "misaligned" appears nowhere in `src` or `experiments`. Only `train_mil.py` returns 6, and only for missing caches. A row-count mismatch raises `FeatureCacheError` at `bag_dataset.py:274` and exits 1 with a traceback.
- "Exit codes shared by every CLI in the project": `prepare_features.py` returns 1 for any failed slide and raises tracebacks for config errors. `register_model.py` and the benchmark were not shown to use the table. The `5` returned by `gpu_lease._cmd_unload` is a literal, not the shared constant.

**Fix:** Say "missing features" only, and "the GPU CLIs share 0, 2, 5; `train_mil.py` also uses 3, 4, 6". Alternatively implement the claim (map `FeatureCacheError` to 6 in `train_mil.py` and give `prepare_features.py` the table).

## Info

### IN-01: ADR-34 credits the live check with evidence it does not contain

**File:** `docs/DECISIONS.md:989-993,1003-1004`; `experiments/benchmarks/gpu_lease_live_check.py:41`
**Issue:** The ADR says the live check "verified two-process exclusion on the repository's volume" and names the schema `gpu-lease-live/1.0`. The script runs its two consumers sequentially, and `LIVE_SCHEMA_NAME` is documented as "not written to the JSON". The committed JSON has no `schema` key and no contention scenario. The exclusion probe exists only as a manual step in `05-16-SUMMARY.md` (ntfs3 volume), so it cannot be reproduced from the repository. `experiments/README.md:24` also describes every `benchmarks/*.json` as `spike-result/1.0`, which `gpu_lease_live.json` is not.
**Fix:** Reword the ADR ("a manual flock probe during the live check showed ..."), or add a small contention scenario to the script. Add `schema` to the JSON or stop naming one. Fix the README table row.

### IN-02: "Every GPU consumer holds the lease" has a known exception

**File:** `AGENTS.md:73-74`, `docs/DECISIONS.md:965`
**Issue:** `experiments/spikes/spike_timm_encoders.py` runs CUDA measurements without `gpu_session` or `GpuLease`. It uses its own `torch.cuda.mem_get_info` check against `CUDA_FREE_MIN_BYTES`, and its own measurement-hygiene rules apply.
**Fix:** Qualify the sentence ("every product GPU consumer; the Phase 4 spikes follow their own D-20 rules"), or route the spike through `gpu_session`.

### IN-03: `train_mil.py` accepts a nested `run_name`, but the docs say run directories sit directly inside the runs directory

**File:** `experiments/train_mil.py:341-345`, `docs/DEV_GUIDE.md:99`
**Issue:** `run_name: "a/b"` passes `assert_run_dir_allowed` (nested paths are allowed) and `mkdir(parents=True)` creates `runs/a/b-<stamp>`. `resolve_run_dir`, which later consumers use, refuses anything but a direct child. The DEV_GUIDE row says "every run dir must sit directly inside it".
**Fix:** Validate `run_name` against `RUN_ID_PATTERN`, or use `resolve_run_dir(..., must_exist=False)`.

### IN-04: Script hygiene in the experiments CLIs

**File:** `experiments/benchmarks/gpu_lease_live_check.py:289-304`; `experiments/benchmarks/benchmark_feature_extraction.py:157,194`; `experiments/train_mil.py:152-160,397`; `src/ai/wsi_ai/runtime/gpu_lease.py:515`
**Issue:**
- `_run_watching_unload` kills the child in `finally` without `wait()`, which leaves a zombie.
- The benchmark uses `__import__("os")` although `os` is imported at the top, and uses `assert hit.cache_hit` for a runtime check that `-O` would remove.
- `--lease-wait-s` and `--min-free-vram-gib` accept `nan`, `inf` and negative values. `int(inf * 1024**3)` raises `OverflowError`, which no handler catches.
- `gpu_lease._cmd_unload` returns the literal `5` instead of a shared constant. The constant lives in `gpu_session`, which imports `gpu_lease`, so move it down.

**Fix:** Add `proc.wait()` after the kill. Use `os.cpu_count()` and an explicit `if not hit.cache_hit: raise`. Validate the lease numbers (`math.isfinite`, `>= 0`) in `_lease_settings` and in `add_gpu_lease_arguments`. Define `GPU_BUSY_EXIT_CODE` in `gpu_lease.py` and import it in `gpu_session.py`.

### IN-05: The WR-03 `fullmatch` change was not applied to sibling patterns

**File:** `src/ai/wsi_ai/models/model_registry.py:62,81`; `src/ai/wsi_ai/slide_identity.py:39`; `src/ai/wsi_ai/imaging/patch_manifest.py:452`; `src/backend/app/services/analysis_service.py:342`
**Issue:** These still call `PATTERN.match` on `^...$` patterns, so a trailing `\n` passes (verified for `is_valid_slide_id("slide_0123456789abcdef\n")`). `model_id` and `job_id` come from API requests. The impact is low (no traversal, the lookup simply fails), and `labels.py` strips the CSV cells first. The fix record already notes these files were left alone.
**Fix:** Switch them to `fullmatch` for consistency, and add a lint or test that greps for `_PATTERN.match(`.

### IN-06: Dead branch in `classification_metrics`, and an inaccurate fix record

**File:** `src/ai/wsi_ai/evaluation/metrics.py:88-93,110`; `05-REVIEW-FIX.md` (WR-13)
**Issue:**
- After the WR-04 early `raise`, the `else` branch that sets `prob_reason = "non-finite probabilities"` can never run, and the `brier_nll_undefined_reason` key is always `None`.
- The fix record says the WR-13 test covers a quoted field with `\n` and U+2028. The test (`test_quoted_multiline_field_and_unicode_line_separator_parse`) only contains `\n`. I verified that the old code does lose the `\n`, so the test is not vacuous, but the U+2028 case is untested.

**Fix:** Delete the dead branch (keep the key as `None`, or drop it). Add U+2028 and `\x0b` to the WR-13 test, or correct the record.

---

_Reviewed: 2026-10-12_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
