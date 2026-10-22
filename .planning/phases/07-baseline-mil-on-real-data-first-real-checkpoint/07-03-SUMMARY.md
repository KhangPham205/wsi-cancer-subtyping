---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 03
subsystem: inference
tags: [calibration, model-confidence, confidence-formatter, model-card, xr-11, r-30, r-44, phase10-gate]

requires:
  - phase: 06-tcga-nsclc-data-pipeline
    provides: public_dataset_summary allowlist projection, TCGA_ACKNOWLEDGEMENT / GDC_CITATION, privacy.scan_public_payload
provides:
  - "result.json keys calibration {method, temperature, source} and calibrated_class_probabilities (null without a contract temperature); no key named calibrated anywhere"
  - "Prediction.calibrated_probabilities(temperature) = NumPy softmax(logits / T)"
  - "wsi_ai.inference.results.model_confidence(result) -> (value, is_calibrated), the only calibrated-ness rule"
  - "wsi_ai.inference.results.format_confidence_percent(value, lang), stdlib-only exact-binary ROUND_HALF_UP"
  - "src/ai/tests/fixtures/confidence_format_cases.json (confidence-format-cases/1.0), shared with Phases 10, 13, 15, 17"
  - "wsi_ai.models.model_card: build_model_card, build_synthetic_card, validate_model_card, load_model_card (torch-free, model-card/1.0)"
affects: [07-06, 07-07, 07-15, 07-18, phase-09, phase-10, phase-12, phase-13, phase-15, phase-16, phase-17]

actuals:
  tokens: 14012
  tasks: 3
  commits: 7

tech-stack:
  added: []
  patterns:
    - "One helper owns each cross-surface rule (model_confidence for calibrated-ness, format_confidence_percent for display text)"
    - "Model card bound to its checkpoint by weights_sha256; a stale or invalid card loads as None"
    - "Shared JSON case file read by Python and (later) TypeScript tests"

key-files:
  created:
    - src/ai/tests/fixtures/confidence_format_cases.json
    - src/ai/tests/test_confidence_format.py
    - src/ai/wsi_ai/models/model_card.py
    - src/ai/tests/test_model_card.py
  modified:
    - src/ai/wsi_ai/inference/predictor.py
    - src/ai/wsi_ai/inference/pipeline.py
    - src/ai/wsi_ai/inference/results.py
    - src/ai/tests/test_inference.py

key-decisions:
  - "build_model_card keeps the D-30 signature plus keyword-only contract_sha256 and created_at; build_synthetic_card(contract, *, contract_sha256) produces the minimal SYNTHETIC-TESTED card for --allow-synthetic (reversible)"
  - "Brier convention (mean summed squared error, halved for two classes) is stated in calibration.note (C-09)"
  - "load_model_card validates the card against the checkpoint contract read with read_contract, so an invalid checkpoint.json also yields None"
  - "ValueError (not TypeError) is kept for a non-numeric temperature and a non-numeric confidence value, as the plan specifies; ruff TRY004 is suppressed with a noqa"

patterns-established:
  - "Exact-binary rounding: Decimal(value) * 100 quantized half-up at 0.1, never Decimal(str(value)) or float multiplication"
  - "Privacy scan on public cards with forbid_internal_ids=True and URLs only in acknowledgement, attribution and gdc_citation"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "Calibrated probabilities end to end: contract temperature -> Prediction.calibrated_probabilities -> result.json calibration + calibrated_class_probabilities; raw class_probabilities, argmax, inference_id and pipeline version unchanged; no calibrated key"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#test_calibrated_probabilities_when_contract_has_temperature"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#test_no_calibration_keys_without_temperature"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_inference.py#test_calibrated_keys_follow_class_order_and_ties"
        status: pass
    human_judgment: false
  - id: D2
    description: "model_confidence(result) single rule: calibrated value when present and non-null, raw otherwise, legacy results included"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference.py#test_model_confidence_helper_calibrated_raw_and_legacy"
        status: pass
    human_judgment: false
  - id: D3
    description: "format_confidence_percent stdlib-only exact-binary ROUND_HALF_UP formatter (EN dot, VI comma, -0.0 normalised, strict validation) and the 13-row shared case file with mandatory trap rows"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_confidence_format.py#test_shared_case_file_en_vi"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_confidence_format.py#test_exact_binary_rounding_traps"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_confidence_format.py#test_case_file_schema"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_confidence_format.py#test_formatter_stdlib_only"
        status: pass
    human_judgment: false
  - id: D4
    description: "Torch-free model_card.py: build/validate/load model-card/1.0 bound to weights_sha256, privacy-scanned, trained-card requirements, synthetic honesty level, forward-compatible loading"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py (17 tests incl. test_trained_card_requires_cv_calibration_refit, test_card_weights_sha_must_equal_contract, test_load_model_card_none_when_missing_invalid_or_stale_sha, test_load_model_card_ignores_unknown_keys)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_model_card_module_is_torch_free"
        status: pass
    human_judgment: false

duration: ~10 min (continuation after the tracer gate; Task 1 ran in the prior session)
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 03: Calibrated confidence contract and model card Summary

**Temperature-calibrated probabilities in result.json read through one `model_confidence()` rule, a stdlib-only exact-binary `format_confidence_percent()` with a shared 13-row case file, and a torch-free `model_card.py` that cannot describe another checkpoint.**

## Performance

- **Duration:** about 10 min for this continuation (Task 1 was committed earlier and approved at the tracer gate)
- **Started (continuation):** 2026-10-15T08:29:59Z
- **Completed:** 2026-10-15T08:40Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 8 (4 created, 4 modified)

## Accomplishments

- A checkpoint whose contract carries `calibration {method: temperature, temperature: T}` now yields `calibration` and `calibrated_class_probabilities` (`softmax(logits / T)`, keyed like `class_probabilities`) in `result.json`; without calibration both keys are `null`. Raw probabilities, argmax, `compute_inference_id` and `INFERENCE_PIPELINE_VERSION` ("1.0.0") are untouched, and no key named `calibrated` exists anywhere (R-30).
- `model_confidence(result)` is the single calibrated-ness rule (calibrated value when the map is present and non-null, raw otherwise, legacy results included).
- `format_confidence_percent(value, lang)` lives in the torch-free `results.py` and uses only `decimal` and builtins. It rounds the exact binary value half-up at 0.1 (0.6785 -> 67.8%, 0.8755 -> 87.5%, where ICU and `Decimal(str(v))` give 67.9% and 87.6%), always shows one decimal, uses a comma for VI, and renders -0.0 as 0.0%.
- `src/ai/tests/fixtures/confidence_format_cases.json` (`confidence-format-cases/1.0`) holds the 13 D-37 rows plus the rule header; `test_case_file_schema` fails if a mandatory row (0.874, 0, 1, 0.6785, 0.8755, -0.0) is removed.
- `model_card.py` builds `model-card/1.0` (D-30), validates it (privacy scan with `forbid_internal_ids=True`, URLs only in acknowledgement/attribution/gdc_citation, trained-card requirements, weights sha binding, held-out honesty, synthetic honesty level) and loads it as `None` whenever the card is missing, zero-byte, invalid, stale or for a different checkpoint, ignoring unknown keys so `model-card/1.1` and `/1.2` stay loadable.

## Task Commits

1. **Task 1 (tracer): Calibrated probabilities end to end** - `33ab9af` (feat). User approved the tracer slice at the feedback gate; autonomous mode then continued.
2. **Task 2: format_confidence_percent and shared case file** - RED `644d0a5` (test), GREEN `bf1974d` (feat)
3. **Task 3: model_card.py** - RED `7a76ed9` (test), GREEN `065e4a5` (feat)

**Plan metadata:** recorded in the docs commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `src/ai/wsi_ai/inference/predictor.py` - `Prediction.calibrated_probabilities(temperature)`
- `src/ai/wsi_ai/inference/pipeline.py` - writes `calibration` and `calibrated_class_probabilities` next to `class_probabilities`
- `src/ai/wsi_ai/inference/results.py` - `model_confidence`, `format_confidence_percent`
- `src/ai/tests/test_inference.py` - four calibration/ordering tests
- `src/ai/tests/fixtures/confidence_format_cases.json` - shared case file
- `src/ai/tests/test_confidence_format.py` - formatter and case-file tests
- `src/ai/wsi_ai/models/model_card.py` - build/validate/load model card
- `src/ai/tests/test_model_card.py` - 17 model card tests (synthetic contracts and summaries only)

## Decisions Made

- `build_model_card` adds keyword-only `contract_sha256` and `created_at`; `build_synthetic_card` produces the minimal SYNTHETIC-TESTED card for `--allow-synthetic` (D-31). Rated reversible.
- The Brier convention is appended to `calibration.note` (C-09).
- `load_model_card` reads the contract with `read_contract` and validates the card against it, so a card next to an unreadable or invalid `checkpoint.json` is also refused.
- A trained card is built only from a contract that has `training.refit` and `calibration`; a fold checkpoint raises `ValueError` ("fold checkpoint") in the builder and fails `validate_model_card` against the same contract.
- `provenance.task_config_sha256` comes from the refit run manifest's `config.sha256`; `run_manifest_sha256` is the sha256 of the refit manifest's canonical JSON.

## Deviations from Plan

None - plan executed exactly as written. Task 2 and Task 3 followed RED (test commit, failing) then GREEN (implementation commit). Two `# noqa: TRY004` suppressions keep the `ValueError` the plan specifies for a non-numeric input.

**Total deviations:** 0
**Impact on plan:** none.

## Issues Encountered

- Pre-existing ruff findings in files touched here (import order, C408 `dict()` calls, RUF009) were left alone as out of scope; new modules were import-sorted. `ruff format` is not enforced by the repository (existing code uses 120-column lines).

## Verification

- `tests/test_inference.py` (17), `tests/test_confidence_format.py` and `tests/test_model_card.py` pass.
- Full `src/ai` suite: 1230 passed, 1 skipped (Linux /proc test), 0 failed.
- `import wsi_ai.models.model_card, wsi_ai.inference.results` leaves `torch` out of `sys.modules`.
- Acceptance greps: one `def calibrated_probabilities`, one `def model_confidence`, one `def format_confidence_percent`, `INFERENCE_PIPELINE_VERSION = "1.0.0"` still present, four model-card functions defined, case file has 13 rows and the right schema.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or file-access surface; the model card is a local JSON file read from the trusted registry directory and scanned by the existing privacy scanner (T-07-16 to T-07-19 mitigated as planned).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- **Phase 10 gate (10-01) is open.** The partial-plan gate it hard-depends on (the 07-03 code tasks: `model_confidence`, `format_confidence_percent`, the shared case file, `model_card.py` with `load_model_card`) has landed and passes in the full suite.
- 07-06, 07-07, 07-15 and 07-18 can produce the `cv_summary`, `calibration`, `bias` and run-manifest inputs `build_model_card` reads; `register_model.py` (D-31) supplies `contract_sha256`.
- The Phase 7 AnalysisPanel adds no TypeScript formatter; Phase 10 reads the same case file with `toFixed(3)` pre-rounding.

## Self-Check: PASSED

- Created files exist: `src/ai/wsi_ai/models/model_card.py`, `src/ai/tests/test_model_card.py`, `src/ai/tests/test_confidence_format.py`, `src/ai/tests/fixtures/confidence_format_cases.json`.
- Commits found in git log: `33ab9af`, `644d0a5`, `bf1974d`, `7a76ed9`, `065e4a5`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
