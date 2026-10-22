---
phase: 10-explainability-screening-output-ui
plan: 04
subsystem: visualization
tags: [heatmap, torch-free, numpy, pillow, viridis, puor, code-gate]

requires:
  - phase: 06-tcga-nsclc-cohort
    provides: wsi_ai.privacy and wsi_ai.datasets.tcga_nsclc (torch-free code gate, XR-17)
  - phase: 07-real-data-training
    provides: wsi_ai.models.model_card, wsi_ai.inference.results and the confidence_format_cases fixture (code gate)
  - phase: 05-feature-extraction-inference
    provides: CHECKPOINT_FORMAT_VERSION = "1.1" (05-02 gate)
provides:
  - "wsi_ai.visualization: torch-free manifest-grid heatmap renderer (grid, normalisation, rank, concentration, contribution margin, PNG, top/bottom-k, legend, overview composite)"
  - "VIRIDIS_RGB and PUOR_RGB lookup tables with the fixed sign convention (index 0 brown, 255 purple)"
  - "HEATMAP_RENDERER_VERSION = heatmap-1.0.0 and the HeatmapError reason vocabulary"
affects: [10-05, 10-09, 10-10, 10-14, 10-17, 10-20, 10-21, 10-23, 10-26, phase-15-pdf]

actuals:
  tokens: 9850
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Duck-typed manifest (SimpleNamespace in tests); PatchManifest imported under TYPE_CHECKING only"
    - "Vectorised numpy rendering, no per-pixel loops; deterministic PNG (compress_level=6, no chunks)"
    - "Subprocess import guard asserting torch, timm and scipy stay out of sys.modules"

key-files:
  created:
    - src/ai/wsi_ai/visualization/__init__.py
    - src/ai/wsi_ai/visualization/colormaps.py
    - src/ai/wsi_ai/visualization/heatmap.py
    - src/ai/tests/test_visualization_heatmap.py
  modified: []

key-decisions:
  - "Contribution layers use the single symmetric-linear rule 0.5 + 0.5*v/max|v| (contribution_values01); layer_values stays in raw logit space and never applies a calibration temperature"
  - "grid_from_manifest also rejects grids above MAX_GRID_CELLS (16,777,216) as manifest_mismatch, bounding image size for a tampered manifest (T-10-04-02)"
  - "layer_values raises HeatmapError(attention_invalid) when class_contribution and class_names disagree, and ValueError for fewer than two classes"
  - "ceil(N*pct/100) and ceil(0.1*N) go through round(x, 9) so float noise cannot move a threshold"

patterns-established:
  - "Pure-function heatmap library with explicit reasons: HeatmapError.reason is validated against HEATMAP_ERROR_REASONS"
  - "RED/GREEN test commits for the numeric functions (Tasks 2 and 3), tracer commit first for Task 1"

requirements-completed: [XAI-01]

coverage:
  - id: D1
    description: "Manifest geometry (stride dict, extraction_config, footprint fallbacks; ROI origin; misaligned and colliding patches raise grid_misaligned) renders to a deterministic cols x rows RGBA PNG whose rank-1 cell is VIRIDIS_RGB[255]"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_render_png_size_alpha_and_top_colour"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_grid_duplicate_cells_raise"
        status: pass
    human_judgment: false
  - id: D2
    description: "Rank and linear normalisation, descending rank tie-break, top-percent mask boundaries, concentration statistic, top/bottom-k determinism"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_rank_norm_ties_and_single"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_concentration_uniform_and_peaked"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_top_pct_mask"
        status: pass
    human_judgment: false
  - id: D3
    description: "Colour maps: viridis endpoints, PuOr direction (brown at 0, purple at 255), nine-stop legend, symmetric-linear contribution scale, class-contribution margin"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_puor_direction"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_legend_nine_stops"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_contribution_margin_binary_and_multiclass"
        status: pass
    human_judgment: false
  - id: D4
    description: "Overview composite pastes the NEAREST-resized cell image at origin*s with alpha 0.5 and can carry a red synthetic watermark"
    requirement: XAI-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_compose_overview_alignment"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_visualization_heatmap.py#test_compose_overview_watermark"
        status: pass
    human_judgment: false
  - id: D5
    description: "wsi_ai.visualization plus the consumed Phase 6/7 modules import without torch, timm or scipy (cross-phase code gate)"
    requirement: XAI-01
    verification:
      - kind: integration
        ref: "src/ai/tests/test_visualization_heatmap.py#test_visualization_import_is_torch_free"
        status: pass
    human_judgment: false

duration: 27min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 04: Torch-free heatmap renderer Summary

**`wsi_ai.visualization`: a stdlib/numpy/Pillow/cv2-only library that turns a patch manifest and per-patch attention into aligned, deterministic viridis/PuOr heatmap PNGs, concentration statistics, top/bottom-k lists, a nine-stop legend and a thumbnail overview composite.**

## Performance

- **Duration:** 27 min
- **Started:** 2026-10-19T09:16Z
- **Completed:** 2026-10-19T09:43Z
- **Tasks:** 3 (tracer + 2 TDD), 6 commits
- **Files modified:** 4 created, 0 modified

## Accomplishments

- Geometry: `grid_from_manifest` takes the cell size from `metadata["stride"]` (dict or int), then `extraction_config` stride_x/y, then the footprint; origin is the minimum x/y; a non-integer offset or two patches in one cell raise `HeatmapError("grid_misaligned")`, an empty manifest raises `manifest_mismatch`.
- Rendering: `render_rgba` + `encode_png` give a `cols x rows` RGBA PNG with alpha 0 for empty and filtered cells and the rank-1 cell equal to `VIRIDIS_RGB[255]`; repeated encodes are byte-identical, no text chunks.
- Numerics (D-06): average-tie rank and linear normalisation, `descending_rank` (ties to the lower index), `top_pct_mask` (`ceil(N*pct/100)`), `concentration` (`near_uniform` documented as a display heuristic), `layer_values` (margin `c[:,k] - mean(others)`), `contribution_values01`, `top_k`/`bottom_k`, `legend`.
- `compose_overview` blends the NEAREST-resized cell image at `origin*s` with alpha 0.5, optional red watermark, never modifies the caller's thumbnail.
- Cross-phase code gate confirmed and recorded (below); `INFERENCE_PIPELINE_VERSION = ` still has exactly one definition (D-02).

## Cross-phase code gate (XR-17, D-19)

The Task 1 precondition passed before any edit: the `python -I` import of the gate modules printed OK with `torch` absent from `sys.modules`, `tests/fixtures/confidence_format_cases.json` exists and `CHECKPOINT_FORMAT_VERSION = "1.1"` is present (grep count 1).

| Gate item | Producing plan | Commit(s) recorded |
|-----------|----------------|--------------------|
| `wsi_ai.privacy.scan_public_payload` | 06-01 | `fd5718e`, `a7b6513`, `1a22c0e` (06-01 code commits); file last touched by `a383d3b` (07-05) |
| `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` | 06-01 | `a7b6513` (single-source TCGA texts); file last touched by `702481c` (06-07) |
| `wsi_ai.models.model_card.load_model_card`, `validate_model_card`, `HELD_OUT_NOT_EVALUATED` | 07-03 | `065e4a5`, `7a76ed9` (07-03); file last touched by `a207472` (09-16) |
| `wsi_ai.inference.results.model_confidence`, `format_confidence_percent` | 07-03 | `bf1974d`, `33ab9af` (07-03); file last touched by `acd4954` (09-02) |
| `tests/fixtures/confidence_format_cases.json` | 07-03 | `644d0a5` |
| `CHECKPOINT_FORMAT_VERSION = "1.1"` in `models/checkpoint.py` | 05-02 | 05-02 commits `571adf1`..`7bc7be8`; file last touched by `af901ed` (09-04) |

Imported names verified: `scan_public_payload`; `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`; `load_model_card`, `validate_model_card`, `HELD_OUT_NOT_EVALUATED`; `model_confidence`, `format_confidence_percent`.

## Colour-map checks (D-07)

- **Viridis:** endpoints `(68, 1, 84)` and `(253, 231, 37)` pinned by `test_viridis_endpoints`. Beyond the plan's endpoint-only claim, the whole 256-entry table was compared with matplotlib 3.11.1 `viridis` (system Python, not a project dependency): maximum absolute difference 0, mean 0. Research assumption A1 (interior equality) now holds for OpenCV 5.0.0 as installed; the repository test still pins the endpoints only, so a different OpenCV build is not pinned beyond the endpoints.
- **PuOr-11:** the eleven stops in D-07 order are identical to the d3-scale-chromatic `PuOr` list in reverse (research note) and agree with matplotlib's `PuOr_r` stops within 1-2 per channel (`#532687` vs `#542788`, `#b1aad1` vs `#b2abd2`, `#fcb761` vs `#fdb863`, `#b25706` vs `#b35806`; the rest exact), matplotlib's own rounding. Index 0 = `#7f3b08` (127, 59, 8), centre = `#f7f7f7`, index 255 = `#2d004b` (45, 0, 75), pinned by `test_puor_direction`.
- **Not done:** colorbrewer2.org itself was not opened (no browser/network use here). Its colour-vision-deficiency rating of PuOr remains `[ASSUMED]` from the research; the cross-check against two independent libraries stands in for the hex values only.

## Task Commits

1. **Task 1 (tracer): manifest geometry renders to a PNG whose top cell is VIRIDIS[255], torch-free** - `b53f9a4` (feat)
2. **Task 2: normalisation, ranking, concentration, contribution layers, top/bottom-k, legend** - `bea858f` (test, RED), `a4fd8f7` (feat, GREEN)
3. **Task 3: overview composite with optional watermark** - `a06f566` (test, RED), `00bd9e7` (feat, GREEN)

**Plan metadata:** recorded in the docs commit that follows this file.

## Files Created/Modified

- `src/ai/wsi_ai/visualization/__init__.py` - re-exports the public names
- `src/ai/wsi_ai/visualization/colormaps.py` - `VIRIDIS_RGB`, `PUOR_RGB`, `PUOR_STOPS`, `lut`
- `src/ai/wsi_ai/visualization/heatmap.py` - grid, normalisation, statistics, render, PNG, legend, overview
- `src/ai/tests/test_visualization_heatmap.py` - 28 tests including the subprocess import guard

## Decisions Made

- `contribution_values01` is the single symmetric-linear rule; `layer_values` returns raw-logit margins and never rescales by a temperature (research F11).
- `MAX_GRID_CELLS` guard added to `grid_from_manifest` for T-10-04-02 (see Deviations).
- `concentration` normalises the vector by its sum before computing `effective_patches` and `top10_mass`, so it stays correct for an attention vector that sums to 1 within tolerance; `max_attention` is the raw peak.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] Grid size cap**
- **Found during:** Task 1 (threat register T-10-04-02 asks for image size bounded by cols x rows of a validated grid)
- **Issue:** a tampered manifest with far-apart coordinates would give an unbounded `cols * rows` image.
- **Fix:** `MAX_GRID_CELLS = 16_777_216`; larger grids raise `HeatmapError("manifest_mismatch")`.
- **Files modified:** `src/ai/wsi_ai/visualization/heatmap.py`
- **Verification:** all manifest tests pass (real grids are about 32k cells); no dedicated test for the cap.
- **Committed in:** `b53f9a4`

**2. [Process] Tracer feedback gate satisfied by automated re-verification**
- **Found during:** Task 1 (type="tracer", interactive config)
- **Issue:** protocol for an interactive run is a human-verify checkpoint after the tracer; its `<verify>` is a pytest command, `workflow.human_verify_mode` is unset (default end-of-phase, #3309) and the orchestrator asked for the plan to complete in one run.
- **Fix:** re-ran the tracer verify end to end before starting expansion (`tests/test_visualization_heatmap.py`, 9 passed), then expanded. No human sign-off was taken; the verifier will harvest it at end of phase.

---

**Total deviations:** 1 auto-fixed (Rule 2), 1 process note
**Impact on plan:** none on scope; the cap is a defensive bound and the gate note records a protocol choice.

## Issues Encountered

- The full `src/ai` suite ends with 4 failed, 1752 passed, 1 skipped. The failures are `tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` (deterministic, also in isolation) and three `tests/test_dual_path.py` learning tests that exceed a 20 s wall-time budget on this machine (31.4 s). None touches `wsi_ai.visualization` and neither file was modified by Phase 10. Per the scope boundary they were not fixed; recorded in `.planning/phases/10-explainability-screening-output-ui/deferred-items.md`. The plan's acceptance line "full ai suite exits 0" is therefore NOT met as written; the 28 new tests all pass.
- A docstring line beginning with "import torch ..." tripped the acceptance grep `^import torch`; reworded.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or file access; the module only transforms in-memory arrays.

## User Setup Required

None - no external service configuration required. No `WSI_*` setting was added.

## Next Phase Readiness

- Ready: 10-05 (attention loader), 10-09/10-10/10-14/10-17/10-20/10-21/10-23 can import `wsi_ai.visualization` and call the functions with the signatures listed in the plan.
- Concern: `load_attention`, `check_alignment` and the `h5py` reader are not part of this plan (the plan's artifacts list stops at the renderer); they belong to a later backend plan.
- Concern: the four failing tests above should be resolved or waived before the Phase 10 exit check requires a green full ai suite.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*

## Self-Check: PASSED

- Files found: `src/ai/wsi_ai/visualization/__init__.py`, `colormaps.py`, `heatmap.py`, `src/ai/tests/test_visualization_heatmap.py`.
- Commits found in `git log`: `b53f9a4`, `bea858f`, `a4fd8f7`, `a06f566`, `00bd9e7`.
- Plan acceptance greps: `HEATMAP_RENDERER_VERSION = "heatmap-1.0.0"` count 1; torch/scipy/timm import grep 0 in all three modules; `COLORMAP_(JET|RAINBOW|HSV)` count 0; `def contribution_values01` count 1; `display heuristic` count 1; `INFERENCE_PIPELINE_VERSION = ` hits 1; `tests/test_visualization_heatmap.py` 28 passed.
- Not satisfied: full `src/ai` suite exit 0 (4 unrelated failures, see Issues Encountered).
