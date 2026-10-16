---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
verified: 2026-10-16T00:00:00Z
status: gaps_found
score: 2/3 must-haves verified
behavior_unverified: 0
overrides_applied: 0
gaps:
  - truth: "SC3 / phase goal: the registered V0 checkpoint (contract 1.1 with calibration) shows a real prediction in the AnalysisPanel for a TCGA slide; its model card says 'held-out test: not yet evaluated'"
    status: failed
    reason: "Nothing is registered. data/models/checkpoints does not exist, no model_card.json was written, the skip-guarded real backend test never ran against a V0, and the app check (07-22 Task 3) was never started. The one real refit (07-22) early-stopped on the initial loss plateau (best epoch 2, inner-val ROC-AUC 0.531, inner-val NLL 0.694 vs chance ln 2 = 0.693, 17 of 18 inner-val slides predicted LUAD). That checkpoint is essentially untrained and was deliberately not registered (user: 'Stop, plan the fix')."
    artifacts:
      - path: "data/models/checkpoints"
        issue: "Directory missing; no registered V0, no model_card.json"
      - path: "experiments/runs/20261016-1203_refit_v0_1d848a6d"
        issue: "Refit run exists (report.json, run_manifest.json, checkpoint/) but its manifest says status 'completed' and test_ids_absent true for an untrained model, so register_model.py would accept it as it stands (no chance-level or plateau gate)"
      - path: "src/backend/tests/test_phase7_real_tcga.py"
        issue: "Skip-guarded real V0 prediction test is skipped (prerequisite: registered V0 absent); never executed green"
      - path: "src/ai/wsi_ai/training/trainer.py"
        issue: "WR-04: strict 'value < best' selection with patience 5 and no min_delta/min_epochs lets loss noise on the plateau pick the best epoch and stop at epoch 7"
    missing:
      - "GAP-1 (decision): choose the refit rule (fixed epoch count such as the CV-median best epoch, a minimum epoch count / min_delta, or a larger refit patience), record it as eval protocol_version 3 plus a DECISIONS entry (changes training_defaults_sha256 if the trainer rule changes), commit it, then re-run refit_model.py"
      - "GAP-2 (guard): make run_refit/register_model refuse a checkpoint whose selected epoch is at chance (val_macro_auroc None or <= 0.5, or best val loss within tolerance of ln K); fixes the 'completed' manifest on an uninformative refit"
      - "GAP-3 (CR-01): decide the test-lock outcome before writing a completed refit/CV manifest, refuse registration when a run records test_access_count != 0, and require test_access_count == 0 for held_out_test.status 'not_yet_evaluated' in model_card validation"
      - "GAP-4 (registration quality, one-way action): carry at_bound / n_fits_at_bound / per_repeat_t into the checkpoint calibration block and refuse or flag at-bound T (WR-02); bind refit config to the CV run config and honour cfg model_version (WR-05); derive card architecture/variant from the contract instead of constants (WR-06); AnalysisPanel crash/no-card handling and display rule (WR-07, WR-08) before the first public registration"
      - "GAP-5 (plan 07-22 remainder): run register_model.py on the corrected refit, run test_real_v0_prediction_on_dev_slide to a green pass, restart the app and check the V0 prediction on a development slide visually, confirm the card shows 'Held-out test: not yet evaluated' with count 0"
      - "GAP-6 (plan 07-23, blocked): docs/phase7-report.md (Vietnamese), TODO.md/AGENTS.md counts, REQUIREMENTS.md closure of BAS-01..04 at evidenced levels, research SUMMARY key numbers; phase exit checks"
deferred: []
human_verification: []
---

# Phase 7: Baseline MIL on real data (first real checkpoint) Verification Report

**Phase Goal:** The existing resnet50_trunc + gated ABMIL pipeline is trained and evaluated on the real cohort under the pre-registered site-preserved CV protocol. The model is calibrated, bias-checked, refit and registered, so the app shows a genuine prediction for a TCGA slide. This clears the v0.3 blocker.
**Verified:** 2026-10-16
**Status:** gaps_found
**Re-verification:** No, initial verification (no prior VERIFICATION.md existed)

All real numbers below were read from the git-ignored run directories and committed files. Counts and 12-hex prefixes only; no slide id, barcode, UUID, name or absolute path is recorded. Held-out data was not opened and the test lock was not touched. The CV numbers are a model-selection estimate (site-preserved 5x3 CV on the 120 development slides), not a held-out result.

## Verdict in one paragraph

The CV half of the goal is genuinely achieved and evidenced: all 150 cohort slides are prepared, the 10-slide pilot is committed, and a real site-preserved 5x3 CV with OOF predictions, corrected CIs, pooled temperature, site/scanner probes and strata exists with the held-out set untouched. The second half is not achieved: the model is not refit-and-registered, no model card exists, the app has never shown a real V0 prediction, and the one real refit produced an essentially untrained checkpoint. The phase goal ("clears the v0.3 blocker") is therefore NOT met. 07-22 is halted and 07-23 has not run. BAS-04 stays open; BAS-01..03 are evidenced.

## Goal Achievement

### Observable Truths (ROADMAP success criteria are the contract)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | SC1: Every cohort slide has a Phase 2 manifest and a resnet feature cache; a 10-slide pilot report gives measured patches/slide, read-wait share and throughput | VERIFIED | `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`: 150 slides, status counter `ok` = 150, `failed` 0, encoder `resnet50_trunc_imagenet`, REAL-VERIFIED manifest, 7656.9 s. On disk, 150 of 150 report slides have a `patch_manifest.json` + `patches.h5` and a `feature_manifest.json` + `features.h5` under `data/processed/` (0 slides without an h5). Pinned registry `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` (+ `.sha256`, 150 slides). Committed `experiments/benchmarks/tcga_resnet_pilot.json` (REAL-VERIFIED): patches/slide median 6643 / mean 8712.3 / p90 14054; read_wait_share median 0.681 / max 0.870; patches/s median 171.74 / min 69.11; projected cohort 1.39 h; num_workers trial adopted 4. |
| 2 | SC2: `experiments/runs/<run>/` has site-preserved 5x3 CV results for V0: per-fold reports, OOF predictions, CIs, calibration before/after temperature scaling, a site probe and scanner/magnification strata, with `run_manifest.json` | VERIFIED | Run `20261015-2325_cv_v0_1d848a6d`: 15 `cv/fold_*_rep_*/report.json`; `cv/oof_predictions.jsonl` 360 rows (120 x 3); `cv/summary.json` (mean ROC-AUC 0.739, corrected 95 % CI [0.624, 0.855]); `cv/reproducibility.json` (max abs delta 0.0); `calibration/temperature.json` (T = 1.2048, pooled OOF, `at_bound` false, before / after cross-fit / after in-sample blocks); `calibration/oof_reliability.json`; `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json` (strata keys: compression, mag_class, scan_year, scanner_id, site_id); `REPORT.md` containing "model-selection estimate" and "Held-out test accessed 0 times"; `run_manifest.json` TRAINED-ON-REAL, kind `cv_v0`, status completed, `test_access_count` 0, `test_ids_absent` true, test lock `locked` with `test_set_sha256` prefix `809bb4c70f2f`. Protocol v2 committed in `0c0033c`. Honest caveat: cross-fitted temperature did not improve Brier (0.214 to 0.218), ECE or NLL on this data (reported as generated in REPORT.md and the 07-21 SUMMARY). |
| 3 | SC3: The registered V0 checkpoint (contract 1.1 with calibration) shows a real prediction in the AnalysisPanel for a TCGA slide; its model card says "held-out test: not yet evaluated" | FAILED | `data/models/` contains only `encoders`; `data/models/checkpoints` does not exist, so no V0 is registered and no `model_card.json` exists. `test_phase7_real_tcga.py` is skip-guarded on a registered V0 and cannot have passed. The app check (07-22 Task 3) was not started. 07-22 SUMMARY `status: halted`; 07-23 has no SUMMARY. The unregistered refit run `20261016-1203_refit_v0_1d848a6d` stopped at epoch 7, best epoch 2, inner-val ROC-AUC 0.531, NLL 0.694; this is a refit-rule failure, not a model result. The code paths for SC3 exist (see artifacts) but nothing real flows through them. |

**Score:** 2/3 truths verified (0 present, behavior-unverified).

Phase-goal clause mapping: "trained and evaluated under the pre-registered CV protocol" achieved (SC2); "calibrated" achieved only at the CV level (T fitted on pooled OOF logits, carried to a refit that does not exist as a registered model); "bias-checked" achieved (SC2); "refit and registered" NOT achieved; "app shows a genuine prediction" NOT achieved; "clears the v0.3 blocker" NOT achieved (TODO.md blockers cannot be closed).

### Deferred Items

None. No later milestone phase owns the refit or registration of V0. Phase 9 and Phase 16 depend on a registered V0 (Phase 9 `run_ablation`, Phase 16 frozen test V0 member), so they are blocked by this gap, not a remedy for it.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json` | 150-slide prepare report | VERIFIED | 150 ok, 0 failed |
| `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` (+ sha) | pinned registry | VERIFIED | 150 slides, schema cohort-extractions/1.0 |
| `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (+ sha) | frozen split | VERIFIED | exists; test lock key equals its test sha prefix `809bb4c70f2f` |
| `experiments/benchmarks/tcga_resnet_pilot.json` | committed pilot (M) | VERIFIED | tracked, REAL-VERIFIED |
| `experiments/configs/eval_protocol.yaml`, `tcga_nsclc_shared_hparams.yaml` | protocol v2 + shared lr | VERIFIED | `protocol_version: 2`, committed `0c0033c`; v3 not drafted |
| `experiments/runs/20261015-2325_cv_v0_1d848a6d/**` | D-17 CV outputs | VERIFIED | all files listed under truth 2 present |
| `experiments/runs/20261016-1203_refit_v0_1d848a6d/` | refit evidence | EXISTS, unusable | essentially untrained checkpoint; must not be registered |
| `experiments/run_cv.py`, `cv_common.py`, `analyze_cv.py`, `refit_model.py`, `register_model.py`, `prepare_features.py` | pipeline CLIs | VERIFIED (code) | substantive (13 to 52 KB each); refit and register ran/exist, register never exercised on a real checkpoint |
| `src/ai/wsi_ai/{evaluation/cv_analysis,evaluation/bias,training/runner,models/model_card}.py` | analysis, runner, card builder | VERIFIED (code) | substantive; model_card never produced a real card |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `src/backend/tests/test_phase7_real_tcga.py` | app display, real test | ORPHANED for the real path | present and wired, but never fed a registered V0; real test skipped |
| `data/models/checkpoints/<V0>/` and `model_card.json` | registered V0 | MISSING | not created |
| `docs/phase7-report.md` | results report (07-23) | MISSING | plan not executed |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| CV run (T, summary) | refit_model.py | `check_cv_run_matches`, `build_calibration_block` | WIRED, incomplete | ran once and read the CV run; does not bind config or at_bound flag (WR-02, WR-05) |
| refit run | register_model.py | `_load_runs` -> `build_model_card` | NOT_WIRED (never executed) | registration not run; gate also lacks `test_access_count` and chance-level checks (CR-01, WR-04) |
| registered V0 | backend `AnalysisService` / AnalysisPanel | `WSI_MODELS_DIR` model card summary | NOT_WIRED for real data | no registered model to resolve |

### Data-Flow Trace (Level 4)

| Artifact | Data variable | Source | Real data | Status |
|----------|---------------|--------|-----------|--------|
| REPORT.md / summary.json / OOF | per-unit metrics | 15 real CV fold trainings (report.json, history) | Yes | FLOWING |
| AnalysisPanel model-confidence + card line | calibrated probabilities, `cv_estimate` | registered checkpoint + model_card.json | No source exists | DISCONNECTED (no registered model) |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| CV run manifest holds the lock invariant | read `run_manifest.json` | status completed, count 0, ids_absent true | PASS |
| Refit manifest holds the lock invariant | read refit `run_manifest.json` | count 0, ids_absent true, but status `completed` on a chance-level model | PASS on lock, flags missing quality gate |
| Registered V0 exists | `ls data/models/checkpoints` | No such directory | FAIL |
| Real V0 backend test | not run: skip-guarded on a registered V0 | prerequisite absent | SKIP (route to GAP-5) |

The full suites were not re-run here; the orchestrator reports them green (backend, src/ai, experiments 390, vitest 20, tsc). Green suites prove the code, not SC3.

### Probe Execution

SKIPPED: no probe-based verification declared by the Phase 7 plans.

### Requirements Coverage

All four IDs appear in plan frontmatter (BAS-04 in 07-03, 07-11, 07-12, 07-16, 07-18, 07-22, 07-23; BAS-01 in 07-01, 07-04, 07-05, 07-09, 07-14; BAS-02 in the CV plans; BAS-03 in 07-06, 07-07, 07-15, 07-21) and are mapped to Phase 7 in REQUIREMENTS.md. No orphaned requirement IDs.

| Requirement | Source plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| BAS-01 (R) | 07-01, 07-04, 07-05, 07-09, 07-14 | Manifests + feature caches for every cohort slide under the GPU lease; per-slide failures; 10-slide pilot | SATISFIED | truth 1; 150/150 ok, pilot committed, per-slide statuses in report |
| BAS-02 (I,S,R) | 07-06, 07-08, 07-10, 07-13, 07-16, 07-17, 07-19, 07-21 | `run_training()` refactored, `run_cv.py` 5x3 site-preserved CV, OOF + per-fold report, pilot G fixes shared lr | SATISFIED | truth 2; pilot G chose lr 1e-4 by the pre-registered rule; 15 of 15 units complete; reproducibility delta 0.0. Review warnings WR-01/WR-03/WR-11 are quality issues, not blockers to this requirement |
| BAS-03 (L) | 07-06, 07-07, 07-15, 07-21 | CV results with CIs + calibration on pooled OOF logits + site probe + strata, labelled model-selection estimate | SATISFIED | truth 2; labels verified in REPORT.md. Not rounded up: L only; calibration did not improve cross-fitted metrics |
| BAS-04 (L,R) | 07-03, 07-11, 07-12, 07-16, 07-18, 07-22, 07-23 | V0 refit, calibrated, registered via `register_model.py` with `model_card.json`; app shows a real prediction; card says "held-out test: not yet evaluated"; clears the Phase 3 blocker | BLOCKED | truth 3; nothing registered |

REQUIREMENTS.md still shows BAS-01..BAS-04 as `[ ]` and "Pending". That is accurate for BAS-04 and stale for BAS-01..03 (07-23 owns the closure). Do not mark BAS-04 complete.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `experiments/refit_model.py` / `register_model.py` / `model_card.py` | 406-472 / 107-140 / 136-142, 369-382 | CR-01: manifest marked `completed` and `test_ids_absent` before the lock comparison; registration and card validation ignore `test_access_count` | BLOCKER (must fix before any registration; registration is one-way) | A checkpoint could be registered with a card saying "not yet evaluated" while the lock count is non-zero |
| `src/ai/wsi_ai/training/trainer.py` | 266-284 | WR-04: strict `<` selection, no min_delta / min_epochs; likely cause of the refit plateau | BLOCKER for SC3 (root cause of the halt) | Reproduces the same untrained checkpoint on any unchanged rerun (seed 1337) |
| refit/register path | n/a | No chance-level or plateau gate on the refit | BLOCKER for registration | An uninformative model is registrable |
| `cv_analysis.build_calibration_block` | 517-531 | WR-02: `at_bound` and `n_fits_at_bound` dropped from the shipped calibration | WARNING | T on a plateaued model could display confident-looking percentages |
| `refit_model.py` | 172-213, 347-356 | WR-05: refit not bound to CV config; `--model_version` overrides config | WARNING | calibration provenance can overstate |
| `model_card.py` | 56, 114, 130 | WR-06: hard-coded architecture / variant | WARNING | card can misdescribe the model |
| `AnalysisPanel.tsx` | 344-353, 361-385 | WR-07 / WR-08: `toFixed` rounding vs ADR rule; `cv.mean.toFixed` can crash; no-card model shows no honesty line | WARNING | affects the exact surface SC3 depends on |
| `runner.py`, `cv_common.py`, `run_cv.py`, others | various | WR-01, WR-03, WR-09, WR-10, WR-11 and IN-01..IN-09 | WARNING / INFO | quality; see 07-REVIEW.md |
| Debt-marker scan (`TBD|FIXME|XXX`) over the main Phase 7 source files | n/a | none found | none | gate clear |

### Human Verification Required

None open for the CV half. The app check for SC3 is part of GAP-5 (visual confirmation of the AnalysisPanel prediction and card line on a development slide) and cannot be done until a V0 is registered.

Decision requested from the user (not a verification item): the refit rule. See GAP-1 and the planner inputs below.

### Gaps Summary

One root cause drives the unmet success criterion: the pre-registered refit rule (early stopping on inner-val loss, patience 5, 18-slide inner split) stopped on the initial loss plateau, so the only real refit is essentially untrained, and the user correctly refused to register it. Everything downstream of registration (real backend test, app check, 07-23 docs, REQUIREMENTS closure, Phase 9 and 10 R-level dependence on a real V0) is blocked.

Inputs for `/gsd-plan-phase 7 --gaps`, in order:

1. **Refit-rule decision (GAP-1).** Candidates named at the 07-22 checkpoint: fixed epoch count at the CV-median best epoch (CV best epochs: min 1, median 39, max 73 over 15 units; fold 0 repeat 1 also stopped at best epoch 1), a minimum epoch count / min_delta, or larger refit patience. Needs `protocol_version: 3` plus a DECISIONS entry and a user-approved single commit before the re-refit. If the trainer rule changes, `training_defaults_sha256` changes and XR-03 (07-23 truth: no change to `trainer.py`) must be explicitly reconsidered; a fixed-epoch refit in `run_refit` avoids touching `trainer.py`. The refit is deterministic, so retrying unchanged is not a fix.
2. **Chance-level guard (GAP-2)** so an uninformative checkpoint can never again reach registration with a `completed` manifest.
3. **CR-01 (GAP-3)** in `refit_model`, `run_cv._final_scan`, `register_model` and `model_card` validation, with tests.
4. **Pre-registration quality fixes (GAP-4)**, because registration is permanent: WR-02, WR-05, WR-06, WR-07, WR-08 (and WR-04 per item 1).
5. **07-22 remainder (GAP-5)** after 1 to 4: refit, user-approved registration, the real backend test green, app restart and visual check, card text and count 0.
6. **07-23 (GAP-6)**: unblock and execute; per its must_haves, REQUIREMENTS closure must not round any level up (BAS-01 R, BAS-02 I·S·R, BAS-03 L, BAS-04 L·R only after the registered model and the real test).

Points the planner and user should keep in view rather than explain away:
- The mean CV ROC-AUC 0.739 (CI [0.624, 0.855]) is below the 0.85-0.93 literature context range cited in REPORT.md; wide intervals (about 24 test slides per fold, 23 institutions). A registered V0 with this performance is an honest L-level baseline, not a strong one.
- The temperature T = 1.205 comes from the CV fold models and is applied to a different (refit) model ("approximation" in `temperature.json`); the cross-fitted CV showed no improvement from scaling. The word "calibrated" on the registered card should be qualified accordingly (user decision at the next checkpoint).
- Site and scanner are identifiable from the features (site probe balanced accuracy 0.351 vs chance 0.043; scanner 0.329 vs 0.091) while confounder-only baselines are at about 0.5 AUC and no confounder flag fired. This is reported, not a gap.

---

_Verified: 2026-10-16_
_Verifier: Claude (gsd-verifier)_
