---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 32
subsystem: model-registration
tags: [gap-closure, gap-5, real-data, refit, protocol-v3, register, model-card, app-check, one-way, main-checkout, d-35]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-31 protocol v3 (fixed-epoch refit rule, chance-level guard, ADR-38) committed c5627c6; 07-29 register_model --dry-run and exit codes; 07-21 CV run 20261015-2325_cv_v0_1d848a6d"
provides:
  - "Guard-passed protocol-v3 refit run 20261017-0237_refit_v0_1d848a6d (git-ignored): E = 39 fixed epochs, constant lr, final weights, weights sha256 prefix dd5681a1820a"
  - "V0 registered permanently as tcga_nsclc_v0_abmil_resnet50trunc_v1 v1.0.0 in data/models/checkpoints (git-ignored) with an honest card: held-out test not yet evaluated, CV model-selection estimate 0.739 (95 % CI 0.624-0.855), qualified temperature calibration"
  - "Real backend test tests/test_phase7_real_tcga.py: 1 passed, no skip, assertions unchanged"
  - "User-confirmed app check of the real V0 prediction on the D-04 development slide, with the Analysis-panel screenshot 07-32-analysis-panel.png"
  - "Outcome block read by 07-23 (BAS-04 branch)"
affects: [07-23, phase-09, phase-16]

actuals:
  tokens: 4500
  tasks: 4
  commits: 1

tech-stack:
  added: []
  patterns:
    - "One-way registration behind a blocking-human decision on the exact dry-run card"
    - "Negative check of the registration gate on a real halted run into an empty scratch models dir"
    - "Blocking-human app check recorded verbatim; executor-captured screenshot documents but never replaces the user's verdict"

key-files:
  created:
    - .planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-32-SUMMARY.md
    - .planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-32-analysis-panel.png
  modified: []

key-decisions:
  - "V0 registered from the protocol-v3 refit (fixed 39 epochs, final weights) after the user approved the exact dry-run card; the refit's training and inner-validation figures are not a performance estimate, the only estimate is the CV model-selection estimate of the early-stopped fold models"
  - "The halted refit 20261016-1203_refit_v0_1d848a6d stays unregistrable (register dry-run exit 7); it is never registered"
  - "The Analysis-panel screenshot is captured by the executor with Playwright at the user's explicit choice (the user had not saved one); internal ids are replaced by a visible placeholder text in the image; the user's reply remains the verdict"

patterns-established:
  - "Screenshot of a real-data UI check masks every internal id with a visible placeholder after the assertions have run on the unmasked DOM"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "Protocol-v3 refit of V0 on the development set: 39 fixed epochs, constant lr 1e-4, final weights, chance-level guard passed, manifest completed, held-out access count 0"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 1 verify block (python assertions over run_manifest.json, report.json, checkpoint.json): 'v3 refit ok'"
        status: pass
    human_judgment: false
  - id: D2
    description: "Halted refit refused by register_model --dry-run (exit 7) into an empty scratch models dir; the halted run's files unchanged"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "register_model.py --dry-run on the halted run, exit 7, scratch dir empty, sha prefixes equal the 07-31 prefixes"
        status: pass
    human_judgment: false
  - id: D3
    description: "V0 registered with an honest card (held-out not yet evaluated, count 0; CV model-selection estimate; qualified calibration; weights sha binding)"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 3 verify block: 'registered ok' (checkpoint.json and model_card.json assertions, load_model_card accepts the directory)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Real backend test on the D-04 development slide passes without skipping"
    requirement: BAS-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide (1 passed in 2.24s)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Real API smoke after backend restart: /api/models lists V0 (TRAINED-ON-REAL, not_yet_evaluated, temperature, cv_estimate), /api/slides lists 151 slides, privacy scan clean"
    requirement: BAS-04
    verification:
      - kind: integration
        ref: "GET /api/models 200, GET /api/slides 200, scan_public_payload on both: 0 TCGA_BARCODE, GDC_UUID, PATH_LIKE findings"
        status: pass
    human_judgment: false
  - id: D6
    description: "App display of the real V0 prediction: heading, temperature-calibrated tag, one-decimal percentages, scope line, model-card line, no ground truth"
    requirement: BAS-04
    verification:
      - kind: automated_ui
        ref: "playwright:07-32-analysis-panel.png (14 of 14 programmatic assertions pass)"
        status: pass
    human_judgment: true
    rationale: "Whether the displayed panel reads honestly to a person is a judgment; the user answered 'confirmed' at the blocking Task 4 checkpoint and the Playwright assertions only back that answer."

duration: 26min
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 32: v3 refit, registration and app check Summary

**V0 (gated ABMIL on frozen truncated ResNet-50 features) refit under pre-registered protocol v3, registered permanently with an honest not-yet-evaluated card after user approval, real backend test passing, and the app display of the real prediction confirmed by the user and captured as a screenshot.**

## Performance

- **Duration:** 26 min wall-clock including the user's decision and app-check waits
- **Started:** 2026-10-17T02:37:31Z
- **Completed:** 2026-10-17T03:03:00Z
- **Tasks:** 4 (1 tracer, 1 blocking-human decision, 1 auto, 1 blocking-human app check)
- **Files modified:** 2 committed (this SUMMARY and the screenshot); the refit run and the registered model are git-ignored data

## Accomplishments

- Refit once under protocol v3 in the main checkout, one GPU lease: E = 39 epochs, constant lr 1e-4, final weights, chance-level guard passed (all four checks), manifest completed, held-out test access count 0 before and after.
- The halted refit 20261016-1203_refit_v0_1d848a6d is provably unregistrable: register dry-run exit 7, nothing written to the scratch dir, its files unchanged.
- The user approved the exact dry-run card, and V0 `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0 was registered; the written card equals the approved card except `created_at`, with the weights sha256 prefix `dd5681a1820a` identical across the refit manifest, checkpoint.json, card and weights file.
- The real backend test passed (1 passed, no skip, assertions unchanged). API smoke clean (V0 listed, privacy scan clean).
- The user confirmed the app display of the real V0 prediction on the D-04 development slide; the Analysis panel was captured with Playwright and 14 of 14 programmatic assertions on the displayed text passed.

## Task Commits

No production-code commits: this plan changes only git-ignored data (the refit run and the registered model) and planning artifacts.

1. **Task 1: v3 refit, guard, negative check, dry-run card** - no commit (git-ignored run dir; evidence in this SUMMARY)
2. **Task 2: registration approval (blocking-human decision)** - no commit (reply `approve`)
3. **Task 3: register, real test, servers, API smoke** - no commit (git-ignored model dir; evidence in this SUMMARY)
4. **Task 4: app visual check (blocking-human)** - committed with the plan metadata: this SUMMARY and the screenshot

**Plan metadata:** the commit that adds this SUMMARY and `07-32-analysis-panel.png`, followed by the STATE.md, ROADMAP.md and requirements update commit.

## Task 1 (tracer): v3 refit, guard, negative check, dry-run card

Labelling rule for every refit figure below: inner-validation / training-set figure on the development set, not a held-out result and not a statement about diagnosis.

### Refit (one run, one GPU lease, main checkout)

- Command: `refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run experiments/runs/20261015-2325_cv_v0_1d848a6d`; exit 0, manifest status `completed`, honesty level TRAINED-ON-REAL.
- Run id `20261017-0237_refit_v0_1d848a6d`; weights sha256 prefix `dd5681a1820a`; temperature T = 1.2048 (from the CV run, not fitted on the refit; at_bound false); test access count 0 before and after, test ids absent true.
- Rule as recorded: protocol_version 3, fixed_epochs, E = 39 = lower median of the 15 CV-unit best epochs (sorted 1, 17, 23, 29, 30, 38, 39, 39, 40, 42, 46, 52, 53, 58, 73), constant lr 1e-4 (every one of the 39 epochs), no scheduler, no early stopping, weights final_epoch (restore_best false). History length 39, stopped_early false, kept epoch 39.
- Data: train 102 slides, inner validation 18 slides (seed 1337).

Final-epoch figures (inner-validation / training-set figures on the development set; not held-out results, not a statement about diagnosis):

| Set | n | ROC-AUC | Balanced accuracy | NLL | Brier | Confusion (rows true LUAD, LUSC; cols predicted) |
|-----|---|---------|-------------------|-----|-------|------------------------------------------------|
| train | 102 | 0.908 | 0.794 | 0.418 | 0.132 | [[39, 12], [9, 42]] |
| inner validation | 18 | 0.593 | 0.500 | 0.816 | 0.277 | [[4, 5], [4, 5]] |

Guard (chance-level guard of protocol v3, thresholds fixed before the refit): all four checks passed.

| Check | Value | Threshold | Result |
|-------|-------|-----------|--------|
| train_nll_below_chance | 0.418 | below 0.668 (ln 2 - 0.025) | pass |
| train_balanced_accuracy | 0.794 | at least 0.6 | pass |
| inner_val_auroc_defined | 0.593 | defined | pass |
| inner_val_not_at_chance | 0.593 | AUC above 0.5 (with NLL tolerance 0.005 around ln 2) | pass |

Honest reading carried to the decision: the guard only rules out an untrained or chance-level fit. The 18-slide inner-validation figures are weak (accuracy 0.500, NLL 0.816 above ln 2 = 0.693, AUC 0.593) and the training figures are much better, i.e. the final weights fit the training slides far more than the inner-validation slides. These figures are noisy at n = 18 and are not a performance estimate; the only performance estimate is the CV model-selection estimate of the early-stopped fold models.

### Negative check (halted refit 20261016-1203_refit_v0_1d848a6d)

- `register_model.py --dry-run --models-dir <empty scratch dir>` on the halted run's checkpoint with `--refit-run` of the halted run: exit 7. Reasons printed: no guard verdict (an unjudged refit is never registered); the refit predates the protocol v3 refit rule (ADR-38); the temperature is at its fitting bound (that run's own calibration record).
- The scratch models dir stayed empty (0 entries) and was removed.
- Halted run files unchanged: report.json `b484c24d1e8f`, run_manifest.json `04128d0a6b1a`, checkpoint.json `e32f4b102dc7`; these equal the 07-31 prefixes.

### Dry-run card (new refit; exit 0, nothing written, target absent)

`register_model.py --dry-run` on `experiments/runs/20261017-0237_refit_v0_1d848a6d/checkpoint/tcga_nsclc_v0_abmil_resnet50trunc_v1` with the CV run and the refit run.

- held_out_test: `{status: not_yet_evaluated, text: "Held-out test: not yet evaluated", test_access_count: 0}`
- cv_estimate: ROC-AUC mean 0.7394, sd 0.0959, 95 % CI [0.6236, 0.8551], method corrected_repeated_cv_t, J 15, label "model-selection estimate"
- calibration: method temperature, T 1.2048, fitted_on pooled_oof_logits (360 predictions, 3 repeats), at_bound false; cross-fitted CV effect: Brier 0.214 before and 0.218 after, ECE 0.036 and 0.042, NLL 0.622 and 0.631; qualification: "Temperature scaling was fitted on pooled out-of-fold logits of the cross-validation fold models ... The temperature is applied to a different (refit) model, so it is an approximation, not a measured property of the registered model."
- limitations include: "The registered model was refit for a fixed 39 epochs on the whole development set and keeps its final weights (protocol v3); the cross-validation estimate comes from early-stopped fold models, so it describes the training procedure, not this exact model."; no external test set; site and scanner effects; ImageNet encoder is not a pathology foundation model.
- model: variant V0, architecture_description "resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128, dropout 0.35) → linear head", weights sha256 prefix `dd5681a1820a`, contract sha256 prefix `f0e8d35f3a76`.
- protocol.refit: rule fixed_epochs, epochs 39, weights final_epoch, epochs_from cv_median_best_epoch, epochs_source.cv_run_id `20261015-2325_cv_v0_1d848a6d`; protocol sha prefixes: v3 `bc8594450a82`, CV-time v2 `ce45108841ca`.

Task 1 verify block: passed ("v3 refit ok"). Tracer feedback gate: the tracer's verify passed end to end; the Task 2 blocking-human decision followed immediately and was the integration checkpoint.

## Task 2 (checkpoint:decision, blocking-human): registration approval

- Shown to the user: the exact dry-run card (the Task 1 section above) with the honesty points (CV mean 0.739 below the 0.85-0.93 literature context; T from CV fold models applied to the refit with no measured gain from scaling; fixed-39-epoch refit differs from the early-stopped fold models; site and scanner identifiable from features) and the weak 18-slide inner-validation figures. The user was also told that provenance records git_dirty true, caused only by the unrelated tracked `.planning/milestone.lock`; the user approved anyway.
- User reply, verbatim: `approve`

## Task 3: registration, real backend test, servers, API smoke

Started after the reply `approve`; the precondition held (target absent, no live GPU lease holder).

- Registration card check before the write: a fresh `register_model.py --dry-run` (exit 0) equalled the approved card in every field except `created_at`.
- Register (`register_model.py`, exit 0, no `--dry-run`): `tcga_nsclc_v0_abmil_resnet50trunc_v1` v1.0.0 written to `data/models/checkpoints`; printed "Held-out test: not yet evaluated".
- Written files (git-ignored, `git check-ignore` succeeds, `git status --porcelain data/` shows nothing): `checkpoint.json`, `model_card.json`, `model_weights.pt`.
- Verified: written card equals the approved dry-run card except `created_at` (registration-time field); weights sha256 prefix `dd5681a1820a` equals the refit manifest's `models[0].weights_sha256`, `checkpoint.json` and `model.weights_sha256` in the card; contract sha256 prefix `f0e8d35f3a76`; format 1.1, provenance trained_on_labeled_data, calibration method temperature with at_bound false, `training.refit.epochs` 39, `training.cv.test_set_sha256` equals the split's test hash, variant V0, `load_model_card` accepts the directory. Card held-out block: `{status: not_yet_evaluated, text: "Held-out test: not yet evaluated", test_access_count: 0}`.
- Real backend test (`tests/test_phase7_real_tcga.py -rs`, GPU lease free, assertions unchanged): `1 passed in 2.24s`, no skip.
- Servers (started for Task 4): backend `uvicorn app.main:app` from `src/backend` (default settings, port 8000); frontend `npm run dev` from `src/frontend` (Vite, port 5173, proxies `/api` to 8000).
- API smoke (against the restarted backend): `GET /api/models` 200 with one entry, V0, status available, honesty_level TRAINED-ON-REAL, held_out_test_status not_yet_evaluated, calibration_method temperature, cv_estimate roc_auc mean 0.7394 CI [0.6236, 0.8551] label "model-selection estimate"; `GET /api/slides` 200 with 151 slides; `scan_public_payload` on both: 0 TCGA_BARCODE, GDC_UUID or PATH_LIKE findings; frontend index and proxied `/api/models` 200.
- D-04 development slide (first dev slide by sorted slide_id with its pinned manifest and feature cache, as the real test picks it): public display name "TCGA slide 00e926ee"; its one patch extraction is ready (19462 patches) and its features are cached. No prediction was run on a test-institution slide.

## Task 4 (checkpoint:human-verify, blocking-human): app check of the real V0 prediction

The checkpoint asked the user to open the D-04 development slide (display name "TCGA slide 00e926ee") in the running app, select the pinned extraction and the registered V0, run the prediction, check the panel items below, and save an Analysis-panel screenshot.

- User reply, verbatim: `confirmed`
- The user had not saved the screenshot and, when asked, chose to have the executor capture it with Playwright. The user's reply is the verdict; the capture documents the panel and did not change it.
- Capture: a one-off Playwright script kept outside the repository opened `http://localhost:5173/`, selected the slide "TCGA slide 00e926ee", the pinned extraction and `tcga_nsclc_v0_abmil_resnet50trunc_v1`, clicked the prediction button, waited for the result, and ran the checks below on the unmasked panel. Only then were internal ids replaced by the visible placeholder text "[internal id hidden]" (the extraction select option, the cached feature id in the Features section and the Features row of the result metadata), and the element screenshot of the Analysis panel alone was saved. No slide tiles are in the image. The image shows no `ext_` id and no long hex string (checked on the panel text before saving; the saved image was viewed).

Programmatic assertions on the displayed panel (14 of 14 pass):

| Item | Result |
|------|--------|
| pinned extraction selected; V0 selected; no failed job | pass |
| heading "Model confidence (not severity)" | pass |
| tag "temperature-calibrated" present; "uncalibrated softmax" tag absent | pass |
| calibrated percentages with one decimal (two classes, 84.3 % and 15.7 %); raw softmax under collapsed details, one decimal (88.3 % and 11.7 %) | pass |
| scope line present ("This model only distinguishes LUAD from LUSC on H&E diagnostic slides. It will output one of these two for any slide, including normal lung, other tumour types, metastases or non-lung tissue.") | pass |
| model-card line exactly "TRAINED-ON-REAL · CV ROC-AUC 0.739 (95 % CI 0.624–0.855), model-selection estimate · Held-out test: not yet evaluated" | pass |
| no ground-truth label shown | pass |
| no `ext_` id and no long hex string visible after masking | pass |

Reading of these numbers: the displayed class and percentages are the model's output on one development-set slide. They are not a performance figure, and the slide is part of the data the refit used, so they say nothing about held-out behaviour (held-out test: not yet evaluated, access count 0).

Screenshot: [07-32-analysis-panel.png](./07-32-analysis-panel.png)

Housekeeping: both servers were stopped (SIGTERM to the backend process and the frontend process group; ports 8000 and 5173 free). No backend logs are included here.

## Files Created/Modified

- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-32-SUMMARY.md` - this record, including the Outcome block read by 07-23
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-32-analysis-panel.png` - Analysis-panel screenshot of the real V0 prediction on the D-04 development slide (internal ids replaced by a visible placeholder)
- Git-ignored, not committed: refit run `experiments/runs/20261017-0237_refit_v0_1d848a6d` and registered model `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1`

## Decisions Made

- Registered V0 only after the user approved the exact dry-run card; the registration is permanent and was not undone.
- Carried the honest reading forward: the refit's training and inner-validation figures are not a performance estimate; the calibration qualification stays on the card; the CV estimate (0.739) is a model-selection estimate below the literature context range.
- Capture of the screenshot by the executor, with ids masked by visible placeholder text, rather than leaving BAS-04's evidence without an image.

## Deviations from Plan

### Process deviations (no code changed)

**1. [Deviation - evidence capture] Screenshot captured by the executor, not the user**
- **Found during:** Task 4
- **Issue:** The plan has the user save the cropped screenshot. The user answered `confirmed` but had not saved one.
- **Fix:** At the user's explicit choice ("Capture it with Playwright") the executor captured the Analysis panel with the project's Playwright dependency after the user's visual confirmation, running the item checks first. The user's verdict was not altered, and no discrepancy was found.
- **Files modified:** `07-32-analysis-panel.png` (new)

**2. [Deviation - provenance] Card provenance records git_dirty true**
- **Found during:** Task 1 dry-run, reported at Task 2
- **Issue:** The card's provenance records git_dirty true at commit 1e3fedd. The only cause is the unrelated tracked `.planning/milestone.lock`, which was modified before this plan started.
- **Fix:** None needed; the user was told and approved with this knowledge, and the card is unchanged.

**3. [Deviation - evidence masking] Internal ids replaced by placeholder text in the screenshot**
- **Found during:** Task 4
- **Issue:** The Analysis panel renders the extraction id (patch data select) and the feature-cache id (Features section and the Features row of the result metadata); the plan wants no internal id in the image.
- **Fix:** After the assertions had run, those texts were replaced in the DOM by "[internal id hidden]" before the element screenshot. The visible panel is otherwise the real rendering.

**Total deviations:** 3 documented (all evidence or provenance handling). **Impact on plan:** none on the registered model or the verdict; the plan ran as written otherwise (Task 2 reply `approve`, Task 4 reply `confirmed`).

## Issues Encountered

- The first run of the capture script reported 13 of 14 assertions: the raw-softmax check read the text of the collapsed details element with `innerText`, which is empty for hidden content. This was a defect in the one-off script, not in the app; reading `textContent` fixed it and the second run passed 14 of 14. Each run clicked the prediction button on the same development slide, so the prediction was recomputed on the same inputs; no other slide was used.

## Known Stubs

None found in the files created by this plan.

## Threat Flags

None. The screenshot and this SUMMARY were scanned for TCGA barcodes, GDC UUIDs, internal ids and patient keys.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-23 can read the Outcome block below: V0 is registered, the real backend test passed, and the app check is CONFIRMED with a screenshot, which is the condition for 07-23 to close BAS-04.
- Phases 9 and 16 can reference `tcga_nsclc_v0_abmil_resnet50trunc_v1` (weights sha256 prefix `dd5681a1820a`); the held-out test is still not evaluated and the access count is 0.
- Open point for the record: the CV estimate is an L-level baseline (0.739, 95 % CI 0.624-0.855), not a strong one, and the registered model was refit for a fixed 39 epochs unlike the early-stopped fold models that produced the estimate.

## Self-Check: PASSED

- Created files present: this SUMMARY and `07-32-analysis-panel.png`.
- SUMMARY identifier scan clean; `grep -c "ext_[0-9a-f]\{16\}"` on this SUMMARY prints 0.
- Servers stopped; ports 8000 and 5173 free.

## Outcome (read by 07-23)

- Registered: yes
- Real backend test: 1 passed
- App visual check: CONFIRMED
- User answer (verbatim): "confirmed"
- Screenshot: 07-32-analysis-panel.png
