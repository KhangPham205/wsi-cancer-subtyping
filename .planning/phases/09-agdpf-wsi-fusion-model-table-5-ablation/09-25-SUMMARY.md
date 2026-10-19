---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 25
subsystem: experiments
tags: [real-data, main-checkout, sensitivity, site-effect, refit, protocol-v3, guard, cpu, detached]

requires:
  - phase: 09-24
    provides: "all 90 V0-V5 CV units on the frozen site-preserved 5x3 folds, stats/comparisons.json, table5.json, REPORT.md in run 20261018-1435_ablation_6369376e"
  - phase: 09-02
    provides: "INFERENCE_PIPELINE_VERSION 1.1.0 (format-1.1 contract with calibration, training.refit, training.ablation, encoders[])"
  - phase: 09-23
    provides: "run 20261018-1435_ablation_6369376e (cpu, frozen protocol v3, pinned patient split sha)"
provides:
  - "sensitivity/site_effect.json (site-effect/1.0): V0 and V4 under patient-grouped 5x3 CV versus site-preserved, with gaps, CIs and interpretation codes; REPORT.md re-rendered with the sensitivity section (FUS-05 L)"
  - "Five guard-passed, calibrated, format-1.1 refit checkpoints refit/V1..V5 under the pre-registered protocol-v3 rule, ready for registration in 09-03 (FUS-04)"
  - "Held-out test set still untouched (access_count 0, test_ids_absent true)"
affects: [09-26, 09-03, 09-28, Phase 16]

actuals:
  tokens: 4500
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "both GPU-class stages launched fully detached (setsid/nohup, own PID) and waited on with a background kill -0 loop; progress read from the log tail and manifests only"
    - "refit exit-9 guard policy honoured by design (never triggered here): no retry, no relaxation, no V0 refit"

key-files:
  created: []
  modified: []

key-decisions:
  - "Task 1 reply 'executor': the executor runs sensitivity and refit in the background; no protocol, config or recipe change"
  - "Tracer gate (Task 2) auto-approved under the user policy (auto-approve if green) after re-running Task 2 verify"
  - "Site-effect result is a descriptive sensitivity analysis only (partitions differ, no paired test); it does not choose or change the deployed variant"
  - "Refits are for registration in 09-03; the guard and inner-validation values below are training-time monitoring checks on the 18-slide inner-validation subset of the development set, not held-out results"

requirements-completed: []

coverage:
  - id: D1
    description: "User reply 'executor' recorded verbatim at the blocking-human decision, after the refit E preview and the exit-9 policy were shown"
    requirement: "FUS-04"
    verification: []
    human_judgment: true
    rationale: "A human consent decision; recorded verbatim, not machine-verifiable"
  - id: D2
    description: "--stage sensitivity trained V0 and V4 on cv_split_patient_v1.json (30 units, 0 failed), analysed them, wrote sensitivity/site_effect.json and re-rendered REPORT.md with the descriptive label"
    requirement: "FUS-05"
    verification:
      - kind: other
        ref: "Task 2 verify: site_effect.json schema site-effect/1.0 with variants {V0,V4}; REPORT.md contains 'descriptive sensitivity analysis; partitions differ; no paired test' (exit 0, re-run twice)"
        status: pass
    human_judgment: false
  - id: D3
    description: "--stage refit refit V1-V5 under protocol v3: every refit manifest completed with refit_guard.passed true; every contract format 1.1 with calibration, training.ablation and the expected encoders (1 for V1/V2, 2 for V3-V5); held-out lock count 0"
    requirement: "FUS-04"
    verification:
      - kind: other
        ref: "Task 3 verify: all five manifests status completed and refit_guard.passed true; checkpoint.json format_version 1.1, calibration, training.ablation, encoder counts; test_lock status access_count 0 (exit 0)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Interpretation of the site-effect gaps and of the refit guard values for the registration decision"
    requirement: "FUS-05"
    verification: []
    human_judgment: true
    rationale: "What a partition gap at 120 development slides means for model selection, and which refits to register, are owner judgments for 09-03 and Phase 16"

duration: 5h00m
completed: 2026-10-19
status: complete
---

# Phase 9 Plan 25: Sensitivity (site effect) and V1-V5 refits Summary

**The real patient-grouped sensitivity stage (V0 and V4, 30 units, 0 failures) and the V1-V5 protocol-v3 refits (E = 10/13/9/10/6) both ran to completion on cpu as detached processes; all five refits passed the pre-registered chance-level guard and carry calibrated format-1.1 contracts, and the held-out test set was never accessed.**

These are descriptive sensitivity numbers and refits for registration in 09-03 on the 120-slide development set. They are not held-out test results; Phase 16 evaluates the test set, once. They do not choose or change the deployed variant.

## Performance

- **Duration:** about 5h00m of wall time from the sensitivity launch to the refit exit, plus close-out
- **sensitivity stage:** launched 2026-10-19T02:04:32Z (setsid/nohup, PID 1042596), exited 2026-10-19T06:37:08Z, about 4h33m
- **refit stage:** launched 2026-10-19T06:38:14Z (setsid/nohup, PID 1068847), exited by 2026-10-19T06:58:22Z, about 20m (sum of per-variant training holds 1195 s)
- **Both stages ran detached (setsid/nohup)**, outside the session, with a background wait on the PID; progress was read from the log tail and run manifests only
- **Tasks:** 3 (Task 1 blocking-human decision, Task 2 tracer, Task 3 refit)
- **Files modified:** 0 tracked files (all outputs are git-ignored under the run dir)

## Accomplishments

- Task 1: the user approved running both stages (reply recorded verbatim below, with the E preview).
- Task 2 (tracer): `--stage sensitivity` finished 30/30 units, site_effect.json written, REPORT.md re-rendered; verify exit 0; tracer gate auto-approved before Task 3.
- Task 3: `--stage refit` refit V1-V5, all guards passed; verify exit 0; lock count still 0.

## Task 1 record (checkpoint:decision, gate=blocking-human)

**User reply, verbatim:** `executor`

Precondition: `INFERENCE_PIPELINE_VERSION = "1.1.0"`; main checkout; `git status` only `.planning/milestone.lock`; no run_ablation process; held-out lock access_count 0 (test_set_sha256 `809bb4c7…c3aa`); run 20261018-1435_ablation_6369376e TRAINED-ON-REAL, last stage cv completed, overrides device cpu (cpu_epoch_s 27.62, cuda_epoch_s 18.84), no D-40 reduction.

**Exit-9 policy shown with the preview:** a refit refused by the pre-registered chance-level guard exits 9; the plan then stops and reports the variant and failed checks; the evidence is kept and not registrable; nothing is retried or relaxed; any rule change needs protocol v4 and a DECISIONS entry.

**Refit E preview, verbatim** (`run_ablation.py --stage refit --dry-run --resume experiments/runs/20261018-1435_ablation_6369376e`, exit 0, schema `ablation-refit-preview/1.0`):

- Rule: "protocol v3: E = lower median of the variant's CV best epochs, constant lr, no early stopping, final weights"; statistic lower_median over 15 units per variant.
- Guard (identical for V1-V5): train_nll_margin_below_ln_k 0.025; train_balanced_accuracy_min 0.6; inner_val_auroc_required true; inner_val_chance_auroc_max 0.5; inner_val_chance_nll_tolerance 0.005.

| Variant | E | Sorted CV best epochs (15) | model_id | temperature_at_bound |
|---|---|---|---|---|
| V1 | 10 | 3,4,4,5,6,9,10,10,11,12,13,17,21,23,23 | tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1 | false |
| V2 | 13 | 3,4,5,5,5,6,7,13,13,14,17,19,22,22,22 | tcga_nsclc_v2_dual_path_abmil_swint_v1 | false |
| V3 | 9 | 3,3,4,4,5,7,8,9,10,10,12,13,18,24,43 | tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1 | false |
| V4 | 10 | 3,4,4,4,7,8,9,10,10,11,12,13,18,23,30 | tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 | false |
| V5 | 6 | 2,2,3,4,5,5,6,6,10,10,12,13,15,18,29 | tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1 | false |

Pooled-CV temperature (log T bounds +-3), none at a bound, n_fits_at_bound 0/15 each: V0 1.183 (reference, not refit); V1 1.782; V2 2.368; V3 2.646; V4 1.758; V5 1.857. Sensitivity units 30 (V0 and V4, 5x3 on cv_split_patient_v1.json, no repeats override); refit units 5 (V1-V5). Projection from estimate.json: 30 x 510.6 s = 4.25 h plus 5 refits 0.71 h = 4.96 h; GPU lease not_required (cpu).

## Task 2 record (tracer: --stage sensitivity and the site-effect report)

Precondition held (reply "executor"; lease not required on cpu). One detached invocation, no reruns.

- **Stage JSON:** n_units 30, n_completed 30, n_resumed_skipped 0, n_failed 0, sensitivity_repeats 3, overrides device cpu (no D-40 override); analysis probes ran for V0 (8 files) and V4 (8 files); test_ids_absent true; stats_compare complete true, REPORT.md re-rendered, conclusions unchanged (H1-H3 no_detectable_difference; X1 and X2 descriptive).
- `stats_compare.py --run-dir <run> --render-report` re-run (idempotent) exit 0, same conclusions.
- **Verify:** plan command exit 0 (schema `site-effect/1.0`, variants exactly V0 and V4, the descriptive label present in REPORT.md). **Tracer gate auto-approved (user policy: auto-approve if green).**

### Site-effect numbers

Label (verbatim from site_effect.json and REPORT.md): "descriptive sensitivity analysis; partitions differ; no paired test". Gap = patient_grouped minus site_preserved, basis gap.unit_mean, threshold 0.02. Split shas: patient `8e5c5a44…7020`, site `f3f3b5dd…0fec5`; overrides {}; bootstrap B 10000 (patient_key clusters, stratified by label, percentile, seed 1337); 15 units per scheme, all defined.

| Variant | Scheme | Unit mean AUROC (SD, 15 units) | Pooled OOF AUROC rep 0 [95 % CI] | rep 1 [95 % CI] | rep 2 [95 % CI] |
|---|---|---|---|---|---|
| V0 | patient_grouped | 0.708 (0.108) | 0.727 [0.634, 0.815] | 0.693 [0.598, 0.785] | 0.678 [0.579, 0.772] |
| V0 | site_preserved | 0.737 (0.099) | 0.724 [0.631, 0.813] | 0.652 [0.552, 0.748] | 0.775 [0.686, 0.854] |
| V4 | patient_grouped | 0.834 (0.077) | 0.817 [0.734, 0.891] | 0.823 [0.744, 0.892] | 0.811 [0.726, 0.886] |
| V4 | site_preserved | 0.824 (0.054) | 0.832 [0.755, 0.901] | 0.778 [0.690, 0.857] | 0.799 [0.715, 0.873] |

| Variant | Gap (unit mean) | Pooled gap rep 0 / 1 / 2 | Interpretation code |
|---|---|---|---|
| V0 | -0.0287 | +0.0028 / +0.0408 / -0.0964 | patient_grouped_lower |
| V4 | +0.0106 | -0.0153 / +0.0444 / +0.0128 | no_material_gap |

Reading limited to what the file states: the V0 unit-mean gap exceeds the 0.02 threshold with the patient-grouped scheme lower; the V4 gap is inside it. The pooled per-repeat gaps change sign between repeats and the two schemes use different partitions, so no paired test is made and no significance claim follows. Whether this reflects a site effect is not established here.

## Task 3 record (--stage refit, V1-V5)

Precondition held (Task 2 verify passed; pipeline 1.1.0). One detached invocation of the plan's command, no extra flags; exit clean, no exit 9, no guard refusal, no rerun. Stage JSON: stage refit, status completed, honesty_level TRAINED-ON-REAL, device cpu, test_ids_absent true. V0 was not refit.

| Variant | E (kept epoch) | Final train NLL (threshold) | Final train bal. acc. (min 0.6) | Inner-val AUROC (chance max 0.5) | Temperature | Duration | weights_sha256 |
|---|---|---|---|---|---|---|---|
| V1 | 10 (10) | 0.318 (0.668) | 0.863 | 0.914 | 1.782 | 139 s | `8ffa26551d31fac…` |
| V2 | 13 (13) | 0.331 (0.668) | 0.863 | 0.864 | 2.368 | 187 s | `deef5c8eb58ed2d…` |
| V3 | 9 (9) | 0.287 (0.668) | 0.873 | 0.914 | 2.646 | 303 s | `e51d84ac94eb0e5…` |
| V4 | 10 (10) | 0.318 (0.668) | 0.853 | 0.914 | 1.758 | 350 s | `1d7b92f4cc49ec2…` |
| V5 | 6 (6) | 0.361 (0.668) | 0.873 | 0.914 | 1.857 | 216 s | `8b275c759b34194…` |

Full weights sha256: V1 `8ffa26551d31fac152ac673a1c2684d39adc05b3cfe7d55a25c67cc3d700fe91`; V2 `deef5c8eb58ed2df8b7b9c9f4c3bddc334ccc37e75c88d642ab9066e4d27ec45`; V3 `e51d84ac94eb0e59bda4f5ac42b3f523da868b0ac8f5cedc2c14e821f54053dc`; V4 `1d7b92f4cc49ec2e8070ba06ce2ed5a26db6dd7239c6e153ca373591b6ddac68`; V5 `8b275c759b34194ee57e0963c78b90a327574835db4ae0420352203f5677858a`.

- **Guard:** all four checks (train_nll_below_chance, train_balanced_accuracy, inner_val_auroc_defined, inner_val_not_at_chance) passed for every variant; failed [] ; thresholds as pre-registered (ln K = 0.6931; train NLL must be below ln K minus 0.025 = 0.6681). Guard values are training-time monitoring on the 18-slide inner-validation subset (102 train / 18 inner-val slides for every variant); the inner-val AUROC is a coarse number (18 slides) and is not a generalisation estimate.
- **E per variant matches the preview** (10, 13, 9, 10, 6); epochs_from cv_median_best_epoch (lower median over 15 units); early_stopping none; stopped_early false; lr_scheduler none; weights final_epoch; seed 1337, lr 0.0001. The kept epoch equals E in every case (final weights).
- **Temperature** equals the pooled-CV temperature of the preview for each variant (none at a bound), carried from the variant's own CV run as calibration.source_run_id.
- **Contracts:** every checkpoint.json is format_version 1.1 with calibration (method, temperature, per-repeat T, bounds, at_bound false), training.refit and training.ablation; V1 has one encoder (cnn), V2 one (transformer), V3-V5 two (cnn + transformer). training.ablation.eval_protocol_sha256 equals the live frozen protocol sha `bc8594450a82f727339fe51c6ee2e53008e8b1edbb8d11b5f616f279e4e4ea17` for all five; cv_split_sha256 `f3f3b5dd…0fec5`; test_set_sha256 `809bb4c7…c3aa`; deployed_by_protocol true for V4 only.
- **Manifests:** honesty_level TRAINED-ON-REAL, status completed, deviations [], test_ids_absent true, refit_guard.passed true for all five.
- **Held-out lock:** `test_lock status` access_count 0 after the stage (test_set_sha256 `809bb4c7…c3aa`); the lock was also 0 before both stages.
- **Verify:** the plan command exited 0.

## Task Commits

1. **Task 1: approve the sensitivity and refit stages after the E preview** - no commit (blocking-human decision; reply "executor")
2. **Task 2: real --stage sensitivity and site-effect report** - no commit (git-ignored outputs only)
3. **Task 3: real --stage refit V1-V5** - no commit (git-ignored outputs only)

**Plan metadata:** the docs(09-25) commit that carries this SUMMARY (STATE.md, ROADMAP.md follow in a second docs commit).

## Files Created/Modified

- No tracked file was created or modified by this plan.
- Git-ignored, not committed: under `experiments/runs/20261018-1435_ablation_6369376e/`: `sensitivity/V0`, `sensitivity/V4`, `sensitivity/site_effect.json`, `refit/V1..V5/` (run_manifest.json, report.json, checkpoint/<model_id>/checkpoint.json and model_weights.pt), `REPORT.md`, `run_manifest.json`.

## Decisions Made

- Both long stages ran detached (setsid/nohup); the identical-command resume contract was not needed.
- No protocol, config or recipe change at any point (T-09-94, T-09-96); nothing was re-run; the guard was not touched; V0 was not refit.
- Results are reported as descriptive sensitivity numbers and registration-bound refits only; the deployed variant is not chosen or changed from them.

## Deviations from Plan

None - plan executed exactly as written.

**Total deviations:** 0
**Impact on plan:** none.

## Authentication Gates

None.

## Issues Encountered

None blocking. One observation, not a failure: each refit run_manifest.json carries `kind: refit_v0`, the generic kind label of the refit manifest, although V0 was not refit (the manifests name V1-V5 model ids, `refit_guard`, and `training.ablation.variant_id`). Nothing was changed; 09-03 should read variant identity from `training.ablation`, not from `kind`.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary surface; run outputs are git-ignored, and this SUMMARY carries counts, run id, slide counts and shas only (no TCGA barcodes, file names or paths).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Five registrable refit checkpoints (V1-V5) exist for 09-03 via `--refit-run refit/<V>` and `--cv-run variants/<V>` on run `20261018-1435_ablation_6369376e`.
- Held-out lock at access_count 0; the held-out set remains locked until Phase 16.
- REQUIREMENTS: `requirements.ready-ids` reported 0/2 ready (FUS-04, FUS-05 blocked by the shared-ID gate): sibling plans 09-03, 09-26 and 09-28 also declare FUS-04, and 09-28 also declares FUS-05, and have no SUMMARY yet. Both stay unticked in REQUIREMENTS.md until the last declaring plan finishes. This plan's own contribution (the real site-effect report for FUS-05; the five registrable refits for FUS-04) is complete.

## Self-Check: PASSED

- Run dir artifacts FOUND: `sensitivity/site_effect.json`, `REPORT.md`, `refit/V1..V5/run_manifest.json` and checkpoints (git-ignored).
- Task 2 and Task 3 verify commands exit 0; `test_lock status` access_count 0; `git status` shows only `.planning/milestone.lock`; no run_ablation process running.
- No per-task commits exist by design (no tracked file changed); the plan's work is evidenced by the git-ignored artifacts above.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-19*
