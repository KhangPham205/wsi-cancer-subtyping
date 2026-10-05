---
phase: 04-feasibility-spikes-repo-hygiene
plan: 02
subsystem: imaging
tags: [mpp-tolerance, extraction-identity, patch-limits, regression-goldens, manifest-resolution]

requires:
  - phase: 04-feasibility-spikes-repo-hygiene
    provides: "04-01 path-free extract response (EXTRACT_RESPONSE_KEYS), spikelib, ADR-26 section"
  - phase: 03-feature-extraction-mil-inference
    provides: "real CMU-1 artifacts (ext_8517d0cebf0b6e74, feat_4f087f39734f8c14) whose identities must not change"
provides:
  - "mpp_tolerance (default 0.05, range [0, 0.10]) in PatchExtractionConfig; resolve_level0_footprint, FootprintResolution, MppOutOfToleranceError"
  - "Conditional identity serialization: '|mpt=' cache-key suffix and extraction_config.mpp_tolerance only when the tolerance changed the geometry"
  - "Manifest top-level 'resolution' block (non-fingerprinted) and manifest_summary()['resolution']"
  - "PatchCountLimitError for max_grid_patches and max_patch_count (no silent truncation); API 422 patch_count_limit_exceeded"
  - "effective_mpp_x/y and mpp_tolerance_applied on preview and extract responses and TS types"
  - "prepare_manifest computes the same ext_ ID as the backend (D-13)"
  - "Four ID goldens plus a real CMU-1 identity gate on a tmp processed_dir"
  - "ADR-27 (Accepted) and ARCHITECTURE on-disk notes"
affects: [04-04, phase-06-qc, phase-07-batch-extraction, phase-08]

actuals:
  tokens: 12400
  tasks: 5
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Conditional identity: a new config knob enters cache keys and fingerprinted dicts only when it changed the result, so existing IDs stay byte-identical"
    - "Test-first goldens on unchanged code, plus a real-artifact gate that writes only into tmp_path"
    - "Typed ValueError subclasses (MppOutOfToleranceError, PatchCountLimitError) caught before the generic ValueError branch"

key-files:
  created:
    - experiments/tests/test_prepare_manifest_tolerance.py
  modified:
    - src/ai/wsi_ai/imaging/patch_extraction.py
    - src/ai/wsi_ai/imaging/patch_sampling.py
    - src/ai/wsi_ai/imaging/patch_manifest.py
    - src/backend/app/schemas/tissue.py
    - src/backend/app/schemas/analysis.py
    - src/backend/app/services/patch_service.py
    - src/backend/app/services/analysis_service.py
    - src/backend/app/api/routes/patches.py
    - src/backend/app/errors.py
    - experiments/prepare_features.py
    - src/frontend/src/services/api.ts
    - src/ai/tests/test_patch_extraction.py
    - src/ai/tests/test_patch_manifest.py
    - src/backend/tests/test_patch_api.py
    - src/backend/tests/test_phase2_real_svs.py
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md

key-decisions:
  - "ADR-27 Accepted: tolerance bounds the downsample shortfall 1 - target/slide_mpp (0.5263 accepted, 0.5264 rejected at 0.05); recorded relative error can reach tol/(1 - tol) about 0.0526"
  - "Tolerance enters the cache key and extraction_config only when it changed the geometry, so every pre-existing extraction ID, fingerprint and feature ID is unchanged"
  - "Candidate-cap PatchCountLimitError.required is the analytic columns x rows count computed from stride and bounds; for the accepted cap it is the accepted count"
  - "No UI change and no prepare_features CLI flag: vitest stays at 16, Phase 7 D-05 owns --mpp-tolerance"

patterns-established:
  - "Backend and batch share one geometry resolver (resolve_level0_footprint) before computing the extraction ID"
  - "Informational manifest blocks (resolution) are excluded from _REQUIRED_KEYS and geometry_config(), so they never move a fingerprint"

requirements-completed: [HYG-02]

coverage:
  - id: D1
    description: "A slide reporting MPP 0.5023 previews and extracts in target_mpp=0.5 mode with mpp_tolerance_applied true and effective MPP 0.5023 in the response and the manifest resolution block; 0.5263 accepted, 0.5264 and 0.53 raise; tolerance 0 is strict"
    requirement: HYG-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_patch_extraction.py::TestMppTolerance (12 tests)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_preview_target_mpp_within_tolerance"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_extract_under_tolerance_writes_resolution_block"
        status: pass
    human_judgment: false
  - id: D2
    description: "Existing extraction IDs, cache key, extraction_config dict and manifest fingerprints are unchanged when the tolerance did not change the geometry; real CMU-1 reproduces ext_8517d0cebf0b6e74 with fingerprint a66ef456...b33da into a tmp processed_dir (not skipped) and the on-disk artifact is untouched"
    requirement: HYG-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_patch_extraction.py::TestExtractionIdentityRegression (7 tests)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_phase2_real_svs.py#test_cmu1_extraction_id_and_fingerprint_unchanged"
        status: pass
      - kind: other
        ref: "load_patch_manifest(data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74).fingerprint == a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da, patch_count 4524"
        status: pass
    human_judgment: false
  - id: D3
    description: "Both patch caps raise PatchCountLimitError instead of truncating (exactly the limit allowed); API answers 422 patch_count_limit_exceeded"
    requirement: HYG-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_patch_extraction.py::TestPatchLimits (5 tests)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_extract_patch_count_limit_is_422"
        status: pass
    human_judgment: false
  - id: D4
    description: "Manifest resolution block is written, summarised and not fingerprinted; manifests without it still load; extract response, TS types and PatchExtractionSummary carry the new fields"
    requirement: HYG-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_patch_manifest.py (4 new tests)"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_patch_api.py#test_extract_response_has_only_ids_and_counts"
        status: pass
      - kind: other
        ref: "npx tsc --noEmit; npx vitest run (16 passed)"
        status: pass
    human_judgment: false
  - id: D5
    description: "prepare_manifest and the backend compute the same extraction ID with and without the tolerance applied"
    requirement: HYG-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_prepare_manifest_tolerance.py (4 tests)"
        status: pass
    human_judgment: false
  - id: D6
    description: "ADR-27 wording and the ARCHITECTURE on-disk notes"
    verification: []
    human_judgment: true
    rationale: "Documentation content and wording; only ordering (ADR-26 < ADR-27 < Not yet decided), Status Accepted and the presence of the 0.5263 boundary are checked mechanically"

duration: 17min
completed: 2026-10-05
status: complete
---

# Phase 4 Plan 02: MPP Tolerance and Explicit Patch-Count Limits Summary

**20x TCGA slides (MPP 0.5005-0.5263) now extract in `target_mpp=0.5` mode through a conditional `mpp_tolerance` (clamped level-0 footprint, `|mpt=` key suffix only when applied), with a non-fingerprinted manifest `resolution` block, typed `PatchCountLimitError` instead of silent truncation, backend/batch ID parity, and every existing CMU-1 ID and fingerprint proven unchanged; ADR-27 Accepted**

## Performance

- **Duration:** 17 min (Task 1 and tracer gate by the previous executor; Tasks 2-5 in this continuation)
- **Started:** 2026-10-05T04:27:07Z
- **Completed:** 2026-10-05T04:44Z
- **Tasks:** 5 (1 tracer, 4 auto/tdd)
- **Files modified:** 18 source/test/doc files (1 created, 17 modified), plus this SUMMARY and planning state

## Accomplishments

- **Tolerance semantics (D-05..D-07):** `resolve_level0_footprint` bounds the downsample shortfall `1 - target/slide_mpp` per axis. 0.5263 is accepted and 0.5264 raises `MppOutOfToleranceError` (a `ValueError` containing "finer") at the default 0.05; tolerance 0 is today's strict check; native_level mode and `allow_upsampling=True` ignore it. Reference footprints hold (0.499 to 257, 0.2520 to 508, 0.2325 to 551, 0.2265 to 565 unclamped; 0.5005, 0.5023, 0.504, 0.525 to 256 clamped).
- **Identity untouched (D-08):** the cache key and `_config_to_dict` are byte-identical unless the tolerance changed the geometry. Four ID goldens (cache key string, `ext_8517d0cebf0b6e74`, `ext_71127863600863c3`, `ext_71d11269347b7894`) and the real CMU-1 gate pin this.
- **Manifest `resolution` block (D-10):** slide, target and effective MPP, signed relative error (rounded to 6 places), tolerance, applied flag. It is not in `_REQUIRED_KEYS` or `geometry_config()`, so the fingerprint does not move; old manifests load with `resolution: None`.
- **Explicit caps (D-11):** `max_grid_patches` and `max_patch_count` raise `PatchCountLimitError` (`limit_name`, `limit`, `required`); exactly the limit is allowed; API 422 `patch_count_limit_exceeded`.
- **API/TS/batch (D-12, D-13):** preview and extract responses, TS types and `PatchExtractionSummary.resolution`; `prepare_manifest` resolves the footprint before computing the ID.

## Verification Evidence

Pre-change (Task 1, previous executor, on the unchanged code and before any source edit): the four `TestExtractionIdentityRegression` goldens and `test_cmu1_extraction_id_and_fingerprint_unchanged` passed (tmp gate, not skipped); the real fingerprint read before any edit equalled the pinned value. Safety copy: `data/spikes/backup/ext_8517d0cebf0b6e74/` (git-ignored).

Gate-before-full-suite order in Task 5 (all on the final code):

1. `pytest "tests/test_phase2_real_svs.py::test_cmu1_extraction_id_and_fingerprint_unchanged" -rs` - `1 passed`, no SKIPPED line.
2. wsi_ai `pytest` - 234 passed (target >= 233).
3. Backend `pytest` unfiltered (re-publishes the real CMU-1 manifest through the pre-existing `test_persistent_extraction`) - 127 passed (target >= 126).
4. Backend `pytest tests/test_phase2_real_svs.py -rs` - 8 passed, 0 skipped.
5. Experiments `pytest tests` - 64 passed.
6. Frontend `npx tsc --noEmit` clean; `npx vitest run` 16 passed.
7. On-disk check: `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74` fingerprint `a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da`, patch_count 4524; `feat_4f087f39734f8c14/feature_manifest.json` `manifest_fingerprint` equals the same value. No restore was needed.

Acceptance counts: `TestMppTolerance` 12 passed, `TestExtractionIdentityRegression` 7 passed, `TestPatchLimits` 5 passed, `test_max_patch_count_limit` removed (grep count 0), ADR-27 sits between ADR-26 and "Not yet decided".

## Task Commits

1. **Task 1 (tracer): tolerance-aware preview behind safety copy and ID goldens** - `6a9f418` (feat)
2. **Task 2: tolerance matrix, conditional identity dict, manifest resolution block** - `8efb0c3` (feat)
3. **Task 3: PatchCountLimitError and 422 patch_count_limit_exceeded** - `78849cf` (feat)
4. **Task 4: extract-response fields, TS types, prepare_manifest ID parity** - `ec4ad38` (feat)
5. **Task 5: ADR-27 and ARCHITECTURE notes (suites run, no source change)** - `6ce37ae` (docs)

**Plan metadata:** committed separately (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/imaging/patch_extraction.py` - `mpp_tolerance`, `FootprintResolution`, `resolve_level0_footprint`, `MppOutOfToleranceError`, `PatchCountLimitError`, conditional `cache_key`.
- `src/ai/wsi_ai/imaging/patch_sampling.py` - `PatchGridResult` tolerance fields; candidate cap raises with an analytic required count; accepted cap raises.
- `src/ai/wsi_ai/imaging/patch_manifest.py` - conditional `_config_to_dict`, `resolution` block, `read_config` tolerance, summary field.
- `src/backend/app/{errors,services/patch_service,services/analysis_service,api/routes/patches,schemas/tissue,schemas/analysis}.py` - 422 code, catch order, response and summary fields, validated `mpp_tolerance`.
- `experiments/prepare_features.py` - resolve footprint before the ID.
- `src/frontend/src/services/api.ts` - optional tolerance and resolution fields.
- Tests: `test_patch_extraction.py`, `test_patch_manifest.py`, `test_patch_api.py`, `test_phase2_real_svs.py`, `experiments/tests/test_prepare_manifest_tolerance.py`.
- Docs: `docs/DECISIONS.md` (ADR-27), `docs/ARCHITECTURE.md` (data boundary, resolution block, conditional key).

## Decisions Made

- The tolerance is defined on the downsample shortfall, not on the relative MPP error, per D-06; ADR-27 documents that the recorded relative error can reach about 0.0526 at the boundary.
- Candidate-cap `required` is the analytic columns x rows count (computed only when the cap trips), not the truncated count.
- No `prepare_features` CLI flag and no ProcessingPanel note were added (plan discretion).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Pass `resolution` through `analysis_service.list_patch_extractions`**
- **Found during:** Task 2
- **Issue:** `PatchExtractionSummary` gained `resolution`, but `AnalysisService.list_patch_extractions` builds the summary field by field and would always return `None` for it. The file was not in the plan's `files_modified`.
- **Fix:** one-line `resolution=meta.get("resolution")`.
- **Files modified:** `src/backend/app/services/analysis_service.py`
- **Verification:** `test_extract_under_tolerance_writes_resolution_block` lists the extraction and asserts the block.
- **Committed in:** `8efb0c3`

### Additions beyond the listed tests (no behavior deviation)

- `test_native_manifest_resolution_has_null_targets` (4th manifest test), `test_mpp_tolerance_out_of_range_is_422` (exact bounds 0.0 and 0.10 and rejects -0.01 and 0.1001 at the API), and two extra parity tests (`reuses_tolerance_manifest`, `rejects_out_of_tolerance_mpp`), which raise the counts above the plan's minimums.

---

**Total deviations:** 1 auto-fixed (1 blocking)
**Impact on plan:** Necessary for the summary field to carry data; no scope creep.

## Issues Encountered

- `addopts = "-ra -q"` plus an extra `-q` hides the pytest summary line; `-p no:warnings` without `-q` was used to read "N passed" (noted by the previous executor).
- The unfiltered backend suite re-publishes the real CMU-1 manifest through the pre-existing `test_persistent_extraction`; the fingerprint was rechecked afterwards and is unchanged.

## Known Stubs

None.

## Threat Flags

None. The new response fields are numbers and booleans; 04-01's `test_no_filesystem_paths_in_phase2_json_responses` still passes. T-04-30 to T-04-34 mitigations are in place (validated range, typed cap error to 422, goldens and tmp gate, no-path test, ID parity test).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- HYG-02 is complete (with HYG-01, HYG-03 from 04-01): 20x slides extract, existing artifacts are untouched, caps are explicit.
- 04-04 SPK-04 can use the tolerance-aware `prepare_manifest`; Phase 6 QC can map `MppOutOfToleranceError` to `X_QC_MPP_RANGE` and `PatchCountLimitError` to `X_QC_GRID_CAP`; Phase 7 owns `--mpp-tolerance`.
- Unresolved flag carried from the plan: HYG-02 edge cases beyond the CONTEXT boundaries remain for reviewer judgment.

## Self-Check: PASSED

- Files: `experiments/tests/test_prepare_manifest_tolerance.py` and all modified files exist; `data/spikes/backup/ext_8517d0cebf0b6e74/` exists.
- Commits `6a9f418`, `8efb0c3`, `78849cf`, `ec4ad38`, `6ce37ae` are present in `git log`.
- All acceptance counts and suite results above were produced by the commands listed under Verification Evidence.

---
*Phase: 04-feasibility-spikes-repo-hygiene*
*Completed: 2026-10-05*
