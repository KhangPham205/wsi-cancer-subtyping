---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 07
subsystem: evaluation
tags: [bias-checks, site-probe, scanner-probe, confounders, strata, scipy, torch-free]

requires:
  - phase: 05-leakage-safe-evaluation-protocol
    provides: stats.monte_carlo_p_value, uncertainty.wilson_interval, metrics.binary_auroc/balanced_accuracy, CVFold, feature_store
  - phase: 06-tcga-nsclc-cohort
    provides: slides_qc.csv (D-43 columns), first-class LabeledSample.site_id
provides:
  - "wsi_ai.evaluation.bias: load_acquisition_metadata, mean_pooled_features, site_probe, scanner_probe, confounder_baselines, stratified_metrics, private _probe"
  - "JSON shapes for bias/site_probe.json, scanner_probe.json, confounder_baselines.json (flags, per_fold_site_auc_ok), strata.json"
affects: [07-15 analyze_cv, 07-16 model card, 07-17 REPORT.md, phase 16 evaluation]

actuals:
  tokens: 10900
  tasks: 3
  commits: 7

tech-stack:
  added: []
  patterns:
    - "Probe fold preparation (z-score + PCA) is label-independent and computed once; permutations only refit the logistic regression"
    - "Wall-clock projection guard with recorded 5-fold group-stratified fallback"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/bias.py
    - src/ai/tests/test_bias_checks.py
  modified: []

key-decisions:
  - "Missing scanner metadata is its own level 'missing' in the probe, baselines and strata; 'other' only collects present levels with fewer than 2 slides (reversible)"
  - "The permutation null permutes site labels at the patient level (group sizes kept) because site is constant per patient; falls back to slide-level when a group has mixed labels"
  - "site_probe interpretation is the D-24 sentence only when the permutation test shows identifiability (p < 0.05 and balanced accuracy above chance); otherwise a 'not shown' sentence"
  - "Confounder flags are per factor and repeat; the missing level is kept explicit via a missing_level count block, not a separate AUC"

patterns-established:
  - "Counts-only warnings: cross-check mismatches name field counts, never slide ids or patient ids"

requirements-completed: [BAS-03]

coverage:
  - id: D1
    description: "load_acquisition_metadata: site_id from LabeledSample, rest from slides_qc.csv, missing as None plus reason, counts-only mismatch warning"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_acquisition_metadata_from_slides_qc_mismatch_warns"
        status: pass
    human_judgment: false
  - id: D2
    description: "mean_pooled_features reads only the pinned feature cache, torch-free"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_mean_pooled_features_reads_pinned_cache"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_bias_imports_without_torch"
        status: pass
    human_judgment: false
  - id: D3
    description: "Site probe: LOPO z-score, PCA-32, L-BFGS-B multinomial logistic regression, permutation p via monte_carlo_p_value, no scikit-learn"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_site_probe_detects_planted_site_offset"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_site_probe_null_near_chance"
        status: pass
    human_judgment: false
  - id: D4
    description: "Scanner probe with other/missing levels and confounder-only baselines with per-fold site assertion and 0.60 flags"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_scanner_probe_other_and_missing_levels"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_site_confounder_baseline_half_per_fold"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_confounder_baseline_flags_planted_confounder"
        status: pass
    human_judgment: false
  - id: D5
    description: "Stratified OOF metrics with Wilson CIs, AUC only when both classes present"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_stratified_metrics_single_class_undefined_reason"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_stratified_metrics_single_level_stratum"
        status: pass
    human_judgment: false
  - id: D6
    description: "Probe runtime at the real scale (about 150 slides x 1024-d x 200 permutations) fits the 30-minute budget"
    verification: []
    human_judgment: true
    rationale: "Measured only on random synthetic features at the real scale (single fit about 7.6 s, so 200 permutations about 25 min); the real run happens in 07-15 and the guard records any fallback"

duration: 11min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 07: Bias Checks Summary

**Torch-free `wsi_ai.evaluation.bias`: slides_qc-based acquisition metadata, a leave-one-patient-out site/scanner probe (PCA-32 + SciPy L-BFGS-B logistic regression, 200 seeded permutations through `monte_carlo_p_value`), confounder-only baselines with a per-fold site-leak assertion, and Wilson-CI strata.**

## Performance

- **Duration:** 11 min
- **Started:** 2026-10-15T09:35:00Z
- **Completed:** 2026-10-15T09:46:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (both new)

## Accomplishments

- `load_acquisition_metadata` joins `slides_qc.csv` on `slide_id` (the patient column is never read), types `mpp_x` as float and `scan_year` as int, records a reason per missing field (`absent in slides_qc.csv`, `empty in slides_qc.csv`, ...), and cross-checks `mag_class`/`compression` with the label CSV `extra` with a counts-only warning.
- `mean_pooled_features` reads only the pinned `(slide_id, feature_id)` cache through `open_feature_cache` and `load_embeddings`, one slide at a time, float64 means.
- `site_probe` / `scanner_probe` share `_probe`: training z-score, PCA (32, falling back to 24 then 16 on ill-conditioning, `pca_dim` and reason recorded), multinomial L2 logistic regression (lambda = 1/n_train, SciPy L-BFGS-B), top-1, balanced accuracy, chance, majority baseline, permutation p-value (200, seed 1337) from `stats.monte_carlo_p_value`, `method`, `seconds`; no scikit-learn.
- `confounder_baselines` fits Laplace(1/2) per-level LUSC rates on each outer-train, gives unseen levels the outer-train overall rate, reports per-fold and pooled-OOF-per-repeat AUC, flags AUC > 0.60, and raises `ValueError("site baseline is not 0.5 in a site-preserved fold")` when a per-fold site AUC is neither exactly 0.5 nor undefined.
- `stratified_metrics` reports per repeat and level: n, n_correct, accuracy with a Wilson CI, ROC-AUC only when both classes are present (else `None` plus "single class in stratum"), and a `single_level` flag per stratum.

## Task Commits

1. **Task 1 (tracer): metadata, mean pooling, site probe** - `221142e` (feat). Tracer gate: verify re-run in auto mode, passed.
2. **Task 2: scanner probe and confounder baselines** - `74daf7b` (test, RED) then `cd9bb55` (feat, GREEN)
3. **Task 3: stratified metrics** - `303723d` (test, RED) then `8b1d928` (feat, GREEN)

**Plan metadata:** recorded by the docs commits that follow this summary.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/bias.py` - the six public functions plus `_probe` and fold helpers.
- `src/ai/tests/test_bias_checks.py` - 14 tests: the five CONTEXT test names, scanner levels, confounder flag and leak assertion, single-level stratum, determinism and 5-fold fallback, undefined single-level probe, torch/scipy-free import.

## Decisions Made

- Missing scanner/scan_year is a separate `missing` level (Pitfall 9), never merged into `other`; the missing group's class counts are exposed via `missing_level` in the baselines.
- Permutations shuffle site labels across patients (group level), because each patient has one site; this keeps the null valid for repeated slides of one patient.
- The D-24 interpretation sentence is emitted verbatim only when the probe shows identifiability; see Deviations.
- Probe fold preparation (z-score, SVD) is computed once per method and reused by all permutations, so only the logistic regression is refit.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical / honesty] Conditional interpretation text**
- **Found during:** Task 1
- **Issue:** The plan says `interpretation` is the D-24 sentence verbatim. Stating "site is identifiable from features" when the permutation test does not show it would be a false claim in REPORT.md and the model card (honesty prohibition).
- **Fix:** `site_probe` adds `identifiable` (p < 0.05 and balanced accuracy > chance) and sets `interpretation` to the verbatim sentence (constant `SITE_PROBE_INTERPRETATION`) when true, else to a "not shown at the 0.05 level" sentence. 07-15 may print either.
- **Files modified:** src/ai/wsi_ai/evaluation/bias.py
- **Committed in:** 221142e

**2. [Test design] Planted-signal fixture uses 6 dimensions**
- **Found during:** Task 1
- **Issue:** With `write_cache`'s fixed +3 offset on one column of 20% of patches and 16 dimensions, the planted test reached balanced accuracy 0.77 (< 0.8). The spec threshold was kept; the cohort fixture uses `dim=6` so each site's offset is not diluted by noise columns.
- **Files modified:** src/ai/tests/test_bias_checks.py
- **Committed in:** 221142e

---

**Total deviations:** 1 auto-fixed (Rule 2), 1 fixture adjustment
**Impact on plan:** No scope change; the flagged assumptions (empty stratum omitted, fewer than 2 levels gives None plus "fewer than 2 levels", ties resolve to the lower sorted label) are implemented as stated.

## Issues Encountered

- A first draft of the site-leak test was convoluted; it was replaced by an explicit 6-slide fold where sites A and B occur in both outer-train and val.
- One test expectation (stratum AUC 0.5) was hand-computed wrongly and corrected to 1.0 (positives 0.9 and 0.4 outrank the negative 0.2) before the Task 3 commit.

## Probe runtime

- Synthetic planted fixture (48 slides, 6 sites, 6-d features, 50 permutations): the whole `test_bias_checks.py` file (14 tests) runs in a few seconds on CPU.
- Real scale on random features (150 slides, 1024-d, 12 levels, LOPO, PCA-32): preparation 2.8 s, one pass of 150 logistic fits 7.6 s, so 200 permutations projects to about 25 min, just under the 30-minute guard. A 21-run probe took 101 s. Real data (07-15) decides whether the recorded 5-fold fallback triggers.

## Known Stubs

None.

## Threat Flags

None. No new endpoints, file access or schema changes; `slides_qc.csv` is read only through the `slide_id` join and the patient column is not read (T-07-23). Flags above 0.60, the per-fold site assertion and the explicit `missing` level address T-07-24; the 30-minute projection guard addresses T-07-25.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-15 (`analyze_cv.py`) can call all six functions and write the four `bias/*.json` files. Inputs it needs: the dataset, `slides_qc.csv`, a `{slide_id: feature_id}` map from the run's pinned selector, `dataset.patient_key` per slide, the `CVFold` list and the OOF rows from `cv_analysis.load_oof`.
- Flags are reported, not gated: REPORT.md and the model card must print `flags` and `interpretation` as they are.

## Self-Check: PASSED

- `src/ai/wsi_ai/evaluation/bias.py` and `src/ai/tests/test_bias_checks.py` exist; commits `221142e`, `74daf7b`, `cd9bb55`, `303723d`, `8b1d928` exist in `git log`.
- `tests/test_bias_checks.py`: 14 passed; full `src/ai` suite passed (no failures, 1 skip as before); backend hygiene tests passed.
- Acceptance greps: 3 + 2 function definitions found, no `sklearn`, `monte_carlo_p_value` and `wilson_interval` referenced, the five CONTEXT test names counted 5, torch not imported.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
