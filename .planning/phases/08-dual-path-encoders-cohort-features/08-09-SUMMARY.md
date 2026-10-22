---
phase: 08-dual-path-encoders-cohort-features
plan: 09
subsystem: api
tags: [api, encoder-ids, composite-dedup, licence-fields, import-guard, torch-free]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-04 encoder specs with licence fields and sha-bound licence availability; 08-06 feature_job_key, FEATURE_ID_PATTERN and JobStore.latest_containing"
provides:
  - "POST /features/extract accepts encoder_ids (1-4 unique, pattern-checked, exclusive with encoder_id); one composite job keyed by feature_job_key(missing feature ids); all-cached answers 200 COMPLETED"
  - "FeatureStatusResponse.feature_ids / encoder_ids / caches in request order; part 0 stays in feature_id / encoder_id / cache"
  - "JobService.latest_for_feature and composite GET lookup reporting the encoder at the feature's index"
  - "EncoderInfo library and licence fields; ModelInfo.encoder_ids"
  - "API multi-encoder predict refusal (422 incompatible_model) until Phase 9"
  - "No-torch subprocess guard extended to torchvision and safetensors.torch with an encoder_ids POST"
affects: [08-10, 08-13, phase-09-multi-encoder-inference, frontend-api-types]

actuals:
  tokens: 6400
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "encoder_ids is the primary identity; legacy encoder_id is an alias of encoder_ids[0] (part 0 of every response)"
    - "Every requested encoder is validated before any path or job is built; the failing id is named in the error"
    - "Composite jobs are found by exact '+'-token lookup after FEATURE_ID_PATTERN validation"

key-files:
  created:
    - src/backend/tests/test_multi_encoder_api.py
  modified:
    - src/backend/app/schemas/analysis.py
    - src/backend/app/services/analysis_service.py
    - src/backend/app/services/job_service.py
    - src/backend/tests/test_analysis_api.py
    - src/backend/tests/test_tcga_redaction.py

key-decisions:
  - "caches lists only the already-cached parts in request order; missing parts are visible through feature_ids/encoder_ids and the single job"
  - "Single-feature GET also fills feature_ids/encoder_ids (and caches when completed) with that one part, so clients read one shape"
  - "_encoder prefixes the encoder id onto an unavailable reason that does not already name it (checksum failure)"
  - "license_url is declared an allowed URL field in the GET-body privacy scan; it is the only intentional public URL"

patterns-established:
  - "Synthetic encoder specs via dataclasses.replace + monkeypatch.setitem(ENCODER_SPECS) with dummy weight files"
  - "Synthetic two-encoder 1.1 checkpoints written with a torch helper inside the test process only"

requirements-completed: [ENC-03, ENC-04]

coverage:
  - id: D1
    description: "encoder_ids request with per-id validation, one composite job keyed by sorted missing feature ids, 200 COMPLETED when all cached, composite GET"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_get_feature_finds_composite_job"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_extract_accepts_encoder_ids_and_legacy_encoder_id"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_multi_dedup_uses_sorted_missing_feature_ids"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_all_cached_returns_200_completed"
        status: pass
    human_judgment: false
  - id: D2
    description: "Request validation (duplicates, five ids, bad pattern, both fields), first failing id named, NC encoder without acceptance is 409 encoder_unavailable"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_encoder_ids_validation"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_first_failing_encoder_id_is_named"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_nc_encoder_without_acceptance_is_409_encoder_unavailable"
        status: pass
    human_judgment: false
  - id: D3
    description: "Encoder catalogue licence fields, ModelInfo.encoder_ids, and the API multi-encoder predict refusal before any job"
    requirement: ENC-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_encoders_catalogue_lists_dual_specs_after_default"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_models_expose_encoder_ids"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_multi_encoder_api.py#test_predict_refuses_multi_encoder_model"
        status: pass
    human_judgment: false
  - id: D4
    description: "API process stays free of torch, torchvision, timm and safetensors.torch while serving catalogue, models, status and an encoder_ids POST"
    requirement: ENC-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
    human_judgment: false

duration: 21min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 09: Multi-encoder API Summary

**`encoder_ids` on the torch-free extract endpoint: per-id validation, one composite-keyed job for the missing parts, composite GET, licence fields in the catalogue, `ModelInfo.encoder_ids`, and a 422 refusal of multi-encoder prediction until Phase 9**

## Performance

- **Duration:** 21 min
- **Started:** 2026-10-17T06:36:00Z
- **Completed:** 2026-10-17T06:57:44Z
- **Tasks:** 2 (tracer + one TDD task)
- **Files modified:** 6 (1 created)

## Accomplishments
- `FeatureExtractionRequest.encoder_ids` (1-4 unique ids matching `^[a-z0-9][a-z0-9_]{0,63}$`) with a mutual-exclusion validator against an explicitly set legacy `encoder_id`; `{encoder_id: X}` and `{encoder_ids: [X]}` give the same feature id, dedup key and job.
- `submit_feature_extraction` validates every id in request order (first failure names its id), returns 200 COMPLETED when all caches exist, otherwise submits exactly one job under `feature_job_key(missing_feature_ids)` whose spec carries only the missing `encoder_ids` / `feature_ids` with `encoder_id == encoder_ids[0]`. Repeats, reorders and supersets with a cached extra part map to the same job; overlapping different sets make a second job.
- `get_feature` falls back to `JobService.latest_for_feature` (exact `+`-token lookup restricted to `feature_extraction` jobs) after pattern validation and reports the encoder at the feature's index.
- `EncoderInfo` gains library and the five licence fields; `ModelInfo.encoder_ids` falls back to `[encoder_id]`; `submit_prediction` raises `IncompatibleModelError("Multi-encoder inference is not available in this version.")` right after `load_contract`, before any compatibility check or job. `inference/pipeline.py` is untouched.
- Tracer feedback gate: pre-approved by the user's standing Phase 8 decision; the tracer verify (`test_multi_encoder_api.py` + `test_analysis_api.py`, 40 passed) was re-run green before expansion.

## Task Commits

1. **Task 1 (tracer): Composite extraction end to end** - `7e4b2bb` (feat)
2. **Task 2 (tdd) RED: licence fields, model encoder_ids, predict guard, validation, no-torch guard** - `03d712f` (test)
3. **Task 2 (tdd) GREEN: implementation** - `fbba3b1` (feat)

**Plan metadata:** recorded in the docs(08-09) commit that follows.

## Files Created/Modified
- `src/backend/app/schemas/analysis.py` - `encoder_ids` request field and validator, multi-part status fields, licence/library fields, `ModelInfo.encoder_ids`
- `src/backend/app/services/analysis_service.py` - multi-encoder submit, composite GET, licence fields in the catalogue, predict guard, `_job_encoder_id`
- `src/backend/app/services/job_service.py` - `latest_for_feature`
- `src/backend/tests/test_multi_encoder_api.py` - 19 new ENC-03 API test cases (new file)
- `src/backend/tests/test_analysis_api.py` - subprocess guard also POSTs `encoder_ids` and asserts torchvision and safetensors.torch are absent
- `src/backend/tests/test_tcga_redaction.py` - privacy scan of GET bodies allows `license_url`

## Decisions Made
- `caches` holds only the cached parts (request order); missing parts are identified through `feature_ids` / `encoder_ids` and the shared job.
- Single-feature GET fills the list fields with its own part so clients see one response shape.
- `_encoder` adds the encoder id to an unavailable reason that does not name it, so "naming the first failing id" also holds for checksum failures.
- In the subprocess guard the worker is disabled (`ai_worker_enabled=False`) so an installed real encoder cannot start a real extraction job during the test; the API process import set is unaffected.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Privacy scan of every GET body rejected `license_url`**
- **Found during:** Task 2 (full backend suite after adding the licence fields)
- **Issue:** `test_tcga_redaction.py::test_no_barcode_uuid_filename_or_path_in_api_bodies` scans every GET body with no allowed URL fields, so the D-31 `license_url` values failed it (`URL_OUTSIDE_ALLOWED_FIELD` at `/1/license_url`, `/2/license_url`).
- **Fix:** passed `url_fields={"license_url"}` to that scan, with a comment; no scanner was weakened (the allowlist is the scanner's own documented mechanism) and no other URL is allowed.
- **Files modified:** `src/backend/tests/test_tcga_redaction.py` (not in the plan's file list)
- **Verification:** full backend suite passes
- **Committed in:** `fbba3b1`

**2. [Rule 3 - Blocking] Test fixture needed a registered slide**
- **Found during:** Task 2 RED run
- **Issue:** the synthetic-models client fixture built its own app without the `wsi_path` fixture, so no slide existed.
- **Fix:** the fixture now depends on `wsi_path`.
- **Files modified:** `src/backend/tests/test_multi_encoder_api.py`
- **Committed in:** `03d712f`

---

**Total deviations:** 2 auto-fixed (2 blocking)
**Impact on plan:** both necessary to land D-31 and its tests; no scope creep.

## Issues Encountered
None. RED failures were the expected ones (missing licence fields, missing `encoder_ids`, predict refused later than D-33 wants); the validation, NC-409 and subprocess tests already passed because 08-04/08-06 and Task 1 supplied their behaviour.

## Verification
- `cd src/backend && .venv/bin/python -m pytest -q`: green (196 tests = 177 baseline + 19 new).
- `cd src/ai && pytest tests/test_inference.py -k multi_encoder`: green (Phase 5 pipeline guard untouched); `git diff --stat -- src/ai/wsi_ai/inference/pipeline.py` is empty.
- Acceptance greps: `feature_job_key` count 2 in `analysis_service.py`, `def latest_for_feature` count 1, the D-33 message count 1, `safetensors.torch` in `test_analysis_api.py` count 1.

## TDD Gate Compliance
RED `03d712f` (test) precedes GREEN `fbba3b1` (feat) for Task 2. No refactor commit.

## User Setup Required
None - no external service configuration required. No new `WSI_` setting was introduced (D-34), so `.env.example` needs no edit.

## Known Stubs
None.

## Threat Flags
None beyond the plan's threat register (T-08-21..T-08-26 are mitigated as listed: pattern/unique/length validation, composite dedup key, pattern-checked bound-parameter lookup, sha-bound licence availability, extended import guard, predict refusal).

## Next Phase Readiness
- Frontend types in `src/frontend/src/services/api.ts` still need the optional mirror fields (D-31); this plan did not touch the frontend.
- Phase 9 must delete or invert the API predict guard and `test_predict_refuses_multi_encoder_model` when multi-encoder inference lands (09-02).

## Self-Check: PASSED

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
