---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
reviewed: 2026-10-19T00:00:00Z
depth: standard
files_reviewed: 61
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/TODO.md
  - experiments/analyze_cv.py
  - experiments/configs/ablation_table5.yaml
  - experiments/cv_common.py
  - experiments/freeze_cv_split.py
  - experiments/README.md
  - experiments/refit_model.py
  - experiments/register_model.py
  - experiments/run_ablation.py
  - experiments/run_cv.py
  - experiments/stats_compare.py
  - experiments/tests/test_ablation.py
  - experiments/tests/test_analyze_cv.py
  - experiments/tests/test_cv_common_units.py
  - experiments/tests/test_freeze_sensitivity.py
  - experiments/tests/test_refit_register.py
  - experiments/tests/test_sensitivity_prereg.py
  - experiments/tests/test_verify_inference.py
  - experiments/verify_inference.py
  - src/ai/tests/fixtures/inference_pipeline_versions.json
  - src/ai/tests/site_cohort_fixtures.py
  - src/ai/tests/test_abmil_and_checkpoint.py
  - src/ai/tests/test_bias_checks.py
  - src/ai/tests/test_cohort_batch.py
  - src/ai/tests/test_contract_regression_pins.py
  - src/ai/tests/test_cv_analysis.py
  - src/ai/tests/test_cv_freeze.py
  - src/ai/tests/test_cv_runner.py
  - src/ai/tests/test_dual_path.py
  - src/ai/tests/test_evaluation_wording.py
  - src/ai/tests/test_inference.py
  - src/ai/tests/test_inference_results_v11.py
  - src/ai/tests/test_model_card.py
  - src/ai/tests/test_runner_dual_path.py
  - src/ai/tests/test_worker.py
  - src/ai/wsi_ai/datasets/cohort_batch.py
  - src/ai/wsi_ai/evaluation/bias.py
  - src/ai/wsi_ai/evaluation/cv_analysis.py
  - src/ai/wsi_ai/evaluation/wording.py
  - src/ai/wsi_ai/inference/pipeline.py
  - src/ai/wsi_ai/inference/predictor.py
  - src/ai/wsi_ai/inference/results.py
  - src/ai/wsi_ai/models/abmil.py
  - src/ai/wsi_ai/models/checkpoint.py
  - src/ai/wsi_ai/models/dual_path.py
  - src/ai/wsi_ai/models/factory.py
  - src/ai/wsi_ai/models/model_card.py
  - src/ai/wsi_ai/tasks/cv_freeze.py
  - src/ai/wsi_ai/training/runner.py
  - src/ai/wsi_ai/workers/analysis_worker.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/services/analysis_service.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_multi_encoder_api.py
  - src/backend/tests/test_phase9_real_tcga.py
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/services/api.ts
findings:
  critical: 0
  warning: 4
  info: 7
  total: 11
status: issues_found
---

# Phase 9: Code Review Report

**Reviewed:** 2026-10-19
**Depth:** standard
**Files Reviewed:** 61
**Status:** issues_found

## Summary

Reviewed the Phase 9 diff (`2f18fa8..HEAD`) in full for the non-test source (dual-path model, checkpoint contract, inference pipeline and results reader, model card 1.1, runner variants, `run_ablation.py` end to end, `stats_compare.py` end to end, `register_model.py`, `refit_model.py`, `freeze_cv_split.py`, `analyze_cv.py`, `verify_inference.py`, backend service and schema, frontend panel) and skimmed the tests for reliability. Ruff (F, B, PLW, PLE, SIM, RET) is clean on the changed source apart from stylistic `zip(strict=)` and loop-variable notes. I executed the AI-side tests for the new modules (all pass) and the experiments tests for analyze, cv_common units, freeze sensitivity, sensitivity prereg, verify_inference and refit/register (95 passed). The backend import path stays torch-free (checked: `torch`, `h5py`, `wsi_ai.models.dual_path` are absent from `sys.modules` after importing `app.main` and the analysis service).

The implementation is generally careful: the fusion math, exact chunked contributions, the cross-part manifest check, the fail-closed card validation and the test-lock handling hold up under review. I found no BLOCKER. The four WARNINGs below are real defects, two of them reproduced by running the code. The known items listed in the task (role-unaware `check_protocol`, the stale YAML comment, `n_slides: null`, `git_dirty: true`, `_cuda_available`, `kind: refit_v0`) are not re-reported.

## Warnings

### WR-01: A single undefined confirmatory p-value shrinks the Holm family and can turn "no detectable difference" into "scored higher"

**File:** `experiments/stats_compare.py:370-375` (cause in `wsi_ai.evaluation.stats.holm_adjust`, which drops `None` entries from the family size)
**Issue:** The family is pre-registered as three tests (`family == ["H1", "H2", "H3"]` is enforced in `_protocol_plan`), but `holm_adjust` excludes `None` p-values from `m`. When any confirmatory p is undefined (zero variance of the paired differences or fewer than two paired units), the other two are corrected for `m = 2`, not 3. Reproduced:

```
holm_adjust({'H1': 0.02, 'H2': None, 'H3': 0.04})  -> H1 0.04, H3 0.04   # "significant" at alpha 0.05
holm_adjust({'H1': 0.02, 'H2': 1.0,  'H3': 0.04})  -> H1 0.06, H3 0.08   # not significant
```

So an undefined H2 can make H1 read "scored higher" through `wording.comparison_wording`, which is the one gate the project relies on to keep small-n claims honest (D-33). The trigger is rare with real data (J = 15 units), but it is reachable (for example a variant whose units all tie, or a partial/imported run), and the failure direction is anti-conservative.
**Fix:** Keep the family size fixed by treating an undefined p as 1.0 for the adjustment only, while the stored `p_raw` and the wording of that comparison stay "undefined":

```python
raw = {c["id"]: (1.0 if c["p_raw"] is None else c["p_raw"]) for c in confirmatory}
holm = stats.holm_adjust(raw)
for c in confirmatory:
    c["p_holm"] = None if c["p_raw"] is None else holm[c["id"]]
# same for the paper-style Welch family
```

### WR-02: `_reason_for_prereg` assigns the wrong D-45 reason code to three of the new sensitivity-split refusals

**File:** `experiments/run_ablation.py:505-519`
**Issue:** Reason codes are derived by substring-matching the message text of `cv_common.check_preregistration`. The new Phase 9 messages added in `cv_common.py:880-898` do not contain the keywords the branch looks for, so they fall through to `amendment_failed`. Reproduced by calling the function on the exact messages:

```
amendment_failed      <- The sensitivity split was frozen from another primary split than cv.primary_split_sha256.
amendment_failed      <- The sensitivity split was not built under this protocol file.
amendment_failed      <- The frozen split is a sensitivity split; it cannot be used under cv.role primary.
split_config_mismatch <- cv.role sensitivity needs a split frozen with purpose sensitivity.     (correct)
```

The exit number (3) is preserved, but the stderr `{error, reason}` that the stage tables and tests key on (`split_sha_mismatch` / `split_config_mismatch` / `protocol_sha_mismatch`) names an amendment failure that did not happen. A user chasing "amendment_failed" will look at the wrong artifact. Matching on prose is also fragile against any later rewording.
**Fix:** Give `CliError` payloads from `check_preregistration` an explicit `reason` (the function already raises `CliError(code, message, payload)` elsewhere) and have `_reason_for_prereg` read `exc.payload["reason"]` first, falling back to the substring map only for legacy messages. Minimum change: add `"primary split"`, `"protocol file"` and `"cv.role"` to the `split_config_mismatch` / `protocol_sha_mismatch` branches and add a regression test per message.

### WR-03: `register_model` ablation checks fail open on absent fields in a trained registration

**File:** `experiments/register_model.py:357, 363-365, 450-452`
**Issue:** Three bindings that guard a TRAINED card are skipped when the field is simply missing, whereas the sibling code in `run_ablation.py` deliberately treats "a missing value is not a verified zero" (`_is_zero_count`):
- `doc.get("schema", COMPARISONS_SCHEMA)` defaults a missing `schema` to the expected value, so a `comparisons.json` without a schema passes the schema check.
- `count is not None and not _is_zero(count)`: a missing `test_access_count` in `stats/comparisons.json` passes, so the held-out-access statement is accepted without ever being recorded.
- `run_id is not None and run_id != abl_dir.name`: a checkpoint whose `training.ablation` has no `ablation_run_id` is accepted for any `--ablation-run` directory, so the member-to-run binding is silently skipped.

`stats_compare.py` always writes all three, so this does not bite on the happy path, but the registration gate exists precisely for hand-edited or partially written files, and the card then carries the ablation block as authoritative.
**Fix:** For `trained_real`, require each field: `if doc.get("schema") != COMPARISONS_SCHEMA`, `if not _is_zero(doc.get("test_access_count"))`, and `if run_id != abl_dir.name` (treat `None` as a mismatch). Keep the lenient path only for synthetic fixtures if tests need it.

### WR-04: The GPU session (lease, Ollama unload, CUDA init) is opened even when no unit needs training, and a busy lease strands a half-created run directory

**File:** `experiments/run_ablation.py:1536-1544` (cv and sensitivity via `_run_units`), `2280-2282` (refit), `2608-2615` (estimate)
**Issue:** `_run_units` and `run_refit_stage` enter `_open_session(...)` unconditionally. On a `--resume` where every unit is already complete (or every refit variant is `resumed`), the invocation still waits up to `lease.wait_s` (1800 s) for the shared GPU lease, unloads Ollama models and initialises CUDA, only to skip all work. That blocks other GPU consumers (the analysis worker, the user's Ollama) for no benefit. Separately, on a fresh run `_create_run_dir` (line 1536) and `_write_variant_files` run before the session is entered, so a `gpu_busy` exit 5 (the documented, expected outcome of a busy GPU) leaves an orphan `<stamp>_ablation_<sha8>` directory with config and protocol copies and no manifest; each retry gets a new stamp and another orphan. `refit_model` handles this with `_remove_created`; the ablation runner does not.
**Fix:** Compute the todo set first and skip the session when it is empty (`if not todo: ...`); acquire the lease before `_create_run_dir`, or remove a freshly created run directory when the session cannot be opened (mirror `refit_model._remove_created`), keeping the directory only when `resuming`.

## Info

### IN-01: `epochs_from_cv_run` ignores its `rule` parameter

**File:** `experiments/refit_model.py:412-427`
**Issue:** The signature takes `rule` and the docstring says the preview and the refit share it, but the body hard-codes `refit_epochs(best_epochs)` (lower median) and writes `"statistic": "lower_median"` regardless of `rule`. It is safe today only because `verify_refit_block` pins the canonical rule upstream; a future protocol revision would be recorded as `lower_median` while training something else.
**Fix:** Either drop the parameter or assert `rule.get("epochs_from")`/statistic equals the implemented one and raise `RefitRuleError` otherwise.

### IN-02: Refit and freeze stages do not mark the run `refused_test_lock` when the lock count moves

**File:** `experiments/run_ablation.py:2319-2324`, `2514-2520`, `1822-1830`
**Issue:** The cv and sensitivity stages write `status: refused_test_lock` when the lock count changed, so the run can never load as complete. The analyze, refit and freeze stages only raise exit 4 after updating their own block, leaving the top-level status `completed`. The next stage's preflight check (h) re-reads the lock and refuses with exit 4, so the window is closed in practice, but the manifest of the affected run reads clean.
**Fix:** Pass `status="refused_test_lock"` in the same `update_run_manifest` call when `changed`, as `run_sensitivity_stage` does.

### IN-03: `_check_pipeline_version` requires exact equality with "1.1.0"

**File:** `experiments/run_ablation.py:821-832`
**Issue:** `--stage refit` and `--stage freeze` preflight fail with "plan 09-02 is not merged" for any pipeline version other than exactly `1.1.0`, including a legitimate later bump. The error text is also misleading once 09-02 is long merged.
**Fix:** Compare as a version tuple (`>= (1, 1, 0)`) and reword the message to "needs INFERENCE_PIPELINE_VERSION >= 1.1.0".

### IN-04: Unit-plan model ids are built twice from independent prefix logic

**File:** `experiments/run_ablation.py:991` (`unit_plan`) and `447, 456` (`materialise_variant_config`)
**Issue:** `unit_plan` recomputes the `tcga_nsclc_ablation_[sens_]<v>` prefix by string formatting, while the real specs use `cfg["model_id_prefix"]` from `materialise_variant_config`. Nothing asserts the two agree; `--dry-run` could print ids that differ from the ones trained if one side changes.
**Fix:** Factor a single `_model_prefix(variant, scheme)` helper used by both.

### IN-05: Cards of probe-skipped variants (V1, V2, V3, V5) store `site_probe: null` / `scanner_probe: null` with no statement that the probes were not run

**File:** `src/ai/wsi_ai/models/model_card.py:493` (`"bias_checks": copy.deepcopy(dict(bias))`), fed by `experiments/cv_common.py:1250-1258`
**Issue:** The CV report states "The site and scanner probes were not run for this variant", but the model card copies the bias dict verbatim, so a reader of the card sees bare nulls. This is honest but silent; the project's honesty convention is to state absence.
**Fix:** Add a `probes: "skipped"` marker (or a limitation sentence) to the card when `analysis.probes == "skipped"`, and validate its presence when either probe is null.

### IN-06: `verify_inference.py` prints absolute filesystem paths

**File:** `experiments/verify_inference.py:104-112`
**Issue:** `processed_dir`, `inference_dir`, `attention_path` and `result_path` are emitted as absolute paths, while every other Phase 9 CLI reports `relative_to_repo(...)` / `resolved_paths_summary(...)` so outputs stay portable and free of host layout. Slide ids are allowed by the conventions, so this is a consistency issue rather than a leak.
**Fix:** Use `relative_to_repo` (falling back to the bare name when the processed dir is outside the repo) or drop the four path fields.

### IN-07: Prediction view shows only part 0 of a multi-encoder bag's feature cache

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:586-590`
**Issue:** The encoder row was updated to join `encoder_ids`, but the "Feature cache" row still renders `result.feature_cache_id` (part 0) with a single `(cached)` / `(extracted)` flag that means "all parts hit". For V3-V5 results the second cache id and its individual hit state are not visible although the API now returns `feature_cache_ids` and `feature_cache_hits`.
**Fix:** Render one `<code>` per `feature_cache_ids` entry with its `feature_cache_hits[i]` flag when the list has more than one element.

---

_Reviewed: 2026-10-19_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
