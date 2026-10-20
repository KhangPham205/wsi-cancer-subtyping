---
phase: 10-explainability-screening-output-ui
plan: 21
subsystem: api
tags: [fastapi, model-card, projection, about-data, etag, privacy]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-17 explainability router/schemas, 10-14 safety-texts route and startup app.state.safety_texts, 10-09 V0-shape card fixture and write_synthetic_inference(card=...)"
provides:
  - "GET /api/models/{model_id}/card -> model-card-view/1 (ModelCardView), mc1 content-hash ETag, 304, private no-cache"
  - "GET /api/about/data -> about-data/1 (AboutDataResponse) from the Phase 6 constants"
  - "ScreeningService(settings, analysis_service, safety_texts): _lookup_model, _read_card, load_card, card_etag, project_card, card_body, about_data (screening added in 10-23)"
  - "app.state.screening_service built in the lifespan with the startup safety-texts object; deps.get_screening_service"
affects: [10-22, 10-23, 10-24, 16-02, 15]

actuals:
  tokens: 10076
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Tolerant explicit projection: every card field is read with a typed .get() helper; unknown keys never reach the body"
    - "Digest scrubbing: every full 64-hex string in the projected body is cut to its 12-character prefix, including in pass-through blocks"
    - "Contract-bound card read: validate_model_card(card, contract=contract), so a stale-weights card is 409 model_card_invalid, not missing"

key-files:
  created:
    - src/backend/app/services/screening_service.py
    - src/backend/app/api/routes/screening.py
    - src/backend/tests/test_screening_api.py
    - src/backend/tests/test_about_data_api.py
  modified:
    - src/backend/app/schemas/explainability.py
    - src/backend/app/main.py
    - src/backend/app/api/deps.py
    - src/backend/tests/test_tcga_redaction.py

key-decisions:
  - "_read_card validates with the model's contract (validate_model_card(card, contract=contract)), so a card whose weights hash, model id or architecture description no longer matches checkpoint.json is reported 409 model_card_invalid instead of being served or nulled"
  - "Every full 64-hex digest in the projected body is shortened to its 12-character prefix, including protocol.*_sha256, calibration and provenance.task_config_sha256, so the 'no 64-hex anywhere' truth holds for the real V0 card, not only for the synthetic one"
  - "A held_out_test block without text gets HELD_OUT_NOT_EVALUATED only while status is not_yet_evaluated; an evaluated block without text stays null rather than claiming 'not yet evaluated'"
  - "About data has no ETag: the body is two constants, so it only carries Cache-Control private, no-cache (D-57)"
  - "validate_model_card messages are capped at 3, 300 characters each, and replaced by 'invalid model card' when scan_public_payload flags the message (R-28); the scanner flags a message only when it is path-like, so the pointer of a leaking field must be at least two segments deep to be replaced"

patterns-established:
  - "New GET path parameters need an entry in UNKNOWN_IDS of test_tcga_redaction.py (model_id added)"
  - "A public JSON body that legitimately carries URLs/DOIs must be added to the url_fields set of the redaction scan (acknowledgement, gdc_citation added)"

requirements-completed: [XAI-04]

coverage:
  - id: D1
    description: "Model card served as an explicit model-card-view/1 projection with a 12-character weights prefix and no 64-hex string, validated against the checkpoint contract"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_prefix_only_no_paths"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_v0_shape"
        status: pass
    human_judgment: false
  - id: D2
    description: "Projection tolerates the real V0 card shape (class_display_names from class_names, vi_review as vi_status, dict n_patients, null n_slides, top-level held_out_test, cv_estimate, calibration qualification) and drops unknown held_out_test keys"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_v0_shape"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_evaluated_generic"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every card error path answers its documented code: 404 model_unavailable (unknown, hidden synthetic, corrupt checkpoint, no exception text), 404 model_card_not_found, 409 model_card_invalid (capped, scanned, malformed JSON, stale weights)"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_missing_404"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_invalid_409"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_invalid_message_with_path_like_text_is_replaced"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_checkpoint_error_404_model_unavailable"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_synthetic_hidden_without_flag"
        status: pass
    human_judgment: false
  - id: D4
    description: "mc1 content-hash ETag changes on atomic card replacement; 304 only after lookup and read; Cache-Control private, no-cache"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_etag_changes_when_card_replaced"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_304_is_answered_only_after_lookup_and_read"
        status: pass
    human_judgment: false
  - id: D5
    description: "About data served from the imported Phase 6 constants, extra=forbid, no ETag, privacy-clean"
    requirement: "XAI-04"
    verification:
      - kind: unit
        ref: "src/backend/tests/test_about_data_api.py#test_about_data_equals_constants_and_passes_privacy_scan"
        status: pass
    human_judgment: false
  - id: D6
    description: "ScreeningService constructed in the lifespan with the same app.state.safety_texts object the safety-texts route serves"
    verification:
      - kind: other
        ref: "grep -c 'app.state.screening_service' src/backend/app/main.py (1); full backend suite green"
        status: pass
    human_judgment: false

duration: 10min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 21: Model card projection and About data Summary

**Tolerant `model-card-view/1` projection of the registered model card (12-character weights prefix, digest-scrubbed, contract-bound validation, mc1 content-hash ETag) and `about-data/1` served from the Phase 6 TCGA constants, through a new `ScreeningService` that shares the startup safety-texts object.**

## Performance

- **Duration:** 10 min
- **Started:** 2026-10-19T13:02Z
- **Completed:** 2026-10-19T13:12Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 8 (4 created, 4 modified)

## Accomplishments

- `GET /api/models/{model_id}/card` returns `model-card-view/1`: an explicit pydantic projection (`ModelCardView` with `ArchitectureView`, `EncoderView`, `TaskView`, `TrainingDataView`, `HeldOutTestSummary`, `MetricsView`, `CvEstimateView`, `ProvenanceView`). It never serves the raw file and carries no full 64-hex digest.
- The projection handles the real V0 shape (research F3): the class list comes from `task.class_names` (the `vi_review` sibling feeds `vi_status`), `held_out_test` is read from the top level with defaults, `n_patients` may be a dict or a number, `n_slides` may be null, `cv_estimate` is carried for the CV row, and `calibration` (qualification, note, transfer_note) passes through. `acknowledgement` and `attribution` are not projected.
- Every error path has its documented code: unknown, hidden-synthetic and corrupt-checkpoint models are a bare 404 `model_unavailable`; an absent card is 404 `model_card_not_found`; malformed JSON, validator errors and a stale-weights card are 409 `model_card_invalid` (at most 3 messages, scanned and capped).
- The ETag is `"mc1-" + sha256(model_id|card_sha256)[:16]` of the bytes read, so an atomic card replacement changes it; 304 is only sent after lookup, read and validation.
- `GET /api/about/data` returns `about-data/1` with `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION` imported from `wsi_ai.datasets.tcga_nsclc` (no copied text), `extra="forbid"`, `private, no-cache`, no ETag.
- `ScreeningService(settings, analysis_service, safety_texts)` is built in the lifespan from the same `app.state.safety_texts` object the safety-texts route serves.

## Task Commits

1. **Task 1 (tracer): the seeded synthetic model's card is served as a model-card-view/1 projection with an mc1 ETag** - `880808d` (feat)
2. **Task 2: real-card tolerance and every card error path** - `df36b95` (test; see Deviations: implementation was already in the tracer commit)
3. **Task 3: About data from the Phase 6 constants** - `767e7a3` (test, RED), `4a597fc` (feat, GREEN)

**Plan metadata:** committed with this SUMMARY (docs: complete plan)

The tracer gate ran in its autonomous form per the user decision of 2026-10-19: after `880808d` the tracer `<verify>` and its three acceptance greps were re-run end to end and passed (`Tracer verified end-to-end — expanding`).

## Files Created/Modified

- `src/backend/app/services/screening_service.py` - `ScreeningService`: lookup, `_read_card`, digest-scrubbed projection, ETag, About data
- `src/backend/app/api/routes/screening.py` - card and About-data routes
- `src/backend/app/schemas/explainability.py` - `ModelCardView` family and `AboutDataResponse`
- `src/backend/app/main.py`, `src/backend/app/api/deps.py` - lifespan wiring, `include_router`, `get_screening_service`
- `src/backend/tests/test_screening_api.py` - 12 card tests (tracer, V0 shape, evaluated, missing, invalid, path-like message, stale weights, checkpoint error, unknown model, hidden synthetic, ETag, 304 ordering)
- `src/backend/tests/test_about_data_api.py` - R-39 About-data test
- `src/backend/tests/test_tcga_redaction.py` - `model_id` added to `UNKNOWN_IDS`; `acknowledgement`/`gdc_citation` allowed as URL fields in the JSON scan

## Decisions Made

- **Contract-bound validation.** `_read_card(model_dir, contract)` calls `validate_model_card(card, contract=contract)`. D-20 names `validate_model_card(card)`; the contract form is a strict superset and is what turns a stale-weights card into a 409 instead of a silently served or nulled one (the very case research Pattern 4 says `load_model_card` hides).
- **Digest scrubbing over the whole body.** D-20 lists `provenance.task_config_sha256` and passes `protocol`/`calibration`/`metrics` through, and the real V0 card holds 64-hex values there (`eval_protocol_sha256`, `cv_split_sha256`, `test_set_sha256`, `task_config_sha256`). The plan truth says no 64-hex string appears anywhere, so `_shorten_digests` cuts every one to its 12-character prefix after projection.
- **`held_out_test` defaults** never claim "not yet evaluated" for an evaluated block that lacks `text`.
- **About data has no ETag**, per D-57.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Redaction scan rejected the About-data URLs**
- **Found during:** Task 3 (full backend suite)
- **Issue:** `test_tcga_redaction.py` GETs every OpenAPI path and scans each JSON body with `url_fields={"license_url"}`; the new `/api/about/data` body legitimately holds the TCGA URL and the GDC DOI, so the test failed. The same test also needs an entry for the new `{model_id}` path parameter.
- **Fix:** Added `model_id` to `UNKNOWN_IDS` (Task 1 commit) and `acknowledgement`/`gdc_citation` to the allowed URL fields of the JSON scan (Task 3 commit).
- **Files modified:** `src/backend/tests/test_tcga_redaction.py`
- **Verification:** `tests/test_tcga_redaction.py` and the full backend suite pass.
- **Committed in:** `880808d`, `4a597fc`

### Process notes (not code deviations)

- **Task 2 had no RED phase.** The tracer commit already implemented the F3 tolerance and the D-20 error rules, so the seven behaviour tests plus five extras passed on their first full run (after fixing test-side fixture details: the contract for the V0-shaped card needed the same cv/calibration keys the card carries, and a path-like validator message needs a pointer at least two segments deep). To check that the tests are not vacuous I temporarily mutated the service (no message cap, no digest scrubbing, no per-class filtering) and confirmed six tests failed, then restored the file. Task 3 followed a normal RED then GREEN sequence.
- Five tests beyond the plan's list were added: path-like message replacement, stale weights, unknown model id, 304 ordering after lookup/read, and the 3-message cap inside `test_card_invalid_409`.

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** The fix is test-side only and necessary for the new public body; no scope creep.

## Issues Encountered

None. The known timing-sensitive `src/ai` tests listed in the phase's deferred-items.md were not run (no `src/ai` file changed).

## Amendments for later plans

- **Additive `cv_estimate` view field (research F3.5):** `ModelCardView.cv_estimate` (`CvEstimateView {metric, mean, ci95, label}`) is carried next to `metrics.cv` so the CV row of the Screening tab and 10-23's `cv_roc_auc` read the model-selection estimate directly.
- **16-02 amendment:** `HeldOutTestSummary` is the Phase 10 view of the top-level `held_out_test` block (`status`, `text`, `test_access_count`, unknown keys dropped). Phase 16 (16-02) extends it additively with a typed `HeldOutTestView` for the `model-card/1.2` block; `ModelCardView.metrics.held_out_test` is where that extension lands, and no 1.2 field is named by Phase 10.

## Known Stubs

None.

## Threat Flags

None. The two new routes are the ones in the plan's threat model (T-10-21-01..04): path traversal is stopped by the registry's id pattern and `resolve_dir` before any read, the body is an explicit projection with digest scrubbing, validator messages are scanned and capped, exception text is never returned, the ETag is a content hash, and hidden synthetic models answer 404.

## User Setup Required

None - no external service configuration required and no new `WSI_*` setting was added.

## Next Phase Readiness

- 10-22/10-23 can add the screening route to `routes/screening.py` and `ScreeningService` (the safety texts object is already stored on the service as `self.safety_texts`).
- Frontend plans can consume `model-card-view/1` and `about-data/1`; `n_patients` is `dict | int | null` and `n_slides` may be null (render "n/a", never 0).

## Self-Check: PASSED

- Files exist: `screening_service.py`, `routes/screening.py`, `test_screening_api.py`, `test_about_data_api.py` (all FOUND).
- Commits `880808d`, `df36b95`, `767e7a3`, `4a597fc` exist in `git log`.
- Acceptance greps: `screening.router` 1, `app.state.screening_service` 1, `load_model_card` 0, `scan_public_payload` 2, `from wsi_ai.datasets.tcga_nsclc import` 1, `cancer.gov` 0.
- `cd src/backend && .venv/bin/python -m pytest tests/test_screening_api.py tests/test_about_data_api.py -q` passes (13 tests) and the full backend suite passes.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
