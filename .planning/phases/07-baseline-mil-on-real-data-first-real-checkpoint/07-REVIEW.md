---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
reviewed: 2026-10-17T00:00:00Z
depth: standard
files_reviewed: 77
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/dataset-tcga-nsclc.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/phase7-report.md
  - docs/TODO.md
  - experiments/analyze_cv.py
  - experiments/benchmarks/tcga_resnet_pilot.json
  - experiments/configs/eval_protocol.yaml
  - experiments/configs/tcga_nsclc_shared_hparams.yaml
  - experiments/configs/tcga_nsclc_v0_cv.yaml
  - experiments/conftest.py
  - experiments/cv_common.py
  - experiments/datasets/tcga_nsclc/download.py
  - experiments/freeze_cv_split.py
  - experiments/prepare_features.py
  - experiments/README.md
  - experiments/refit_model.py
  - experiments/register_model.py
  - experiments/run_cv.py
  - experiments/tests/test_analyze_cv.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_gpu_lease_cli.py
  - experiments/tests/test_prepare_features_batch.py
  - experiments/tests/test_privacy_spikelib_parity.py
  - experiments/tests/test_refit_register.py
  - experiments/tests/test_run_cv.py
  - experiments/tests/test_tcga_nsclc_download_cli.py
  - experiments/tests/test_train_mil_contracts.py
  - experiments/train_mil.py
  - src/ai/tests/conftest.py
  - src/ai/tests/fixtures/confidence_format_cases.json
  - src/ai/tests/fixtures/eval_protocol_template.yaml
  - src/ai/tests/site_cohort_fixtures.py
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
  - src/ai/tests/test_refit_rule.py
  - src/ai/tests/test_run_manifest.py
  - src/ai/tests/test_runner_hardening.py
  - src/ai/tests/test_trainer_final_weights.py
  - src/ai/wsi_ai/datasets/cohort_batch.py
  - src/ai/wsi_ai/evaluation/bias.py
  - src/ai/wsi_ai/evaluation/cv_analysis.py
  - src/ai/wsi_ai/evaluation/metrics.py
  - src/ai/wsi_ai/evaluation/protocol.py
  - src/ai/wsi_ai/evaluation/refit_rule.py
  - src/ai/wsi_ai/evaluation/run_manifest.py
  - src/ai/wsi_ai/inference/pipeline.py
  - src/ai/wsi_ai/inference/predictor.py
  - src/ai/wsi_ai/inference/results.py
  - src/ai/wsi_ai/models/model_card.py
  - src/ai/wsi_ai/privacy.py
  - src/ai/wsi_ai/tasks/cv_freeze.py
  - src/ai/wsi_ai/training/runner.py
  - src/ai/wsi_ai/training/trainer.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/slide_registry.py
  - src/backend/tests/conftest.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_phase7_real_tcga.py
  - src/backend/tests/test_registry.py
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/services/api.ts
findings:
  critical: 1
  warning: 11
  info: 4
  total: 16
status: issues_found
---

# Phase 7: Code Review Report

**Reviewed:** 2026-10-17
**Depth:** standard
**Files Reviewed:** 77 (scope list; see "Review coverage" for how deeply each tier was read)
**Status:** issues_found

## Summary

This is a re-review after gap-closure plans 07-24..07-32 and 07-23. Priority went to the 32 files those plans touched
(the whole registration chain `refit_model.py` / `register_model.py` / `cv_common.py` / `run_cv.py`, `refit_rule.py`,
`protocol.py`, `runner.py`, `trainer.py`, `model_card.py`, the backend service/schema and the panel). The three suites
that cover those files were also run read-only (`src/ai` refit-rule / model-card / protocol / template / final-weights
tests, and `experiments/tests/test_refit_register.py` + `test_run_cv.py`: 75 passed). Collected counts match the docs
(`src/ai` 1428 = 1427 passed + 1 skipped, backend 177, experiments 426). The registered V0 card and the two refit run
manifests under `data/` and `experiments/runs/` were read (counts and metric values only) to check the code against the
artefact that was actually produced.

**Previous findings, verified against the current code and artefacts:**

| Previous | Status | Evidence |
|---|---|---|
| CR-01 held-out accounting | **Fixed** (refit, CV, registration, card) | `refit_model.py:474-486,598` decides `lock_changed` and the guard first, writes `finalizing` / `refused_*`, and writes `completed` as the very last manifest update; `run_cv.py:969-980` decides the lock before `write_cv_manifest`; `cv_common.py:1171-1180` refuses a recorded access; `register_model.py:116-127` and `model_card.py:204-219,519-520` require integer 0. The real V0 card says `test_access_count: 0` and both manifests carry `access_count_after: 0`. See CR-01 below for a different honesty hole on the same path. |
| WR-02 at-bound temperature | **Fixed** | `refit_model.py:432` refuses `at_bound is not False` before the lease; `build_calibration_block` carries `at_bound`, `n_fits_at_bound`, `per_repeat_t`; `register_model.py:219` and `model_card.py:493` refuse. Real V0: T = 1.2048, `at_bound: false`, `n_fits_at_bound: 0`. |
| WR-05 refit config binding | **Fixed** | `check_cv_run_config` (`refit_model.py:198-215`) compares the recipe keys against the CV run's byte copy of the config (exit 3); `model_version` now `args > config > default` (`:448`). |
| WR-06 card architecture / variant | **Fixed** (variant: from the refit manifest) | `describe_architecture` derives the line from the contract and `validate_model_card` compares it (`model_card.py:473-477`); `variant` must match `^V[0-9]+$` and is taken from the refit manifest (a plain config copy that `check_cv_run_config` ties to the CV run's). |
| WR-07 percent display | **Fixed** | `analysis_service._result_fields` always derives `*_display` strings from the stored numbers with `format_confidence_percent` (exact `Decimal` half-up; I re-derived that the 28-digit context cannot create a spurious tie for doubles); the panel renders them verbatim and shows `n/a` for a missing class (`AnalysisPanel.tsx:348-374`). |
| WR-08 `ModelCardLine` | **Fixed** | null/non-finite `mean` and CI render `n/a` / `CI n/a`; a model without a valid card renders "No model card: performance not documented". Residual: IN-01. |
| WR-04 trainer selection noise | **Mitigated, root cause open** | The v3 refit (fixed E = 39, final weights, `restore_best=False`) no longer depends on the rule, and `run_refit` asserts exactly E epochs. The strict `<` with no `min_delta` still decides the CV units' `best_epoch` (one real unit has best epoch 1). See WR-11. |
| WR-01 test-id guard default-open | **Not fixed** | `runner.py:518-530` unchanged. WR-02 below. |
| WR-03 CPU fallback / exit mapping | **Not fixed** | WR-06 below. |
| WR-09 registry cache | **Not fixed** | WR-09 below. |
| WR-10 `scan_run_dir` empty needles | **Not fixed** | WR-08 below. |
| WR-11 partial analysis / subset status | **Not fixed** | WR-10 below. |
| IN-01, IN-02, IN-05, IN-07, IN-08, IN-09 | **Not fixed** (IN-06 first half fixed: `copytree` is now inside the `try`) | IN-02 / IN-04 and WR-03 below. |

The pre-registration chain, the v3 rule and guard (`refit_rule.py`), the amendment-chain checks (`protocol.py`), the
fixed-epoch refit (`runner.run_refit`, `trainer.restore_best`) and the registration gate are in good shape. No defect
was found in how E, the guard thresholds or the chain shas are computed or compared. The remaining problems are a
card-honesty hole behind the `--allow-synthetic` flag (CR-01), live-lock and provenance gaps in the registration
gate, and the carried-forward robustness items.

## Critical Issues

### CR-01: `--allow-synthetic` registers a SYNTHETIC-TESTED cohort run with a `TRAINED-ON-REAL` card

**File:** `experiments/register_model.py:228-234`, `src/ai/wsi_ai/models/model_card.py:383,456-458`
**Issue:** For a non-synthetic contract, `_load_runs` refuses runs whose `honesty_level` is not `TRAINED-ON-REAL`
only when `--allow-synthetic` is absent (exit 2). With the flag the check is skipped entirely, but
`build_model_card` hard-codes `"honesty_level": HONESTY_TRAINED` (`model_card.py:383`), `validate_model_card` accepts
it for any non-synthetic contract (`:454-456`), and `_trained_requirements` never looks at the runs. A
checkpoint trained on a synthetic cohort with `provenance: trained_on_labeled_data` (allowed by
`cv_common.PROVENANCES`) therefore gets a registry entry whose card says "TRAINED-ON-REAL", with a CV estimate and
a `training_data` block from the synthetic cohort. The backend lists it like any real model
(`analysis_service._card_public_fields` copies `honesty_level` and `cv_estimate`), and the panel prints
"TRAINED-ON-REAL · CV ROC-AUC ..." for it. The tests in `test_refit_register.py` (lines 224-880) register through
exactly this path and so lock the false claim in. Reach is limited to an operator passing the "tests only" flag, and
the real registry today holds only the real V0, but a false honesty level on a registrable card is the one claim
this project must never make ("Synthetic fixtures must never be reported as performance", AGENTS.md).
**Fix:** derive the card's honesty level from the runs, not from a constant, and let the flag only waive the exit-2
refusal:
```python
# model_card.build_model_card
run_levels = {_mapping(cv_manifest).get("honesty_level"), _mapping(refit_manifest).get("honesty_level")}
if run_levels != {HONESTY_TRAINED}:
    honesty, note = HONESTY_SYNTHETIC, SYNTHETIC_HONESTY_NOTE   # a synthetic-cohort card can never read TRAINED-ON-REAL
else:
    honesty, note = HONESTY_TRAINED, HONESTY_NOTE
...
# validate_model_card: pass the manifests' level (or a flag) and reject TRAINED for a SYNTHETIC-TESTED run
```
and update the tests to expect `SYNTHETIC-TESTED` for the synthetic-cohort worlds (the real-card assertions stay).

## Warnings

### WR-01: Registration never reads the live held-out lock; the card's "not yet evaluated, 0 accesses" is a snapshot of two older manifests

**File:** `experiments/register_model.py:116-127,180-235,277-357`, `src/ai/wsi_ai/models/model_card.py:222-228`
**Issue:** The held-out accounting is checked only from the CV and refit run manifests (`test_access_count`,
`test_lock.access_count_after`), which were written when those runs ended. Registration is one-way and writes
`held_out_test = {status: not_yet_evaluated, test_access_count: 0}` from those snapshots. If the lock count changed
after the refit finished (an ad-hoc evaluation, a Phase 16 rehearsal, a second tool that acquires the lock), nothing
in the registration path notices, and the card asserts a count the lock contradicts. The lock is the single source of
truth (`cv_common.read_lock`, already used by `refit_model` and `run_cv`), and `register_model` is the last gate
before an irreversible write.
**Fix:** re-read the lock at registration and refuse on any non-zero count (and on a lock-key mismatch with the CV
run's `test_set_sha256`):
```python
# _load_runs, after the manifest checks
inputs = cv_common.load_cv_inputs(cv_common.load_cv_config(cv_run.run_dir / "config.yaml"), original_cfg_path)
live = cv_common.read_lock(inputs)
if live["access_count"] != 0 or live["test_set_sha256"] != cv_run.manifest["split"]["test_set_sha256"]:
    problems.append(f"the held-out test lock currently records {live['access_count']} access(es).")
```
(or a smaller helper that opens `TestLock.from_cv_split_dict` of the frozen split).

### WR-02: The test-id guard is still default-open (carried from the previous WR-01)

**File:** `src/ai/wsi_ai/training/runner.py:518-530` (and `CVContext` defaults at 430-432)
**Issue:** `_refuse_locked_ids` returns without checking anything when `ctx.test_policy != "locked"` or
`not ctx.test_ids`. `CVContext.test_ids` defaults to `frozenset()` and `test_policy` is an unvalidated string, so a
Phase 9 context, a test double, or a typo (`"lock"`) gets no protection and no warning; `run_refit` now shares the
guard (`:683`). If the lock file is unreadable, `lock.access_count()` raises `ValueError` / `OSError`, which the CLIs
map to exit 2 instead of the intended `TestAccessRefused` (exit 4). `cv_common.build_cv_context` sets both fields
correctly today, so this is a latent hole, not a live one.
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

### WR-03: The registered V0 carries `git_dirty: true`, the gate ignores it, and the CV and refit ran at different commits (carried IN-09, now observed)

**File:** `src/ai/wsi_ai/evaluation/run_manifest.py:106-121`, `src/ai/wsi_ai/models/model_card.py:338,386-395`,
`experiments/cv_common.py:863-868`
**Issue:** The real V0 card has `provenance.git_commit = 1e3fedd...` and `git_dirty: true`; the CV run
(`0c0033c`), the halted refit (`cb90d7f`) and the v3 refit (`1e3fedd`) manifests are all `dirty: true`.
`check_preregistration` demands that only the protocol, config and shared-hparams files are git-clean, and
`git_state()["dirty"]` is true for any porcelain line (it fires for `.planning/milestone.lock`, which is modified
right now). The flag therefore cannot tell "a planning file changed" from "`wsi_ai` was edited", so the checkpoint
that "Phase 16 will test" has no verifiable code state, and the card records only the refit's commit, not the CV
run's, although the code changed between them (07-24..07-32 touched `trainer.py` and `runner.py`; the CV path is
unchanged by design, but nothing records that).
**Fix:** compute a scoped dirty flag (`git status --porcelain -- src experiments docs/DECISIONS.md`, ignoring
`.planning/`), refuse a real run when tracked source is dirty (or require `--allow-dirty-source` with a recorded
note), and add the CV run's `git.commit` to the card's `provenance`.

### WR-04: The API and the panel surface neither the refit-specific limitation nor the temperature-transfer qualification

**File:** `src/backend/app/services/analysis_service.py:418-436`, `src/frontend/src/features/analysis/AnalysisPanel.tsx:381-416,426-437`
**Issue:** The card carries two sentences that qualify the numbers users read: the limitation "the registered model was
refit for a fixed 39 epochs ... the cross-validation estimate ... describes the training procedure, not this exact
model", and `calibration.qualification` ("the temperature is applied to a different (refit) model, so it is an
approximation"). `_card_public_fields` copies neither, and the UI shows a bare "temperature-calibrated" tag and
"CV ROC-AUC 0.739 (95 % CI 0.624-0.855), model-selection estimate" next to the prediction. The refit model's own
sanity numbers (`docs/phase7-report.md`: inner-validation n = 18, ROC-AUC 0.593, balanced accuracy 0.500, NLL 0.816,
above ln 2) exist only in the report. The display labels are literally correct, but a reader of the app cannot learn
that the 0.739 belongs to the fold models and the confidence scaling to another model.
**Fix:** add `refit_note` and `calibration_note` (both strings from the validated card) to `ModelInfo` and render them
under the `ModelCardLine` (a `title`/`<details>` is enough); keep the PHASE7 wording test over the new strings.

### WR-05: Card numbers are assembled from mutable run files that nothing binds to the contract, and `analyze_cv` can be re-run in place with a hidden `--n-boot`

**File:** `src/ai/wsi_ai/models/model_card.py:322-336,365-377`, `experiments/register_model.py:243-266`,
`experiments/analyze_cv.py:387-403,454-455`
**Issue:** `card.calibration.temperature` comes from the contract (recorded at refit time) while
`calibration.before`, `calibration.qualification` and `calibration.transfer_note` are taken from the CV run's current
`calibration/temperature.json`; `cv_estimate` and `metrics` come from the current `cv/summary.json`, whereas
`protocol.cv` (the contract's `training.cv.summary`) was frozen at refit time. `analyze_cv.py` overwrites those files
in place (no guard against a second run), and `--n-boot` / `--probe-permutations` (suppressed from `--help`) accept any
value on a real run; the report marks B != 10000 as "diagnostic", but `register_model` never checks
`manifest.analysis.n_boot` or compares the files with the contract. A re-analysis after the refit can therefore
produce a card that contradicts its own checkpoint (two different CIs, or a qualification computed from another T).
**Fix:** in `register_model._load_runs` require `cv_run.temperature["temperature"] == contract.calibration["temperature"]`,
`cv_run.summary["metrics"]` equal to `contract.training["cv"]["summary"]` on the keys the contract stores, and
`manifest["analysis"]["n_boot"] == protocol bootstrap.B` (and the pre-registered probe permutations) for a
`TRAINED-ON-REAL` run; or make `analyze_cv.py` refuse to overwrite an existing `cv/summary.json`.

### WR-06: "Never a silent CPU fallback" is still not enforced for `device: auto`; `DeviceUnavailableError` / `CheckpointError` still escape (carried WR-03)

**File:** `experiments/cv_common.py:219-260,494-506`, `experiments/run_cv.py:141-165`, `experiments/refit_model.py:155-185`
**Issue:** `load_cv_config` accepts any `training.device` (or none) and `recipe_problems` excludes `device`. The committed
config says `device: cuda` (so the real runs were GPU), but nothing enforces it: with `auto` and no usable CUDA the lease
is not required and `train_mil` falls back to the CPU with only a `fallback_reason` in the report, which contradicts
AGENTS.md and DEV_GUIDE. Separately `DeviceUnavailableError` (explicit `cuda` without CUDA) and, in `run_cv`,
`CheckpointError` are `RuntimeError`s that neither `_runtime_errors` handles (refit handles only the latter), so the
process ends in a traceback with Python's exit status 1, which the shared table reserves for "a unit diverged".
**Fix:** for `provenance: trained_on_labeled_data` require `training.device in ("cuda", "cpu")` (reject `auto`), and add
`except DeviceUnavailableError -> CliError(EXIT_CONFIG, ...)` to both `_runtime_errors` and
`except CheckpointError -> CliError(EXIT_CONFIG, ...)` to `run_cv`.

### WR-07: The refit's check that the CV run's protocol copy is valid passes by accident when the copy is missing

**File:** `experiments/refit_model.py:235-239`
**Issue:** `cv_run.protocol_sha256` is `None` when the CV run's `eval_protocol.yaml` copy is unreadable
(`load_completed_cv_run` tolerates this, `cv_common.py:1195-1203`). The refusal condition is
`sha != current and sha != _v2_sha_amended_from(...)`; for a v3 protocol whose last amendment names a different CV
run, `_v2_sha_amended_from` returns `None`, so `None != None` is False and the protocol-copy check does not fire. The
run is still refused later, but only because `shared_lr(cv_run.protocol)` is `None` and the generic "learning rate ...
differs" message is raised, which names the wrong cause and would stop working if the learning-rate comparison ever
changed.
**Fix:** refuse explicitly before the comparison:
```python
if cv_run.protocol_sha256 is None:
    raise CliError(EXIT_INTEGRITY, "The CV run has no readable protocol copy (eval_protocol.yaml).")
```

### WR-08: `scan_run_dir` reports "clean" when it has nothing to look for (carried WR-10)

**File:** `src/ai/wsi_ai/evaluation/cv_analysis.py:617-642`
**Issue:** With `check_test_ids=True` and empty `test_slide_ids` and `test_patient_keys`, `needles == ()` and
`any(needle in text for needle in ())` is always False, so a caller that passes the wrong (empty) list gets
`clean: True` and records `test_ids_absent: true`, a false proof of absence. Today all callers pass
`inputs.test_ids` (non-empty for the frozen split), so this is latent.
**Fix:** `if check_test_ids and not needles: raise ValueError("check_test_ids needs at least one test slide id or patient key.")`.

### WR-09: `SlideRegistry.discover()` cache is keyed on the data directory's own mtime (carried)

**File:** `src/backend/app/services/slide_registry.py:63-93`
**Issue:** Adding or removing a file below `tcga_nsclc/slides/<id>/` does not change the root directory's mtime, so new
slides are not listed and pruned slides stay listed until a restart (`download.py` even tells operators to restart the
backend). `resolve` only papers over deletions.
**Fix:** key the cache on a cheap recursive signature (max mtime over the directories `os.walk` visits) or add a short
TTL plus an explicit `invalidate()` the downloader can call.

### WR-10: Subset CV runs are labelled "completed", and a failing analysis leaves a half-written run (carried WR-11)

**File:** `experiments/run_cv.py:969-986`, `experiments/analyze_cv.py:387-403`
**Issue:** `--repeats` / `--folds` runs write `status="completed"` with `len(completed) != n_units_total`
(only `failed` flips it to `units_failed`). `load_completed_cv_run` still rejects them by the unit count, so this is a
misleading status, not a hole. `analyze_cv` writes seven files in a loop, so a privacy refusal on `strata.json` leaves
`summary.json` and `temperature.json` (all `load_completed_cv_run` needs) in place; and a non-`CliError` raised by
`_run_analysis` (for example `ValueError` from `summarize_cv`) skips `_final_scan`, leaving a "completed" manifest with
no `test_ids_absent` (fail-closed: the loader then exits 4, with a misleading reason).
**Fix:** `status = "partial"` when `len(completed) < n_units_total`; write the analysis files to a temp directory and
`os.replace` them in one step; wrap `_run_analysis` so `ValueError` becomes exit 3 and run `_final_scan` in a `finally`.

### WR-11: The trainer's selection rule is still a strict `<` with no minimum improvement (carried WR-04)

**File:** `src/ai/wsi_ai/training/trainer.py:275-282`
**Issue:** The v3 refit no longer depends on this rule, but the CV units (and Phase 9 units) still do: on the initial
loss plateau sub-1e-3 fluctuations pick `best_epoch` and patience 5 stops the unit, which is why one real unit has
best epoch 1 and why E = 39 is a median over a noisy list. Changing it changes `training_defaults_sha256` (a protocol
v4 decision), so this is a documented limitation rather than a quick fix.
**Fix:** record the decision in DECISIONS before Phase 9: add `min_delta` / `min_epochs` to `TrainingConfig` and the
paper-defaults file under a new `training_defaults_sha256`, or state in the Phase 9 plan that the noisy best-epoch rule is
retained on purpose.

## Info

### IN-01: `ModelCardLine` asserts "not yet evaluated" without data, and a trained model without a card is still predictable

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:399-402`, `src/backend/app/services/analysis_service.py:295-336`
**Issue:** `heldOut` is "not yet evaluated" for every status other than `"evaluated"`, including `null`/absent; a card
always supplies the status today (the validator guarantees it), but the fallback claims something the data does not say.
`submit_prediction` still does not require a valid card, so a hand-copied trained checkpoint predicts and shows
calibrated confidence under the "No model card" line.
**Fix:** render `n/a` for a null status; optionally refuse `submit_prediction` for a non-synthetic model whose
`load_model_card` is `None`.

### IN-02: Carried-forward small items (unchanged since the last review)

**File:** `experiments/prepare_features.py:196,604-610,654` (`--min-patches` default 1, not asserted),
`src/ai/wsi_ai/datasets/cohort_batch.py:504,518` (generator input consumed twice), `src/ai/wsi_ai/datasets/cohort_batch.py:683`
(sidecar written after the registry, so a crash between them wedges later calls), `src/ai/wsi_ai/evaluation/bias.py:301`
(`assert` for a data invariant; `_typed` does not catch `OverflowError`), `src/ai/wsi_ai/evaluation/metrics.py:96-101`
(unreachable `else` branch), `src/ai/wsi_ai/privacy.py:94` (no `tif|tiff` file-name rule), `experiments/run_cv.py:576,614`
(`_AMENDMENT_MISMATCH` substring matching picks the exit code of `--record-pilot-g`; `--record-refit-rule` already uses
`ProtocolError.kind`).
**Fix:** as in the previous review: assert `min_patches == 50` for real runs, `base_rows = list(base_rows)`, rewrite a
missing sidecar in the "same pins" branch, raise instead of `assert`, add `tiff?` to `PATH_LIKE`, give the pilot-G
`ProtocolError` a `kind`.

### IN-03: The halted v2 refit run is still a `completed` run directory

**File:** `experiments/runs/20261016-1203_refit_v0_1d848a6d/run_manifest.json` (data, not code)
**Issue:** The 07-22 refit that early-stopped on the plateau has `status: completed`, `test_ids_absent: true` and no
`refit_guard` / `refit_rule`. The registration gate refuses it (`_refit_rule_problems`, `_guard_problems`), but only by
the absence of keys, and the directory is a plausible target for a future `--refit-run` typo.
**Fix:** keep it as evidence but add a committed note (or a `superseded_by` field written by a small CLI) so the status
alone cannot be mistaken for "registrable".

### IN-04: `load_inference_result` and the status endpoint still trust stored results (carried IN-07)

**File:** `src/ai/wsi_ai/inference/results.py:101-105`, `src/backend/app/services/analysis_service.py:321,382-383`
**Issue:** `json.loads(...)` may return a non-dict (`.get` raises `AttributeError`), and `InferenceResult(**_result_fields(r))`
for up to ten stored results has no guard, so one truncated or hand-edited `result.json` that still says
`"status": "completed"` turns the one-second status poll into HTTP 500.
**Fix:** `isinstance(result, dict)` in the loader; wrap the per-result construction in `try/except ValidationError` and
skip (log a count of) invalid results.

---

## Review coverage

- **Read in full:** `refit_model.py`, `register_model.py`, `cv_common.py`, `run_cv.py`, `refit_rule.py`, `protocol.py`,
  `runner.py`, `trainer.py`, `model_card.py`, `analysis_service.py`, `schemas/analysis.py`, `AnalysisPanel.tsx`,
  `analyze_cv.py` (from the analysis section on), the `api.ts` diff since 95079cd, `results.format_confidence_percent`
  and the calibration parts of `pipeline.py` / `predictor.py` / `cv_analysis.py`.
- **Executed (read-only, `-p no:cacheprovider`):** `src/ai` tests for refit rule, model card, protocol, template and
  final weights; `experiments/tests/test_refit_register.py` and `test_run_cv.py` (75 passed); `--collect-only` counts for
  `src/ai`, backend and experiments, which match AGENTS.md.
- **Real artefacts read (counts and metric values only):** the registered V0 `model_card.json`, the v3 refit and halted
  v2 refit manifests and `report.json`, the CV run manifest.
- **Checked by targeted grep only:** `slide_registry.py`, `cohort_batch.py`, `bias.py`, `metrics.py`, `privacy.py`,
  `prepare_features.py` (carried items); `freeze_cv_split.py`, `train_mil.py`, `download.py`, `cv_freeze.py`,
  `run_manifest.py` (except `git_state` / `update_run_manifest`), `bias.py`, the other test modules, fixtures, conftests
  and docs received no per-line review. Docs were checked for the suite counts and the registered-V0 numbers (0.739,
  0.624-0.855, E = 39, T = 1.2048), which agree with the artefacts.
- **Not verified:** that every individual test asserts the behaviour its name claims; no frontend or backend suite was run.

---

_Reviewed: 2026-10-17_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
