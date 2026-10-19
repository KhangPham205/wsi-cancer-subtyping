---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
verified: 2026-10-17T00:00:00Z
status: passed
score: 3/3 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification:
  previous_status: gaps_found
  previous_score: 2/3
  gaps_closed:
    - "GAP-1 refit-rule decision (protocol v3, ADR-38, commit c5627c6)"
    - "GAP-2 chance-level guard on refit and registration"
    - "GAP-3 CR-01 held-out accounting (decide lock before completed manifest; registration and card require integer 0)"
    - "GAP-4 registration quality (WR-02 at-bound T, WR-05 config binding, WR-06 card derivation, WR-07 display rule, WR-08 ModelCardLine)"
    - "GAP-5 07-22 remainder (refit, registration, real backend test green, app check) as 07-32"
    - "GAP-6 07-23 documentation and REQUIREMENTS closure"
  gaps_remaining: []
  regressions: []
gaps: []
deferred: []
behavior_unverified_items: []
coincidental_reliance_items: []
human_verification: []
followups_non_blocking:
  - "CR-01 (07-REVIEW): --allow-synthetic can write a TRAINED-ON-REAL card for a SYNTHETIC-TESTED run (tests-only flag, latent)"
  - "WR-04 (07-REVIEW): API/UI omit the refit and temperature-transfer qualifiers that are on the card"
  - "WR-03 (07-REVIEW): git_dirty true on the card (tracked .planning/milestone.lock), CV and refit at different commits"
  - "WR-01 (07-REVIEW): registration does not re-read the live test lock"
---

# Phase 7: Baseline MIL on real data (first real checkpoint) Verification Report

**Phase Goal:** The existing resnet50_trunc + gated ABMIL pipeline is trained and evaluated on the real cohort under the pre-registered site-preserved CV protocol. The model is calibrated, bias-checked, refit and registered, so the app shows a genuine prediction for a TCGA slide. This clears the v0.3 blocker.
**Verified:** 2026-10-17
**Status:** passed
**Re-verification:** Yes, after gap closure (07-24..07-32 and revised 07-23). Replaces the 2026-10-16 report (gaps_found, 2/3).

Real artefacts were read from the git-ignored directories (`experiments/runs/`, `data/models/checkpoints/`). Counts, metric values and 12-hex prefixes only; no slide id, barcode, UUID or absolute path is recorded. No training, refit, registration or prediction was run on a held-out slide, and the held-out test set was not opened. The only prediction run was the existing test on the development slide, into a tmp directory.

## Verdict in one paragraph

The phase goal is achieved. All 150 cohort slides are prepared with a 10-slide pilot; a site-preserved 5x3 CV with OOF predictions, CIs, calibration, probes and strata exists; and the one gap (SC3) is closed on disk. The V0 is refit under the committed protocol v3 rule (fixed 39 epochs, final weights, chance-level guard passed), registered as `tcga_nsclc_v0_abmil_resnet50trunc_v1` (contract 1.1 with a calibration block, weights sha equal across the refit run and the registry), and carries a model card saying "Held-out test: not yet evaluated" with `test_access_count` 0. The real backend test passes (re-run here), the user confirmed the app display, and the executor screenshot shows the AnalysisPanel prediction. The review findings (CR-01, WR-01, WR-03, WR-04) are real but none defeats a success criterion or falsifies a claim on the registered card; they are follow-ups (see "Review findings judged").

## Goal Achievement

### Observable Truths (ROADMAP success criteria are the contract)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | SC1: Every cohort slide has a Phase 2 manifest and a resnet feature cache; a 10-slide pilot report gives measured patches/slide, read-wait share and throughput | VERIFIED (regression check) | `prepare_report.json`: ok 150, failed 0, encoder `resnet50_trunc_imagenet`, 7656.9 s, schema prepare-report/1.0. `data/processed` has 152 entries (not itemised here; the previous report counted 150 of 150 report slides with manifest and feature h5). `experiments/benchmarks/tcga_resnet_pilot.json` is tracked, with `aggregate`, `rows`, `num_workers_trial`, `adopted_num_workers`, `replaces_estimates`. Unchanged from the previous report. |
| 2 | SC2: `experiments/runs/<run>/` has site-preserved 5x3 CV for V0: per-fold reports, OOF, CIs, calibration before/after temperature scaling, a site probe and scanner/magnification strata, with `run_manifest.json` | VERIFIED (regression check) | Run `20261015-2325_cv_v0_1d848a6d`: 15 `cv/fold_*_rep_*/report.json`; `oof_predictions.jsonl` 360 rows; `summary.json`, `reproducibility.json`, `calibration/temperature.json`, `calibration/oof_reliability.json`, `bias/{site_probe,scanner_probe,confounder_baselines,strata}.json`, `REPORT.md`, `run_manifest.json` all present. Manifest: completed, TRAINED-ON-REAL, kind `cv_v0`, `test_access_count` 0, `test_ids_absent` true, protocol_version 2. Card copy of the summary: ROC-AUC 0.7394 (corrected 95 % CI 0.624-0.855, J = 15). Site probe BA 0.351 vs chance 0.043; scanner probe 0.329 vs 0.091. Calibration `before` vs `after_crossfit` (Brier 0.2143 vs 0.2181, ECE 0.036 vs 0.042, NLL 0.622 vs 0.631) is reported as it came out (no improvement) and is stated in the card's `qualification`. |
| 3 | SC3: The registered V0 checkpoint (contract 1.1 with calibration) shows a real prediction in the AnalysisPanel for a TCGA slide; its model card says "held-out test: not yet evaluated" | VERIFIED | See the evidence list below. |

**Score:** 3/3 truths verified (0 present, behavior-unverified).

#### SC3 evidence (checked here, not taken from SUMMARY.md)

- Registry: `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/{checkpoint.json,model_card.json,model_weights.pt}`. `checkpoint.json` has `format_version` "1.1", `provenance` "trained_on_labeled_data", and a `calibration` block (temperature 1.2048, fitted_on pooled_oof_logits, n_predictions 360, `at_bound` false, `n_fits_at_bound` 0, source CV run id).
- Weights binding: sha256 of `model_weights.pt` computed here equals `dd5681a1820a...` in the registry, in the refit run's `checkpoint/` copy, in `checkpoint.json` and in the card (`weights_sha256`).
- Card: `held_out_test` = `{status: not_yet_evaluated, text: "Held-out test: not yet evaluated", test_access_count: 0}`; `honesty_level` TRAINED-ON-REAL; `honesty_note` "CV model-selection estimate; held-out test not yet evaluated"; `cv_estimate` mean 0.7394, CI [0.6236, 0.8551], label "model-selection estimate"; calibration `qualification` and `transfer_note` say T comes from CV fold models and is an approximation for the refit model; `limitations` include the fixed-39-epoch refit statement.
- Refit run `20261017-0237_refit_v0_1d848a6d`: kind `refit_v0`, status `completed`, `refit_rule` fixed_epochs, epochs 39 from the lower median of the 15 CV best epochs ([1,17,23,29,30,38,39,39,40,42,46,52,53,58,73], 8th value = 39, re-derived here), weights `final_epoch`, early_stopping none, `stopped_early` false, device cuda:0, no deviations. `refit_guard.passed` true (train NLL 0.418 vs threshold 0.668; train BA 0.794 vs 0.6; inner-val AUROC 0.593 defined and above 0.5). `test_access_count` 0, `test_ids_absent` true, `access_count_after` 0.
- Pre-registration order: protocol v3 and ADR-38 are committed in `c5627c6` (2026-10-17 09:35 +0700 = 02:35Z) before the refit started (manifest `created_at` 02:39:28Z). `eval_protocol.yaml` sha256 computed here equals `bc8594450a82...` recorded in the refit manifest, the contract and the card; `git status` shows `experiments/configs` and `docs/DECISIONS.md` clean.
- Held-out set untouched: no lock file exists under `data/eval_locks` (the lock writes a file only on access, a missing file reads as count 0), and both manifests record count 0 before and after.
- Real backend test: `src/backend/.venv/bin/python -m pytest tests/test_phase7_real_tcga.py` re-run here: 1 passed, no skip. The test picks the first `dev` slide by id, copies the pinned manifest, feature cache and the registered V0 into tmp, calls `/api/slides/<id>/predict`, and asserts provenance trained_on_labeled_data, calibrated probabilities summing to 1, `feature_cache_hit`, `/api/models` entry with TRAINED-ON-REAL, `held_out_test_status` not_yet_evaluated, `calibration_method` temperature, a privacy scan of every public payload, and that the real processed dir gained no inference result.
- UI: the executor Playwright screenshot `07-32-analysis-panel.png` (viewed here) shows the AnalysisPanel with model `tcga_nsclc_v0_abmil_resnet50trunc_v1`, "TRAINED-ON-REAL · CV ROC-AUC 0.739 (95 % CI 0.624-0.855), model-selection estimate · Held-out test: not yet evaluated", predicted class LUAD, calibrated confidence 84.3 % / 15.7 % tagged "temperature-calibrated", provenance trained_on_labeled_data, 19462 patches, the "only distinguishes LUAD from LUSC" caveat and the research-use footer. Internal ids are masked. The user's own check was the reply "confirmed" at 07-32 Task 4 (recorded in the 07-32 SUMMARY); the screenshot was taken by the executor at the user's explicit choice and documents, not replaces, that verdict.
- The screenshot slide is a development (in-sample) slide, so its 84.3 % is a demonstration of the wiring, not evidence about model quality. The test says so and asserts nothing about the true class.

### Re-verification: each previous gap

| Previous gap | Now | Evidence |
|---|---|---|
| GAP-1 refit-rule decision (protocol v3 plus DECISIONS entry, committed, then re-refit) | CLOSED | `c5627c6` adds `cv.refit` (fixed E epochs, lower median of CV best epochs, constant lr, final weights, no early stopping) and ADR-38 (96 lines in `docs/DECISIONS.md`), one amendment from v2 naming CV run `20261015-2325_cv_v0_1d848a6d`; approved at 07-31 (commit-approve reply). Re-refit ran after it with E = 39. ADR-38 honestly discloses that thresholds were chosen after reading CV-unit and halted-refit metrics. The fixed-epoch rule did not change `trainer.py` selection (the `restore_best` flag is opt-in, default True; `git diff 0c0033c 1e3fedd -- trainer.py` is 14 lines), so `training_defaults_sha256` for the CV path is unchanged. |
| GAP-2 chance-level guard | CLOSED | `refit_rule.py` plus `refit_guard` block in the refit manifest (4 checks, all passed, thresholds recorded). Registration gate verified negatively here: `register_model.py --dry-run` on the halted refit `20261016-1203_refit_v0_1d848a6d` with an empty scratch `--models-dir` refused with three reasons (no guard verdict, predates the v3 rule, `at_bound` not false) and wrote nothing; the real registry is unchanged. Tests `test_refit_rule.py`, `test_trainer_final_weights.py`, `test_model_card.py`, `test_eval_protocol.py` (src/ai) pass, and `test_refit_register.py` (experiments, 37) passes, re-run here. |
| GAP-3 CR-01 held-out accounting | CLOSED | Code review re-check (07-REVIEW) found it fixed in `refit_model.py`, `run_cv.py`, `cv_common.py`, `register_model.py`, `model_card.py`; the real artefacts agree: card count 0, both manifests `access_count_after` 0, `completed` written last. The residual WR-01 (no live lock re-read at registration) is judged below. |
| GAP-4 registration quality (WR-02, WR-05, WR-06, WR-07, WR-08, WR-04 root) | CLOSED | Real card: `at_bound` false, `n_fits_at_bound` 0, `per_repeat_t` carried; architecture line `resnet50_trunc_imagenet (frozen) -> gated ABMIL (256/128, dropout 0.35) -> linear head` derived from the contract; variant "V0" from the refit manifest; `*_display` strings and `n/a` rendering exercised by vitest (24 passed per orchestrator gate) and visible in the screenshot. WR-04 trainer noise is mitigated for the refit (fixed epochs); the CV `best_epoch` rule is unchanged and noted as a limitation. |
| GAP-5 07-22 remainder (refit, registered, real test green, app check, card line) | CLOSED by 07-32 | Registered V0, real test re-run green here, user app check "confirmed", card line "Held-out test: not yet evaluated" with count 0. 07-22 stays `status: halted` as written; its remainder is superseded by 07-32, which is the correct accounting. |
| GAP-6 07-23 docs and REQUIREMENTS closure | CLOSED | `docs/phase7-report.md` exists (167 lines, Vietnamese); `docs/TODO.md` records the Phase 7 closure at L and the registered V0 and clears the "Real labelled training and evaluation BLOCKED" item; `AGENTS.md` counts (backend 177, src/ai 1427 + 1 skipped, experiments 426) match the orchestrator's and the reviewer's collected counts; REQUIREMENTS.md closes BAS-01..04 at the evidenced levels (R; I,S,R; L; L,R) with the held-out test explicitly pending Phase 16. |

### Deferred Items

None. The unregistered-held-out evaluation belongs to Phase 16 by design and is not a Phase 7 success criterion.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/{checkpoint.json,model_card.json,model_weights.pt}` | registered V0, contract 1.1 with calibration, card | VERIFIED | format_version 1.1, calibration block, card as above, weights sha bound |
| `experiments/runs/20261017-0237_refit_v0_1d848a6d/` | guard-passed v3 refit | VERIFIED | completed, guard passed, count 0 |
| `experiments/runs/20261015-2325_cv_v0_1d848a6d/**` | D-17 CV outputs | VERIFIED | see SC2 |
| `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`, `experiments/benchmarks/tcga_resnet_pilot.json` | SC1 | VERIFIED | see SC1 |
| `experiments/configs/eval_protocol.yaml` (v3) + `docs/DECISIONS.md` ADR-38 | committed pre-registration | VERIFIED | `c5627c6`, clean, sha matches the run |
| `experiments/{refit_model,register_model,run_cv,cv_common}.py`, `src/ai/wsi_ai/{evaluation/refit_rule,models/model_card,training/runner}.py` | v3 chain and gate | VERIFIED | substantive, exercised on real artefacts, negative gate check passed |
| `src/backend/tests/test_phase7_real_tcga.py`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` | real path test and display | VERIFIED | test passes unskipped; screenshot and user check |
| `docs/phase7-report.md` | Phase 7 report | VERIFIED | present |
| `data/models/checkpoints/.../model_card.json` `training_data.n_slides` | slide count | INFO | `null` while `n_patients` is 75/75 and the checkpoint records `num_slides` 150; cosmetic card gap, not a success criterion |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| CV run (T, summary, best epochs) | refit_model.py | `check_cv_run_matches`, `check_cv_run_config`, E from `cv_best_epochs` | WIRED | refit manifest `epochs_source.cv_run_id` equals the CV run id; T source equals the CV run; config sha equals the CV config sha |
| refit run | register_model.py -> model_card | `_load_runs`, `build_model_card`, `validate_model_card` | WIRED | card `provenance.refit_run_id`, `cv_run_id`, `run_manifest_sha256`, weights sha bound; halted refit refused by the same gate |
| registered V0 | backend `AnalysisService` / AnalysisPanel | `WSI_MODELS_DIR`, `_card_public_fields`, `_result_fields` | WIRED | real test asserts `/api/models` entry and a completed prediction; screenshot shows the panel |

### Data-Flow Trace (Level 4)

| Artifact | Data variable | Source | Real data | Status |
|----------|---------------|--------|-----------|--------|
| AnalysisPanel confidence and card line | calibrated probabilities, `cv_estimate`, `held_out_test_status` | registered checkpoint inference on cached real features; `model_card.json` built from real CV and refit runs | Yes (0.739, CI, T = 1.2048 trace to `cv/summary.json` and `temperature.json`) | FLOWING |
| REPORT.md / summary.json / OOF | per-unit metrics | 15 real fold trainings | Yes | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Real V0 predicts through the backend on a dev slide | `src/backend/.venv/bin/python -m pytest tests/test_phase7_real_tcga.py -q` | 1 passed, no skip | PASS |
| Halted refit cannot be registered | `register_model.py --dry-run` on the halted run into an empty scratch dir | refused with 3 reasons, scratch dir empty, registry unchanged | PASS |
| v3 chain, guard, card, protocol, final-weights units | pytest in `src/ai` (4 modules) and `experiments/tests/test_refit_register.py` | all passed (37 in the experiments file) | PASS |
| Weights binding | sha256 of registry weights vs refit run copy vs card | all `dd5681a1820a...` | PASS |
| Lock invariant | refit manifest and absence of a lock file | count 0, `test_ids_absent` true, no lock file | PASS |

Full suites were not re-run here; the orchestrator's gate (src/ai 1427 passed / 1 skipped, backend 177, experiments 426, vitest 24, tsc and vite build clean; one Phase 6 test-double test flaky once, passed 3/3 on rerun) is recorded as reported. The targeted runs above are mine.

### Probe Execution

SKIPPED: no probe-based verification is declared by the Phase 7 plans.

### Requirements Coverage

All four IDs appear in plan frontmatter and are mapped to Phase 7 in REQUIREMENTS.md; no orphaned IDs. 07-23 declares all four; 07-24..07-32 declare BAS-04 (07-27 also BAS-02).

| Requirement | Source plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| BAS-01 (R) | 07-01, 07-04, 07-05, 07-09, 07-14, 07-23 | Manifests and feature caches for every cohort slide; per-slide failures; 10-slide pilot | SATISFIED | SC1; 150/150 |
| BAS-02 (I,S,R) | 07-02, 07-06, 07-08, 07-10, 07-13, 07-16, 07-17, 07-19, 07-20, 07-21, 07-23, 07-27 | `run_training()` refactor, `run_cv.py` site-preserved 5x3 CV, OOF, per-fold report, pilot G fixes lr | SATISFIED | SC2; lr 1e-4 by the pre-registered rule, 15/15 units, reproducibility delta 0.0 |
| BAS-03 (L) | 07-06, 07-07, 07-15, 07-21, 07-23 | CIs, calibration on pooled OOF logits, site probe, strata, labelled model-selection estimate | SATISFIED at L | SC2; calibration did not improve cross-fitted metrics and the card says so |
| BAS-04 (L,R) | 07-03, 07-11, 07-12, 07-16, 07-18, 07-20, 07-22 (halted), 07-23..07-32 | V0 refit, calibrated, registered via `register_model.py`, card "held-out test: not yet evaluated", app shows a real prediction, clears the blocker | SATISFIED at L,R | SC3 evidence above. Not rounded up: the held-out test is not evaluated (Phase 16), the 0.739 describes the early-stopped fold models, and T is an approximation on the refit model |

REQUIREMENTS.md checkboxes and traceability rows now read Complete for BAS-01..04 at those levels; this matches the evidence.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| Debt-marker scan (`TBD`, `FIXME`, `XXX`) over non-test `.py/.ts/.tsx/.yaml` files changed since `0c0033c` | n/a | none found | none | gate clear |
| `experiments/register_model.py:228-234`, `model_card.py:383,456` | | CR-01 (review): `--allow-synthetic` skips the exit-2 refusal but the card constant is TRAINED-ON-REAL | WARNING (follow-up) | see judgment below |
| `src/backend/app/services/analysis_service.py:418-436`, `AnalysisPanel.tsx` | | WR-04 (review): card qualifiers not surfaced | WARNING (follow-up) | see judgment below |
| `experiments/register_model.py` | 116-127, 180-235 | WR-01 (review): live lock not re-read | WARNING (follow-up) | see judgment below |
| `run_manifest.py`, `model_card.py` | | WR-03 (review): `git_dirty` true | WARNING (follow-up) | see judgment below |
| WR-02, WR-05..WR-11, IN-01..IN-04 (review) | various | latent robustness items | WARNING / INFO | none defeats a criterion; carry to a cleanup phase |

### Review findings judged (07-REVIEW.md, advisory)

- **CR-01 (`--allow-synthetic` can write TRAINED-ON-REAL for a SYNTHETIC-TESTED run): follow-up, not a Phase 7 blocker.** I confirmed the code path (`register_model.py:228-234` waives the refusal, `model_card.py:383` hard-codes the level). It does not touch the registered card: the real registry holds one model, and both the CV and the refit manifests that feed it say TRAINED-ON-REAL on the real 150-slide cohort (checked here), so the card's level is true. The flag is documented "tests only". It is nonetheless the one claim the project must never get wrong, so it should be fixed (derive the level from the manifests; update the `test_refit_register.py` expectations) before Phase 9 registers more models or any demo registry is shared. Recorded as a non-blocking follow-up.
- **WR-01 (registration does not re-read the live lock): follow-up.** The claim on the card is true today: no lock file exists (count 0) and both manifests record 0 before and after. The hole is a future-state one. Fix before Phase 16 registers a frozen test member.
- **WR-03 (`git_dirty: true`): follow-up.** Cause confirmed: the only dirty tracked file is `.planning/milestone.lock` (current `git status`); protocol, config and shared-hparams were clean and pre-registered, and `trainer.py` changed only with an opt-in flag with a default that preserves the CV path. It weakens "exact code state" provenance, not any success criterion. Scope the dirty flag to `src experiments docs/DECISIONS.md` and add the CV commit to the card.
- **WR-04 (UI shows "temperature-calibrated" and the CV figure without the refit and temperature-transfer qualifiers): follow-up, flagged for a human decision on timing.** The label is literally true (a temperature is applied), and the panel does show "model-selection estimate" and "Held-out test: not yet evaluated", which are the two honesty items SC3 names. The qualifiers (that 0.739 belongs to early-stopped fold models, and that T from fold logits is an approximation here) live on the card and in `docs/phase7-report.md`, but not in the app. This does not defeat SC3 or the honesty contract as written in the roadmap, but a reader of the app alone can over-read both numbers. Recommended before any external demo or Phase 10 surface work; it is a small change (`refit_note` and `calibration_note` in `ModelInfo`).

### Honest caveats carried (reported, not gaps)

- The registered model is a weak L-level baseline. CV ROC-AUC 0.739 (CI 0.624-0.855) is below the 0.85-0.93 literature context cited in REPORT.md. The refit's inner-validation (n = 18) ROC-AUC is 0.593 and balanced accuracy 0.500, which passes the guard (above chance, defined) but only narrowly. ADR-38 discloses that the guard thresholds were set after reading CV-unit and halted-refit metrics, so the guard is a sanity gate, not an independent test.
- E = 39 is the lower median of a noisy list (min 1, max 73), the same plateau-sensitive selection rule (WR-11 in the review) still governs CV `best_epoch`.
- Cross-fitted temperature scaling did not improve Brier, ECE or NLL; the card states this.
- Site and scanner are identifiable from the features (probe BA 0.351 and 0.329 vs chance 0.043 and 0.091) while confounder-only baselines sit near 0.5 AUC and no confounder flag fired.
- The held-out test set is untouched and remains for Phase 16; every number above is a development or CV estimate.

### Human Verification Required

None open. The one human item in the previous report (visual app check of the V0 prediction and card line) was performed by the user at 07-32 Task 4 ("confirmed") and is corroborated by the screenshot and the passing real backend test.

### Gaps Summary

No gaps. All three success criteria and all four requirement IDs are evidenced in the codebase and the real artefacts. The phase goal ("registered V0, app shows a genuine prediction for a TCGA slide, clears the v0.3 blocker") is met. Four review findings are logged as non-blocking follow-ups (CR-01, WR-01, WR-03, WR-04).

---

_Verified: 2026-10-17_
_Verifier: Claude (gsd-verifier)_
