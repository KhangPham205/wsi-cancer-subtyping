---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
reviewed: 2026-10-16T00:00:00Z
depth: standard
files_reviewed: 70
files_reviewed_list:
  - src/ai/wsi_ai/training/runner.py
  - src/ai/wsi_ai/evaluation/cv_analysis.py
  - src/ai/wsi_ai/evaluation/bias.py
  - src/ai/wsi_ai/evaluation/protocol.py
  - src/ai/wsi_ai/evaluation/run_manifest.py
  - src/ai/wsi_ai/evaluation/metrics.py
  - src/ai/wsi_ai/privacy.py
  - src/ai/wsi_ai/datasets/cohort_batch.py
  - src/ai/wsi_ai/tasks/cv_freeze.py
  - src/ai/wsi_ai/models/model_card.py
  - src/ai/wsi_ai/inference/pipeline.py
  - src/ai/wsi_ai/inference/predictor.py
  - src/ai/wsi_ai/inference/results.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/slide_registry.py
  - src/frontend/src/services/api.ts
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - experiments/run_cv.py
  - experiments/cv_common.py
  - experiments/analyze_cv.py
  - experiments/prepare_features.py
  - experiments/freeze_cv_split.py
  - experiments/refit_model.py
  - experiments/register_model.py
  - experiments/train_mil.py
  - experiments/datasets/tcga_nsclc/download.py
  - experiments/configs/eval_protocol.yaml
  - experiments/configs/tcga_nsclc_shared_hparams.yaml
  - experiments/configs/tcga_nsclc_v0_cv.yaml
  - experiments/benchmarks/tcga_resnet_pilot.json
  - experiments/conftest.py
  - src/ai/tests/conftest.py
  - src/backend/tests/conftest.py
  - src/ai/tests/site_cohort_fixtures.py
  - src/ai/tests/fixtures/confidence_format_cases.json
  - src/ai/tests/fixtures/eval_protocol_template.yaml
  - experiments/tests/test_analyze_cv.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_gpu_lease_cli.py
  - experiments/tests/test_prepare_features_batch.py
  - experiments/tests/test_privacy_spikelib_parity.py
  - experiments/tests/test_refit_register.py
  - experiments/tests/test_run_cv.py
  - experiments/tests/test_tcga_nsclc_download_cli.py
  - experiments/tests/test_train_mil_contracts.py
  - src/ai/tests/test_bias_checks.py
  - src/ai/tests/test_cohort_batch.py
  - src/ai/tests/test_confidence_format.py
  - src/ai/tests/test_contract_regression_pins.py
  - src/ai/tests/test_cv_analysis.py
  - src/ai/tests/test_cv_freeze.py
  - src/ai/tests/test_cv_runner.py
  - src/ai/tests/test_datasets_docs.py
  - src/ai/tests/test_eval_protocol.py
  - src/ai/tests/test_eval_protocol_template.py
  - src/ai/tests/test_inference.py
  - src/ai/tests/test_model_card.py
  - src/ai/tests/test_privacy.py
  - src/ai/tests/test_run_manifest.py
  - src/ai/tests/test_runner_hardening.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_phase7_real_tcga.py
  - src/backend/tests/test_registry.py
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/dataset-tcga-nsclc.md
  - experiments/README.md
findings:
  critical: 1
  warning: 11
  info: 9
  total: 21
status: issues_found
---

# Phase 7: Code Review Report

**Reviewed:** 2026-10-16
**Depth:** standard
**Files Reviewed:** 70 (scope list; see "Review coverage" for how deeply each tier was read)
**Status:** issues_found

## Summary

Priority 1 production source was read in full (runner, cv_analysis, bias, protocol, run_manifest, metrics, privacy,
cohort_batch, cv_freeze, model_card, inference, backend schema/services, AnalysisPanel, all Phase 7 CLIs, the download
CLI) together with `training/trainer.py`, `models/model_registry.py`, `runtime/device.py` and `runtime/gpu_session.py`
where they are called by the reviewed code. Priority 2 configs and the committed pilot benchmark were read (the
benchmark passes `scan_committed_json` with zero findings). Tests and docs received a light pass only (targeted
greps, the conftest fixtures, the privacy parity table, `test_phase7_real_tcga.py`, the exit-code doc sections);
no per-test line review was done.

The pre-registration chain (protocol v1 -> v2 amendment check, sha pins, git-clean gate), patient/site-level
split re-assertions, the test-id guard before bag resolution, the label-free run-dir scan and the privacy
scanner are in good shape. The defects found cluster in four places: (1) the refit -> register path does not carry
the test-lock accounting through to the model card, (2) the temperature that becomes the shipped "calibrated
confidence" drops its at-bound flag and is not bound to the CV run's configuration, (3) the "never a silent CPU
fallback" rule is only enforced where the committed config happens to say `cuda`, and (4) a few UI/API paths
display or serve things without the honesty qualifiers the ADRs require.

Context for the halted refit (plan 07-22): the early stop at epoch 7 with best epoch 2 is produced by
`trainer.train_mil`'s selection rule (WR-04), not by `runner.run_refit`; the runner passes the frozen refit split
through unchanged.

## Critical Issues

### CR-01: A refit whose test-lock count changed still leaves a "completed", registrable run, and the model card can say "not yet evaluated" with `test_access_count >= 1`

**File:** `experiments/refit_model.py:406-472`, `experiments/register_model.py:107-140`,
`src/ai/wsi_ai/models/model_card.py:136-142,369-382`
**Issue:** `refit_model._run` writes `run_manifest.json` with `status="completed"` and
`test_access.test_access_count = lock_after["access_count"]` (line 406-440), then runs the scan and
`update_run_manifest(test_ids_absent=bool(scan["clean"]))` (456-459), and only afterwards compares
`lock_after` with `lock_before` (467-472) and exits 4. When the count changed (or on any later failure) the run
directory is kept (the cleanup at 473-476 only removes a stub with no manifest) and its manifest reads
`completed` + `test_ids_absent: true`. `register_model._load_runs` checks only `kind`, `status`, the model list,
`test_ids_absent` and the cv_run linkage - it never looks at `test_access_count`. `build_model_card` then sets
`held_out_test = {status: "not_yet_evaluated", text: "Held-out test: not yet evaluated",
test_access_count: max(counts)}` and `_held_out_errors` accepts any non-negative count together with the
"not evaluated" status. The same hole exists for the CV manifest (`run_cv._final_scan` sets `test_ids_absent`
before it compares the lock count, and `load_completed_cv_run` ignores the count; only the later refit's
`lock_status` start-of-run check happens to catch it). The result is a registered checkpoint "Phase 16 will
test" whose public card says the held-out set was never touched while the lock says it was - exactly the
accounting the project's core value forbids.
**Fix:**
```python
# refit_model.py: decide the lock outcome BEFORE writing the manifest, and never leave a completed manifest behind
lock_after = cv_common.read_lock(inputs)
if lock_after["access_count"] != lock_before["access_count"]:
    raise CliError(EXIT_TEST_REFUSED, "The held-out test lock count changed during the run.",
                   {"error": "test_access_refused", "reason_code": "test_lock_changed", "message": "..."})
# ... write_run_manifest(...), scan_run_dir(...), update_run_manifest(...)

# register_model._load_runs: refuse a run whose recorded access count is not 0
for name, m in (("CV", cv_run.manifest), ("refit", refit_manifest)):
    if int(m.get("test_access_count", 0) or 0) != 0:
        problems.append(f"the {name} run recorded {m.get('test_access_count')} held-out test access(es).")

# model_card._held_out_errors: not_yet_evaluated requires count == 0
if status == HELD_OUT_NOT_EVALUATED_STATUS and count != 0:
    errors.append("held_out_test.status 'not_yet_evaluated' requires test_access_count == 0.")
```
Apply the same ordering in `run_cv._final_scan` (compare the lock first, or set `status` to a non-completed
value before raising).

## Warnings

### WR-01: The test-id guard is default-open (empty `test_ids` or an unknown `test_policy` silently disables it)

**File:** `src/ai/wsi_ai/training/runner.py:516-528` (and `CVContext` defaults at 428-431)
**Issue:** `_refuse_locked_ids` returns without checking anything when `ctx.test_policy != "locked"` or
`not ctx.test_ids`. `CVContext.test_ids` defaults to `frozenset()` and `test_policy` is an unvalidated string, so a
consumer that forgets to pass the held-out ids (Phase 9 contexts, a test double, a typo such as `"lock"`) gets no
protection and no warning. `cv_common.build_cv_context` sets both correctly today, but the guard is the D-03(c)
last line of defence and should fail closed. A second small defect in the same function: if the lock file is
unreadable, `lock.access_count()` raises `ValueError`/`JSONDecodeError`, which `_runtime_errors` maps to exit 2
instead of the intended `TestAccessRefused` (exit 4).
**Fix:**
```python
def _refuse_locked_ids(ctx, ids):
    if ctx.test_policy not in ("locked", "evaluate"):
        raise ValueError(f"unknown test_policy {ctx.test_policy!r}")
    if ctx.test_policy == "evaluate":
        return
    if not ctx.test_ids:
        raise ValueError("test_policy 'locked' needs ctx.test_ids (an empty set would disable the guard).")
    if set(ids).isdisjoint(ctx.test_ids):
        return
    try:
        count = TestLock(ctx.task.task_id, test_set_sha256(sorted(ctx.test_ids))).access_count()
    except (OSError, ValueError):
        count = -1
    raise TestAccessRefused("a test slide id is in a CV unit's training or evaluation sets",
                            reason_code="test_id_in_training_sets", access_count=count)
```

### WR-02: The shipped temperature drops its `at_bound` flag and is accepted whatever its value

**File:** `experiments/refit_model.py:220-234`, `src/ai/wsi_ai/evaluation/cv_analysis.py:517-531`,
`src/ai/wsi_ai/models/checkpoint.py:483-500`
**Issue:** `temperature.json` records `at_bound`, `log_t`, `per_repeat_t` and `after_crossfit.n_fits_at_bound`.
`build_calibration_block` copies only `temperature`, `n_predictions`, `repeats`, `bounds` and three
`after_crossfit` numbers into the checkpoint contract. A pooled T pinned at a bound of `log T in [-3, 3]`
(T ~ 0.05 or ~ 20) means the one-parameter fit did not converge; it is then applied to a different (refit) model
and displayed to users as "temperature-calibrated" model confidence. With near-constant logits (the loss plateau
seen in the real refit) a T near 0.05 multiplies logits by about 20 and turns an uninformative model into one
that shows confident-looking percentages. Contract validation only enforces `0 < T <= MAX_CALIBRATION_TEMPERATURE`.
**Fix:** carry `at_bound`, `n_fits_at_bound` and `per_repeat_t` into `build_calibration_block`, and make
`refit_model` (and `register_model`) refuse - or require an explicit review note for - `at_bound is True`, a
lower-bound T below 1 on a refit that early-stopped, or `n_fits_at_bound > 0`. At minimum surface
`at_bound` in the model card `calibration` block so the UI can drop the "temperature-calibrated" tag.

### WR-03: "Never a silent CPU fallback" is not enforced for `device: auto`; several runtime errors map to the wrong exit code

**File:** `experiments/cv_common.py:211-253,487-499`, `src/ai/wsi_ai/training/runner.py:531-536`,
`experiments/run_cv.py:131-155`, `experiments/refit_model.py:138-168`
**Issue:** `load_cv_config` accepts any `training.device` (the key may even be absent, and `recipe_problems`
deliberately excludes `device`). With `device: auto` and no usable CUDA, `lease_required("auto", ...)` is False,
`_require_caller_lease` passes, `gpu_session` yields without a lease and `train_mil -> resolve_device("auto")`
returns the CPU with only a `fallback_reason` stored in the report. `prepare_features.py` refuses exactly this
(`cpu_fallback_refused`, line 805-811); AGENTS.md ("never a silent CPU fallback") and DEV_GUIDE ("Codes 5 and 6
never fall back to the CPU") promise it for every GPU consumer. Separately, `DeviceUnavailableError` (explicit
`cuda` without CUDA) and, in `run_cv`, `CheckpointError` are `RuntimeError`s that neither `_runtime_errors`
handles, so the process dies with a traceback and Python's exit status 1, which the shared table reserves for
"a unit diverged".
**Fix:** in `load_cv_config` require `training.device in ("cuda", "cpu")` for `provenance: trained_on_labeled_data`
(or reject `auto` unless an `--allow-cpu` style flag is passed), and add
`except DeviceUnavailableError -> CliError(EXIT_CONFIG, ...)` and `except CheckpointError -> CliError(EXIT_CONFIG, ...)`
to `run_cv._runtime_errors` (refit already has the latter).

### WR-04: Early stopping and best-epoch selection operate on loss noise on a plateau (cause candidate for the halted refit)

**File:** `src/ai/wsi_ai/training/trainer.py:266-284` (outside the review list, but this is the code the refit runs)
**Issue:** The selection rule is a strict `value < best_value` with no minimum improvement, and the patience counter
starts at epoch 1 with `early_stopping_patience: 5`. The LR scheduler, by contrast, uses a relative `threshold`
of 1e-4. While the model is still on the initial plateau (val loss ~ ln 2 = 0.6931 on an 18-slide inner-val set,
class-weighted), sub-1e-3 fluctuations decide which epoch is "best": epoch 2 wins by noise and epochs 3-7 fail to
beat it, so training stops at epoch 7 with a near-initial model, which is then saved, calibrated and would be
registered. Nothing in `run_refit`/`run_training` detects that the selected model is no better than chance
(`val_macro_auroc`/`val_accuracy` are in the history but unused). Changing the rule changes the pre-registered
recipe (`training_defaults_sha256`), so this is a decision, but the defect is real.
**Fix:** options for the refit-rule decision: add `min_delta`/`min_epochs` (e.g. no stopping before the loss has
left the plateau, delta equal to the scheduler threshold) to `TrainingConfig` and to `train_paper_defaults.yaml`
(new `training_defaults_sha256` under protocol v3); and/or make `run_refit` refuse to save when the selected
epoch's `val_macro_auroc` is `None` or <= 0.5 or `best_value` is within a tolerance of ln(K). Record the chosen rule
in DECISIONS before re-running 07-22.

### WR-05: The refit is not bound to the CV run's configuration (only to the split, protocol and learning rate)

**File:** `experiments/refit_model.py:172-213,347-356`
**Issue:** `check_cv_run_matches` compares the split sha, test-set sha, honesty level, protocol bytes and learning
rate, but not the config sha, architecture, `model`, `training` or `features` blocks. The temperature that
`build_calibration_block` takes from `cv_run.temperature` belongs to fold models of the CV config. A refit run
from a config that differs in any of those keys (for example `refit_model_id` changed after the failed refit, a
committed change that alters the config sha, then something else edited alongside it) passes every check
while `calibration.source_run_id` and `training.cv.cv_run_id` assert that the CV run produced this recipe. In
addition, `args.model_version` (default `"1.0.0"`) unconditionally overrides `cfg["model_version"]` via
`dataclasses.replace(ctx, model_version=args.model_version)`, so a `model_version` set in the config is silently
ignored.
**Fix:** compare the CV run's config copy to the refit config on the keys that define the recipe:
```python
cv_cfg = yaml.safe_load((cv_run.run_dir / "config.yaml").read_bytes())
for key in ("architecture", "model", "training", "features", "variant", "task_config", "provenance"):
    if cv_cfg.get(key) != cfg.get(key):
        raise CliError(EXIT_INTEGRITY, f"The refit config differs from the CV run's config in '{key}'.")
```
and use `args.model_version or cfg.get("model_version", DEFAULT_MODEL_VERSION)`.

### WR-06: The model card hard-codes architecture, variant and encoder claims instead of deriving them from the contract

**File:** `src/ai/wsi_ai/models/model_card.py:56,114,130`
**Issue:** `ARCHITECTURE_DESCRIPTION` ("resnet50_trunc (frozen, ImageNet) -> gated ABMIL (256/128, dropout 0.35) ->
linear head") and `"variant": "V0"` are constants written into every card; `LIMITATIONS` states the encoder is
ImageNet-pretrained. `refit_model.py` is documented as "generic by config, so Phase 9 reuses it for V1-V5", and
`validate_model_card` never compares these fields with `contract.model_config`/`contract.encoders`. A card for a
checkpoint trained with other dimensions, dropout or encoder would validate and be shown by the API
(`variant` is copied into `ModelInfo`).
**Fix:** build the description from `contract.model_config` (`hidden_dim`, `attention_dim`, `dropout`, `gated`) and
`contract.encoders`; take `variant` from `contract.training["cv"]`/the refit manifest `variant`; add a validation
rule that rejects a card whose derived description differs from the contract.

### WR-07: AnalysisPanel renders percentages with `(p * 100).toFixed(1)` instead of the ADR display rule, and defaults missing probabilities to 0

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:344-353`
**Issue:** DECISIONS (D-37/R-44/XR-11) mandates exact-binary half-up rounding via `format_confidence_percent` and
says Phase 7 adds no TypeScript formatter, yet the panel formats with float multiplication and `toFixed`.
Checked against the Python rule over 40k values: 796 disagree on tie-adjacent inputs (for example 0.8825 -> "88.3"
vs the specified "88.2", 0.0075 -> "0.8" vs "0.7", 0.8205 -> "82.0" vs "82.1"). Practical impact is small for
12-digit probabilities, but it is a spec deviation in the one number users read. Also `probabilities[name] ?? 0`
shows a missing class (stale or malformed `calibrated_class_probabilities`) as a confident-looking "0.0%" rather
than an error.
**Fix:** have the backend return display strings produced by `format_confidence_percent` (or implement the Decimal
rule in TS against `confidence_format_cases.json`), and render "n/a" when a class key is missing:
`const p = probabilities[name]; if (p == null) return <li ...>n/a</li>;`

### WR-08: `ModelCardLine` can crash the whole panel and says nothing for a model without a valid card

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:361-385`,
`src/backend/app/services/analysis_service.py:417-435`, `src/ai/wsi_ai/models/model_card.py:350-366`
**Issue:** `cv.mean.toFixed(3)` runs on `cv_estimate.mean`, which the backend copies verbatim (`cv.get("mean")`);
`summarize_cv` yields `mean: null` when no unit has a defined ROC-AUC and `_trained_requirements` only demands a
non-empty `cv_estimate` mapping, so such a card is valid and the render throws a `TypeError`, blanking the panel
(no error boundary). Conversely `if (!model.honesty_level) return null;` renders nothing for a model with no valid
card, and `AnalysisService.submit_prediction` does not require a card at all, so a trained checkpoint copied into
`WSI_MODELS_DIR` by hand is selectable and predicts with no honesty line, no CV estimate and no held-out status.
**Fix:** require `isFinite(cv.mean)` in the type guard (render `CV ROC-AUC undefined` otherwise); for
`provenance !== "synthetic_test_fixture"` and `!honesty_level` render an explicit "No model card: performance not
documented" line, and consider refusing `submit_prediction` for trained models whose `load_model_card` is `None`
(plain "unavailable" per the project core value).

### WR-09: `SlideRegistry.discover()` cache is keyed on the data dir's own mtime only

**File:** `src/backend/app/services/slide_registry.py:63-93`
**Issue:** The cache is invalidated by `data_dir.stat().st_mtime_ns`. Adding, replacing or removing a file in a
subdirectory (every TCGA slide lives under `tcga_nsclc/slides/<id>/`) does not change the root mtime, so new slides
are not discovered and pruned slides stay listed until restart; `download.py`'s own docstring tells operators to
"restart the backend so the registry drops the pruned slides". `resolve` papers over deletions only.
**Fix:** key the cache on a cheap recursive signature (max mtime over directories visited by `os.walk`) or add a
short TTL (a few seconds) plus an explicit `invalidate()` the downloader/prune path can call.

### WR-10: `scan_run_dir` reports "clean" when it has nothing to look for

**File:** `src/ai/wsi_ai/evaluation/cv_analysis.py:617-642`
**Issue:** With `check_test_ids=True` and empty `test_slide_ids`/`test_patient_keys`, `needles` is `()` and
`any(needle in text for needle in ())` is always False, so a caller that passes the wrong (empty) id list gets
`clean: True` and then records `test_ids_absent: true` in the manifest - a false proof of absence, the same
failure mode the function already guards for a missing directory.
**Fix:** `if check_test_ids and not needles: raise ValueError("check_test_ids needs at least one test slide id or patient key.")`.

### WR-11: Partial or interrupted analysis leaves a half-written run that still loads as complete; subset CV runs are labelled "completed"

**File:** `experiments/analyze_cv.py:392-403`, `experiments/run_cv.py:874-884`
**Issue:** `analyze_cv` computes everything first but then writes seven files in a loop; a privacy refusal on a later
file (`strata.json`) leaves `summary.json` and `temperature.json` in place, which is all `load_completed_cv_run`
requires (bias is optional there), while the manifest already says `test_ids_absent: true` from `run_cv`. In
`run_cv`, `--repeats`/`--folds` subset runs write `status="completed"` (only `failed` flips it to `units_failed`)
although `len(completed) != n_units_total`; later consumers catch it via the unit count, but the status field is
misleading. If `_run_analysis` raises a non-`CliError` (for example `ValueError` from `summarize_cv`), `_final_scan`
never runs and `test_ids_absent` is never recorded.
**Fix:** write the analysis files to a temp directory and `os.replace` them in one step (or delete the ones written
on failure), set `status="partial"` when `len(completed) < n_units_total`, and run `_final_scan` in a `finally`
(or catch `ValueError` around `_run_analysis` and map it to exit 3).

## Info

### IN-01: `prepare_features` real-cohort check does not enforce `--min-patches 50`, the preflight and docs do

**File:** `experiments/prepare_features.py:604-610,654-655`
**Issue:** `_assert_patch_definition` compares only the `PATCH_DEFINITION` fields (it has no `min_patches`), while the
preflight FAILs unless `--min-patches 50`, and the argparse default is 1. A real run started without
`--min-patches 50` is accepted, records `patch_config.min_patches = 1` in the pinned registry and lets a 1-patch slide
count as `ok`.
**Fix:** put `min_patches: 50` into `PATCH_DEFINITION` (or a sibling constant) and assert it in
`_assert_patch_definition`.

### IN-02: `adopt_num_workers` iterates `base_rows` twice

**File:** `src/ai/wsi_ai/datasets/cohort_batch.py:504,518`
**Issue:** The parameter is typed `Iterable`; `base = [r for r in base_rows ...]` consumes a generator and the `roles`
comprehension at line 518 then sees nothing. Today the only caller passes a list.
**Fix:** `base_rows = list(base_rows)` at the top of the function.

### IN-03: `train_mil.py` duplicates `cv_common` helpers

**File:** `experiments/train_mil.py:118-124,150-174,192-224`
**Issue:** `CliError`, `_lease_settings`, `_encoder_entries` and `_headline` are near copies of
`cv_common.CliError/lease_settings/encoder_entries` and `runner._headline`; the three `CliError` classes already
differ in signature (`prepare_features`, `freeze_cv_split`, `cv_common`). Drift between copies of the exit-code
logic is a standing risk.
**Fix:** move the shared pieces into one module (`cv_common` or a new `cli_common`) and import them.

### IN-04: Fragile string matching to choose the exit code in `--record-pilot-g`

**File:** `experiments/run_cv.py:548,584-586`
**Issue:** `_AMENDMENT_MISMATCH` substrings (`"changed"`, `"amendment"`, ...) decide exit 3 versus 2 from the free-text
`ProtocolError` messages; rewording a message silently changes the exit code.
**Fix:** give `ProtocolError` a `kind` (`"state"` / `"integrity"`) set by the raiser.

### IN-05: Dead code and unchecked parse errors in the evaluation helpers

**File:** `src/ai/wsi_ai/evaluation/metrics.py:96-101`, `src/ai/wsi_ai/evaluation/bias.py:67-72,301`
**Issue:** `classification_metrics` re-checks `np.isfinite(y_prob).all()` after it already raised on non-finite input,
so the `else` branch (`brier, nll = None`) is unreachable; `bias._typed` catches `ValueError` but
`int(float("inf"))` raises `OverflowError`; `bias._folds` uses a bare `assert` for a data invariant (stripped
under `-O`); `site_probe` reports `n_excluded_without_site` as `len(metadata) - len(ids)`, which also counts slides
dropped for a missing feature or patient key.
**Fix:** drop the dead branch, catch `(ValueError, OverflowError)`, raise `ValueError` instead of `assert`, and count
the three exclusion reasons separately.

### IN-06: Registration and extraction-registry write ordering leaves recoverable-only failure states

**File:** `experiments/register_model.py:229-243`, `src/ai/wsi_ai/datasets/cohort_batch.py:667-683`
**Issue:** `shutil.copytree(args.checkpoint, tmp)` runs before the `try`, so a partial copy leaves a hidden
`.<model_id>.tmp-*` directory in the registry; `write_cohort_extractions` writes the registry, then its sidecar -
if the process dies between them, every later call hits the "existing pins equal" branch, returns the existing
sha and never writes the sidecar, so `load_registry` fails with "no .sha256 sidecar" until the file is deleted by hand.
**Fix:** move `copytree` inside the `try`; in the "same pins" branch rewrite a missing/mismatching sidecar.

### IN-07: `load_inference_result` and the status endpoint are not robust to malformed stored results

**File:** `src/ai/wsi_ai/inference/results.py:101-105`, `src/backend/app/services/analysis_service.py:381-383`
**Issue:** `json.loads(...)` may return a non-dict (`.get` -> `AttributeError`), and `analysis_status` builds
`InferenceResult(**_result_fields(r))` for up to ten stored results with no guard, so one hand-edited or truncated
`result.json` that still says `"status": "completed"` turns the whole one-second status poll into HTTP 500.
**Fix:** `isinstance(result, dict)` in the loader; wrap the per-result construction in `try/except ValidationError`
and skip (and log a count of) invalid results.

### IN-08: Privacy scanner has no `.tif`/`.tiff` file-name rule although those are supported slide formats

**File:** `src/ai/wsi_ai/privacy.py:94`, `experiments/tests/test_privacy_spikelib_parity.py:73-79`
**Issue:** `PATH_LIKE`'s file-name alternative lists `svs|csv|h5|pt|safetensors`; `x.tif`/`x.tiff` pass
`scan_committed_json`, while `cohort_batch._FILE_NAME` (error redaction) does include `tiff?`. The parity test
records this as a known spikelib-only difference, so it is accepted, but the registry profile of a synthetic or
non-TCGA cohort can then carry a slide file name. The same test module computes `socket.gethostname()` and
`getpass.getuser()` at import time; `getuser()` raises in a container without a passwd entry, turning that into a
collection error.
**Fix:** add `tiff?` (additively, Phase 13 hashes the file) and guard the host/user lookups with `try/except` in the test.

### IN-09: Provenance records `git_dirty` but nothing acts on it

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:106-121`, `src/ai/wsi_ai/models/model_card.py:257-260`,
`experiments/cv_common.py:795-800`
**Issue:** `check_preregistration` demands that protocol, config and shared-hparams are git-clean, not the source
tree; a refit made with uncommitted `wsi_ai` changes registers a checkpoint that "Phase 16 will test" whose card
shows `git_dirty: true` only as data.
**Fix:** for real cohorts refuse (or require a note) when `git_state()["dirty"]` is true for tracked source paths
(`git status --porcelain -- src experiments`), ignoring `.planning/`.

---

## Review coverage

- **Read in full:** all Priority 1 files except `api.ts` (only the Phase 7 diff, `modelConfidence` and the new
  `ModelInfo`/`InferenceResult` fields); Priority 2 configs and `tcga_resnet_pilot.json`.
- **Also read for context:** `training/trainer.py`, `models/model_registry.py`, `runtime/device.py`,
  `runtime/gpu_session.py`, parts of `models/checkpoint.py`, `evaluation/test_lock.py`.
- **Light pass only:** all Priority 3 tests/fixtures (conftests, privacy parity, `test_phase7_real_tcga.py`, skip/sleep
  greps) and Priority 4 docs (identifier/absolute-path grep returned nothing; exit-code tables are consistent with the
  CLIs except for the CPU-fallback statement in WR-03).
- **Not verified:** that any individual test actually asserts the behaviours above; no test was run.

---

_Reviewed: 2026-10-16_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
