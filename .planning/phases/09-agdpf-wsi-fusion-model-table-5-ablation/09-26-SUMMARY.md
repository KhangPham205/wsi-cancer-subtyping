---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 26
subsystem: real-data-app-check
tags: [real-data, main-checkout, app-check, verify-inference, real-backend-test, human-verify]

requires:
  - phase: 09-03
    provides: "registered V0-V5 checkpoints; V4 (tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1) deployed, calibrated, format 1.1"
  - phase: 09-09
    provides: "AnalysisPanel defaulting to the deployed model, two encoder ids, Pipeline 1.1.0, calibrated confidence labelling, qualifiers disclosure, CC-BY-NC badge"
provides:
  - "ROADMAP SC3 shown on real data: the deployed V4 (format 1.1, two encoders, calibration) predicted a real development slide in the running app with class contributions summing to the logits"
  - "Both real backend tests (test_phase9_real_tcga, test_phase7_real_tcga) pass without a skip"
  - "User confirmation of the panel labels and qualifiers (verbatim reply recorded below)"
affects: [09-28, Phase 16]

actuals:
  tokens: 6000
  tasks: 2
  commits: 0

tech-stack:
  added: []
  patterns:
    - "app servers started detached for the check and stopped by PID after the user reply (ports 8000/5173 confirmed free)"

key-files:
  created: []
  modified: []

key-decisions:
  - "Task 2 user reply recorded verbatim: \"confirmed\""
  - "Tracer gate (Task 1) auto-approved under the user policy (auto-approve if green) after the tracer verify was re-run"
  - "The one app prediction is IN-SAMPLE for the V4 refit (the slide is in the development set the refit was trained on); it demonstrates the pipeline, calibration and contribution identity, and is not a performance statement"

requirements-completed: [FUS-02, FUS-04]

coverage:
  - id: D1
    description: "Real backend tests unskipped: test_real_v4_prediction_on_dev_slide (V4: trained_on_labeled_data, two encoder_ids, pipeline_version 1.1.0, class contribution residual, calibrated probabilities, /api/models deployed flags) and test_real_v0_prediction_on_dev_slide (single-encoder V0 path) both pass"
    requirement: "FUS-02"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide and src/backend/tests/test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide (pytest -rs: 2 passed in 4.3 s, no SKIPPED line)"
        status: pass
    human_judgment: false
  - id: D2
    description: "A prediction in the running app on one development slide with the default model (V4) completed on cuda:0 under the worker GPU lease, and experiments/verify_inference.py confirms the artifacts on disk (class contributions sum to the logits, rows == patch_count, calibrated)"
    requirement: "FUS-04"
    verification:
      - kind: e2e
        ref: "python experiments/verify_inference.py --processed-dir data/processed --inference-id inf_a6b52878b22eddaf (exit 0, ok true, has_class_contribution true, contribution_residual_max 1.46e-07, rows 19462 == patch_count, problems [])"
        status: pass
      - kind: automated_ui
        ref: "playwright: experiments/runs/09-26-app-check/panel_v4_prediction.png (git-ignored)"
        status: pass
    human_judgment: false
  - id: D3
    description: "The user confirmed the panel presentation: V4 default, both encoder ids and Pipeline 1.1.0, confidence labelled calibrated, qualifiers and licence badge present (in the layout 09-09 built), and the model selector"
    requirement: "FUS-02"
    verification: []
    human_judgment: true
    rationale: "Labelling adequacy and whether the UI could imply a validated model (T-09-103) are a human judgment; recorded verbatim as \"confirmed\" after being shown the actual qualifier placement"

duration: 15min
completed: 2026-10-19
status: complete
---

# Phase 9 Plan 26: Real V4 end-to-end app check Summary

**The deployed V4 (two-encoder ConvNeXtV2 + Swin dual-path ABMIL, format 1.1, calibrated) produced a real prediction in the running app on one development slide, the artifact verifier passed with class contributions matching the logits to 1.5e-07, both real backend tests pass without a skip, and the user replied "confirmed" on the panel labels.**

## Performance

- **Duration:** about 15 min wall clock (execution portion; excludes the wait for the user reply)
- **Started:** 2026-10-19T07:08Z (approximately, after the 09-03 close-out commit)
- **Completed:** 2026-10-19T07:25Z
- **Tasks:** 2 (1 tracer, 1 human-verify checkpoint)
- **Files modified:** 0 tracked (git-ignored evidence only)

## Accomplishments

- **Real backend tests, no skip.** `test_phase9_real_tcga.py::test_real_v4_prediction_on_dev_slide` PASSED on its first real run with no fix needed (about 2.2 s with warm caches); `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` PASSED. Run with `-rs`: "2 passed in 4.3 s", no SKIPPED line.
- **App prediction on a development slide.** Slide `slide_00e926eeeac0623b`, chosen by the real test's rule (first sorted slide_id not in the frozen test set, partition dev; never a held-out slide). Extraction `ext_aed18cd6181b2c34` (19462 patches); feature caches `feat_976a79c76ae6bb89` (ConvNeXtV2) and `feat_df282f3e9a110fc8` (Swin), both cache hits. The UI was driven with Playwright; the model selector defaulted to V4 without a click. Inference `inf_a6b52878b22eddaf` completed in 0.78 s on cuda:0 under the worker's GPU lease: LUAD calibrated 0.870 (raw 0.966), LUSC 0.130.
- **Verifier.** `experiments/verify_inference.py` exit 0: ok true, has_class_contribution true, logits_match_result true, contribution_residual_max 1.46e-07 (limit 1e-3), rows 19462 == manifest patch_count, attention_sum 0.9999999, schema_version 1.1, pipeline_version 1.1.0, problems []; model_confidence 0.86998 (calibrated); result.json encoder_ids [convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet], feature_cache_hits [true, true], model_provenance trained_on_labeled_data. Raw output: `/tmp/claude-1000/-media-Data-MyDocuments-D-Lecture-SE374-ComputerVisionInMedical-02--project-wsi-cancer-subtyping/93d0f285-57e7-4a4a-8801-45a50192cb55/scratchpad/verify.json`.
- **Model registry via API.** `GET /api/models` lists V0-V5, `deployed` true only for V4.
- **Privacy and lock.** Slide list showed redacted names; no TCGA names in screenshots; no page errors. Held-out lock `test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json`: access_count 0 (test_set_sha256 `809bb4c7...c3aa`), re-checked after the app was stopped.
- **User confirmation (Task 2).** User reply, verbatim: **"confirmed"**. Before replying the user was shown that the app places the refit/calibration qualifiers in the collapsed "About these numbers" disclosure (not on the card line) and the CC-BY-NC badge on the ConvNeXt encoder row (not on the card line), as 09-09 built it, and that the result block's Features entry lists only the first cache id (both ids appear in result.json and in the Features section). The user accepted this layout by replying "confirmed".

Screenshots (git-ignored): `experiments/runs/09-26-app-check/panel_v4_prediction.png`, `panel_only.png`, `panel_v4_qualifiers_open.png`, `panel_before.png`.

**Honest scope of the prediction.** The slide is a development slide on which the V4 refit was trained, so the 0.870 / 0.130 output is in-sample. It demonstrates that the pipeline, calibration and the exact contribution identity work end to end; it says nothing about generalisation. Generalisation is only assessable on the held-out set in Phase 16, which remains locked.

## Task Commits

No tracked files were changed by this plan, so there are no per-task commits (by design; the plan's `files_modified` is empty).

1. **Task 1: Real backend tests unskipped, then one app prediction on a development slide verified on disk** - no commit (evidence is git-ignored; tracer gate green, auto-approved)
2. **Task 2: [USER] Confirm the panel shows the deployed V4 correctly** - no commit (user reply "confirmed")

**Plan metadata:** the docs commit that carries this SUMMARY.

## Files Created/Modified

None tracked. Git-ignored artifacts: one real inference under `data/processed/slide_00e926eeeac0623b/inference/inf_a6b52878b22eddaf/` (result.json 1.1.0, attention.h5 1.1), the screenshots above.

## Decisions Made

- Tracer gate auto-approved under the user policy (auto-approve if green).
- The in-sample caveat is stated explicitly wherever the prediction is quoted.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Plan's literal tracer verify command exits 1 for a plan-defect reason**
- **Found during:** Task 1 (tracer verify)
- **Issue:** `pyproject.toml` already sets `-q` in pytest's addopts, so the extra `-q` in the plan's command suppresses pytest's final summary line and `grep -qE "2 passed"` never matches. The tests themselves pass.
- **Fix:** Ran the same check without the extra `-q`: "2 passed" matched and `grep -c SKIPPED` returned 0 (and `-rs` printed no skips). No product or test change.
- **Files modified:** none
- **Verification:** both tests report PASSED; no SKIPPED line
- **Committed in:** n/a (no tracked change)

---

**Total deviations:** 1 (Rule 3, a plan-text defect in the verify command, not a product defect)
**Impact on plan:** None on the result. The 09-28 plan or a future plan author may want to drop the extra `-q` from this style of verify command.

## Issues Encountered

None in the product. No fix was needed for the real V4 test; it passed on its first real run.

## Authentication Gates

None.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No files were created or modified, so there is nothing to scan for stub patterns.

## Threat Flags

None. No new network endpoints, auth paths or schema changes. Threat register status: T-09-101 mitigated (development slide from the frozen split only; held-out access_count 0), T-09-102 mitigated (redacted names in the UI; this SUMMARY carries only slide_/inf_/feat_/ext_ ids and counts), T-09-103 mitigated (the user inspected the labels and qualifiers and replied "confirmed").

## Requirements

`requirements.ready-ids` reported 0/2 ready for FUS-02 and FUS-04 (shared-ID gate: sibling plan 09-28 also declares them and has no SUMMARY yet). Neither ID was ticked in REQUIREMENTS.md; they become ready when the last declaring plan finishes. This plan's own contribution (real V4 app prediction, verifier pass, user confirmation) is complete.

## Next Phase Readiness

- ROADMAP SC3 evidence is in place on real data. Remaining in Phase 9: plan 09-28.
- Held-out test set untouched (access_count 0); app servers stopped, ports 8000/5173 free; `git status` shows only `.planning/milestone.lock`.

## Self-Check: PASSED

- Evidence files FOUND: `experiments/runs/09-26-app-check/panel_v4_prediction.png`, `panel_only.png`, `panel_v4_qualifiers_open.png`, `panel_before.png`; scratchpad `verify.json`.
- No per-task commits exist by design; `git status --short` shows only `.planning/milestone.lock`.
- App processes (uvicorn 1073069, vite 1073083, sh 1073082) exited; ports 8000/5173 free; `test_lock status` access_count 0.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-19*
