---
phase: 10-explainability-screening-output-ui
plan: 09
subsystem: testing
tags: [synthetic-fixture, attention-h5, single-reader, model-card-shape, torch-free]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-04 torch-free heatmap library (HeatmapError, AttentionData, grid_from_manifest, descending_rank)"
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-06 wsi_ai.inference.results.load_attention_arrays (the one attention.h5 reader) and attention.h5 schema 1.1"
provides:
  - "heatmap.py: load_attention(path), load_inference_attention(processed_dir, slide_id, inference_id), check_alignment(att, manifest), all wrapping the Phase 9 reader"
  - "inference/synthetic_fixture.py: write_synthetic_inference, write_synthetic_inference_for_manifest, write_synthetic_manifest, SyntheticInferenceFixture, SYNTHETIC_PROVENANCE (torch-free, D-50)"
  - "tests/fixtures/model_card_v0_shape.json: identifier-free card with the registered V0 structure and strings for projection tests"
affects: [10-10, 10-11, 10-12, 10-13, backend heatmap/screening endpoints, E2E seeder (10-D51), frontend ModelCard fixtures]

actuals:
  tokens: 24000
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "One attention.h5 reader: visualization.heatmap wraps inference.results.load_attention_arrays and imports no h5py"
    - "Torch-free seeded fixture writer: manifest + synthetic checkpoint (format 1.1, dummy weights) + completed result.json + Gaussian-peak attention.h5, byte-deterministic (fixed created_at)"
    - "Real card fixtures are produced by an in-memory sanitising copy of the registered card, scanned with scan_public_payload before writing"

key-files:
  created:
    - src/ai/wsi_ai/inference/synthetic_fixture.py
    - src/ai/tests/test_synthetic_fixture.py
    - src/ai/tests/fixtures/model_card_v0_shape.json
  modified:
    - src/ai/wsi_ai/visualization/heatmap.py
    - src/ai/wsi_ai/visualization/__init__.py
    - src/ai/tests/test_visualization_heatmap.py

key-decisions:
  - "Reader branch: Phase 9's load_attention_arrays (09-06) already existed, so load_attention/load_inference_attention WRAP it and open no HDF5 file; no amendment for 09-06 is needed (it is already the single reader). The 'extend heatmap.load_attention' amendment applies only if Phase 10 had landed first, which it did not."
  - "load_attention(path) accepts only the canonical <processed>/<slide_id>/inference/<inference_id>/attention.h5 layout (the wrapped reader is addressed by ids); any other path raises attention_invalid"
  - "class_names come from the file attr only (JSON); the wrapped reader returns file attrs but not per-dataset attrs, so the 'dataset attr' fallback of D-06 is not implemented (the pipeline writes the file attr)"
  - "A malformed inference id or unsafe slide id raises attention_missing (nothing addressable exists); an existing but unreadable or malformed file raises attention_invalid"
  - "class_contribution fixture rows stay proportional to attention: raw = a_i*(logit_c + noise) then a_i*(logit_c - S_c) is added, so each column sums to the logit exactly without the sign-flip risk of rescaling"
  - "with_class_contribution=False mimics a legacy 1.0 inference: no class_contribution/logits datasets, attention_schema_version 1.0, result class_logits null"
  - "The model-card fixture also replaces site and scanner level names in bias_checks.level_counts with site_NN/scanner_NN, beyond the plan's hash/commit/run-id list, to keep institution and scanner identifiers out of a committed file"

patterns-established:
  - "Synthetic labelling on every fixture model: provenance synthetic_test_fixture plus a SYNTHETIC-TESTED card (T-10-09-03)"

requirements-completed: [XAI-01, XAI-02]

coverage:
  - id: D1
    description: "A single attention.h5 reader (wrapping Phase 9's) returns validated AttentionData for 1.0 and 1.1 files, rejects missing, non-arange, non-finite, sum != 1 and inconsistent class_names, and check_alignment raises manifest_mismatch on a count or coordinate difference"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_load_attention_v10_and_v11, test_check_alignment_mismatch, test_load_attention_rejects_invalid, test_load_attention_missing_and_non_canonical_paths, test_single_attention_reader"
        status: pass
    human_judgment: false
  - id: D2
    description: "write_synthetic_inference is torch-free and writes artifacts the existing readers accept, with a rank-1 Gaussian peak, contribution columns summing to the logits, calibrated/card/no-attention/overlap/existing-manifest modes, all labelled synthetic"
    requirement: XAI-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_synthetic_fixture.py#test_fixture_loads_via_existing_readers, test_fixture_peak_is_rank1, test_fixture_contribution_sums_to_logits, test_fixture_is_labelled_synthetic, test_fixture_card_modes, test_fixture_calibrated_mode, test_fixture_without_attention, test_fixture_overlapping_grid, test_for_manifest_reuses_an_existing_manifest, test_fixture_is_torch_free"
        status: pass
    human_judgment: false
  - id: D3
    description: "Committed real-V0-shaped card fixture passes validate_model_card and scan_public_payload(forbid_internal_ids=True), carries the vi_review sibling key, top-level held_out_test and confidence_bands, null n_slides, dict n_patients, label_source, cv_estimate and calibration.qualification, and no barcode or real hash"
    requirement: XAI-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_synthetic_fixture.py#test_v0_shape_card_fixture_is_valid_and_identifier_free"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 09: Synthetic Inference Fixture and Attention Reader Summary

**One torch-free attention.h5 reader wrapping Phase 9's, a seeded D-50 synthetic inference writer covering every mode, and an identifier-free real-V0-shaped model card fixture**

## Performance

- **Duration:** ~25 min
- **Started:** 2026-10-19T17:45:00+07:00 (approximate, after the 10-08 docs commit)
- **Completed:** 2026-10-19T18:10:00+07:00
- **Tasks:** 3 (1 tracer, 2 auto/tdd)
- **Files modified:** 6 (3 created, 3 modified)

## Accomplishments

- `load_attention`, `load_inference_attention` and `check_alignment` added to `wsi_ai.visualization.heatmap` and re-exported. They wrap `wsi_ai.inference.results.load_attention_arrays` (Phase 9 landed first), so exactly one module opens `attention.h5` for reading (asserted by `test_single_attention_reader`).
- `wsi_ai.inference.synthetic_fixture` writes a manifest, a format 1.1 synthetic checkpoint with a dummy weights file, an optional valid/invalid card, a completed `result.json` with every `InferenceResult` field and an `attention.h5` with a Gaussian peak (sigma 1.5 cells, floor 1e-4, sum 1). It never imports torch (subprocess test) and is byte-deterministic.
- Fixture options verified: class contribution (columns sum to logits within 1e-4, `verify_inference_artifacts` ok), calibrated (`model_confidence` returns calibrated True), `card` valid/missing/invalid, `write_attention=False`, overlapping stride, custom `peak_cell`, and reuse of an existing manifest.
- `tests/fixtures/model_card_v0_shape.json` carries the registered V0 card's structure and strings with every hash, commit, run id and timestamp replaced by synthetic values.

## Task Commits

1. **Task 1 (tracer): seeded synthetic inference read back by load_attention, aligned, peak rank 1** - `20acc86` (feat)
2. **Task 2: fixture modes and reader edge cases** - `75aa8c7` (test)
3. **Task 3 RED: failing test for the V0-shaped card fixture** - `86f95e3` (test)
4. **Task 3 GREEN: identifier-free V0-shaped card fixture** - `90e9c7d` (feat)

**Plan metadata:** recorded in the docs(10-09) commit that follows this file.

The tracer gate ran in autonomous form per the user decision of 2026-10-19: after `20acc86` the tracer `<verify>` was re-run end-to-end, passed, and execution continued ("Tracer verified end-to-end - expanding") without a human checkpoint.

## Files Created/Modified

- `src/ai/wsi_ai/inference/synthetic_fixture.py` - D-50 writer, `write_synthetic_manifest`, `SyntheticInferenceFixture`
- `src/ai/wsi_ai/visualization/heatmap.py` - attention reader wrappers and alignment check
- `src/ai/wsi_ai/visualization/__init__.py` - re-exports `load_attention`, `load_inference_attention`, `check_alignment`
- `src/ai/tests/test_synthetic_fixture.py` - 14 fixture and card tests
- `src/ai/tests/test_visualization_heatmap.py` - reader tests (v1.0/v1.1, alignment, invalid, missing, single reader)
- `src/ai/tests/fixtures/model_card_v0_shape.json` - V0-shaped card (48 KB)

## Decisions Made

See `key-decisions` above. The reader-branch record the plan asked for: **09-06 was present, `load_attention` wraps `load_attention_arrays`, and nothing needs amending in 09-06.**

## Deviations from Plan

### Auto-fixed Issues

**1. [Process - TDD ordering] Task 2 behaviour implemented inside the tracer commit**
- **Found during:** Task 2
- **Issue:** The tracer built `synthetic_fixture.py` as one module including the Task 2 options (contribution, calibration, card modes, no-attention, overlap, existing manifest), so the Task 2 tests passed on first run and no RED commit exists for them.
- **Fix:** None needed for behaviour; the tests were still written against the plan's behaviour list and each assertion was checked against stored artifacts (not the writer's own variables). Task 3 followed strict RED then GREEN.
- **Files modified:** none beyond plan
- **Verification:** all Task 2 tests pass; Task 3 RED commit `86f95e3` precedes GREEN `90e9c7d`
- **Committed in:** `20acc86`, `75aa8c7`

**2. [Rule 2 - Missing critical] Site and scanner level names removed from the committed card fixture**
- **Found during:** Task 3
- **Issue:** The real card's `bias_checks.site_probe.level_counts` and `scanner_probe.level_counts` carry institution and scanner identifiers (not barcodes, so `scan_public_payload` does not flag them), which the plan's replacement list did not cover (T-10-09-01).
- **Fix:** Replaced with `site_NN` / `scanner_NN` (keeping `missing` and `other`); counts preserved.
- **Files modified:** `src/ai/tests/fixtures/model_card_v0_shape.json`
- **Verification:** privacy scan 0 findings, barcode grep 0, `validate_model_card(card) == []`
- **Committed in:** `90e9c7d`

---

**Total deviations:** 2 (1 process ordering, 1 Rule 2). **Impact on plan:** none on scope; the second tightens the T-10-09-01 mitigation.

## Issues Encountered

- The fixture was generated from the real registered card (present at execution), not authored from RESEARCH F3. The one-off generator lived in the scratchpad and is not committed; the committed JSON is the artifact. Regenerating needs the git-ignored `data/models` V0 card.
- Full `src/ai` suite: 1799 passed, 1 skipped. `ruff` UP031 in the 10-04 legend test is pre-existing (logged in `deferred-items.md`).

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Next Phase Readiness

- Every later backend, seeder and E2E test can call `write_synthetic_inference(...)`; the seeder (D-51) should use `write_synthetic_manifest` for its `noinfer` slide.
- The card fixture is ready for the backend projection and frontend ModelCard tests (it keeps the F3/F4 real-card deltas and the `label_source`/`task_name` strings that trip the forbidden-term check).
- No blockers.

## Self-Check: PASSED

- Files exist: `synthetic_fixture.py`, `test_synthetic_fixture.py`, `model_card_v0_shape.json` (checked below with `[ -f ]`).
- Commits `20acc86`, `75aa8c7`, `86f95e3`, `90e9c7d` found in `git log`.
- Acceptance greps: `def write_synthetic_inference` count 2 (>= 1), torch import count 0, `INFERENCE_PIPELINE_VERSION = ` defined once, `def write_synthetic_inference_for_manifest` count 1, card fixture `vi_review` ok, barcode count 0.
- Plan verification: `pytest tests/test_synthetic_fixture.py tests/test_visualization_heatmap.py` and the full `src/ai` suite pass.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
