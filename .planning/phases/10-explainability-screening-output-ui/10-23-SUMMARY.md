---
phase: 10-explainability-screening-output-ui
plan: 23
subsystem: api
tags: [fastapi, screening, model-confidence, r-30, r-21, safety-texts, etag]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-21 ScreeningService(settings, analysis_service, safety_texts) with _lookup_model/_read_card/load_card, 10-14 require_fresh_inference, 10-05 SafetyTexts, 10-10 heatmap library"
provides:
  - "GET /api/inference/{inference_id}/screening?lang=en|vi returning screening/1 (D-21) with an sc1 content-hash ETag and 304 after the fresh check"
  - "ScreeningService.screening, screening_etag, _class_display, _scope_text, _band, _card_summary, _heatmap_block"
  - "ScreeningResponse and nested views (extra=forbid) in schemas/explainability.py"
affects: [10-24 screening hooks and client types, 10-01 backend closure privacy scan, Phase 14 safety-text v1 switch, Phase 15 Insight and PDF scope reuse]

actuals:
  tokens: 10000
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Calibrated-ness decided only by wsi_ai.inference.results.model_confidence; confidence_kind, raw_probabilities and the calibration echo follow its second return value"
    - "Scope text and class display names come from the served safety texts first (tasks.<task_id>.* keys), then the card, then the raw name; the card scope_statement is never read"
    - "A missing, invalid or hidden card and any HeatmapError degrade to an available:false block with a reason code, never a failed response"
    - "sc1 ETag hashes inference_id, lang, the card bytes actually read (or none), the texts sha256 and the schema version"

key-files:
  created: []
  modified:
    - src/backend/app/services/screening_service.py
    - src/backend/app/api/routes/screening.py
    - src/backend/app/schemas/explainability.py
    - src/backend/tests/test_screening_api.py

key-decisions:
  - "Safety-text v1 keys are read as flat dotted texts keys (tasks.<task_id>.scope, tasks.<task_id>.class_display.<label>) through SafetyTexts.keys()/get(), the same dotted style as the v0 model_confidence_meaning.* keys, so no SafetyTexts API change was needed"
  - "class_display_unverified for names that come from the card is true unless the card's vi_status (or the inner vi_review) says REVIEWED, so a card with no review status is treated as unreviewed rather than assumed reviewed"
  - "cv_roc_auc is projected only when the card's cv_estimate.metric is roc_auc or absent, so a different metric is never labelled ROC-AUC"
  - "The calibration echo (method, temperature, source) is emitted only when model_confidence reports calibrated; a result with a calibration block but no calibrated probabilities stays uncalibrated with calibration null"
  - "Heatmap available:true requires the manifest, the attention and grid_from_manifest to agree, so true means the heatmap routes will answer"

patterns-established:
  - "Screening body is built before If-None-Match is compared, so 304 can only confirm an inference that is fresh right now"

requirements-completed: [XAI-04]

coverage:
  - id: D1
    description: "GET /api/inference/{id}/screening returns screening/1 for an uncalibrated synthetic inference with the safety-text scope, SYNTHETIC-TESTED honesty, null band, heatmap available and an sc1 ETag"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_uncalibrated"
        status: pass
    human_judgment: false
  - id: D2
    description: "Confidence is decided only by model_confidence: calibrated results serve calibrated probabilities with raw probabilities and the calibration echo, and a calibration block without calibrated probabilities stays uncalibrated (R-30)"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_calibrated_uses_model_confidence"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_calibration_block_ignored_without_calibrated_probabilities"
        status: pass
    human_judgment: false
  - id: D3
    description: "Scope text and class display names follow D-23 precedence (v1 task keys, card names, raw names), never use the card scope statement, and flag unreviewed VI names"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_scope_text_from_safety_texts"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_scope_uses_v1_task_key_when_present"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_vi_class_names_unverified"
        status: pass
    human_judgment: false
  - id: D4
    description: "Card and heatmap problems degrade to available:false with a reason; honesty_level is null without a card for a non-synthetic model and SYNTHETIC-TESTED for a synthetic one"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_without_card"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_invalid_card_degrades_not_fails"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_heatmap_unavailable_reason"
        status: pass
    human_judgment: false
  - id: D5
    description: "band is null unless the card defines thresholds (top-level confidence_bands first, then calibration.confidence_bands); invented or malformed thresholds are ignored"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_band_only_with_card_thresholds"
        status: pass
    human_judgment: false
  - id: D6
    description: "The sc1 ETag changes when the card bytes, the language or the served texts change; 304 is answered only after the fresh check (stale 409 and hidden 404 win over a matching validator)"
    requirement: XAI-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_etag_changes_when_card_replaced"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_screening_api.py#test_screening_stale_and_hidden"
        status: pass
    human_judgment: false

duration: 7 min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 23: Screening payload endpoint Summary

**`GET /api/inference/{id}/screening` serving screening/1 with confidence decided only by `model_confidence()`, scope text and class names from the served safety texts, honest card and heatmap degradation, and a content-hash sc1 ETag**

## Performance

- **Duration:** 7 min
- **Started:** 2026-10-19T13:24:15Z
- **Completed:** 2026-10-19T13:31:29Z
- **Tasks:** 2
- **Files modified:** 4

## Accomplishments

- `ScreeningService.screening(inference_id, lang)` returns the D-21 body and the sc1 ETag. It runs `require_fresh_inference` first, so an unknown (404), hidden synthetic (404) or stale (409) inference is answered before anything else. The result is read with `.get()` defaults, so pipeline 1.0 and 1.1 results both work.
- R-30: `model_confidence(result)` is the only calibration test. When calibrated, `confidence` is `calibrated_class_probabilities`, `raw_probabilities` is `class_probabilities` and the `calibration` echo is served; otherwise `confidence` is the raw softmax with `raw_probabilities` and `calibration` null. No code reads a `calibrated` key or branches on `calibration.method`.
- R-21: scope text and class display names come from the served safety texts (`tasks.<task_id>.scope` and `...class_display.<label>` keys when present, else `scope_note` with `{class_list}` joined by " and " / " và "), then the card's `class_display_names[cls][lang]` (iterating `class_names`, so `vi_review` is never a class), then the raw name. The card's `task.scope_statement` is never read.
- Card problems (model unknown, hidden, card missing, card invalid) become `model_card {available: false, reason: <error code>}`; `honesty_level` falls back to SYNTHETIC-TESTED for a synthetic model and null otherwise. Any `HeatmapError`, or a missing manifest, becomes `heatmap {available: false, reason}`.
- `band` is null unless the card defines `confidence_bands` (top-level first, then `calibration.confidence_bands`); malformed entries are ignored and a confidence below every threshold stays null.
- The route validates `lang` as `Literal["en", "vi"]` (422 otherwise), sets `ETag` and `Cache-Control: private, no-cache`, and answers 304 only after the body (and therefore the fresh check) has been built.

## Task Commits

1. **Task 1 (tracer): An uncalibrated synthetic inference yields a screening/1 payload with the safety-text scope and an sc1 ETag** - `f56f794` (feat)
2. **Task 2: Calibration, scope and class-name sources, card and heatmap degradation, bands and ETag changes** - `621f189` (test)

**Plan metadata:** recorded in the `docs(10-23)` commit that follows this file.

_Task 2 is tests only: the tracer commit already carried the full hardened implementation (class-display precedence, scope, band, degradation, ETag), so the Task 2 tests passed on their first run. As a substitute for a RED run, three deliberate mutations of the service (a wrong band for card-less results, a hard-coded scope string, a hard-coded VI-reviewed flag) were applied and made four tests fail; the service was restored byte for byte before the commit._

## Tracer gate

The tracer feedback gate ran in its autonomous form per the user decision of 2026-10-19: after committing Task 1, its `<verify>` (`pytest tests/test_screening_api.py -q`) was re-run end to end, passed, and the run logged "Tracer verified end-to-end - expanding" before Task 2.

## Files Created/Modified

- `src/backend/app/services/screening_service.py` - `screening`, `screening_etag`, `_screening_card`, `_class_display`, `_scope_text`, `_band`, `_card_summary`, `_heatmap_block`, `_confidence_bands`, `_probabilities`
- `src/backend/app/api/routes/screening.py` - the `/inference/{inference_id}/screening` route
- `src/backend/app/schemas/explainability.py` - `SCREENING_SCHEMA_VERSION`, `ScreeningResponse` and nested views, all `extra="forbid"`
- `src/backend/tests/test_screening_api.py` - 14 new screening tests (tracer plus the 13 Task 2 tests)

## Decisions Made

See `key-decisions` above. Two amendments from the plan output section:

- **Amendment 14 (D-32):** the screening scope is read from `app.state.safety_texts` through the one object `ScreeningService` shares with the safety-texts route. Switching `app.state.safety_texts` to the Phase 13 (v1) texts therefore switches the screening scope, class display names and `texts_version`/`texts_sha256` (and, through the sha256, the ETag) with no further change. The test swaps that object on the service to prove the `tasks.<task_id>.*` precedence.
- **Amendment 15:** the PDF report must take its scope text and class display names from the same keys and the same precedence (`tasks.<task_id>.scope` / `class_display.<label>` first, then `scope_note`; card names second; raw name last). `_scope_text` and `_class_display` are the single backend implementation to reuse, so the Screening tab, the Insight and the PDF cannot contradict each other.

## Deviations from Plan

None - plan executed exactly as written.

Notes on interpretation, none of which changed a plan truth:

- The plan's vi unverified wording ("card vi_status == UNVERIFIED") was implemented as "the card does not say REVIEWED" (see key-decisions). For every validated card (status UNVERIFIED or REVIEWED) the two agree; a card with no status is treated as unreviewed.
- The sc1 ETag follows the plan formula exactly, so a missing card and an invalid card both hash `none`. If a card moves from missing to invalid (or back) while the texts and language stay the same, the ETag does not change although `model_card.reason` does. Phase 16's atomic card replacement changes the card bytes and is covered; this missing-to-invalid case is an accepted limit of the specified formula.
- The tracer test asserts `predicted_confidence` equals the served `confidence` value (the raw softmax map for an uncalibrated result) rather than re-reading `result.json`; the calibrated test compares against `result.json` directly.

## Issues Encountered

- While checking whether the ruff findings in the touched files pre-dated this plan, I ran a bare `git stash` by mistake. It stashed the plan's uncommitted edits (the stash list was empty beforehand, so the top entry was mine); I restored it immediately with `git stash pop` and confirmed all five modified files returned and nothing under `.planning/phases/16-*` was involved. No work was lost. The ruff findings (B008 on `Depends` defaults in this route file and an I001 import-order note in `screening_service.py`) pre-date this plan and were left alone.

## Known Stubs

None. No placeholder values flow to a response; `None` fields are the documented "unavailable" values.

## Threat Flags

None. The new endpoint is the one the plan's threat model already covers (T-10-23-01..04): `model_confidence` only with null bands, card-derived honesty with null without a card, no filesystem paths in the body (the tracer test runs `scan_public_payload` on it), and `require_fresh_inference` before any id use.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The 10-24 hook and client types can bind to `screening/1` as served; all fields are always present (nullable where documented).
- 10-01 (backend closure) should include this route in its full privacy scan and its R-47 and ETag cross-checks.
- Full backend suite is green after the plan (`cd src/backend && .venv/bin/python -m pytest -q`), including `test_tcga_redaction.py` (the `inference_id` path parameter was already covered).

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

- `src/backend/app/services/screening_service.py`, `src/backend/app/api/routes/screening.py`, `src/backend/app/schemas/explainability.py`, `src/backend/tests/test_screening_api.py` exist on disk.
- Commits `f56f794` and `621f189` are present in `git log`.
- Acceptance criteria re-run: `model_confidence(` appears once in the service; the calibration-key grep prints 0; `"safety_texts:scope_note"` appears once; `tests/test_screening_api.py` passes (26 tests) and the full backend suite is green.
