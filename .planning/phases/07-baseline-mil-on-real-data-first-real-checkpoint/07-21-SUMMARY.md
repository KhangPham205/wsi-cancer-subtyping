---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 21
subsystem: real-data-cv
tags: [real-data, pilot-g, amendment-v2, v0-cv, calibration, bias, xr-01, main-checkout]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-02 approved pilot G and the frozen split / protocol v1, 07-17 run_cv.py --pilot-g / --record-pilot-g / in-process analysis, 07-13 CV runner, 07-15 analyze_cv"
provides:
  - "Committed protocol v2 (shared_hparams.learning_rate 1e-4, one amendment) and experiments/configs/tcga_nsclc_shared_hparams.yaml (shared-hparams/1.0), commit 0c0033c"
  - "Git-ignored pilot run 20261015-1902_pilot_g_v0_1d848a6d (pilot_g.json, lr-selection pilot) and CV run 20261015-2325_cv_v0_1d848a6d with every D-17 file"
  - "V0 model-selection CV estimate with corrected CI, temperature T, bias probes, strata and a reproducibility check (max abs delta 0.0)"
affects: [07-22 real-data checkpoint, 07-18 refit_model (T and summary), phase-09 run_ablation (shared lr)]

actuals:
  tokens: 9000
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "pre-registration chain: pilot G -> record-pilot-g (check_amendment == []) -> user-approved single commit of both files -> git-clean CV preflight -> CV run"

key-files:
  created:
    - experiments/configs/tcga_nsclc_shared_hparams.yaml
  modified:
    - experiments/configs/eval_protocol.yaml

key-decisions:
  - "Shared learning rate for V0 and Phase 9 is 1e-4, chosen by the pre-registered rule (tie within 0.005 -> lower lr); no re-run, no change"
  - "No protocol_version 3 needed: all 15 CV units completed with no divergence and no undefined metric"

requirements-completed: [BAS-02, BAS-03]

duration: ~1h 35min for the resumed stage (pilot-G stage was a separate earlier session)
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 21: Real pilot G, amendment v2 and the real V0 5x3 CV Summary

**The pre-registered rule chose lr 1e-4 (tie break), protocol v2 plus the shared-hparams file were committed with the user's approval, and the real V0 site-preserved 5x3 CV (15 units, 120 development slides) completed with ROC-AUC 0.739 (corrected 95 % CI 0.624 to 0.855), a calibration, bias and strata analysis, and the held-out test set accessed 0 times.**

All CV numbers below are copied from `cv/summary.json`, `REPORT.md`, `calibration/*.json`, `bias/*.json` and `cv/reproducibility.json` of run `20261015-2325_cv_v0_1d848a6d`. Label for every CV number: **model-selection estimate (site-preserved 5x3 CV on the development set)**. It is not a held-out result and not a statement about diagnosis. Counts and 12-hex prefixes only; no slide ids, barcodes or paths.

## Task 1 (tracer): real pilot G, amendment v2 drafted - record from the earlier stage

Label for this section: **lr-selection pilot (repeat 0) - not a performance estimate** (D-18).

- **Run id:** `20261015-1902_pilot_g_v0_1d848a6d` (git-ignored `experiments/runs/`), kind `pilot_g_v0`, honesty `TRAINED-ON-REAL`, status `completed`, `test_ids_absent: true`, test access count 0.
- **Preflight (`--preflight --pilot-g`):** exit 0, 10 PASS lines (split pin, protocol v1 sha prefix `c28c1686ec1e`, test_lock key `test_set_sha256` prefix `809bb4c70f2f` access_count 0, gpu_holder none, all 120 development slides resolve at their pinned extraction).
- **Run:** `--pilot-g` started 2026-10-15T19:02:44Z, finished before 2026-10-15T19:35:03Z (about 32 min wall clock, 10 units, one GPU lease). n_units 10, n_completed 10, n_failed 0, n_diverged 0, status `selected`.
- **Fold ROC-AUC per learning rate (V0, repeat 0, folds 0-4):**

| lr | fold AUCs (folds 0..4) | mean | n_undefined |
|----|------------------------|------|-------------|
| 1e-4 | 0.7292, 0.6250, 0.7778, 0.8542, 0.6528 | 0.72778 | 0 |
| 5e-4 | 0.7431, 0.6528, 0.7639, 0.8542, 0.6389 | 0.73056 | 0 |

- **Pre-registered rule applied by `protocol.select_learning_rate`:** higher mean fold ROC-AUC; |delta| <= tie_tolerance_auc (0.005) -> lower lr. delta = 0.002778, **tie = true**, **chosen_lr = 1e-4** (5e-4 was nominally higher by 0.0028).
- **Epoch timing (s/epoch):** lr 1e-4 median 3.713, p90 3.875; lr 5e-4 median 3.675, p90 3.841.
- **load_share:** 1e-4 = 0.6903, 5e-4 = 0.6935 (> 0.5: HDF5 re-reads dominate epoch time; CONTEXT Discretion options noted, no cache format changed, nothing changed for the CV).
- **Projection (pilot basis):** V0 CV 0.715 h, refit 0.060 h, Phase 9 9.009 h.
- **Amendment v2:** `run_cv.py --record-pilot-g` exit 0, `check_amendment == []`, equal learning rates, v2 sha256 prefix `ce45108841ca`, shared-hparams sha256 prefix `7bdecfde18c5`. Semantic v1 -> v2 diff: `protocol_version` 1 -> 2; `shared_hparams.learning_rate` null -> 0.0001; `shared_hparams.pilot_run_id` and `pilot_summary_sha256` filled; one `amendments` entry (from_version 1, from_sha256 prefix `c28c1686ec1e`, changed_keys `[shared_hparams]`, cv_split_sha256 prefix `f3f3b5dd45e0`, test_set_sha256 prefix `809bb4c70f2f`). No other key changed.

## Task 2: checkpoint decision (blocking-human)

User reply, recorded verbatim: "approve-executor-commits"

## Task 3: v2 commit, real V0 CV, exit items

- **Commit:** `0c0033c` "pre-register(07): amendment v2 - pilot-G learning rate + shared hparams (approved at 07-21)", containing exactly `experiments/configs/eval_protocol.yaml` and `experiments/configs/tcga_nsclc_shared_hparams.yaml`. After it `git status --porcelain experiments/configs/` was empty and both files were tracked.
- **CV-mode `--preflight`:** exit 0, all 10 lines PASS (cv.split_sha256 pin, protocol v2 sha prefix `ce45108841ca`, test_lock `test_set_sha256` prefix `809bb4c70f2f` access_count 0, gpu_holder none, 120 features resolve, qc_csv acquisition columns present).
- **CV run:** `python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml`, run id **`20261015-2325_cv_v0_1d848a6d`** (needed by 07-22). Started 2026-10-15T23:25:55Z; the 15 units finished 23:50:05Z (GPU lease hold 1448.7 s, about 24.1 min, vs the pilot's 0.715 h projection; epoch seconds median 2.156, p90 2.239 with a warm page cache); the in-process analysis (10000 bootstrap draws, 200-permutation probes) finished about 00:40Z. Final JSON: n_units 15, n_completed 15, n_resumed_skipped 0, n_failed 0, test_ids_absent true; reproducibility `max_abs_delta` 0.0, `flagged` false; analysis wrote REPORT.md, 4 bias JSONs, 2 calibration JSONs and cv/summary.json. No unit diverged; no metric undefined.
- **Cohort in the run:** 120 patients = 120 slides (LUAD 60, LUSC 60), 23 institutions, 15 of 15 units stopped early.

### Headline (model-selection estimate, mean over 15 units; corrected repeated-CV t interval, test/train ratio 0.250, correction factor 0.317; resampling unit = the CV unit)

| Metric | Mean | SD | Corrected 95 % CI | Repeat means (0, 1, 2) |
|---|---|---|---|---|
| ROC-AUC | 0.739 | 0.096 | [0.624, 0.855] | 0.728, 0.706, 0.785 |
| Balanced accuracy | 0.656 | 0.091 | [0.546, 0.766] | 0.667, 0.608, 0.692 |
| Accuracy | 0.656 | 0.091 | [0.546, 0.766] | 0.667, 0.608, 0.692 |
| Macro-F1 | 0.633 | 0.121 | [0.486, 0.779] | 0.663, 0.553, 0.682 |
| Brier (headline calibration number) | 0.214 | 0.036 | [0.171, 0.258] | 0.211, 0.233, 0.198 |

SD of the repeat means (ROC-AUC) 0.041. The 15 unit ROC-AUCs range from 0.5625 to 0.8542. The learning rate was chosen on V0 repeat 0, so that repeat's score is slightly optimistic (stated in REPORT.md).

- **Pooled OOF per repeat (patient-cluster percentile bootstrap, B = 10000, seed 1337, 0 undefined resamples):** ROC-AUC rep_0 0.737 [0.646, 0.824], rep_1 0.649 [0.549, 0.744], rep_2 0.763 [0.674, 0.845]; balanced accuracy 0.667, 0.608, 0.692; Brier 0.211, 0.233, 0.198. 360 OOF rows (120 x 3) carry `patient_key`, no `patient_id`.
- **Calibration (temperature scaling):** T = 1.205 (log T 0.186), `at_bound` false (bounds -3..3; 0 of 15 cross-fit fits at the bound); T per repeat 1.186, 0.981, 1.286. Before (T = 1) vs after, cross-fitted: Brier 0.214 -> 0.218, ECE (5 equal-mass bins) 0.036 -> 0.042, ECE (10 equal-width bins) 0.018 -> 0.043, NLL 0.622 -> 0.631. In-sample for T: Brier 0.214, ECE 0.036 / 0.034, NLL 0.619. So the cross-fitted temperature did not improve Brier, ECE or NLL on this development data; T stays an approximation when transferred to the refit model.
- **Bias probes (200 permutations):** site probe 23 levels, balanced accuracy 0.351 vs chance 0.043 (majority baseline 0.067), p = 0.005, method 5-fold group-stratified CV (leave-one-patient-out projected over the 30 min limit), PCA 32. Scanner probe 11 levels, balanced accuracy 0.329 vs chance 0.091 (majority baseline 0.550), p = 0.005, method leave-one-patient-out. Site and scanner are both identifiable from the features; the site-preserved folds and within-site class balance mean this does not by itself inflate the LUAD/LUSC estimate.
- **Confounder-only baselines (pooled OOF ROC-AUC, repeats 0/1/2):** scanner_id 0.469/0.517/0.526, mag_class 0.500 x3, compression 0.425/0.490/0.448, scan_year 0.466/0.472/0.510, site_id 0.500 x3. Per-fold site-only AUC is exactly 0.5 or undefined in every fold. Confounder flags: none (no factor above 0.60).
- **Reproducibility (repeat 0 at lr 1e-4 vs the pilot's chosen-lr arm):** the five fold AUCs match exactly, max |delta| = 0.0, flag threshold 0.02, not flagged.
- **Shortcut-review trigger (mean CV ROC-AUC > 0.95):** not fired (mean 0.739; upper corrected CI bound 0.855). REPORT.md has no shortcut-review section, so the 07-22 checkpoint needs no shortcut note.
- **Held-out test set:** access count 0 before and after (`run_manifest.json` test_access_count 0, test_lock access_count_after 0, `test_set_sha256` equals `cv_split_v1.json` test.slide_ids_sha256, prefix `809bb4c70f2f`), `test_ids_absent` true. No copy of `cv_split_v1.json` in the run dir.
- **Manifest:** honesty TRAINED-ON-REAL, kind cv_v0, learning_rate 0.0001, inputs shas for split (prefix `f3f3b5dd45e0`), cohort extractions, protocol v2 (`ce45108841ca`), training defaults, shared hparams (`7bdecfde18c5`); git commit `0c0033c`, dirty true only because of the orchestrator-owned `.planning/config.json` and `.planning/milestone.lock` and this untracked SUMMARY.

### Observations that need reading, not explaining away

- The mean ROC-AUC 0.739 is below the REPORT.md context range of 0.85-0.93 for this kind of baseline (literature estimate, context only, not a target); the corrected CI [0.624, 0.855] reaches only the bottom of that range. Repeat 1 is the weakest (pooled OOF ROC-AUC 0.649). Nothing is concluded here about why; 07-22 and the user decide how to read it.
- One unit (fold 0, repeat 1) stopped with best epoch 1 (it still scored ROC-AUC 0.715); best epochs over the 15 units: minimum 1, median 39, maximum 73.
- In the REPORT.md pooled-OOF table the rep_0 point estimate of ECE (5 equal-mass bins) 0.027 lies outside its bootstrap interval [0.039, 0.156]; the bootstrap ECE interval is biased upward at n = 120 and the pooled ECE is not the same quantity as the per-unit headline ECE mean (0.159). Reported as generated; the headline calibration number is Brier.
- Intervals are wide (corrected CI half-width about 0.115 on ROC-AUC) because 120 slides and 23 institutions leave about 24 test slides per fold.

## BAS-02 / BAS-03 exit checks (verify block, all passed)

`cv ok experiments/runs/20261015-2325_cv_v0_1d848a6d`: honesty TRAINED-ON-REAL, test_access_count 0, test_ids_absent true, test_lock sha equals the split's held-out sha with access_count_after 0; all D-17 files exist (cv/oof_predictions.jsonl with 360 rows, cv/summary.json, cv/reproducibility.json, calibration/{temperature,oof_reliability}.json, bias/{site_probe,scanner_probe,confounder_baselines,strata}.json, REPORT.md); 15 fold_*_rep_*/report.json; no cv_split_v1.json copy; REPORT.md contains "model-selection estimate" and "Held-out test accessed 0 times". Task 1 verify block (`v2 ok`) passed in the earlier stage.

## Task Commits

1. **Task 1 (tracer): real pilot G, v2 drafted** - no commit by design (working-tree changes for the user decision)
2. **Task 2: user decision** - n/a (reply "approve-executor-commits")
3. **Task 3: protocol v2 + shared hparams** - `0c0033c` (pre-register); the CV run dir is git-ignored

**Plan metadata:** the docs commit that carries this SUMMARY, STATE.md, ROADMAP.md and REQUIREMENTS.md.

## Files Created/Modified

- `experiments/configs/eval_protocol.yaml` - protocol v2 (learning_rate 1e-4, pilot provenance, one amendment)
- `experiments/configs/tcga_nsclc_shared_hparams.yaml` - shared-hparams/1.0 for the refit and Phase 9
- Git-ignored: `experiments/runs/20261015-1902_pilot_g_v0_1d848a6d/`, `experiments/runs/20261015-2325_cv_v0_1d848a6d/`

## Decisions Made

- lr 1e-4 is the shared learning rate (pre-registered rule, tie within 0.005 chooses the lower lr).
- No protocol_version 3 and no change of split, protocol or hyperparameters were needed or made.

## Deviations from Plan

None - plan executed exactly as written. (Both test suites were run after the GPU run finished, not during it.)

## Issues Encountered

- The in-process analysis took about 50 min after the 24 min of training (CPU-bound permutation probes; the site probe fell back to 5-fold group-stratified CV by its own 30 min projection guard, as designed). No impact.
- The earlier stage's first polling command used the default 120 s tool timeout; it did not affect the detached pilot run.

## Verification (after the run, GPU idle)

- `cd experiments && ../src/backend/.venv/bin/python -m pytest -q -o pythonpath=../src/ai tests`: 390 passed.
- `cd src/ai && ../backend/.venv/bin/python -m pytest`: 1357 passed, 1 skipped (Linux /proc test).
- No background process left running; `git status` shows only the orchestrator-owned `.planning/config.json` and `.planning/milestone.lock` as modified.

## Known Stubs

None.

## Threat Flags

None. T-07-74 mitigated (record-pilot-g, check_amendment == [], user-approved single commit, git-clean preflight), T-07-75 (lock count 0 before and after, test_ids_absent true, key equality checked), T-07-76 (label and "accessed 0 times" asserted), T-07-77 (user approval, one lease per invocation).

## Next Phase Readiness

- 07-22 can use run id `20261015-2325_cv_v0_1d848a6d` (T = 1.205, shared lr 1e-4, protocol v2 sha prefix `ce45108841ca`); no shortcut-review note is required.
- The mean ROC-AUC below the literature context range should be shown to the user at the 07-22 checkpoint.

## Self-Check: PASSED

Commit `0c0033c` exists with both v2 files; the CV run dir and its D-17 files exist; the verify block printed `cv ok`; both suites are green.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
