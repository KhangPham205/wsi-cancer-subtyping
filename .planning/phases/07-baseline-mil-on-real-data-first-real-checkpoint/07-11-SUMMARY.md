---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 11
subsystem: api
tags: [backend, model-card-summary, calibration-passthrough, r-30, r-40, d-33, d-35, pydantic, fastapi]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-03 load_model_card, model_confidence and the calibration / calibrated_class_probabilities result keys; 07-19 suite isolation of WSI_PROCESSED_DIR / WSI_MODELS_DIR"
provides:
  - "ModelInfo card-summary fields variant, honesty_level, held_out_test_status, cv_estimate, calibration_method, scope_statement on GET /api/models and analysis-status (null without a valid current card)"
  - "InferenceResult calibration and calibrated_class_probabilities passthrough (no field named calibrated anywhere)"
  - "mtime-keyed private card-summary cache in AnalysisService"
  - "src/backend/tests/test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide, skip-guarded until the V0 is registered (07-22)"
affects: [07-12, 07-22, phase-10, phase-14, phase-15]

actuals:
  tokens: 11500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Public API fields are copied by name from a validated card; neither the raw card nor the checkpoint summary dict reaches a response"
    - "Real-data tests compute real locations from data_root() and run on tmp copies, so a test run can never write into data/processed or data/models"

key-files:
  created:
    - src/backend/tests/test_phase7_real_tcga.py
  modified:
    - src/backend/app/schemas/analysis.py
    - src/backend/app/services/analysis_service.py
    - src/backend/tests/test_analysis_api.py

key-decisions:
  - "A missing model_card.json skips load_model_card entirely and yields all-null card fields; the cache key is (model_card.json mtime_ns, checkpoint.json mtime_ns), so a card or a checkpoint change forces a re-read"
  - "The backend card tests build a trained contract plus build_model_card from synthetic summaries without any weights file or PyTorch (the registry and the card reader only parse checkpoint.json)"
  - "The real test uses ai_device default (auto) as test_phase3_real_svs.py does; the cache hit means only the ABMIL head runs, and the real GPU lease holder check skips the test while another job holds the GPU"

patterns-established:
  - "ModelInfo(**card_fields): optional card keys are unpacked from one helper so an absent card leaves every field at its None default"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "GET /api/models reports an honest card summary (variant V0, TRAINED-ON-REAL, not_yet_evaluated, cv_estimate, temperature, scope statement) with no calibrated key, no raw card and no paths; a stale-sha card gives null fields"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_list_exposes_card_summary"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_without_card_have_null_card_fields"
        status: pass
    human_judgment: false
  - id: D2
    description: "InferenceResult passes calibration and calibrated_class_probabilities through unchanged; legacy results give null; no calibrated key in the result or analysis-status"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_inference_result_passes_calibration_fields_without_calibrated_key"
        status: pass
    human_judgment: false
  - id: D3
    description: "Card read is cached by the mtimes of model_card.json and checkpoint.json; touching either re-reads"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_card_read_is_cached_by_mtime"
        status: pass
    human_judgment: false
  - id: D4
    description: "The API process still imports no torch"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false
  - id: D5
    description: "Skip-guarded real V0 prediction test on the D-04 dev slide exists, is isolated to tmp copies and skips with a named reason; its real body runs only after 07-22 registers the V0"
    requirement: BAS-04
    verification:
      - kind: command
        ref: "cd src/backend && .venv/bin/python -m pytest -q -rs tests/test_phase7_real_tcga.py (1 skipped: no registered V0 model)"
        status: pass
    human_judgment: true
    rationale: "The test body (worker run, D-35 assertions, privacy scan) cannot execute until the real V0 is registered in 07-22, so its logic is unverified until then"

duration: 5 min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 11: Model-card summary and calibrated fields in the backend API Summary

**ModelInfo now carries a validated model-card summary (variant, honesty level, held-out status, CV estimate, calibration method, scope statement) behind an mtime-keyed cache, InferenceResult passes the 07-03 calibrated probabilities through with no `calibrated` flag, and a skip-guarded D-35 real V0 prediction test is ready for 07-22.**

## Performance

- **Duration:** about 5 min
- **Started:** 2026-10-15T12:18Z
- **Completed:** 2026-10-15T12:23Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 4 (1 created, 3 modified)

## Accomplishments

- `ModelInfo` gained `variant`, `honesty_level`, `held_out_test_status` (`not_yet_evaluated | evaluated | None`), `cv_estimate {metric, mean, ci95, label}`, `calibration_method` and `scope_statement`. `AnalysisService.list_models()` fills them for `available` entries from `load_model_card`, copying named fields only. A missing, invalid or stale (weights sha mismatch) card gives all-null fields. No new route and no new `WSI_*` key (D-33).
- `InferenceResult` gained `calibration` and `calibrated_class_probabilities`; `_result_fields` passes them through and a legacy result.json yields null for both. No field, key or API JSON is named `calibrated` (R-30); consumers decide calibrated-ness with `model_confidence()` only.
- The card read sits behind a private cache keyed by the mtimes of `model_card.json` and `checkpoint.json`, so the one-second `analysis_status` poll does not re-read the card; the spy test proves one read for two polls and a re-read after touching either file.
- `test_api_process_does_not_import_torch` stays green: the service imports only the torch-free `wsi_ai.models.model_card`.
- `test_phase7_real_tcga.py::test_real_v0_prediction_on_dev_slide` computes real locations from `data_root()`, picks the first dev slide with a pinned manifest and feature cache from `cohort_extractions_v1.json`, copies the manifest, cache and registered V0 into tmp, symlinks the installed resnet weights, and asserts the D-35 properties (trained provenance, `model_confidence == (calibrated[pred], True)`, probabilities sum to 1, same argmax, cache hit, honest `/api/models` fields, privacy scan of `/api/slides`, slide metadata, `/api/models` and the result, and no new inference dir in the real `data/processed`). It skips today with "no registered V0 model ... run 07-22 first".

## Task Commits

1. **Task 1 (tracer): card summary and calibrated fields end to end** - `cebb61d` (feat). The tracer `<verify>` (`tests/test_analysis_api.py`, 25 passed) was re-run end to end before Task 2 under auto mode.
2. **Task 2: skip-guarded real V0 prediction test (D-35)** - `f3f882e` (test)

**Plan metadata:** recorded in the docs commit carrying this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `src/backend/app/schemas/analysis.py` - ModelInfo card-summary fields, InferenceResult calibration fields
- `src/backend/app/services/analysis_service.py` - `_card_summary` cache, `_card_public_fields`, `_mtime_ns`, `load_model_card` wiring in `list_models`
- `src/backend/tests/test_analysis_api.py` - trained-model-dir helper plus four tests (card summary, no-card nulls, calibration passthrough, mtime cache)
- `src/backend/tests/test_phase7_real_tcga.py` - the real V0 prediction test (skips until 07-22)

## Decisions Made

- A missing `model_card.json` skips `load_model_card` and caches an empty summary; the key still includes the checkpoint mtime so a later card appearing is picked up.
- Backend card tests need no weights file or PyTorch: `build_model_card` runs on a synthetic trained contract and the registry only parses `checkpoint.json`.
- Real test keeps the default `ai_device` as in `test_phase3_real_svs.py`; the GPU lease holder check protects a concurrent real CLI run.

## Deviations from Plan

None - plan executed exactly as written. One small addition: `test_models_without_card_have_null_card_fields` covers the no-card path beyond the three planned Task 1 tests.

**Total deviations:** 0
**Impact on plan:** none.

## Issues Encountered

- The body of the real test could not be exercised here (no registered V0, by design); only collection, the skip reason and the isolation logic were checked. It will first run for real in 07-22.
- Pre-existing ruff findings in the touched files were left alone (out of scope).

## Verification

- `tests/test_analysis_api.py`: 25 passed (includes `test_api_process_does_not_import_torch`).
- Full backend suite: all passed, 1 skipped (the new real V0 test, reason names the missing registered V0), i.e. exactly one more skip than before.
- Acceptance greps: `calibrated_class_probabilities` appears once in the schema, `grep -nw "calibrated:"` prints nothing, `load_model_card` is used in `analysis_service.py`, `data_root()` is used in the real test.
- `src/ai` was not touched and its suite was not re-run.

## Known Stubs

None.

## Threat Flags

None. The only new surface is the named-field card summary on the existing `/api/models` route; T-07-39 to T-07-42 are mitigated as planned (named fields only, stale card gives null, tmp copies for the real test, privacy scan in the real test).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-12 (AnalysisPanel) can read the new `ModelInfo` and `InferenceResult` fields from the API.
- 07-22 runs `test_real_v0_prediction_on_dev_slide` unchanged after registering the V0; a privacy finding there is a Phase 6 D-49 redaction defect to report, not to work around.

## Self-Check: PASSED

- Files exist: `src/backend/tests/test_phase7_real_tcga.py`, and the three modified files.
- Commits found in git log: `cebb61d`, `f3f882e`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
