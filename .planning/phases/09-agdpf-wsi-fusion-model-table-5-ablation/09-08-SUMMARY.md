---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 08
subsystem: api
tags: [worker, backend, api, composite-id, deployed-flag, wr-04, torch-free, dual-path]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-07 multi-part run_slide_inference (composite inference id, result 1.1 list keys); 09-16 model-card/1.1 deployment block and card_refit_note / card_calibration_note"
provides:
  - "POST /api/slides/{id}/predict accepts dual-path models: one inference job keyed by the composite id, spec carries feature_ids (contract order) and feature_id = part 0"
  - "InferenceStatusResponse.feature_ids (pending from the job spec, completed from feature_cache_ids or [feature_cache_id])"
  - "run_inference_job returns feature_cache_ids, encoder_ids, has_class_contribution"
  - "ModelInfo.fusion, .deployed (single newest validated claim), .refit_note, .calibration_note"
  - "InferenceResult optional result-1.1 fields (encoder_ids, feature_cache_ids, feature_cache_hits, bag_feature_key, model_fusion, class_logits, has_class_contribution, class_contribution_residual_max, attention_schema_version)"
affects: [09-09, 09-02, 09-17, frontend analysis panel (still disables multi-encoder predict), docs/AGENTS.md wording]

actuals:
  tokens: 10600
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "API computes the composite id from manifests and installed weights (torch-free) exactly as the pipeline does: compute_inference_id(bag_feature_key(feature_ids), ...)"
    - "deployed is a per-card claim; list_models lets only the newest created_at (ties: greater model_id) keep it"
    - "card qualifiers are copied through model_card helpers, never searched as free text in the service"

key-files:
  created: []
  modified:
    - src/backend/app/services/analysis_service.py
    - src/backend/app/schemas/analysis.py
    - src/ai/wsi_ai/workers/analysis_worker.py
    - src/ai/tests/test_worker.py
    - src/backend/tests/test_multi_encoder_api.py
    - src/backend/tests/test_analysis_api.py

key-decisions:
  - "Per-part failure text uses the pipeline's prefix 'part k (role): ' (only when the contract has two or more parts), so API and worker messages read the same"
  - "deployed tie-break: among equal created_at the greater model_id wins, so the answer is stable; a missing created_at sorts oldest"
  - "InferenceResult 1.1 fields and ModelInfo fields stay optional with empty/None defaults, so every stored 1.0.0 result and every card-less model still validates"
  - "No route, error code or WSI_* setting was added; the existing encoder_unavailable / incompatible_model codes carry the per-part refusals"

patterns-established:
  - "Dual-path API fixtures: write_dual_model (checkpoint only, installed-encoder parts via installed_parts) and write_dual_trained_model_dir (checkpoint + validated 1.1 card)"

requirements-completed: [FUS-02, FUS-04]

coverage:
  - id: D1
    description: "A dual-path model is predicted through the API as one job keyed by the composite id; the worker reports every part; the status shows them"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_multi_encoder_model_submits_one_job"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_single_encoder_model_id_unchanged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_worker.py#test_inference_job_returns_feature_cache_ids"
        status: pass
    human_judgment: false
  - id: D2
    description: "Result reuse, per-part refusals and feature_ids for pending and completed jobs behave the same for one-part and two-part models"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_dual_path_reuses_completed_result"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_dual_path_missing_branch_weights_is_encoder_unavailable"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_dual_path_checksum_mismatch_names_the_part"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_get_inference_fills_feature_ids"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_status_carries_feature_ids_for_pending_dual_path_job"
        status: pass
    human_judgment: false
  - id: D3
    description: "GET /api/models reports fusion, a single deployed model from the validated card, and the card's refit and calibration qualifiers verbatim"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_expose_fusion_variant_and_deployed"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_expose_card_qualifiers"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_invalid_dual_path_contract_listed_as_invalid"
        status: pass
    human_judgment: false
  - id: D4
    description: "InferenceResult accepts every 1.0.0 and 1.1.0 result with no calibrated field, and the API process stays torch- and timm-free while listing a dual-path contract and reading a 1.1.0 result"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_inference_result_schema_accepts_v1_0_and_v1_1"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false

duration: 26min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 08: Multi-part prediction through the API and worker Summary

**Dual-path predict now runs end to end through the API: one inference job per predict, keyed by the composite `bag_feature_key` id, with `feature_ids` on the job spec and status, per-part worker results, and `GET /api/models` reporting `fusion`, a single `deployed` model read from the validated card, and the card's verbatim refit/calibration qualifiers, all without importing torch.**

## Performance

- **Duration:** 26 min
- **Started:** 2026-10-18T07:44:37Z
- **Completed:** 2026-10-18T08:10:15Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 6

## Accomplishments

- The Phase 8 422 ("Multi-encoder inference is not available in this version.") is gone from `AnalysisService.submit_prediction`. It iterates `contract.encoders` (a 1.0 contract normalises to one part), checks installed weights sha and preprocessing fingerprint per part, computes every feature id, then `inference_id = compute_inference_id(bag_feature_key(feature_ids), ...)`, the same id the pipeline writes. A completed result is reused (200, no job); otherwise exactly one `inference` job is submitted with `feature_ids` and `feature_id = feature_ids[0]`.
- Per-part refusals carry the pipeline's prefix (`part 1 (transformer): ...`) when there are two or more parts: a missing branch weight gives 409 `encoder_unavailable`, a checksum or fingerprint mismatch gives 422 `incompatible_model`, and no job row exists after either.
- `InferenceStatusResponse.feature_ids` is filled for pending jobs (spec `feature_ids`, else `[feature_id]`, so a job queued before this plan still reads) and for completed ones (`feature_cache_ids`, else `[feature_cache_id]`).
- The worker's `run_inference_job` returns `feature_cache_ids`, `encoder_ids` and `has_class_contribution` next to the old keys (fallbacks to part 0 for a stored 1.0 result). The dedup key stays `inference_id`; the job spec's `feature_ids` is informational. No GPU/lease code was touched: `MULTI_ENCODER_MIN_FREE_BYTES = DEFAULT_MIN_FREE_BYTES` (`extractor.py:58`, 2 GiB, asserted by the existing `test_worker_relies_on_gpu_session_headroom`), and no second lease or headroom path exists.
- `ModelInfo` gains `fusion` (from `summary()`), `deployed`, `refit_note` and `calibration_note`. `deployed` is true only when the validated card (`load_model_card`) has `deployment.status == "deployed"` and the model holds the newest `created_at` among such claims; a hand-edited card fails validation, clears every card field, and the next valid claim wins. Notes come from `card_refit_note(card)` and `card_calibration_note(card)` (09-16), never from free-text search.
- `InferenceResult` gains the nine optional result-1.1 fields with empty defaults and no calibrated-ness field (R-30); a 1.0.0 result still validates and unknown keys (for example a stray path) are still dropped by `_result_fields`.
- `test_api_process_does_not_import_torch` now also lists a synthetic dual-path contract with its validated 1.1 card (deployed, fusion, refit note asserted) and reads a seeded 1.1.0-shaped result, then asserts neither torch nor timm entered `sys.modules`.

**Tracer gate auto-approved (user policy: auto-approve if green).** After the tracer commit `c55ac93` its `<verify>` was re-run (`tests/test_multi_encoder_api.py` 20 passed; `src/ai tests/test_worker.py` 22 passed), so the expansion tasks continued.

## Task Commits

1. **Task 1: dual-path predict, one composite-id job, worker per-part ids (tracer)** - `c55ac93` (feat)
2. **Task 2: result reuse, branch refusals, feature_ids on GET** - `9040e81` (test; no service gap found, see Issues Encountered)
3. **Task 3: ModelInfo fusion/deployed/notes, InferenceResult 1.1 fields, no-torch guard** - RED `bd09374` (test), GREEN `5968fe0` (feat)

**Plan metadata:** recorded in the docs(09-08) commit that follows this file.

## Files Created/Modified

- `src/backend/app/services/analysis_service.py` - multi-part `submit_prediction`, `_result_feature_ids`, `_newest_deployed_claim`, card notes in `_card_public_fields`.
- `src/backend/app/schemas/analysis.py` - `InferenceStatusResponse.feature_ids`, `ModelInfo` fusion/deployed/notes, `InferenceResult` 1.1 fields.
- `src/ai/wsi_ai/workers/analysis_worker.py` - `run_inference_job` return keys.
- `src/ai/tests/test_worker.py` - `test_inference_job_returns_feature_cache_ids` (V0 and dual-path synthetic jobs, informational `feature_ids` does not change the dedup key).
- `src/backend/tests/test_multi_encoder_api.py` - the refusal test is replaced by `test_predict_multi_encoder_model_submits_one_job`; adds single-id invariant, reuse, missing-weights and checksum tests; `write_dual_model` and `installed_parts` helpers.
- `src/backend/tests/test_analysis_api.py` - `result_payload`/`seed_result`, `write_dual_trained_model_dir`, the feature_ids, schema, deployed, qualifier and invalid-contract tests, the extended torch-free guard.

## Decisions Made

See `key-decisions` in the frontmatter. In short: the part prefix matches the pipeline, `deployed` is a single newest validated claim with a stable tie-break, all new fields are optional so 1.0 data keeps validating, and no new route, error code or setting was introduced.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- Task 2 is marked TDD, but its four behaviours were already produced by the Task 1 implementation, so the new tests passed on first run (no RED phase). I checked they are not vacuous by temporarily breaking `_result_feature_ids` and the pending-job branch: the reuse, GET and pending-status tests then failed, and the service was restored byte-for-byte before the commit. The plan's "fix any service gap they reveal" found no gap. I also added a checksum-mismatch test that the plan did not list.
- The frontend still disables predict for multi-encoder models (`multiEncoderModel` guard from 08-REVIEW-FIX, text "Multi-encoder inference is not available in this version.") and `AGENTS.md` line 88 still says the API refuses multi-encoder prediction until Phase 9. Both are outside this plan's file list; a frontend/docs plan must lift them now that the API accepts dual-path predicts.
- The backend `test_phase2_real_svs.py` persistent-extraction test again refreshed the mtime of the CMU-1 `patches.h5` and `patch_manifest.json` under `data/processed` (same sizes). This is the known pre-existing exception; nothing else under `data/` or `experiments/runs` changed (stat listing diffed before and after the three suites).

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path, file access or schema at a trust boundary: the job spec and responses carry ids only (T-09-24), `model_id` and `extraction_id` validation is unchanged (T-09-21), `deployed` reads only validated cards and a single newest claim (T-09-22), the torch-free guard is extended (T-09-23), the qualifiers are copied from the validated card (T-09-25), and dedup by `inference_id` is unchanged (T-09-26).

## Verification

- `tests/test_multi_encoder_api.py` + `tests/test_analysis_api.py`: 65 passed. `src/ai tests/test_worker.py`: 22 passed.
- Full suites (GPU lease free before and after): backend 206 passed (baseline 196, +10 new tests; includes the real V0 test); src/ai 1726 passed, 1 skipped (baseline 1725, +1 `test_inference_job_returns_feature_cache_ids`); experiments 525 passed (unchanged).
- Acceptance greps: `Multi-encoder inference is not available` in `analysis_service.py` 0; `def test_predict_refuses_multi_encoder_model` 0; `def test_predict_multi_encoder_model_submits_one_job` 1; `feature_ids` in `schemas/analysis.py` 2; `deployed: bool = False` 1; `refit_note` 1.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-09 and 09-02 can consume `ModelInfo.fusion/deployed/refit_note/calibration_note`, the `InferenceResult` 1.1 fields and `InferenceStatusResponse.feature_ids`. `INFERENCE_PIPELINE_VERSION` stays "1.0.0" (09-02 owns the bump).
- Open follow-ups for a later plan: lift the frontend multi-encoder predict guard and update the AGENTS.md sentence; 09-17 registration still has to refuse `--deployed` for a non-protocol variant (T-09-22 relies on it).

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*

## Self-Check: PASSED

- Modified files exist: analysis_service.py, schemas/analysis.py, analysis_worker.py, test_worker.py, test_multi_encoder_api.py, test_analysis_api.py (all FOUND).
- Commits `c55ac93`, `9040e81`, `bd09374`, `5968fe0` FOUND in `git log`.
