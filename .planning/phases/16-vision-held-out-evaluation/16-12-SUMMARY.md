---
phase: 16-vision-held-out-evaluation
plan: 12
subsystem: evaluation
tags: [calibration-on-test, strata, descriptive-comparisons, mcnemar, cv-vs-test, shortcut-trigger, card-block, selective-prediction, d-17, d-18, d-19, d-20, d-21, d-33]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "heldout.py part 1 (shared_bootstrap_indices, heldout_metrics, load_predictions; 16-05), wording.descriptive_comparison_wording / held_out_label / R24_CONFOUND_NOTE / check_heldout_text (16-03), model_card.apply_held_out_results and the 1.2 evaluated-block validator (16-10)"
  - phase: 05-evaluation-libraries
    provides: "stats.mcnemar_exact, calibration.apply_temperature and calibration_summary, metrics (binary_auroc, balanced_accuracy, brier_score, nll_from_logits), uncertainty.wilson_interval"
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "bias.stratified_metrics and bias.load_acquisition_metadata output shape"
  - phase: 09-dual-path-fusion-ablation
    provides: "stats/comparisons.json (h2_comparator, H1-H3 confirmatory wording) and stats/table5.json row shape"
provides:
  - "heldout.calibration_on_test(preds, T, *, ece_bins, indices): before/after {brier, nll, ece_em5, ece_ew10} with shared-index CIs and reliability bins, checkpoint T only, never fitted"
  - "heldout.strata_metrics: per-level n, class counts, accuracy + Wilson, Brier, AUC only when both classes are present, labelled descriptive"
  - "heldout.paired_comparison / build_comparisons: paired delta AUC, accuracy and balanced accuracy over the shared indices, exact McNemar, descriptive wording, T-H2 comparator read from Phase 9"
  - "heldout.cv_vs_test: CV AUROC next to the held-out AUROC with their labels and the strict > 0.95 shortcut trigger"
  - "heldout.selective_prediction: per-band coverage and accuracy from the card's own bands, null with 'no bands defined' otherwise"
  - "heldout.held_out_card_block: the 16-10 model-card/1.2 held_out_test block"
affects: [16-17 evaluate_test writer and aggregation, 16-22 report, 16-23 update_model_card, 16-14 backend projection, Phase 18 report]

actuals:
  tokens: 17260
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "New aggregates reuse the 16-05 _summarise percentile rule over the shared index list, so a paired or before/after interval is taken over the same replicates"
    - "Every number or sentence that reaches the card is built from counts (held_out_label) or fixed sentences that pass check_heldout_text; hashes are cut to 12-hex and validated"
    - "Patient identity guard: every new aggregate refuses a row whose patient_key is not a pat_ key, without echoing the value"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/evaluation/heldout.py
    - src/ai/tests/test_heldout_eval.py

key-decisions:
  - "calibration_on_test takes class_names as an optional keyword (default LUAD, LUSC) because the plan signature has no class names and prediction rows may carry probabilities as a mapping; the result's brier/nll/ece_em5/ece_ew10 keys are the card shape {before_t, after_t} so held_out_card_block copies them directly"
  - "cv_vs_test takes n_institutions and test_access_count as required keywords and renders the test label through wording.held_out_label; deployed defaults to true so a caller that forgets it raises the shortcut flag rather than hiding it"
  - "held_out_card_block takes member_id and member_weights_sha256_prefix as keywords (the metrics dict does not carry them), reads the rest from the access record (full or cut hashes, cut to 12-hex) and refuses counts that disagree with the member metrics"
  - "attention_summary contract for 16-23: {member_weights_sha256_prefix, randomisation_median_rho, deletion_d_q10, fold_stability_median_rho as {value, ci95}, caveat}; it is attached only when its prefix equals the member's own"
  - "selective_prediction takes the confidence from calibrated_probabilities when every row has them (as model_confidence does for an inference), else from probabilities, and records confidence_kind; band edges are the card's min values, nothing is searched on the test"
  - "build_comparisons checks that the Phase 9 H<k> row compares the same two variants as the resolved T-H<k> pair and raises otherwise, so a mismatched comparator can never carry another comparison's confirmatory wording"

patterns-established:
  - "A comparison pair with V0 carries the verbatim R-24 note because the text comes from wording.descriptive_comparison_wording, never composed here"

requirements-completed: [EVV-01, EVV-03]

coverage:
  - id: D1
    description: "calibration_on_test applies only the checkpoint temperature (after-T = apply_temperature), reports before/after Brier, NLL and both ECEs with shared-index CIs equal to heldout_metrics for before-T, reliability bins before and after, refuses a changed argmax, and gives after-T null with 'no temperature in checkpoint' when T is missing; a monkeypatched fit function that raises is never reached"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_calibration_applies_checkpoint_temperature_and_never_fits"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_missing_temperature_gives_null_after_with_reason"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_calibration_refuses_a_non_positive_or_non_finite_temperature"
        status: pass
    human_judgment: false
  - id: D2
    description: "strata_metrics reuses bias.stratified_metrics (repeat 0) and adds class counts and Brier per level; a single-class level has AUC null with 'single-class stratum', a one-level stratum is flagged, a one-slide level reports n 1 with Wilson and AUC null; labelled 'descriptive; too small for inference'"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_strata_single_class_auc_undefined_with_reason"
        status: pass
    human_judgment: false
  - id: D3
    description: "paired_comparison gives delta AUC, accuracy and balanced accuracy with paired CIs over the shared indices and exact McNemar {b, c, n_discordant, p_exact} from stats.mcnemar_exact; b=6, c=0 gives 0.03125; identical members give delta 0 with CI [0, 0] and p_exact null with the McNemar reason; different patients are refused"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_mcnemar_exact_six_discordant_one_direction"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_paired_delta_auc_identical_models_is_zero"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_paired_comparison_refuses_different_patients"
        status: pass
    human_judgment: false
  - id: D4
    description: "build_comparisons resolves T-H2's comparator from the Phase 9 h2_comparator (never re-chosen), copies the Phase 9 H1-H3 confirmatory wording verbatim, every V0 pair ends with the R-24 note, every wording is descriptive or undefined, and no output text contains better, worse, outperform, no difference or equivalent; an unresolvable or inconsistent comparator is refused"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_descriptive_wording_never_claims_better"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_build_comparisons_refuses_unresolvable_or_inconsistent_comparators"
        status: pass
    human_judgment: false
  - id: D5
    description: "cv_vs_test reports the Phase 9 CV AUROC (mean, SD, corrected CI, pooled OOF) next to the held-out AUROC with MODEL_SELECTION_LABEL verbatim and wording.held_out_label, delta_cv_minus_test, and sets shortcut_review_required only when the deployed held-out ROC-AUC is strictly above 0.95 (0.95 false, 0.951 true)"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_cv_vs_test_labels_and_shortcut_trigger"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_cv_vs_test_undefined_test_auc_gives_null_delta_with_reason"
        status: pass
    human_judgment: false
  - id: D6
    description: "selective_prediction is null with 'no bands defined' when the card has no usable confidence bands and otherwise reports per-band coverage and accuracy with Wilson at the card's own thresholds, choosing none on the test"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_selective_prediction_null_without_bands"
        status: pass
    human_judgment: false
  - id: D7
    description: "held_out_card_block builds the 16-10 block (label from wording, 12-hex prefixes, checked sentences, attention checks only for the member's own weights, counts cross-checked) that apply_held_out_results applies and validate_model_card accepts, and refuses inconsistent counts, hashes, run id and banned note text"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_held_out_card_block_validates_with_model_card_1_2"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_held_out_card_block_refuses_inconsistent_inputs"
        status: pass
    human_judgment: false
  - id: D8
    description: "Metrics, calibration, strata and comparison JSON built from TCGA-Z fixture patients carry pat_ keys only: scan_run_dir finds nothing, no barcode substring appears, and a barcode used as a patient key is refused by every new aggregate without being echoed"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_eval.py#test_outputs_carry_patient_key_never_barcode_or_path"
        status: pass
    human_judgment: false

duration: 17min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 12: Held-out aggregation part 2 Summary

**`heldout.py` part 2: calibration on the test with the checkpoint's own temperature (no fitting path), descriptive strata and paired comparisons with exact McNemar, CV versus test with the strict 0.95 shortcut trigger, conditional selective prediction, and the model-card/1.2 held-out block that validates under `validate_model_card`**

## Performance

- **Duration:** 17 min (about 11 min of work plus the full `src/ai` suite run of 5 min 42 s). The start time was not recorded, so the figure is counted from the previous plan's closing commit (19:27Z).
- **Completed:** 2026-10-20T19:46Z
- **Tasks:** 3 (a tracer and two TDD tasks)
- **Files modified:** 2 (`src/ai/wsi_ai/evaluation/heldout.py`, `src/ai/tests/test_heldout_eval.py`)

## Accomplishments

- **Calibration on the test (D-17, T-16-33).** `calibration_on_test` scores `softmax(logits)` before and `calibration.apply_temperature(logits, T)` after, with `T` read from the checkpoint. A monkeypatched `calibration.fit_temperature` that raises is never reached, `heldout.py` has no fitting import, and the before-T values and CIs equal `heldout_metrics` on the same indices (tested to 1e-12). A missing `T` gives after-T null with "no temperature in checkpoint". It also carries the text "Brier is the headline; ECE at n≈30 is noisy and biased upward".
- **Strata and paired comparisons (D-19, D-20, T-16-34).** Strata delegate accuracy, Wilson and AUC to `bias.stratified_metrics` and add class counts and Brier. Paired deltas use the same shared indices for both members and McNemar comes from `stats.mcnemar_exact` (b=6, c=0 gives 0.03125). Wording is `wording.descriptive_comparison_wording` only.
- **T-H2 comparator (T-16-36).** `build_comparisons` reads the comparator from the Phase 9 `h2_comparator.variant`, copies the Phase 9 H1-H3 wording verbatim after checking the row compares the same two variants, and a V0 pair ends with the R-24 note.
- **CV versus test and the shortcut trigger (D-21).** CV numbers are copied from the table5 row, never recomputed. The flag fires only for the deployed member and only above 0.95 strictly.
- **Selective prediction and the card block (D-18, D-33).** `selective_prediction` returns null with "no bands defined" unless the card has bands, and uses only the card's own thresholds. `held_out_card_block` builds exactly the 16-10 field list; the block applies to a saved dual-path V4 card, validates with `validate_model_card` and loads through `load_model_card`.
- **Pseudonymity (T-16-35, R-27).** Every new aggregate refuses a row whose `patient_key` is not a `pat_` key. Outputs written from `TCGA-Z` fixture patients scan clean and hold no barcode.

## Task Commits

1. **Task 1: Calibration on the test, checkpoint temperature only (tracer)** - `f28c4ba` (feat). The tracer verify (`-k "calibration or temperature"`) was re-run after the commit: 7 passed, so expansion went ahead.
2. **Task 2: Strata, descriptive paired comparisons, CV versus test (TDD)**
   - RED: `ebf639d` (test) - 8 new tests failed with `AttributeError` on the missing functions
   - GREEN: `83a35d6` (feat) - 26 passed in the file
3. **Task 3: Selective prediction, the card block, the pseudonymity check (TDD)**
   - RED: `93db5b4` (test) - 3 of 4 new tests failed with `AttributeError`; the pseudonymity test already passed (see TDD Gate Compliance)
   - GREEN: `10455a9` (feat) - 30 passed in the file, 117 with `test_model_card.py`

No refactor commit was needed.

**Plan metadata:** the docs commit that carries this file (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/heldout.py` - part 2: `calibration_on_test`, `strata_metrics`, `paired_comparison`, `build_comparisons`, `cv_vs_test`, `selective_prediction`, `held_out_card_block` and their constants; still torch-free (tested)
- `src/ai/tests/test_heldout_eval.py` - 18 new tests (30 in the file)

## Interface notes for downstream plans (16-17, 16-22, 16-23)

- `calibration_on_test(preds, temperature, *, ece_bins, indices, class_names=("LUAD","LUSC"))` returns `{n_patients, n_slides, temperature, ece_bins, argmax_unchanged, headline_note, calibration_note, brier|nll|ece_em5|ece_ew10: {before_t, after_t}, reliability: {ece_em5|ece_ew10: {before_t: [bins], after_t: [bins] | None}}}`. Each leaf is `{value, ci95, ci_method, n_patients, n_slides, undefined_resamples, reason}`.
- `strata_metrics(preds, metadata, *, strata, class_names, positive_class)` returns `{label, n_slides, class_names, positive_class, strata: {<stratum>: {single_level, n_levels, levels: {<level>: {n, n_correct, class_counts, accuracy, accuracy_wilson95, brier, roc_auc, roc_auc_reason}}}}}`.
- `paired_comparison(preds_a, preds_b, *, indices, a, b)` returns `{a, b, n_patients, metric, delta_auc, delta_accuracy, delta_balanced_accuracy, mcnemar: {b, c, n_discordant, p_exact, reason, test}, min_discordant_one_direction_for_p05, multiplicity, wording: {code, text}}`; the delta entries carry a paired CI (`ci_method` starts with "paired").
- `build_comparisons(predictions_by_variant, plan_pairs, phase9_comparisons, *, indices)` takes the plan's `comparisons.pairs` list and the parsed Phase 9 `stats/comparisons.json`, and returns `{family, multiplicity, tests, h2_comparator: {variant, source, rule}, pairs: [{id, ...paired_comparison, cv_confirmatory_wording}]}`.
- `cv_vs_test(cv_summary_variant, test_metrics_variant, *, n_institutions, test_access_count, deployed=True)` takes the variant's row of `table5.json` and the `heldout_metrics` result; 16-17 must pass `deployed=False` for every member but the deployed one.
- `selective_prediction(card_bands, preds)` returns `{bands: None, reason: "no bands defined"}` or `{bands: [...], reason: None, n, n_below_lowest_band, confidence_kind, ...}`.
- `held_out_card_block(member_metrics, calibration, attention_summary, access, n, *, member_id, member_weights_sha256_prefix, shortcut_review_note=None)`: `access` needs `test_access_count`, `rerun_count`, `evaluated_at`, `test_run_id`, `subject_sha256` and `lock_file_sha256_after` (full or already cut); `n` needs `n_patients`, `n_slides`, `n_institutions`, `class_counts`. The attention summary shape is in key-decisions.

## Decisions Made

See `key-decisions` in the frontmatter. In short: optional `class_names` keyword, `deployed` defaulting to true for the shortcut flag, explicit member keywords on the card block, the attention summary contract, calibrated-else-raw confidence for bands, and a hard check that the Phase 9 row matches the resolved pair.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Pseudonymous patient-key guard on every new aggregate**
- **Found during:** Task 2 (writing `strata_metrics` and `paired_comparison`)
- **Issue:** the plan's threat T-16-35 mitigation was a scan test only; an input row carrying a barcode as `patient_key` would pass through unchecked.
- **Fix:** `_require_pseudonymous` refuses a `patient_key` that does not start with `pat_` (message never echoes the value); used by `calibration_on_test`, `strata_metrics`, `paired_comparison` and `selective_prediction`. `test_outputs_carry_patient_key_never_barcode_or_path` covers the refusal.
- **Files modified:** `src/ai/wsi_ai/evaluation/heldout.py`
- **Verification:** the pseudonymity test and the whole file pass; the 16-05 functions (`heldout_metrics`, `aux_metrics`) are unchanged.
- **Committed in:** `83a35d6`

**2. [Rule 3 - Blocking] Signatures needed extra keywords the plan text omits**
- **Found during:** Tasks 1-3
- **Issue:** the plan's signatures give no class names (probabilities may be a mapping keyed by class), no way to render the test label from counts in `cv_vs_test`, no member identity for the card block and no clock for `evaluated_at`.
- **Fix:** optional `class_names` and `positive_class`; required keywords `n_institutions` and `test_access_count` on `cv_vs_test`; keywords `member_id`, `member_weights_sha256_prefix` and `shortcut_review_note` on `held_out_card_block`; the access record carries `evaluated_at` (no clock inside the module). Documented above for 16-17 and 16-23.
- **Files modified:** `src/ai/wsi_ai/evaluation/heldout.py`
- **Verification:** all 30 tests in the file.
- **Committed in:** `f28c4ba`, `83a35d6`, `10455a9`

**3. [Rule 1 - Bug] A first draft of the strata test expected the wrong AUC**
- **Found during:** Task 2 RED (before the RED commit)
- **Issue:** I wrote 0.5 for a level whose two positives both rank above its one negative; the hand value is 1.0.
- **Fix:** corrected the expected value and added the matching accuracy assertion before committing RED.
- **Files modified:** `src/ai/tests/test_heldout_eval.py`
- **Committed in:** `ebf639d`

---

**Total deviations:** 3 (1 missing critical, 1 blocking interface completion, 1 test bug fixed before commit)
**Impact on plan:** no scope creep; only the two declared files changed, and no existing function's behaviour changed.

## TDD Gate Compliance

Tasks 2 and 3 followed RED then GREEN (`ebf639d` then `83a35d6`; `93db5b4` then `10455a9`). In Task 3's RED commit, `test_outputs_carry_patient_key_never_barcode_or_path` passed on arrival, which the fail-fast rule asks to investigate: the functions it exercises (metrics, calibration, strata, comparisons and the `pat_` guard) already existed from Tasks 1 and 2, so the test pins them rather than driving new code. The other three Task 3 tests failed on the missing `selective_prediction` and `held_out_card_block`. Task 1 is a tracer and was committed as one `feat` commit.

## Verification

- Plan verification `pytest tests/test_heldout_eval.py tests/test_model_card.py`: 117 passed (30 in `test_heldout_eval.py`, 87 in `test_model_card.py`).
- Acceptance greps: `def calibration_on_test` 1, `def held_out_card_block` 1, `no bands defined` 1, `min_discordant_one_direction_for_p05` 1, `mcnemar_exact(` 1, the fit-function grep (`import .*fit_temperature|fit_temperature\(`) 0.
- `ruff check` on both files, run from `src/ai`: clean. (Run from the repo root it reports an import-order finding on the test file that already existed before this plan; it comes from first-party detection, not from the code.)
- Full `src/ai` suite, own run (`16-12-ai-suite.txt` in the session scratchpad): 4590 selected (7 deselected), 124 failed + 94 errors = 218 failed or errored, 1 skipped (`test_filelock.py:133`), 4466 passed. The failing set is exactly the known one: every FAILED or ERROR test is in a `test_knowledge_*` file or is one of the 3 `test_retrieval_linking` errors (the missing `[rag-build]` extra); none in a heldout, model-card or Phase 16 file. 16-10's 4448 passed plus this plan's 18 new tests equals 4466.
- Backend and experiments suites were not run: this plan touches no backend or `experiments/` file.
- Real held-out test untouched: `data/eval_locks/` still does not exist; no file under `data/` was read or written; everything here is synthetic (the `TCGA-Z` fixtures and toy worlds).

## Issues Encountered

None.

## Known Stubs

None.

## Threat Flags

None. The plan's four threats are covered (T-16-33: no fitting path and a raising monkeypatch in the test; T-16-34: descriptive wording only, McNemar and paired CIs, small-n note; T-16-35: `patient_key` guard and scan test; T-16-36: comparator read from Phase 9 and cross-checked). `heldout.py` now imports `wsi_ai.models.model_card` for `HELD_OUT_RUN_ID_PATTERN` (so the run-id pattern is not retyped); that module is torch-free and `test_heldout_module_is_torch_free` still passes.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 16-13 and 16-14 (the rest of wave 3) do not depend on this file. 16-17 can now assemble `calibration.json`, `strata.json`, `comparisons.json`, `cv_vs_test.json` and the `selective_prediction` entry from these functions, and 16-23 can build the card block from `held_out_card_block`.
- No blockers.

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/evaluation/heldout.py`, `src/ai/tests/test_heldout_eval.py`
- FOUND commits: `f28c4ba`, `ebf639d`, `83a35d6`, `93db5b4`, `10455a9`
- All task acceptance criteria and the plan verification re-run green (117 passed); the full-suite failing set equals the known 218.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*
