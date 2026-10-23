# Phase 10: Explainability & screening output UI - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** XAI-01, XAI-02, XAI-03, XAI-04, XAI-05, XAI-06 · **Honesty target:** XAI-01..XAI-04 are IMPLEMENTED + SYNTHETIC-TESTED (seeded synthetic fixtures and a synthetic 31k-patch heatmap). They become REAL-VERIFIED on a real prediction from the registered TRAINED-ON-REAL V0 model on a TCGA **development** slide (Phase 7). The class-contribution layer stays SYNTHETIC-TESTED until Phase 9's V4 writes `attention.h5` v1.1; it is then re-verified. XAI-05 and XAI-06 are IMPLEMENTED + SYNTHETIC-TESTED. This phase makes no performance claims. Attention is always captioned "association, not localisation". Success criterion 2 can close as "NOT MET, environment-limited" (D-53). It is never reported as met on the basis of overlay-only timing. · **Depends on** (R-37, plan level; the plan table is in §plan_breakdown):
- Phase 4: 04-01 (HYG-01 `data/*` ignore).
- Phase 5, needed to start:
  - 05-02 (checkpoint 1.1, `check_features_compatibility`), hard for 10-01;
  - 05-04 (`wsi_ai.evaluation.stats`, run-manifest writer, GpuLease, `wsi_ai.runtime.paths`; R-25/R-26/R-36/R-42), hard for 10-03. Phase 10 uses **no** test lock (R-49, D-48).
- Phase 6: **06-01, hard `depends_on` of 10-01** (`wsi_ai.privacy`, R-28; `wsi_ai.datasets.tcga_nsclc.TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION`, R-39). 06-01 lands both modules (06 D-56, D-51).
- Phase 7: **07-03, hard `depends_on` of 10-01** (XR-17), through two gates (§plan_breakdown):
  - *code gate* (starts 10-01; synthetic development): 07-03's code tasks have committed `model_card.py`, the calibrated result fields with `model_confidence()` (R-30), and `format_confidence_percent` with the shared fixture `src/ai/tests/fixtures/confidence_format_cases.json` (R-44). The real V0 is not needed for this gate;
  - *real gate* (10-03 task 7, D-55 only): 07-03 complete, i.e. the registered TRAINED-ON-REAL V0 plus one real dev-slide inference.

  Phase 10 creates none of the Phase 7 symbols (D-19; the earlier create-if-absent branch is withdrawn).
- Phase 9 (soft): 09-02 (`attention.h5` v1.1 `class_contribution`), for the V4 addendum only.

Phases 13, 14, 15 and 16 consume the outputs of this phase.

<domain>
## Phase Boundary

**Delivers.** The paper's Fig. 8 screening output, adapted honestly to WSI (PAPER §6; deviations P6, P9, P11):
1. **Heatmap library (XAI-01).** A torch-free `wsi_ai.visualization` package. It provides grid geometry from the Phase 2 manifest, viridis/PuOr LUTs, rank/linear normalisation, a concentration statistic, a 1 px/cell RGBA PNG, top/bottom-k selection, optional signed class-contribution layers and an overview composite. The Phase 15 PDF reuses it.
2. **Endpoints (XAI-01).** Torch-free, ETag-cached endpoints in the API process: `attention/summary`, `heatmap.png`, `attention/cells` and `overview.jpg`. A shared freshness check returns 409 `stale_inference`. The screening and model-card JSON carry content-hash ETags (D-12).
3. **Patch thumbnails (XAI-02).** The manifest-backed endpoint `/api/inference/{id}/patches/{patch_index}/image`. It works after an API restart, which fixes CODEBASE F9 / REPORT-UI F4.
4. **Viewer heatmap layer (XAI-03).** The heatmap is drawn with `drawImage` into the existing overlay canvas, with opacity, a top-% threshold, hover, top-k outlines and focus-to-patch. DOM overlays are keyed, so the tissue mask and the heatmap coexist. The phase also adds culling, DPR scaling, and a fix for the verified redraw defects (§code_context).
5. **Screening tab (XAI-04).** The right column gets tabs (Processing · AI Analysis · Screening). The Screening tab shows:
   - a persistent non-diagnostic banner;
   - the model-predicted subtype, the fixed class list and the scope statement. The scope statement comes from the backend safety texts (R-21, D-23);
   - "model confidence (not severity or stage)" with a calibrated/uncalibrated tag (via `model_confidence()`, R-30);
   - the model card (`GET /api/models/{id}/card`);
   - heatmap controls and legend;
   - a top-k gallery with a "least attended" row;
   - original and heatmap overview thumbnails;
   - an "About data" section. It renders the Phase 6 acknowledgement constants (R-39, D-57).

   Every surface that shows the heatmap carries the caption "association, not localisation" (R-19): the viewer HUD, the overview thumbnail, the controls and the gallery. Every row of the honest state matrix (D-36) is tested.
6. **i18n (XAI-05).** In-house typed `en.ts`/`vi.ts` with key parity, `Intl` formatting (confidence per the shared R-44 contract, D-43) and a persisted EN|VI toggle that sets `<html lang>`. Backend-owned safety texts v0 are served from versioned YAML at `GET /api/assistant/safety-texts`, with VI marked UNVERIFIED. Ownership (XR-18): safety-texts backend → 10-01; i18n core and `useSafetyTexts` → 10-02; migration of the existing chrome → 10-03.
7. **Attention sanity checks (XAI-06).** Implemented in `wsi_ai` plus the CLI `experiments/attention_checks.py`: model randomisation (Spearman), deletion vs random removal, and fold stability. Synthetic-tested only here. The CLI is development-split only and refuses `--split test` without acquiring any grant; held-out attention is Phase 16's, through the library (R-49).
8. **Harness and measurements.** A seeded synthetic E2E harness, a per-frame main-thread frame-time measurement and a tile-latency benchmark (success criteria 2 and 3).

**Not in this phase:**

| Item | Owner |
|---|---|
| `class_contribution`/`logits` in `attention.h5`, the single `INFERENCE_PIPELINE_VERSION` bump, multi-encoder result fields | Phase 9 (consumed; Phase 10 never bumps the version) |
| Writing `model_card.json` (`build_model_card`, `register_model.py`); `model_card.py`; calibration fields in `result.json`; `model_confidence()`; `format_confidence_percent` and `confidence_format_cases.json` | Phase 7, 07-03 (consumed through a hard `depends_on`; never created here, D-19; R-30/R-44) |
| `wsi_ai.privacy` (`scan_public_payload`), `TCGA_ACKNOWLEDGEMENT` / `GDC_CITATION` | Phase 6 (consumed; never duplicated, R-28/R-39) |
| AI Insight, evidence drawer, Q&A chat, PDF report, axe WCAG scans, native VI sign-off (UI-05) | Phase 15 |
| `/api/assistant/status`, insight/follow-up APIs, safety-texts v1 source switch, `assistant.status.*` i18n keys | Phase 14 |
| Safety texts v1 (`safety_texts.v1.*.yaml`, rule engine, fixed blocks) | Phase 13 (keeps every v0 key) |
| Attention checks on the held-out test (the D-47 library under Phase 16's own frozen subject and access count, never this CLI; R-49), model-card test metrics, channel-gate/branch-weight summary | Phase 16 |
| SSE streaming, OSD upgrade, confidence bands without card thresholds, pathology encoders | v2 |

</domain>

<decisions>
## Implementation Decisions

### A. Scope, honesty and invariants
- **D-01: Honesty labels.** These outputs record `honesty_level` and are never described as performance:
  - seeded fixtures: checkpoint provenance `synthetic_test_fixture`, model card `SYNTHETIC-TESTED`;
  - the E2E and frame-time JSON (`SYNTHETIC-TESTED`);
  - the tile-latency benchmark, labelled per entry (D-54):
    - CMU-1 entries are `REAL-VERIFIED` (a systems measurement on the real slide with synthetic attention);
    - `dense` entries are `SYNTHETIC-TESTED`.

  R-level claims need the Phase 7 V0 real prediction (D-55). R-23.
- **D-02: No artifact-format changes.**
  - Phase 10 never edits `INFERENCE_PIPELINE_VERSION` (`results.py:25`), the `result.json` writer or the `attention.h5` writer (`pipeline.py:195-217`).
  - It reads v1.1 datasets only when they are present (R-08; 09-CONTEXT D-12/D-14).
  - It creates no Phase 7 symbol (D-19); `model_confidence()` and `format_confidence_percent` are consumed readers.
  - An exit grep asserts a single `INFERENCE_PIPELINE_VERSION = ` hit.
- **D-03: Superseded proposals.** CODEBASE-INTEGRATION §2.7/§2.8 proposed:
  - `overlay.png`, `top-patches` and `/slides/{id}/patch-extractions/{ext}/patches/{row}.jpeg`;
  - drawing the heatmap as an OSD `addOverlay` `<img>`.

  These are replaced by the R-19 / REPORT-UI §2.4 design used below (canvas `drawImage`, since `clearOverlays` wipes DOM overlays). SUMMARY R-19 wins.

### B. Torch-free heatmap library (`src/ai/wsi_ai/visualization/`)
- **D-04: Layout and import rule.**
  - Files: `__init__.py`, `colormaps.py` and `heatmap.py`.
  - Allowed imports: stdlib, numpy, h5py, Pillow, and cv2 (for the LUT only; already a core `wsi-ai` dependency). Never torch, timm or scipy.
  - `HEATMAP_RENDERER_VERSION = "heatmap-1.0.0"`.
  - Test `test_visualization_import_is_torch_free` runs in a subprocess.
- **D-05: Types** (frozen dataclasses):
  - `HeatmapGrid(origin_x, origin_y, cell_w, cell_h, cols, rows, level0_width, level0_height, footprint_w, footprint_h)` with the property `overlap = cell_w < footprint_w or cell_h < footprint_h` and `to_dict()`.
  - `AttentionData(attention f32[N], x_level0, y_level0, width_level0, height_level0 i64[N], class_contribution f32[N,C] | None, logits f32[C] | None, class_names list[str] | None, pipeline_version str | None)`.
  - `class HeatmapError(ValueError)` has `.reason` ∈ {`attention_missing`, `attention_invalid`, `manifest_missing`, `manifest_mismatch`, `grid_misaligned`, `no_class_contribution`}.
- **D-06: Functions** (all pure except the I/O helpers):
  - `load_attention(path) -> AttentionData`. It reads the v1.0 datasets (`pipeline.py:204-212`). If present, it also reads `class_contribution` (attr `class_names` as a JSON list), `logits` and the file attr `pipeline_version`. It asserts `patch_index == arange(N)`, finite values, and a sum of 1 ± 1e-3.
    - **One `attention.h5` reader** (09 "one reader, never two"). If Phase 9's `load_attention_arrays` (09-02) already exists when 10-01 runs, `load_attention` wraps it and opens no HDF5 file itself; otherwise `load_attention` is the single reader and 09-02 extends it. `grep -rn "h5py.File" src/ai/wsi_ai` shows no second `attention.h5` reader.
  - `grid_from_manifest(manifest) -> HeatmapGrid`:
    - the stride comes from `metadata["stride"]` (`patch_manifest.py:123`). In real manifests this is a `{x, y}` dict; CMU-1 has `{"x": 256, "y": 256}`, verified 2026-09-29. Otherwise it comes from `extraction_config.stride_x/y`, else from the footprint (`metadata["footprint"]`, `{width, height}`);
    - `origin = min(x), min(y)`;
    - it raises `grid_misaligned` unless `(x − origin_x) % cell_w == 0`. The grid is row-major in stride steps from the region origin (`patch_sampling.py:191-226`);
    - `cols = max(col) + 1`;
    - level-0 size comes from `original_dimensions` (`:119`).
  - `check_alignment(att, manifest)`: `N == manifest.patch_count`, and x/y equal the manifest arrays, else `manifest_mismatch`.
  - `cell_indices(grid, x, y) -> i64[N]` (`row*cols + col`).
  - `normalize(values, method: Literal["rank","linear"]) -> f32[N]` in [0, 1]:
    - rank = average-tie ascending rank, `(r − 1)/(N − 1)`, and 1.0 when N = 1;
    - linear = min-max, and 1.0 when the values are constant.
  - `descending_rank(values) -> i64[N]`: 1 is the highest; ties go to the lower patch index (deterministic).
  - `concentration(attention) -> {n, effective_patches: 1/Σa², effective_fraction, top10_mass, max_attention, uniform_attention: 1/N, near_uniform}`:
    - `top10_mass` is the mass of the top `ceil(0.1·N)` patches divided by the total;
    - `near_uniform = top10_mass < 0.15`, a **display heuristic, not validated** (uniform gives 0.10; REPORT-UI §2.3).
  - `layer_values(att, layer) -> (values, kind)`:
    - `attention`, or `contribution:<class>` = `c[:,k] − mean_{j≠k} c[:,j]` (the signed LUAD-vs-LUSC margin when C = 2);
    - an unknown class raises `ValueError`; a missing contribution raises `HeatmapError("no_class_contribution")`.
  - `top_pct_mask(desc_rank, top_pct) -> bool[N]` keeps `rank ≤ ceil(N·top_pct/100)`.
  - `render_rgba(grid, cells, values01, mask, cmap) -> u8[rows, cols, 4]`: alpha is 255 for drawn cells and 0 for empty or filtered cells.
  - `encode_png(rgba) -> bytes`: Pillow, `compress_level=6`, no metadata, so the output is deterministic.
  - `top_k(values, k)` / `bottom_k(values, k)` return row indices in deterministic order.
  - `legend(cmap) -> {cmap, stops: [9 "#rrggbb"]}`, sampled at LUT indices `round(i·255/8)`.
  - `compose_overview(thumbnail: Image, level0_size, grid, rgba, *, alpha=0.5, watermark: str | None) -> Image(RGB)`:
    - scale `s = thumb_w/level0_w`;
    - the NEAREST-resized cell image is pasted at `origin·s`;
    - an optional watermark text is drawn in red.
- **D-07: Colour maps and contribution normalisation.**
  - `VIRIDIS_RGB` = `cv2.applyColorMap(arange(256)[:,None], cv2.COLORMAP_VIRIDIS)`, BGR converted to RGB. A test checks the endpoints (68,1,84) and (253,231,37) within ±2. That OpenCV's viridis equals the matplotlib/CC0 data is UNVERIFIED.
  - `PUOR_RGB` is linearly interpolated from the ColorBrewer PuOr-11 stops `#7f3b08 #b35806 #e08214 #fdb863 #fee0b6 #f7f7f7 #d8daeb #b2abd2 #8073ac #542788 #2d004b`. These hex values and the CVD safety are UNVERIFIED; the executor checks them against colorbrewer2.org and records the result in the SUMMARY.
  - Never use jet or rainbow (REPORT-UI U2).
  - Contribution layers always use a symmetric-linear scale: `0.5 + 0.5·v/max|v|`. The request `norm` is ignored and echoed as `symmetric_linear`.

### C. Backend endpoints (all torch-free, served by the API process)
- **D-08: Freshness check (shared with Phase 14).** `AnalysisService.require_fresh_inference(inference_id) -> FreshInference(slide_id, record, result: dict, inference_dir, manifest_dir)`. The steps run in this order:
  1. Validate `INFERENCE_ID_PATTERN`; otherwise 404 `inference_not_found`.
  2. Find the slide from `jobs.latest(inference_id)`, else by scanning `_slide_dirs()` (the `get_inference` logic at `analysis_service.py:313-337`). The inference→slide map is cached in memory.
  3. Load the result with `load_inference_result`; none → 404.
  4. **Provenance first.** If `result["model_provenance"] == "synthetic_test_fixture"` and `settings.allow_synthetic_models` is false → 404 `model_unavailable` with `MODEL_UNAVAILABLE_MESSAGE`. This matches the registry hiding synthetic models (ADR-22). It runs before any slide or staleness check, so a hidden synthetic result never produces a 409 that would reveal it.
  5. `registry.resolve(slide_id)`; a missing file → 404 `slide_not_found`.
  6. If `str(registry.file_version(abs_path)) != result["slide_version"]` → 409 `stale_inference`.
  7. `result["extraction_id"]` must match `EXTRACTION_ID_PATTERN` (`patch_manifest.py:53`, defence in depth), else 404 `inference_not_found`. Only then `manifest_dir = processed_dir/slide_id/extraction_id`.

  Phase 14 D-28 (staleness step) calls this method.
  - Phase 10's routes are reads, not persistence, so they are **not** subject to the R-47 pipeline-version gate: a result with an older `pipeline_version` still renders (the screening payload echoes `pipeline_version`, D-21). Phase 14 and Phase 15 apply the R-47 gate (409 `inference_pipeline_stale`) **after** this check, reading `FreshInference.result["pipeline_version"]`; Phase 10 adds no pipeline check of its own.
- **D-09: New `WsiError` classes** (`app/errors.py`, pattern `:23-31`):

  | Class | Code | HTTP |
  |---|---|---|
  | `StaleInferenceError` | `stale_inference` | 409 |
  | `HeatmapUnavailableError` | `heatmap_unavailable` (detail = reason) | 409 |
  | `InvalidHeatmapParamsError` | `invalid_heatmap_params` | 422 |
  | `ModelCardNotFoundError` | `model_card_not_found` | 404 |
  | `InvalidModelCardError` | `model_card_invalid` | 409 |

  Existing codes are reused: `inference_not_found`, `slide_not_found`, `model_unavailable`, `patch_not_found`. Literal/range query validation keeps FastAPI's default 422 body, as the existing `test_request_validation` expects.
- **D-10: Services.**
  - `app/services/explainability_service.py::ExplainabilityService(settings, analysis_service, manager, cache)` provides `summary`, `heatmap_png`, `cells`, `overview` and `patch_image`.
  - `app/services/screening_service.py::ScreeningService(settings, analysis_service, safety_texts)` provides `screening`, `model_card` and `about_data`. `safety_texts` is the same object as `app.state.safety_texts` (D-46).
  - `app/services/render_cache.py::ByteLRU(max_bytes)` is thread-safe (`threading.Lock`), keyed by `(inference_id, kind, params, HEATMAP_RENDERER_VERSION)`. Next to it sit an `AttentionData`/manifest LRU (8 entries) and a thumbnail LRU keyed by `(slide_id, slide_version, max_size)`.
  - Everything is wired in the lifespan (`main.py:61-72`) plus `deps.py`. The routers `explainability`, `screening` and `assistant` (safety texts) are included next to `:92-96`. **10-01 is the only Phase 10 plan that edits `main.py`, `deps.py` and `config.py`.**
- **D-11: Routes** (`app/api/routes/explainability.py`, `screening.py`, `assistant.py`; opaque IDs only):

  | Route | Query | 200 |
  |---|---|---|
  | `GET /api/inference/{inference_id}/attention/summary` | `k` 1–32 (default 8), `bottom` 0–16 (default 4) | `attention-summary/1` (D-13) |
  | `GET …/heatmap.png` | `layer` matching `^(attention\|contribution:[A-Za-z0-9_.\-]{1,64})$` (default `attention`), `norm` `rank\|linear` (default `rank`), `top_pct` ∈ {100, 50, 20, 10} (default 100) | RGBA PNG, cols×rows |
  | `GET …/attention/cells` | `layer` | `attention-cells/1` (D-14) |
  | `GET …/overview.jpg` | `variant` `original\|heatmap`, `max_size` 256–2048 (default 1024), plus the heatmap params | JPEG q85 (D-15) |
  | `GET …/patches/{patch_index}/image` | `patch_index` int ≥ 0 (path), `size` 128\|256 (default 128) | JPEG q85 (D-16) |
  | `GET /api/inference/{inference_id}/screening` | `lang` en\|vi | `screening/1` (D-21) |
  | `GET /api/models/{model_id}/card` | — | `model-card-view/1` (D-20) |
  | `GET /api/assistant/safety-texts` (`assistant.py`) | `lang` en\|vi | `safety-texts/0` (D-46) |
  | `GET /api/about/data` (`screening.py`) | — | `about-data/1` (D-57) |

  Error behaviour:
  - every inference route runs D-08 first;
  - a heatmap-only failure gives 409 `heatmap_unavailable`;
  - `contribution:<unknown class>` gives 422 `invalid_heatmap_params`;
  - `patch_index ≥ N` gives 404 `patch_not_found`.
- **D-12: Caching headers.**
  - The `hm1` ETag is used only by routes whose output is a pure function of the immutable inference artifacts. `result.json` and `attention.h5` are immutable per `inference_id`; the slide file is covered by D-08. These routes are `attention/summary`, `heatmap.png`, `attention/cells`, `overview.jpg` and `patches/{i}/image`, with ETag = `"hm1-" + sha256(inference_id|route|sorted params|renderer version)[:16]`.
  - The JSON routes with mutable inputs hash those inputs:
    - `screening`: `"sc1-" + sha256(inference_id|lang|card_sha256 or "none"|texts_sha256|schema_version)[:16]`;
    - `models/{id}/card`: `"mc1-" + sha256(model_id|card_sha256)[:16]`;
    - `card_sha256` is the sha256 of the `model_card.json` bytes read for this response, so Phase 16's atomic card replacement (07 D-30) changes the ETag;
    - safety texts: the texts sha256 plus `lang`;
    - `about/data` has no ETag.
  - `If-None-Match` returns 304 only **after** D-08 (inference routes) or the model lookup plus card read (card route) has passed.
  - Images use `Cache-Control: private, max-age=3600`; JSON uses `private, no-cache`, so the browser always revalidates.
  - `cells` is gzip-compressed inside the route (`gzip.compress(level 6)`, `Content-Encoding: gzip`, `Vary: Accept-Encoding`) when the client accepts gzip. There is **no** global `GZipMiddleware`, so JPEG tiles pay no CPU and tile p95 is protected.
  - Budget: `WSI_EXPLAIN_CACHE_BYTES` (D-17).
- **D-13: `attention-summary/1`** (grid values below are CMU-1's, verified 2026-09-29 from its manifest):
  ```json
  {"schema_version":"attention-summary/1","inference_id":"inf_…","slide_id":"slide_…","pipeline_version":"1.0.0",
   "patch_count":4524,"grid":{"origin_x":2560,"origin_y":1024,"cell_w":256,"cell_h":256,"cols":164,"rows":118,
   "level0_width":46000,"level0_height":32914,"footprint_w":256,"footprint_h":256,"overlap":false},
   "layers":["attention"],"has_class_contribution":false,
   "stats":{"n":4524,"effective_patches":0.0,"effective_fraction":0.0,"top10_mass":0.0,"max_attention":0.0,"uniform_attention":0.0,"near_uniform":false},
   "top_k":[{"rank":1,"patch_index":0,"patch_id":"p000123","x_level0":2560,"y_level0":1024,"width_level0":256,"height_level0":256,"attention":0.0,"rank_pct":0.02}],
   "bottom_k":[…],"contribution_top":{"LUAD":[…4],"LUSC":[…4]} | null,
   "legend":{"attention":{"cmap":"viridis","stops":["#440154",…],"norm":"rank"},"contribution":{"cmap":"puor","stops":[…],"norm":"symmetric_linear"} | null},
   "renderer_version":"heatmap-1.0.0","synthetic":false}
  ```
  - `patch_id` comes from the manifest, because `attention.h5` has none.
  - `rank_pct = 100·rank/N`.
  - `has_class_contribution` = the dataset is present.
  - The response contains no paths.
- **D-14 `attention-cells/1`:** `{schema_version, layer, n, cols, rows, cell: int[], rank: int[], value: float[]}`.
  - The arrays are in manifest-row order, so the index is the `patch_index`.
  - `value` is the attention (or the signed contribution) rounded to 6 significant digits.
  - The gzipped size at 30k is UNVERIFIED and is measured in D-54.
- **D-15: Overview.**
  - The thumbnail is read with `read_thumbnail(osr, max_size)` (`tissue_detection.py:287`) under `manager.lease(slide_id)` + `entry.lock`, the same pattern as `tissue_service.py:86-93`, and it is cached (D-10).
  - `variant=heatmap` composites via `compose_overview`, with α = 0.5.
  - A synthetic result gets the watermark `SYNTHETIC TEST FIXTURE`.
  - The first cold read holds the slide lock, so tiles of that slide queue behind it. This is measured in D-54.
- **D-16: Patch image (fixes F4).**
  - The manifest is loaded with `load_patch_manifest(manifest_dir)` and cached per `(extraction_id, slide_version)`.
  - The patch is read with `read_patch(osr, manifest.patch_record(i), manifest.read_config())` (`patch_extraction.py:263-299`, `patch_manifest.py:255-289`) under lease + lock. This replaces the minimal `_get_config_for_patch` (`patch_service.py:278-283`).
  - `size=128` downsizes with LANCZOS.
  - The existing in-memory `/preview/{patch_id}` route (`patches.py:94-125`) is left unchanged.
- **D-17: Setting.** `explain_cache_bytes: int = 67_108_864` (`WSI_EXPLAIN_CACHE_BYTES`) in the AI block (`config.py:51-68`). There are no other new settings. The user adds it to `.env.example` (deny rule).
- **D-18: Import guard.** `test_api_process_does_not_import_torch` (`test_analysis_api.py:178-196`) is extended **in 10-01**, the plan that creates every route it calls:
  - it seeds a synthetic inference with the D-50 fixture writer (`allow_synthetic_models=True`);
  - it GETs every D-11 route, including `/api/assistant/safety-texts?lang=vi` (D-46) and `/api/about/data` (D-57), and asserts 200 for each;
  - it asserts that none of `torch`, `timm`, `qdrant_client`, `weasyprint` or `transformers` is in `sys.modules`.

  10-02 and 10-03 add no backend route. Phase 14 (14-03) extends the same test and keeps these GETs.

### D. Screening and model card
- **D-19: Model-card, confidence and formatter ownership (hard dependency on 07-03; XR-17).** Phase 10 consumes three Phase 7 (07-03) contracts and creates **none** of them.
  - `src/ai/wsi_ai/models/model_card.py` (07-CONTEXT D-30):
    - `load_model_card(model_dir) -> dict | None` returns None for a missing card *and* for an invalid one;
    - `validate_model_card(card) -> list[str]`;
    - `HELD_OUT_NOT_EVALUATED`;
    - schema chain `model-card/1.0` (07 D-30) → `1.1` (Phase 9) → `1.2` (Phase 16, additive held-out block); the validator accepts all three, and the D-20 projection reads each tolerantly.
  - `wsi_ai.inference.results.model_confidence(result) -> (value: float, calibrated: bool)` (R-30).
  - `wsi_ai.inference.results.format_confidence_percent(value, lang)` and its shared case file `src/ai/tests/fixtures/confidence_format_cases.json` (R-44). The backend does not format confidence for Phase 10's JSON (numbers stay numeric, R-44); the file is the oracle for the TS twin `formatPercent` (D-43).
  - **The earlier create-if-absent branch is withdrawn.** 10-01 starts only after 07-03's code tasks have committed these symbols (the code gate in §plan_breakdown). If one is missing when 10-01 starts, 10-01 is blocked and says so; it never writes a stand-in, so 07-03 simply creates them.
  - No other Phase 10 code re-implements any of these helpers.
- **D-20: `GET /api/models/{model_id}/card` → `model-card-view/1`.** An explicit pydantic projection (`app/schemas/explainability.py::ModelCardView`) that ignores unknown keys. The raw file is never served (07-CONTEXT D-33). Fields:
  - `model_id`, `model_version`, `created_at`, `weights_sha256_prefix` (12 chars), `variant`;
  - `architecture{name, description}`;
  - `encoders[{encoder_id, encoder_version, license, category, note}]`;
  - `task{task_id, task_name, class_names, class_display_names, vi_status, scope_statement{en, vi}}`;
  - `training_data{dataset, source, gdc_data_release, label_source, n_patients, n_slides, n_institutions}`. The card's `acknowledgement`/`attribution` are **not** projected, because About data (D-57) is their single rendering (R-39);
  - `protocol: dict`, `metrics{cv: dict | None, held_out_test{status, text, test_access_count, …}}`. `held_out_test` is read with defaults, and its unknown keys are dropped like any other. Phase 16 (16 D-33) extends this schema **additively** with a typed `HeldOutTestView` for the `model-card/1.2` block; Phase 10 names no 1.2 field itself, and D-38 renders evaluated metrics generically;
  - `calibration: dict | None`, `bias_checks: dict | None`;
  - `honesty_level`, `honesty_note`, `limitations[]`;
  - `provenance{git_commit, git_dirty, cv_run_id, refit_run_id, task_config_sha256}`.

  Lookup:
  - `model_registry.load_contract(model_id)`: a `ModelNotFoundError`, a hidden synthetic model or a `CheckpointError` (invalid contract) → 404 `model_unavailable` with `MODEL_UNAVAILABLE_MESSAGE`. The exception text is never returned. This mirrors `submit_prediction` (`analysis_service.py:272-277`).
  - `ScreeningService._read_card(model_dir) -> (card, card_sha256)` does **not** use `load_model_card`, because that function cannot tell a missing card from an invalid one. Instead:
    - `model_card.json` absent → 404 `model_card_not_found`;
    - a JSON parse error or `validate_model_card(card)` errors → 409 `model_card_invalid` with at most 3 messages;
    - each message passes `scan_public_payload` (R-28). A message with findings is replaced by "invalid model card".
- **D-21 `GET /api/inference/{id}/screening?lang=` → `screening/1`:**
  ```json
  {"schema_version":"screening/1","inference_id":"inf_…","slide_id":"slide_…","model_id":"…","language":"en","synthetic":false,
   "honesty_level":"TRAINED-ON-REAL|SYNTHETIC-TESTED|null",
   "prediction":{"predicted_class":"LUAD","class_names":["LUAD","LUSC"],"class_display_names":{"LUAD":"Lung adenocarcinoma (LUAD)","LUSC":"…"},
     "class_display_unverified":false,"confidence":{"LUAD":0.874,"LUSC":0.126},"predicted_confidence":0.874,
     "confidence_kind":"calibrated|uncalibrated","raw_probabilities":{…} | null,
     "calibration":{"method":"temperature","temperature":1.3,"source":"checkpoint"} | null,"band":null},
   "scope_text":"This model only distinguishes …","scope_source":"safety_texts:scope_note | safety_texts:tasks.<task_id>.scope",
   "texts_version":"texts-0.1.0","texts_sha256":"…",
   "model_card":{"available":true,"reason":null,"summary":{"model_version":"…","architecture_description":"…","encoders":[{"encoder_id":"…","license":"…","note":"…"}],
     "held_out_test_text":"Held-out test: not yet evaluated","cv_roc_auc":{"mean":0.0,"ci95":[0.0,0.0],"label":"model-selection estimate"},"calibration_method":"temperature | null"}},
   "heatmap":{"available":true,"reason":null,"has_class_contribution":false,"layers":["attention"],"patch_count":4524},
   "pipeline_version":"1.0.0","disclaimer":"<result.json disclaimer>"}
  ```
  - `honesty_level` comes from the card. Without a card it is `SYNTHETIC-TESTED` for a synthetic model and null otherwise; the UI shows null as "UNKNOWN — no model card".
  - Heatmap problems never fail the screening response; they show up as `heatmap.available=false` with a `reason`.
  - The result dict is read with `.get()` defaults, so pipeline 1.0 and 1.1 results both work.
  - `calibration.method` uses Phase 7's key value `"temperature"` (07 D-29/D-32, 09 D-10). The code never branches on that value (D-22).
  - The card summary carries `calibration_method` (a card fact), never a derived `calibrated` flag (R-30).
  - `scope_text` is never null. The safety texts are packaged data, and a load failure at startup is a startup error.
- **D-22: Confidence rules** (REPORT-UI §3.2; R-30).
  - `(value, calibrated) = model_confidence(result)` is the **only** calibration test. No Phase 10 code reads a `calibrated` key or branches on `calibration.method`'s value.
  - When `calibrated`:
    - `confidence` = `calibrated_class_probabilities`, `raw_probabilities` = `class_probabilities`, `predicted_confidence` = `value`;
    - the tag reads "temperature-calibrated (T = x)" when `calibration.temperature` is present, else "calibrated".
  - Otherwise `confidence` = raw softmax, tagged uncalibrated, and `raw_probabilities` is null.
  - `band` is always null unless the card has `calibration.confidence_bands: [{label: low|moderate|high, min}]`. Phase 7 cards define none, so there are **no bands in v1**; thresholds are never invented.
  - The wording is "model confidence"; the words severity, stage, risk, certainty and "probability of disease" appear only inside the negated safety texts.
- **D-23: Sources and precedence** (R-21: one backend source, so the Screening tab, the Insight and the PDF cannot drift).
  - **Scope text.**
    - The primary source is `tasks.<task_id>.scope[lang]` from the served safety texts, when that key exists (Phase 13 v1, once Phase 14 switches the source). The fallback is v0 `scope_note[lang]` with `{class_list}` = the class display names joined by the language's conjunction ("A and B" / "A và B"; the VI conjunction is UNVERIFIED).
    - `task_id` comes from `result["task_id"]` (`pipeline.py:162`).
    - `scope_source` names the key used.
    - The card's `task.scope_statement` is **never** used as `scope_text`. It appears only inside ModelCard, labelled "Model card statement" (D-38).
    - Before an inference exists (states `stale`, `no_model`, `inference_running`, `no_inference`), the UI renders the same `scope_note` from `useSafetyTexts` with `ModelInfo.class_names`.
  - **Class display names.** The first source that exists wins:
    1. `tasks.<task_id>.class_display.<label>[lang]` from the served texts (v1);
    2. `card.task.class_display_names[cls][lang]`;
    3. the raw class name.

    `class_display_unverified` is set when `lang == "vi"` and the source is unreviewed: texts `review_status("vi") != reviewed`, or card `vi_status == "UNVERIFIED"`.
  - ScreeningService reads texts through `app.state.safety_texts`, the object behind the safety-texts route. When Phase 14 switches that source to v1, both move together.

### E. Viewer heatmap layer (`WSIViewer.tsx` + `heatmapLayer.ts`)
- **D-24: New props** (all optional, so existing callers and tests are unchanged):
  ```ts
  heatmap?: { image: CanvasImageSource; grid: HeatmapGrid; opacity: number; caption: string; synthetic?: boolean } | null;
  highlights?: Array<{ rank: number; x: number; y: number; w: number; h: number; focused?: boolean }>;
  focusRegion?: { x: number; y: number; width: number; height: number; nonce: number } | null;
  heatmapTooltip?: (level0: { x: number; y: number }) => string | null;
  ```
  `caption` is required whenever `heatmap` is set, so `tsc` enforces R-19 at the call site. Its text is the safety text `heatmap_caption`.
- **D-25: Redraw wiring (fixes verified defects).**
  - The draw function is held in `drawRef.current` and refreshed on every render, so the init effect no longer calls the first-render closure (`WSIViewer.tsx:92-103` captures the `redrawOverlay` of `:301`).
  - Redraw happens synchronously on OSD `update-viewport` (raised after each world draw, `openseadragon.js:11428`) and on `resize` (`:21029`). The `zoom`/`pan` handlers only update the HUD, throttled with rAF.
  - All conversions pass `current = true`: `pixelFromPoint(p, true)` and `getBounds(true)`. The OSD 4.1.1 default is the *target* location (`openseadragon.js:21222-21226`), which today misplaces overlays during animations (`WSIViewer.tsx:320-321`).
- **D-26: Keyed DOM overlays.**
  - `overlaysRef: Map<"tissue", HTMLElement>`.
  - `viewer.clearOverlays()` (`:157`) is removed; the tissue effect removes only its own element.
  - The exit grep covers **production sources only**: `grep -rn clearOverlays src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'` must return zero hits. The OSD mock in `WSIViewer.test.tsx` legitimately defines a `clearOverlays` spy, and the behavioural check is `expect(clearOverlaysSpy).not.toHaveBeenCalled()`.
  - The heatmap, patch grid, outlines and ROI are canvas layers.
- **D-27: Canvas sizing.**
  - `ResizeObserver` on the container (falling back to window `resize` in jsdom) sets `canvas.width = round(cssW·dpr)` and the same for height, then `ctx.setTransform(dpr, 0, 0, dpr, 0, 0)`.
  - The canvas is no longer resized every frame (`:310-311`). Each frame calls `clearRect` only.
- **D-28: Draw order, heatmap draw and HUD caption.**
  - Order: heatmap → Phase 2 patch grid → top-k outlines (rank labels) → ROI (REPORT-UI §2.5).
  - Heatmap: `visible = tiled.viewportToImageRectangle(viewport.getBounds(true))` → `visibleCellRect(grid, visible)` → `{sx, sy, sw, sh}` in cell units, clamped. The destination is `imgToContainer(origin + s·cell)`. Then `imageSmoothingEnabled = false`, `globalAlpha = opacity` and `drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh)`.
  - The heatmap is skipped (with a HUD note) when `getRotation() !== 0`, or when `img.naturalWidth/Height ≠ cols/rows` (with a `console.warn`).
  - A synthetic heatmap shows the HUD badge `data-testid="heatmap-synthetic-watermark"`.
  - **R-19 caption.** Whenever `heatmap` is non-null, the HUD (`wsi-hud`, `WSIViewer.tsx:387`) shows `<span data-testid="heatmap-caption">{heatmap.caption}</span>`. This includes the case where the Screening tab is hidden: panels stay mounted and `enabled` persists (D-33, D-39), so the heatmap can stay on the slide while Processing or AI Analysis is shown.
- **D-29: Patch-grid culling.**
  - Each frame converts the visible rect to level-0 once and filters the patches by 4 comparisons in level-0 space; only visible rects are converted to screen space.
  - `MAX_RENDER` (`:343`) becomes 4000 drawn rects. Hitting it shows a HUD hint `viewer-grid-dense-hint` ("zoom in to see all patches") instead of silently stopping.
- **D-30: Hover.**
  - In navigate mode, `pointermove` is throttled with rAF: pixel → image coordinates → `heatmapTooltip(level0)`.
  - The result renders in `<div class="wsi-viewer__tooltip" data-testid="heatmap-tooltip">` next to the pointer, with no `aria-live`. The gallery and stats are the accessible alternative.
  - The lookup is O(1) through `buildCellLookup`.
  - A tooltip appears only for drawn cells (inside `top_pct`). It shows rank and attention (criterion 1).
- **D-31: Focus and highlights.**
  - When `focusRegion.nonce` changes: `viewport.fitBounds(tiled.imageToViewportRectangle(expandRect(r, 4, slideSize)))`.
  - The focused highlight is drawn with a 3 px accent stroke plus a dashed outer ring; the others use a 1.5 px stroke with a rank label.
- **D-32: `heatmapLayer.ts`** (pure and unit-tested, with no canvas):
  - `visibleCellRect(grid, rect) -> {sx, sy, sw, sh} | null`;
  - `cellAt(grid, x, y) -> number | null` (the far edge is exclusive);
  - `cellToLevel0(grid, cell)`;
  - `buildCellLookup(cells: number[], cols, rows) -> Int32Array` (−1 = empty);
  - `cullRects(rects, level0View) -> number[]`;
  - `expandRect(r, factor, bounds)`;
  - `formatHover(...)`.

### F. Right column, Screening tab and state matrix
- **D-33: Tabs.**
  - `src/frontend/src/components/Tabs.tsx` follows the WAI-ARIA tabs pattern (`role=tablist/tab/tabpanel`, `aria-selected`, `aria-controls`, arrow/Home/End keys, roving `tabIndex`).
  - Tab ids: `processing` (ProcessingPanel + MetadataPanel), `analysis` (AnalysisPanel) and `screening`. The default is `processing`, persisted in `localStorage["wsi.rightTab"]` inside try/catch.
  - **All panels stay mounted.** Inactive panels get the `hidden` attribute, so AnalysisPanel polling and selections survive tab switches.
  - Test ids: `right-tab-<id>` and `right-panel-<id>`.
  - `.app__right` changes from 340 px (`global.css:132-138`) to `flex: 0 0 auto; width: 380px; min-width: 380px; max-width: 50vw; resize: horizontal; overflow: auto`, using flexbox (ADR-8). A fixed `flex-basis` would override the inline width that CSS `resize` sets. `screening.spec.ts` asserts that setting an inline `width` changes the rendered width (`getBoundingClientRect`).
  - `viewer.spec.ts:65-71` gains a click on the "AI Analysis" tab before its assertions; no other change.
- **D-34: Selection lifting.**
  - `AnalysisPanel` gains an optional `onSelectionChange?: (s: AnalysisSelection) => void`, called from an effect keyed on `[slideId, status, extraction_id, model_id, result?.inference_id, activeInferenceJob?.job_id, loadError]`.
  - Type: `AnalysisSelection {slideId, status, loadError, extraction, model, result, activeInferenceJob, featureCacheReady}`, where `extraction`, `model` and `result` are the values derived at `AnalysisPanel.tsx:78-102`.
  - `App` stores the selection. The Screening tab reuses AnalysisPanel's single polling loop, so nothing is fetched twice.
- **D-35: ScreeningTab composition** (`src/frontend/src/features/screening/ScreeningTab.tsx`), in order:
  1. `screening-banner` (`role="note"`, safety text `banner`, always rendered);
  2. `screening-synthetic-banner` (red; first when synthetic);
  3. `ScreeningOutput`, which ends with the result `disclaimer` line (`lang="en"`, since it comes from the artifact);
  4. `OverviewThumbs`;
  5. `HeatmapControls`;
  6. `TopPatchGallery`;
  7. `ModelCard` (collapsed `<details>`);
  8. `AboutData` (collapsed `<details data-testid="about-data">`, D-57; rendered in every state);
  9. `assistantSlot?: ReactNode`, rendered inside `data-testid="screening-assistant-slot"` only when given.

  Phase 14's `AssistantStatusPanel` (14 D-39) and Phase 15's `AssistantSection` (15 D-11) mount in that slot; there is no separate "AI Insight" tab.
- **D-36: Honest state matrix.**
  - `screeningState.ts::deriveScreeningState({selection, screening, screeningError, summaryError, card, cardError, texts, textsError}) -> ScreeningView`.
  - `ScreeningView = {state, synthetic, heatmap: "shown"|"hidden"|"unavailable", cardStatus: "ok"|"missing"|"invalid"|"loading", reasonKey}`.
  - **Precedence** (the first match wins; a `screeningState.test.ts` case pins the order):
    1. `texts_unavailable`;
    2. `no_slide`;
    3. `loading` (texts pending or `status == null`) / `load_error`;
    4. `stale`;
    5. `no_patch_data`;
    6. `no_model`;
    7. `inference_running`;
    8. `no_inference`;
    9. `screening_error` (any screening failure except 409 `stale_inference`, which maps to `stale`);
    10. `ready`, whose orthogonal attributes are `synthetic`, `cardStatus` and `heatmap`.
  - Each row below has one vitest case in `screeningState.test.ts` and one render assertion in `ScreeningOutput.test.tsx`.
  - Fault-injected Playwright rows use `page.route`: `fulfill` with a status, a held response, or `route.fetch()` plus a JSON patch of the real backend response. These cover UI state handling only; the backend paths are covered by pytest.

  | state | Trigger | Screening UI | Heatmap | Playwright |
  |---|---|---|---|---|
  | `no_slide` | no slide | banner + "Select a slide" | none | clean, before selection |
  | `loading` / `load_error` | texts pending or status null / loadError | spinner line / error code | none | seeded: analysis-status held until asserted / `fulfill(500)` |
  | `no_patch_data` | no ready extraction and none stale | pointer to Processing/AI Analysis | none | clean. Backend A has no manifest and no model; `no_patch_data` wins by precedence, as `viewer.spec.ts` expects |
  | `stale` | (no ready extraction and ≥ 1 `stale`) or a 409 `stale_inference` from screening/summary | "Result is stale — re-run processing and prediction" | hidden | seeded `stale.tif` |
  | `no_model` | 0 available models | EN: the backend `model_unavailable_message` verbatim; VI: `vi.ts` text | none | seeded `noinfer.tif` with analysis-status patched to `models: []` |
  | `inference_running` | active inference job | "Prediction queued/running · {stage}" | none | seeded `noinfer.tif` with a queued `inference` job injected into `active_jobs` |
  | `no_inference` | model + extraction, no result (plus "Extract features first" without a cache) | pointer to AI Analysis | none | seeded `noinfer.tif` |
  | `ready` + synthetic | provenance synthetic (test mode only) | synthetic banner first, then the output; the synthetic card shows "Held-out test: not yet evaluated" | shown + watermark | seeded `sample.tif` |
  | `ready` real, not evaluated | non-synthetic card, `held_out_test.status = not_yet_evaluated` | output + "Held-out test: not yet evaluated" | shown | **Exception, justified.** It needs a TRAINED-ON-REAL model, and mocking one in the browser would make synthetic output look real. It is covered by vitest, the D-55 real test and the UAT. The not-evaluated rendering itself is covered by the seeded synthetic card |
  | `ready` real, evaluated | card status `evaluated` (Phase 16) | output + test metrics with CIs and the access count | shown | seeded `sample.tif` with the card response replaced by a SYNTHETIC-TESTED `evaluated` card-view fixture (rendering only; `test_card_projection_evaluated_generic` covers the backend) |
  | card missing / invalid | card 404 / 409 | output + "No model card registered — performance unknown" / error, honesty "UNKNOWN" | shown | seeded `nocard.tif` / `badcard.tif` (real backend 404 / 409) |
  | heatmap unavailable | summary 409 `heatmap_unavailable` | output | "Heatmap unavailable ({reason})" | seeded `noattn.tif` |
  | `screening_error` | any other screening error | error code + message | hidden | seeded: screening `fulfill(500)` |
  | `texts_unavailable` | safety texts failed | "Safety texts could not be loaded — screening output hidden" (from `en.ts`/`vi.ts`) | hidden | seeded: safety-texts `fulfill(500)` |
  | LLM offline, index missing, queued LLM job, generation failed | assistant rows | unchanged (independent of `assistantSlot`) | unchanged | the Insight/Q&A/PDF columns belong to Phase 15 UI-04 |

  For `nocard.tif` and `badcard.tif`, the spec selects that slide's model in the AI Analysis tab before opening Screening.
- **D-37: Content rules.**
  - The wording is "Model-predicted subtype", never "diagnosis", "detected" or "disease" (P9).
  - The class list is always shown once a model is known, from `ModelInfo.class_names` or the screening response. The scope uses `scope_text`, or `scope_note` before an inference exists (D-23).
  - The confidence label is the safety text `confidence_label` ("Model confidence (not severity or stage)"). Bars reuse `.analysis-probs`. The tag follows D-22, and raw softmax values go in `<details>` when calibrated. No `%` is rendered without an inference.
  - **Forbidden-term tests, two scopes.**
    - **Authored text.** This covers Phase 10's `en.ts`/`vi.ts` values and every safety text. After removing the YAML `allowed_negations[lang]` fragments, none of these may remain:
      - EN: `\b(diagnos\w*|detected|severity|severe|stag(e|ing)|risk|certain\w*)\b`;
      - VI: `chẩn đoán`, `giai đoạn`, `mức độ nặng`, `nguy cơ` (the VI list itself is UNVERIFIED).

      Tested by `test_safety_texts_v0.py::test_forbidden_terms_only_negated` and `i18n.test.tsx`.
    - **Rendered Screening tab** (`ScreeningOutput.test.tsx`, `ModelCard.test.tsx`, `AboutData.test.tsx`, E2E). Some strings are data the phase does not author: card fields, the result `disclaimer` and the About-data constants. From these, the YAML `allowed_data_terms[lang]` (regexes) are also stripped before the same check runs.
      - v0 `allowed_data_terms.en` holds `\bdiagnostic(\s*\([^)]*\))?\s+slides?\b`, the TCGA sample-type nomenclature. Examples: "H&E diagnostic slides" in `SCOPE_STATEMENT_EN`; "diagnostic (DX, FFPE) slides" and "diagnostic slides" in the dataset and attribution texts (06 D-51).
      - It also holds the escaped exact pipeline `DISCLAIMER` (`pipeline.py:55-58`, "…Not a clinical diagnosis; attention values are not validated explanations.").
      - `test_safety_texts_v0.py::test_allowed_data_terms_include_pipeline_disclaimer` reads the constant from `pipeline.py` via `ast` (torch-free) and asserts equality.
      - The fixtures use a Phase-7-shaped card with 07 D-30 wording: the scope statement, the dataset text and the limitations list.
- **D-38: ModelCard.**
  - It renders the D-20 fields:
    - the SHA prefix only; a test asserts that no 64-hex string appears;
    - the honesty badge with a one-line meaning;
    - the held-out text;
    - CV ROC-AUC with CI and the label "model-selection estimate";
    - calibration, limitations and encoders;
    - the licence badge "Non-commercial licence: CC-BY-NC-4.0" for NC encoders;
    - `encoder_note_imagenet`, which comes from the safety texts.
  - `task.scope_statement[lang]` is shown only here, labelled "Model card statement". It is never the Screening scope (D-23).
  - Everything is rendered from the card; the protocol wording is never hard-coded.
  - Evaluated test metrics (Phase 16) are rendered generically: every numeric entry with a `ci95`.
- **D-39: HeatmapControls.**
  - Controls:
    - toggle `heatmap-toggle` (`role="switch"`, default **off**);
    - layer select (`attention` plus `contribution:<cls>` only when `has_class_contribution`);
    - norm select (`rank` / `linear`; disabled for contribution);
    - opacity range 0–1, step 0.05, default 0.5;
    - top % select (100/50/20/10);
    - "outlines" checkbox (default on).
  - Legend: CSS gradient from the 9 stops, low/high labels and the norm text.
  - Stats: "effective patches N_eff of N · top 10 % hold Y % of attention", plus a near-uniform note.
  - Caption: `heatmap_note` (or `contribution_note`) from the safety texts.
  - `useHeatmap(inferenceId, summary)` in `App` holds `{enabled, layer, norm, topPct, opacity, showOutlines}`.
    - It resets `enabled` and `layer` when the inference changes.
    - `enabled` persists across tab switches; the viewer HUD caption (D-28) covers the hidden-tab case.
    - It decodes the PNG (`img.decode()`) and loads cells only while enabled.
- **D-40: TopPatchGallery and OverviewThumbs.**
  - Gallery:
    - 8 tiles in a 2×4 grid, `<img loading="lazy">` from D-16 with `size=128` and alt "Patch rank {r} of {N}";
    - each tile shows rank, `rank_pct` and level-0 coordinates, and has a "Show in viewer" button that sets `focusRegion`;
    - a collapsed `<details data-testid="gallery-least">` holds the 4 least-attended patches;
    - when `contribution_top` exists, there are also tabs "Most {A}-supporting / Most {B}-supporting" (4 each);
    - the caption is `gallery_note`, which contains "association, not localisation".
  - OverviewThumbs: `overview.jpg`, variants original and heatmap, `max_size=512`. Directly under the heatmap variant is `<p data-testid="overview-heatmap-caption">` with the safety text `heatmap_caption` (R-19).

### G. i18n and safety texts v0
- **D-41: Files and API.** `src/frontend/src/i18n/`:
  - `en.ts` (`export const en = {...} as const; export type MessageKey = keyof typeof en`);
  - `vi.ts` (`export const vi = {...} satisfies Record<MessageKey, string>`, so a missing or extra key fails `tsc`);
  - `I18nProvider.tsx` (`useT(): (key: MessageKey, vars?: Record<string, string | number>) => string` with `{name}` interpolation, and `useLang(): [Lang, (l: Lang) => void]`);
  - `format.ts`, `review.ts`, `safetyTexts.ts`, `LanguageToggle.tsx`, `index.ts`.
  - Without a provider the context defaults to EN, so existing tests that render components bare keep passing.
  - `main.tsx:6-10` wraps `<App/>`.
  - The language is persisted in `localStorage["wsi.lang"]`, default `en`. An effect sets `document.documentElement.lang`, replacing the static `lang="en"` of `index.html:2` at runtime.
  - Keys are flat and dotted, with namespaces `app.*`, `tabs.*`, `lang.*`, `viewer.*`, `processing.*`, `slides.*`, `metadata.*`, `status.*`, `analysis.*`, `screening.*`, `heatmap.*`, `gallery.*`, `modelcard.*`, `about.*` and `error.<code>`. Phase 14 adds `assistant.status.*`; Phase 15 adds `assistant.*`, `evidence.*`, `qa.*` and `report.ui.*`.
  - 10-02 creates the core and the keys of the new components. 10-03 adds the keys of the existing components (D-42).
- **D-42: Migration** (10-03).
  - Every visible string in App, StatusBar, SlideBrowser, MetadataPanel, ProcessingPanel, AnalysisPanel and the WSIViewer HUD goes through `t()`. The new components use `t()` from 10-02 on.
  - The EN values are byte-identical to today's strings, so the 16 existing vitest tests and the `viewer.spec.ts` assertions keep passing.
  - Strings added later by Phases 8 and 9 follow the same rule (DEV_GUIDE).
- **D-43: `format.ts`** (one confidence display contract, R-44; XR-11).
  - `formatPercent(v, lang, digits = 1)` stays `Intl`-based: `new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", {style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits}).format(Number(v.toFixed(digits + 2)))`.
  - **Semantics, identical to Phase 7's `wsi_ai.inference.results.format_confidence_percent` (07 D-37, 07-03):** take the exact binary value of the IEEE-754 double (the number parsed from JSON), multiply by 100 exactly, and round to 0.1 half-up (Python: `Decimal(value) * 100` quantised to `0.1` with `ROUND_HALF_UP`; never `Decimal(str(value))`, never float `value * 100`). EN renders `87.4%` and VI `87,4%`, always one decimal, with no space or NBSP before `%`, and `-0` renders `0.0%`. The domain is finite probabilities in [0, 1]: anything else throws `RangeError`, mirroring the Python `ValueError`. Confidence always uses `digits = 1`, the only value the fixture covers.
  - **Why the `toFixed` pre-quantisation.** `Number.prototype.toFixed` rounds the exact binary value and, on an exact tie, picks the larger candidate (ECMA-262), which equals `ROUND_HALF_UP` for v ≥ 0; it also maps `-0` to `"0.000"`. ICU instead rounds the *shortest round-trip* decimal of the double, so a bare `Intl` call breaks the contract. Measured 2026-09-29 (Node 24.18, ICU 78.3): bare `Intl` gives 0.6785 → `67.9%`, 0.8755 → `87.6%`, 0.1235 → `12.4%` and -0 → `-0.0%`, where the exact-binary rule gives `67.8%`, `87.5%`, `12.3%` and `0.0%`. Phase 7 found the same result independently (07 D-37 "measured conflict") and put trap rows in the fixture. With the pre-quantisation, `Intl` only renders the separator and sign (its own `halfExpand` is a no-op on a 3-decimal value). All 13 rows of the 07 D-37 table, including the traps 0.0015, 0.6785, 0.8755 and -0.0, pass in EN and VI. A scratch comparison of 50,014 further values (10,000 computed 0.1 % ties, 20,000 float32-derived and 20,000 random doubles) gave 0 mismatches. R-44's remark that the exact-binary rule "equals ICU `halfExpand`" therefore holds only after this pre-quantisation.
  - `formatNumber`, `formatInteger` and `formatDateTime(iso, lang)` follow the same `Intl` pattern.
  - Every confidence string in Phase 10 goes through `formatPercent`: the Screening headline, the per-class bars, the raw-softmax `<details>`, and the heatmap `top10_mass` statistic. No other percent formatting exists in production sources: `grep -rn 'style: *"percent"' src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'` hits only `i18n/format.ts`.
  - **Tests** (`i18n.test.tsx`; exact string equality, no regex):
    - `formatPercent matches the shared confidence fixture`: reads `src/ai/tests/fixtures/confidence_format_cases.json` (schema `confidence-format-cases/1.0`; Phase 7 07-03 owns it together with the Python formatter) with `node:fs`, resolved from the repo root, never copied into `src/frontend`, and asserts every case in EN and VI. The file must contain at least 0.874, 0, 1, 0.8745, 0.9995, 0.00049 and 0.05 (R-44), plus the ICU trap rows 0.0015, 0.6785, 0.8755 and -0.0 (07 D-37). A missing file fails the test instead of skipping it.
    - `formatPercent does not use raw Intl rounding`: 0.6785 → `67.8%`/`67,8%` and 0.1235 → `12.3%`/`12,3%` (bare `Intl` gives 67.9 %/12.4 %). This guards the pre-quantisation even if a fixture row is removed.
    - `formatPercent rejects non-finite and out-of-range values` (`NaN`, `Infinity`, -0.01, 1.01 → `RangeError`).
- **D-44: VI review markers.**
  - `review.ts` exports `VI_REVIEW = {status: "UNVERIFIED", reviewer: null, reviewed_at: null, en_sha256: null}`. Phase 15 UI-05 replaces it with a hash-bound record.
  - When `lang === "vi"` and the status is not `REVIEWED`, `LanguageReviewNotice` (`lang-review-notice`) is shown under the header.
  - `<UnverifiedMark/>` (`unverified-marker`, text "UNVERIFIED", with a title) follows every backend safety text listed in `unverified_keys` and every VI class name with `class_display_unverified`.
  - Tests:
    - key parity at runtime as well as in `tsc`;
    - no empty values;
    - all values NFC;
    - no VI value identical to EN outside the allowlist `{LUAD, LUSC, ABMIL, ID, PNG, EN, VI, …}`.
- **D-45: Safety texts v0** (`src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml` + `src/ai/wsi_ai/generation/safety_texts.py`; `generation/__init__.py` stays import-light). **Created in 10-01**, because ScreeningService (D-23) and the import guard (D-18) need them.
  - Schema `safety-texts/0`, `texts_version: "texts-0.1.0"`, `review: {vi: UNVERIFIED, reviewer: null, reviewed_at: null}`, `texts.<key>.{en, vi}`, `allowed_negations.{en, vi}: [str]`, `allowed_data_terms.{en, vi}: [regex]` (D-37).
  - Loader: `load_safety_texts(version: str = "v0") -> SafetyTexts` with `.get(key, lang, **vars)` (strict: a missing variable raises), `.as_dict(lang)`, `.keys()`, `.version`, `.sha256` (16 hex of the file bytes), `.review_status(lang)` and `.unverified_keys(lang)`. These are Phase 13 D-42's method names; Phase 14 calls `load_safety_texts("v1")`.
  - **Key names use Phase 13's v1 dotted spelling**, so v0 → v1 needs no key rename.
  - **Ownership branch.**
    - If Phase 13's `wsi_ai/generation/safety_texts.py` already exists when 10-01 runs, 10-01 creates no second loader. It adds the v0 keys (or the v0 YAML) through that loader's API and binds the route to it.
    - Otherwise 10-01 creates the loader. Phase 13 (13-01) then keeps **all 12** v0 keys below, with the same names and meaning (`test_v0_keys_preserved`), plus the `allowed_negations`/`allowed_data_terms` semantics, and 13-04 migrates the call sites.
  - Add `[tool.setuptools.package-data] "wsi_ai.generation" = ["texts/*.yaml"]` to `src/ai/pyproject.toml`.
  - v0 keys and EN text (12):

    | Key | EN text (from REPORT-UI §2.3, §2.7, §3.2, §3.4; R-19) |
    |---|---|
    | `banner` | "AI screening support — not a diagnosis. Findings must be reviewed by a qualified pathologist." |
    | `scope_note` | "This model only distinguishes {class_list}. It will output one of these for any slide, including normal lung, other tumour types, metastases or non-lung tissue." |
    | `confidence_label` | "Model confidence (not severity or stage)" |
    | `confidence_note` | "Model confidence is the model's output score for each class. It is not a probability of disease, severity, stage or risk." |
    | `model_confidence_meaning.uncalibrated` | "Uncalibrated softmax output." |
    | `model_confidence_meaning.calibrated` | "Temperature-calibrated on out-of-fold predictions (model-selection estimate)." |
    | `heatmap_note` | "Relative attention (rank within this slide). Shows regions that most influenced the model's pooled slide representation — association, not tumour localisation. Attention is not an explanation." |
    | `heatmap_caption` | "Attention map — association, not localisation." (viewer HUD, overview thumbnail, Phase 15 figures) |
    | `contribution_note` | "Signed contribution of each region to the model's {class_a}-vs-{class_b} logit. Internal model decomposition, not ground truth." |
    | `gallery_note` | "Patches ranked by model attention — association, not localisation. Not annotated tumour regions; a pathologist must review the full slide." |
    | `encoder_note_imagenet` | "ImageNet-pretrained encoder, not a pathology foundation model." |
    | `synthetic_watermark` | "SYNTHETIC TEST FIXTURE — outputs are meaningless." |

    Every VI value is drafted by the executor and marked UNVERIFIED (Q-F). The REPORT-UI VI drafts are reused where they exist. Every fixed text must pass the D-37 authored-text check once its `allowed_negations` are removed.
- **D-46: Endpoint.** `GET /api/assistant/safety-texts?lang=en|vi`.
  - Backend (10-01): new `src/backend/app/api/routes/assistant.py` and `src/backend/app/schemas/assistant.py::SafetyTextsResponse` (`extra="forbid"`). Phase 14 (14-02) *extends* both files; its file list changes from "create" to "create or extend".
  - Response: `{schema_version: "safety-texts/0", version: "texts-0.1.0", sha256, lang, texts: {key: str}, unverified_keys: [str], review: {status, reviewer, reviewed_at}}`, with `Cache-Control: private, no-cache` and an ETag (D-12).
  - The texts are loaded once at startup into `app.state.safety_texts`, shared with ScreeningService (D-23).
  - Frontend (10-02): `fetchSafetyTexts(lang)` in `api.ts`, and `useSafetyTexts(lang)` (in `i18n/safetyTexts.ts`), which caches per language for the session.
    - The TS type **requires only `lang`, `texts` and `unverified_keys`**. These fields survive Phase 14's switch to `{lang, sets[], texts, unverified_keys}` (14 D-32). `schema_version`, `version`, `sha256` and `review` are optional.
    - Phase 15 reuses this hook rather than creating `features/assistant/useSafetyTexts.ts`, reconciled through its D-01 seam.

### H. Attention sanity checks (XAI-06; EVALUATION §3.9)
- **D-47: Placement** (one implementation).
  - `src/ai/wsi_ai/evaluation/attention_checks.py` (torch-free numerics):
    - `spearman(a, b) -> tuple[float | None, str | None]` (None + reason when an input is constant). It reuses a rank correlation from `wsi_ai.evaluation.stats` if 05-04 exposes one; otherwise it is a local average-rank Pearson (no scipy);
    - `summarize_randomization(per_slide) -> dict`;
    - `summarize_deletion(records, qs, *, groups, B = 2000, seed = 1337) -> dict`, which **delegates** its CI to the Phase 5 `wsi_ai.evaluation.stats` cluster bootstrap with `cluster_key = patient_key` (R-36; function name per 05-SUMMARY). It has no local resampling code;
    - `stability(attn_by_model: dict[str, np.ndarray]) -> dict`.
  - `src/ai/wsi_ai/inference/attention_probes.py` (torch; workers and experiments only):
    - `randomize_cascade(model, stage, seed) -> nn.Module`. It works on a deep copy and re-initialises `classifier` → `attention_w` → `attention_u`/`attention_v` → `instance_encoder`, the modules at `abmil.py:73-81`. A dual-path model's fusion lives inside `instance_encoder`;
    - `attention_for_bag(model, bag, chunk)`;
    - `deletion_probe(model, bag, attention, target_index, qs = (1, 5, 10, 20), n_random = 20, seed = 1337) -> DeletionRecord`.
  - **The library is split-agnostic and holds no lock** (R-49). It takes models, bags and arrays, never slide lists or label CSVs, and imports no test-lock API. The only split guard lives in the CLI (D-48). Phase 16 computes held-out attention by calling these functions under its **own** frozen evaluation subject and access count (16 D-22..D-26). The cascade stage names and `summarize_deletion` (B, `patient_key` clusters) are the contract Phase 16 consumes; where Phase 16 needs a missing semantic, it extends this module (16-02), never a copy.
- **D-48: CLI `experiments/attention_checks.py`.**
  - Flags: `--models-dir DIR --model-id ID`, `--processed-dir DIR`, `--inference-id inf_…` (repeatable) or `--inference-list FILE`, `--checks randomization,deletion,stability`, `--fold-checkpoint DIR` (repeatable; Phase 7 `cv/fold_{k}_rep_{r}/checkpoint/…`), `--label-csv PATH`, `--split dev`, `--device cpu|cuda` (default cpu), `--gpu-lease on|off` (default on), `--allow-synthetic`, `--out-root DIR`.
  - **Paths (R-25).**
    - Defaults come from `wsi_ai.runtime.paths`: `WSI_*` directories and `experiments_runs_dir()` for `--out-root`.
    - Relative flag values are resolved against `repo_root()`, never the CWD.
    - The summary JSON prints absolute resolved paths.
    - An `--out-root` outside `experiments/runs/` is refused (exit 2). Tests redirect it through the Phase 5 override (name per 05-SUMMARY).
  - **GPU order (R-26).** `--device cuda` runs: acquire `GpuLease` → `unload_ollama_models()` → `check_cuda_headroom()` → only then `resolve_device`. `--gpu-lease off` is accepted only with `--device cpu`.
  - Bags are loaded from `result.json` `feature_cache_ids` (else `feature_cache_id`), concatenated in contract order after the Phase 5 compatibility check.
  - Guards:
    - a trained model requires `--label-csv`. The slide → patient/split mapping lives in memory only (R-27);
    - **single path to held-out attention (R-49; XR-15).** The CLI has **no** test-unlock branch:
      - `--split` accepts only `dev`. The value `test` is recognised explicitly (not left to an argparse `choices` error) and exits **4** (`test_access_refused`) during argument validation, before any model, label, feature or result file is opened. Any other value exits 2;
      - there are no `--new-test-access` or `--reason` flags; passing them is an argparse error (exit 2);
      - a dev run whose inference list contains a slide whose patient is `split == "test"` in the label CSV also exits 4, fail-closed, before any bag is loaded and without writing a run directory;
      - the CLI imports and calls **no** Phase 5 test-lock or grant API, so it can never create, extend or count a held-out access. No phase runs it on the test split; Phase 16 uses the D-47 library instead.
  - Exit codes follow the R-41 / 07 D-05 table: 2 config, 3 integrity, 4 test access refused, 5 `gpu_busy` (lease held elsewhere under `--device cuda`), 6 missing or misaligned features (the Phase 5 compatibility check).
- **D-49: Output.**
  - Location: `experiments/runs/<UTC-stamp>_attention-checks_<sha8>/{attention_checks.json, run_manifest.json}` (Phase 5 writer).
  - Schema `attention-checks/1`: `{honesty_level, model_id, n_slides, split, split_check: "label_csv|not_performed", randomization: {cascade: [{stage, median_rho, iqr, per_slide}], differs_heuristic: median_rho < 0.5}, deletion: {qs, n_random, per_q: [{q, mean_drop_top, mean_drop_random, mean_diff, ci95, ci_method, B}]}, stability: {models, pairwise_median_rho, per_slide}, caveat}`.
  - `per_slide` entries are keyed by `patient_key` (`wsi_ai.tasks.labels.patient_key`, R-27) and `inference_id`. They never contain a TCGA barcode, a GDC UUID or a slide file name. A CLI test runs `scan_public_payload` over the JSON (R-28).
  - The caveat reads "attention is not explanation (Jain & Wallace 2019); association, not localisation".
  - The drop is measured in the predicted class's raw softmax probability.

### I. Fixtures, E2E and performance
- **D-50: Synthetic fixture.** `src/ai/wsi_ai/inference/synthetic_fixture.py::write_synthetic_inference(*, slide_path, data_dir, processed_dir, models_dir, output_size = 128, stride = None, model_id = "synthetic_fixture_abmil", class_names = ("LUAD", "LUSC"), task_id = "synthetic_fixture_task", peak_cell = None, with_class_contribution = True, calibrated = False, card: Literal["valid", "missing", "invalid"] = "valid", write_attention = True, seed = 1337) -> SyntheticInferenceFixture(slide_id, extraction_id, model_id, inference_id, patch_count, peak_patch_index, low_patch_index, grid)`. Torch-free. It writes:
  - the manifest, following the `conftest.py:48-90` pattern;
  - `checkpoint.json` (format 1.1, 05-02) plus a placeholder `model_weights.pt` (`read_contract` never reads weights, `checkpoint.py:220-232`), provenance `synthetic_test_fixture`;
  - the card:
    - `valid` writes a `SYNTHETIC-TESTED` card validated by D-19, with 07 D-30 wording for the scope statement, the dataset and the limitations;
    - `missing` writes none;
    - `invalid` writes a card that fails `validate_model_card`;
  - `result.json` with every `InferenceResult` field, plus the Phase 7 calibration fields when `calibrated`;
  - `attention.h5` with a Gaussian peak (σ = 1.5 cells, floor 1e-4, sum 1), and optionally `class_contribution`/`logits` with rows summing to logits.

  `write_synthetic_inference_for_manifest(manifest_dir, …)` reuses an existing manifest (CMU-1 benchmark). The ai tests' `build_manifest` switches to this helper only if that is trivial; otherwise it is left alone.
- **D-51: Seed CLI** `src/backend/scripts/seed_e2e_fixture.py`.
  - Invocation: `--data-dir D --processed-dir P --models-dir M --out FIXTURE_JSON`, or the shorthand `--root DIR`, which maps to `DIR/raw`, `DIR/processed`, `DIR/models` and `DIR/fixture.json`. Phase 15 D-64 uses `--root` and extends this seeder; there is one implementation. Relative paths resolve against `repo_root()` (R-25).
  - It creates these slides with `make_synthetic_wsi.py`:

    | Slide | Base | Setup | Patches |
    |---|---|---|---|
    | `sample.tif` | 2048 | footprint 128 | 16×16 = 256; peak and low patch |
    | `dense.tif` | 4096 | output 32, stride 23 (overlap) | 177×177 = 31,329 |
    | `stale.tif` | 2048 | result, then the file mtime is bumped (so both manifest and result are stale) | — |
    | `noinfer.tif` | 2048 | manifest only | — |
    | `noattn.tif` | 2048 | result without `attention.h5` | — |
    | `nocard.tif` | 2048 | result from model `synthetic_fixture_nocard` (`card="missing"`) | 256 |
    | `badcard.tif` | 2048 | result from model `synthetic_fixture_badcard` (`card="invalid"`) | 256 |

  - It writes the fixture JSON `{slides: {name: {slide_id, extraction_id, inference_id, model_id, peak_patch_index, low_patch_index, patch_count}}}`.
  - **Accepted Phase 15 extension (15 D-05h).** 15-03 adds `--only NAME` (repeatable; seeds only the named slides) and a top-level `processed_dir` field in the fixture JSON. Phase 10's specs read only `slides.*`, so both additions are backward compatible; there is still one seeder.
  - If the extraction config rejects output 32 or stride 23, the executor picks the nearest accepted values, ≥ 30k patches with overlap, and records them.
- **D-52: Playwright harness** (10-03).
  - Before 10-03, the pre-existing single-project config applies (`playwright.config.ts`: one `baseURL` 4173, no projects). 10-02 therefore runs `npx playwright test` without `--project`.
  - `vite.config.ts:13,22` targets become `process.env.WSI_API_PROXY_TARGET ?? "http://localhost:8000"`.
  - `global.setup.ts` keeps backend A on :8000 with preview on :4173, unchanged. It adds backend B on :8001 with a second `vite preview` on :4174 (`WSI_API_PROXY_TARGET=http://localhost:8001`). Backend B has:
    - `WSI_ALLOW_SYNTHETIC_MODELS=1`;
    - every `WSI_*` data directory under its own temp root (R-40): data, processed, models, encoders, jobs, and any directory a later phase adds, such as Phase 14's assistant/audit/index directories;
    - the D-51 seed data.
  - It sets `process.env.WSI_E2E_FIXTURE_JSON` for the specs. That the variable propagates to workers is UNVERIFIED; the fallback is a fixed path under `test-results/`.
  - `playwright.config.ts` defines the projects `clean` (baseURL 4173, `viewer.spec.ts`, `screening-clean.spec.ts`) and `seeded` (baseURL 4174, `screening.spec.ts`, `heatmap-perf.spec.ts`), with `workers: 1`. `--project` flags are valid only from this task on.
- **D-53: Frame-time metric** (XAI-03; success criterion 2 measures real per-frame main-thread work).
  - When `window.__WSI_PERF__` exists (installed by `page.addInitScript`), `WSIViewer` records these per OSD frame:
    - **`frame_main_ms`**, the gated value, runs from `t0` to `t1`:
      - `t0` is taken by a perf-mode-only wrapper around `viewer.viewport.update`, installed on `open`. OSD's `updateOnce` calls `viewport.update()` first, before `world.update()` and before raising `viewport-change` (`openseadragon.js:11325-11339`);
      - `t1` is the end of our `update-viewport` handler, which OSD raises after `drawer.clear()` + `world.draw()` in `drawWorld` (`:11414-11428`);
      - the value covers the spring update, tile selection (`world.update`), the canvas tile draw and our overlay draw, i.e. all synchronous main-thread work of that frame;
      - it excludes browser style/paint/composite and asynchronous tile decode, and the JSON says so;
      - only frames with a `viewport-change` are gated. Tile-load-only redraws are recorded separately.
    - If the wrapper cannot be installed on OSD 4.1.1, `t0` falls back to our `viewport-change` handler, which misses `world.update`. The JSON records `t0_source`.
    - **`overlay_ms`** is our overlay draw only (heatmap + outlines + grid). It is a diagnostic and never the gate.
  - **Gate:** `frame_main_ms` p95 < 16 ms on `dense.tif` (31,329 cells), with the heatmap and outlines on. The script runs ≥ 300 viewport-change frames of scripted wheel-zoom and drag, at DPR 1 and DPR 2 (`deviceScaleFactor: 2`).
  - **Baseline and environment limit.** The same script also runs with the heatmap off.
    - If the heatmap-off p95 is already ≥ 16 ms (for example with software-rendered headless Chromium), criterion 2 is recorded as **NOT MET, environment-limited**, with both p95s and the on − off delta. It is never reported as met.
    - The executor may retry with GPU-enabled Chromium flags (UNVERIFIED on this machine) and asks the user before any change to the criterion.
  - Informational: rAF-interval p95 and long-animation-frame counts. rAF deltas are always ≈ 16.7 ms at 60 Hz, so they are not a gate.
  - The spec writes `test-results/heatmap-perf.json`. The executor copies it to `experiments/benchmarks/heatmap_frame_time.json` with a hardware snapshot and `honesty_level: "SYNTHETIC-TESTED"`.
- **D-54: Tile-latency gate.** `experiments/benchmarks/heatmap_overhead.py`:
  - flags `--data-dir` (default `paths.data_root()`, R-42), `--manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74`, `--tiles 100`, `--output experiments/benchmarks/heatmap_overhead.json`. Relative paths resolve against `repo_root()`, never the CWD (R-25);
  - reuses `sample_tiles` from `viewer_responsiveness.py:30`, running in-process with TestClient as Phase 3 did;
  - seeds synthetic attention over a copy of the CMU-1 manifest, plus the `dense` fixture;
  - measures 100 distinct uncached tiles idle, then again while a thread cycles through summary, png, cells, overview (cold, then warm) and the 12 thumbnails;
  - records cold/warm endpoint latencies, PNG bytes, and cells bytes raw and gzip, each entry with its `honesty_level` (D-01).
  - **Committed JSON carries no internal IDs (R-43).** Entries are keyed by role labels (`cmu1`, `dense`) and hold aggregates only: no `slide_`/`ext_`/`inf_`/`job_` IDs, file names or `data/` paths (the `--manifest` value is never written). `heatmap_overhead.py` and the frame-time copy step (D-53) run `scan_public_payload(obj, forbid_internal_ids=True)` before writing and refuse to write on a finding.
  - **Operationalisation of "tile p95 unchanged against the Phase 3 baseline (11.4 ms idle)":**
    - (a) **Gate:** tile p95 during heatmap traffic ≤ 1.10 × the same-run idle p95. A same-run comparison removes machine-state drift.
    - (b) **Comparability:** the same-run idle p95 lies within ±20 % of 11.4 ms (`docs/phase3-report.md:234`).
  - **Drift handling.** If (b) fails:
    - the executor checks for and records competing load (GPU jobs, Ollama, other processes) and re-runs up to 2 more times;
    - if the idle p95 is still outside ±20 %, the JSON records `baseline_comparable: false`;
    - the SUMMARY then states "tile p95 ratio met; absolute comparison with 11.4 ms not comparable on this run". It never states "unchanged vs 11.4 ms".
  - **AMENDMENT of (a): how the gate is measured (user-authored, 2026-10-20; debug session `tile-p95-heatmap-traffic`, answer "B: amend how D-54 measures").**
    The user amended the measurement method of (a) and nothing else. The 1.10 limit, the ratio form of the gate, the roadmap success-criterion sentence ("tile p95 is unchanged against the Phase 3 baseline") and 10-VERIFICATION are unchanged. The original in-process wording of (a) above stays as written and is superseded only in the three parts below, which are exactly the parts the user selected:
    1. **Separate server and client.** The app runs under uvicorn in its own process. The tile sampler (`http.client`, keep-alive) runs in the harness process and the heatmap traffic generator in a third process, so no TestClient, portal event loop or GIL is shared between the server, the sampler and the traffic. "Running in-process with TestClient as Phase 3 did" no longer applies to the gate (it still applies to the cold/warm endpoint and size measurements, which are not part of the gate).
    2. **Paced, viewer-like traffic.** The generator walks the same cycle as before (summary, PNG, cells with gzip, heatmap and original overview, 12 patch thumbnails) at no more than 15 requests per second, instead of back-to-back (about 150 requests per second, busy fraction 1.0, a rate no viewer produces). Every cycle's overviews are cold (10-REVIEW WR-01): the cycle starts by purging the overview renders and the thumbnails through a benchmark-only route that is added only inside the benchmark's own server process (the product app is not changed).
    3. **At least 20 interleaved paired trials and an interval rule.** A trial is one idle block and one traffic block of `--tiles` (100) distinct tiles from the same region, the order alternating from trial to trial, after one unmeasured warm-up pair. The ratio is the pooled traffic p95 over the pooled idle p95 of all trials. Gate (a) is met only if the **upper bound of the 95 % bootstrap interval of that ratio is at most 1.10** (trials are resampled, 2,000 resamples, fixed seed). The point estimate, the interval, the per-trial ratios, the load average of every trial and the method are recorded in the JSON.
    - **Not selected: an absolute budget for the dense role.** Dense keeps the 1.10 ratio and the same interval rule; the option of a millisecond budget for its 2 ms tile was offered and declined. If dense fails under this method it is reported as failing, and XAI-03 is not marked Complete.
    - (b) comparability, the drift handling and the privacy rules (R-43) are unchanged; (b) uses the pooled idle p95.
    - **Why (evidence, `.planning/debug/resolved/tile-p95-heatmap-traffic.md`).** The old instrument ran sampler and traffic through one TestClient (one portal loop, one GIL, a few logical CPUs) at a back-to-back rate. A `/health` loop through the same client gave 90-100 % of the heatmap inflation (cmu1 1.11-1.21 against 1.13-1.23; dense 1.5 against 1.5-1.6), a code-free CPU spinner in another process gave 1.18-1.23, lock waits were at most 21 µs and the GIL switch interval changed nothing. The same heatmap traffic from a separate process against uvicorn gave 1.051 [1.039, 1.064] on cmu1, and paced in-process traffic fell with the request rate (1.131 unpaced, 1.100 at about 43 requests per second, 1.070 at about 15). Idle against idle gave 1.00, and one 100-tile run has a spread of about +/-9 % on cmu1 and +/-15-40 % on dense, which is why a single point estimate cannot carry the verdict.

### J. Real verification, docs and ADRs
- **D-55: Real verification (R).**
  - `src/backend/tests/test_phase10_real_heatmap.py` is skipped (with a reason) unless the configured `data/` holds a registered `trained_on_labeled_data` model and one completed real inference **on a development-split slide**.
    - The slide qualifies if its patient is `split == "dev"` in the label CSV (looked up in memory, R-27) or if it is the Phase 7 D-04 app-verification slide.
    - Test-split inferences are never used. If only those exist, the test skips.
  - Settings: the real `data_dir`, `processed_dir` and `models_dir` are read-only. `jobs_dir` and every other writable directory are in tmp, and `ai_worker_enabled=False` (R-40, D-58).
  - It asserts:
    - the summary grid equals the manifest (`x_level0 == origin_x + col·cell_w` for the top 8);
    - the PNG pixel at the top-1 cell equals `VIRIDIS[255]`;
    - `patch_image` matches `read_patch` → LANCZOS 128 → JPEG q85 with a decoded mean absolute difference < 3;
    - the screening `honesty_level == "TRAINED-ON-REAL"` and `held_out_test_text == HELD_OUT_NOT_EVALUATED`;
    - `scope_text` equals the safety-text rendering (D-23);
    - every JSON response passes `scan_public_payload` (R-28).
  - Manual UAT on the TCGA dev slide, with screenshots in `.planning/phases/10-explainability-screening-output-ui/uat/`:
    - toggle, fade and threshold at 3 zoom levels;
    - hovering the top-1 cell shows its rank and attention in the tooltip (criterion 1);
    - the top-1 outline sits over the brightest cell;
    - the tissue overlay and the heatmap are both visible, with the HUD caption;
    - the gallery "Show in viewer" works;
    - EN↔VI.

    Screenshots are cropped to the viewer and the right panel: no slide list, no file names. Phase 7 treats `TCGA-` in the UI as a defect. Each screenshot is checked for barcodes before commit.
  - After Phase 9, repeat on V4 with a `contribution:*` layer and record the result as an addendum to 10-VERIFICATION.
- **D-56: Docs and ADRs.**
  - Update `docs/ARCHITECTURE.md`: API table (including safety texts and About data), `wsi_ai.visualization`, `wsi_ai.generation` (texts only), frontend `i18n/`, `screening/`, tabs.
  - Update `docs/DEV_GUIDE.md`: `WSI_EXPLAIN_CACHE_BYTES`, the two-backend Playwright setup, the seed script, i18n rules, UNVERIFIED VI, the heatmap-caption rule.
  - Update `docs/TODO.md`, and `AGENTS.md` (test counts, repo map).
  - Add ADRs in `docs/DECISIONS.md` with the next free numbers (ADR-25 is reserved for 14-03):
    - (a) "Server-rendered 1 px/cell heatmap PNG drawn into the overlay canvas; keyed DOM overlays; update-viewport/current=true redraw";
    - (b) "Backend-owned safety texts v0 + in-house typed i18n; scope text from the safety texts, not the card; VI UNVERIFIED until reviewed";
    - (c) "Attention sanity-check protocol and 'association, not localisation' wording on every heatmap surface; no confidence bands without card thresholds".
- **D-57: About data (R-39).**
  - `GET /api/about/data` (served by the `screening` router; `AboutDataResponse` in `schemas/explainability.py`, `extra="forbid"`) → `{schema_version: "about-data/1", acknowledgement, gdc_citation}`.
    - The values are `TCGA_ACKNOWLEDGEMENT` and `GDC_CITATION`, imported from `wsi_ai.datasets.tcga_nsclc` (Phase 6 06-01, stdlib-only, 06 D-51). They are never copied.
    - `Cache-Control: private, no-cache`.
  - Frontend `features/screening/AboutData.tsx` renders both strings verbatim with `lang="en"` in both UI languages (headings from `en.ts`/`vi.ts`), in every screening state.
  - Tests:
    - `test_about_data_api.py::test_about_data_equals_constants_and_passes_privacy_scan`, using `scan_public_payload(obj, url_fields=("acknowledgement", "gdc_citation"))`;
    - `AboutData.test.tsx` renders the fetched strings;
    - a production-source grep `grep -rnE "cancer.gov/tcga|NEJMp1607591" src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'` returns 0, so there is no hard-coded copy.
  - Phase 15's PDF renders the same constants (R-39).
- **D-58: Test isolation, privacy scanning and CLI paths** (R-40, R-28, R-25).
  - **Settings.** Every Phase 10 backend test builds `Settings` through an isolated builder: `conftest.py::settings`, `test_analysis_api.py::ai_settings`, or Phase 14's shared R-40 builder once it exists.
    - **Every** data directory is in tmp: data, processed, models, encoders (tmp, never `REAL_WEIGHTS`, because Phase 10 tests need no weights) and jobs. Phase 14's assistant/audit/indexes/knowledge directories are added once they exist.
    - The only exception is D-55.
    - Phase 14's autouse guard (R-40) then also covers Phase 10 tests.
  - **Privacy.** Every public-payload test uses `wsi_ai.privacy.scan_public_payload` (R-28) instead of ad-hoc substring checks.
    - This covers every D-11 JSON body, the error bodies and the attention-checks JSON.
    - `url_fields` are passed only for acknowledgement/citation fields.
    - Opaque ID fields follow the Phase 6 API defaults: `INTERNAL_ID` is enforced only "where relevant".
  - **CLI paths.** `seed_e2e_fixture.py`, `heatmap_overhead.py` and `attention_checks.py` resolve paths as in D-48 (R-25).

### Claude's Discretion
- CSS details (`src/frontend/src/styles/screening.css`, imported in `main.tsx`), badge colours from the existing tokens (`global.css:2-14`), outline styling and the tooltip offset.
- Internal module split of the backend services, as long as the routes, schemas and error codes stay exactly as above.
- The LRU eviction policy details and the thumbnail cache size inside the `WSI_EXPLAIN_CACHE_BYTES` budget.
- Whether `synthetic_fixture` also replaces the `build_manifest` test helper.
- The exact VI draft wording (always marked UNVERIFIED), and extra i18n keys beyond those required.
- Whether the viewer tooltip also shows `patch_id`.
- How `page.route` holds a response for the `loading` row (a deferred promise or a timed delay), as long as the assertion happens while the request is held.

</decisions>

<plan_breakdown>
## Plan Breakdown

**Execution order.** R-37 applies: `.planning/config.json` sets `parallelization.task_level: false`, so waves are assigned per plan and no plan is split across waves.

| Wave | Plan | depends_on (all hard unless marked) |
|---|---|---|
| 1 | 10-01 | 05-02 (checkpoint 1.1); **06-01** (`wsi_ai.privacy`, `tcga_nsclc` acknowledgement constants; R-28/R-39); **07-03, code gate** (`model_card.py`, calibrated fields + `model_confidence()`, `format_confidence_percent` + `confidence_format_cases.json`; R-30/R-44) |
| 2 | 10-02 | 10-01 (routes, schemas, safety-texts endpoint, seed CLI). The 07-03 fixture read by the `formatPercent` vitest is reached transitively through 10-01, so no extra edge |
| 3 | 10-03 | 10-01, 10-02, 05-04 (stats, run manifest, GpuLease, paths; no test lock, R-49). **Real gate** for task 7 (D-55): 07-03 complete. Soft, V4 addendum only: 09-02/09-03 |

- **Gates: synthetic development vs real verification (XR-17).**
  - *Code gates* are the hard edges above. A plan starts only when the plans it lists have committed the code it imports. For 07-03 the edge is a **partial-plan gate**: it is met once 07-03's code tasks (model card, calibrated fields + `model_confidence()`, formatter + fixture) are committed, which precedes 07-03's user-approved real refit. So 10-01 and 10-02, and 10-03 tasks 1–6, run on the seeded synthetic fixtures (D-50/D-51) without waiting for the real V0. If the scheduler supports only whole-plan edges, it treats 07-03 as a whole-plan edge of 10-01; that delays Phase 10 but breaks nothing. The ROADMAP records the partial gate.
  - The *real gate* covers only 10-03 task 7 (the D-55 real test and UAT): it needs 07-03 **complete**, i.e. a registered TRAINED-ON-REAL V0 plus one completed real inference on a development-split slide. The contribution-layer addendum additionally needs 09-02/09-03.
  - Every hard prerequisite is thus reachable from the plan graph, and a topological schedule cannot start the R-level verification early.
- One plan runs per wave, so no two plans share a file within a wave.
- Only 10-01 edits `main.py`, `deps.py`, `config.py` and `test_analysis_api.py`.
- **Ownership (authoritative for the ROADMAP plan bullets; XR-18).** The orchestrator updates the ROADMAP bullets to match:
  - **10-01** owns the **safety-texts v0 backend**: the library `wsi_ai/generation/safety_texts.py`, `texts/safety_texts.v0.yaml` and the `GET /api/assistant/safety-texts` route and schema (D-45/D-46 backend). It also owns the heatmap library, every backend read endpoint, About data and the import guard. The safety-texts backend sits here because the screening service and the import guard need it in the same plan.
  - **10-02** owns the **i18n core**: `en.ts`/`vi.ts`, `I18nProvider`, `format.ts` (D-43), `review.ts`, `LanguageToggle`, `LanguageReviewNotice`, `UnverifiedMark`, and the frontend `fetchSafetyTexts`/`useSafetyTexts` hook (D-41, D-43, D-44, D-46 frontend). It also owns the viewer heatmap layer, tabs and Screening components.
  - **10-03** owns only the migration of the *existing* components' strings (D-42), the attention checks (D-47..D-49), the Playwright harness, the perf/E2E evidence and the real verification. It creates no i18n core file and no safety-texts backend.

  Each SUMMARY records this ownership, its `depends_on` and which gate each task needed.

### 10-01: `wsi_ai.visualization.heatmap` + torch-free endpoints + screening/model-card endpoints (+ safety texts v0 backend, About data)
- **Objective:** a tested, torch-free renderer plus every backend read endpoint of the phase: the freshness check, the manifest-backed thumbnail, the screening/card projections, the safety texts v0 and About data. It includes the extended import guard.
- **Requirements:** XAI-01, XAI-02, XAI-04 (backend half), XAI-05 (backend safety texts).
- **depends_on:** 05-02, 06-01 (hard), 07-03 (hard, code gate; §Gates above).
- **Files to create:**
  - `src/ai/wsi_ai/visualization/{__init__,colormaps,heatmap}.py`;
  - `src/ai/wsi_ai/inference/synthetic_fixture.py`;
  - no Phase 7 module: `model_card.py`, `model_confidence()` and `format_confidence_percent` come from 07-03 (D-19);
  - `src/ai/wsi_ai/generation/{__init__.py, safety_texts.py, texts/safety_texts.v0.yaml}`, or an extension of Phase 13's loader if it exists (D-45 branch);
  - `src/ai/tests/{test_visualization_heatmap,test_synthetic_fixture,test_safety_texts_v0}.py`;
  - `src/backend/app/services/{explainability_service,screening_service,render_cache}.py`;
  - `src/backend/app/schemas/{explainability,assistant}.py`;
  - `src/backend/app/api/routes/{explainability,screening,assistant}.py`;
  - `src/backend/scripts/seed_e2e_fixture.py`;
  - `src/backend/tests/{test_explainability_api,test_screening_api,test_safety_texts_api,test_about_data_api}.py`.
- **Files to modify:**
  - `src/backend/app/{errors.py, main.py, api/deps.py, core/config.py}`;
  - `src/backend/app/services/analysis_service.py` (`require_fresh_inference`, `FreshInference`);
  - `src/backend/tests/test_analysis_api.py` (import guard);
  - `src/ai/pyproject.toml` (package-data).
- **Ordered tasks:**
  1. `colormaps.py` + `heatmap.py` core (D-04..D-07). *Verify:* unit tests.
  2. `load_attention` / `check_alignment` (v1.0 + v1.1 datasets) + `synthetic_fixture.py` (D-50). *Verify:* fixture tests.
  3. Confirm the 07-03 code gate (D-19): import `load_model_card`, `validate_model_card`, `HELD_OUT_NOT_EVALUATED`, `model_confidence` and `format_confidence_percent` torch-free, and record their exact names in the SUMMARY. A missing symbol blocks the plan; nothing is stubbed. *Verify:* 07-03's `test_model_card.py`/`test_inference.py` stay green, and the subprocess import check passes.
  4. Safety texts v0 library + YAML (D-45, including the ownership branch). *Verify:* `test_safety_texts_v0.py`.
  5. Errors, the setting, `ByteLRU`, `require_fresh_inference`, schemas (D-08, D-09, D-17). *Verify:* stale/404/order tests.
  6. `ExplainabilityService` + routes (D-10..D-16). *Verify:* API tests, including restart and 304.
  7. `ScreeningService` + screening/card/About-data routes (D-20..D-23, D-57). *Verify:* screening, card and About-data tests.
  8. Safety-texts route (D-46 backend), seed CLI (D-51), import-guard extension (D-18) and privacy-scan tests (D-58). *Verify:* the full backend and ai suites.
- **Tests to add:**
  - `test_visualization_heatmap.py`:
    - `test_grid_from_manifest_basic`, `test_grid_overlap_stride_cell`, `test_grid_roi_origin`, `test_grid_misaligned_raises`, `test_grid_stride_dict_format` (the `{x, y}` stride);
    - `test_rank_norm_ties_and_single`, `test_linear_norm_constant`, `test_descending_rank_tiebreak`;
    - `test_concentration_uniform_and_peaked` (uniform → N_eff = N, top10 = 0.10);
    - `test_render_png_size_alpha_and_top_colour` (size == cols×rows, empty α = 0, rank-1 == LUT[255]);
    - `test_top_pct_mask`, `test_top_bottom_k_deterministic`;
    - `test_contribution_margin_binary_and_multiclass`, `test_unknown_contribution_class_raises`;
    - `test_legend_nine_stops`, `test_viridis_endpoints`;
    - `test_compose_overview_alignment` (the peak's thumbnail pixel differs from the original);
    - `test_load_attention_v10_and_v11`, `test_check_alignment_mismatch`;
    - `test_visualization_import_is_torch_free`.
  - `test_synthetic_fixture.py`:
    - `test_fixture_loads_via_existing_readers` (manifest/contract/result via `load_patch_manifest`, `read_contract`, `load_inference_result`);
    - `test_fixture_peak_is_rank1`;
    - `test_fixture_contribution_sums_to_logits` (≤ 1e-4);
    - `test_fixture_is_labelled_synthetic`;
    - `test_fixture_card_modes` (valid validates; missing has no file; invalid fails `validate_model_card`).
  - `test_safety_texts_v0.py`:
    - `test_schema_and_required_keys` (all 12 keys, dotted spelling), `test_en_vi_parity`, `test_vi_marked_unverified`;
    - `test_get_interpolation_and_missing_var_error`, `test_sha_stable`, `test_nfc`;
    - `test_forbidden_terms_only_negated`, `test_allowed_data_terms_include_pipeline_disclaimer`;
    - `test_import_is_torch_free`.
  - `test_explainability_api.py`:
    - `test_summary_grid_topk_bottomk`;
    - `test_png_matches_renderer`, `test_png_etag_304_after_fresh_check`, `test_top_pct_threshold`;
    - `test_cells_payload_and_gzip`;
    - `test_contribution_layer_ok_and_409_without`, `test_invalid_params_422`;
    - `test_overview_original_and_heatmap`, `test_overview_synthetic_watermark`;
    - `test_patch_image_after_restart`: a new app instance; the decoded image vs `read_patch` → LANCZOS 128 → JPEG q85 decoded, MAE < 3, never exact equality;
    - `test_patch_image_out_of_range_404`;
    - `test_stale_inference_409_all_routes` (`os.utime` on the slide);
    - `test_hidden_synthetic_404_before_stale_check` (a synthetic result on a touched slide gives 404, not 409), `test_extraction_id_revalidated`;
    - `test_unknown_and_invalid_ids`, `test_synthetic_result_hidden_without_flag`;
    - `test_public_payloads_pass_privacy_scan` (R-28; replaces the ad-hoc no-path test).
  - `test_screening_api.py`:
    - `test_screening_uncalibrated`, `test_screening_calibrated_uses_model_confidence` (R-30);
    - `test_screening_scope_text_from_safety_texts` (never the card statement), `test_screening_scope_uses_v1_task_key_when_present` (stub texts object with `tasks.<task_id>.scope`);
    - `test_screening_vi_class_names_unverified`, `test_screening_without_card`, `test_screening_heatmap_unavailable_reason`;
    - `test_screening_etag_changes_when_card_replaced`;
    - `test_card_projection_prefix_only_no_paths`, `test_card_projection_evaluated_generic`;
    - `test_card_missing_404`, `test_card_invalid_409` (validation errors and malformed JSON), `test_card_checkpoint_error_404_model_unavailable`, `test_card_synthetic_hidden_without_flag`.
  - `test_safety_texts_api.py`: `test_en_and_vi_payload`, `test_unverified_keys_vi`, `test_invalid_lang_422`, `test_response_schema_forbids_extra`.
  - `test_about_data_api.py`: `test_about_data_equals_constants_and_passes_privacy_scan`.
- **Verification commands:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_visualization_heatmap.py tests/test_synthetic_fixture.py tests/test_safety_texts_v0.py -q`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_explainability_api.py tests/test_screening_api.py tests/test_safety_texts_api.py tests/test_about_data_api.py tests/test_analysis_api.py -q`
  - `cd src/backend && .venv/bin/python -m pytest && cd ../ai && ../backend/.venv/bin/python -m pytest`
  - `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai`: one hit.
- **Done when:**
  - every D-11 route returns the documented payloads on the seeded fixture;
  - a touched slide gives 409 on every inference route, while a hidden synthetic result gives 404;
  - the thumbnail survives a restart;
  - the import guard (including safety texts and About data) passes.
- **Wave:** 1. No frontend dependency.

### 10-02: WSIViewer heatmap layer + right-column tabs + ScreeningOutput / ModelCard / HeatmapControls / TopPatchGallery (+ i18n core)
- **Objective:**
  - the viewer draws an aligned, culled, DPR-correct heatmap with hover, outlines, focus and the R-19 HUD caption;
  - the right column is tabbed;
  - the Screening tab renders the full state matrix;
  - the i18n core (including `format.ts` per R-44) and the frontend safety-texts hook are in place for the new components. The safety-texts backend is 10-01's.
- **Requirements:** XAI-03, XAI-04, XAI-05 (core).
- **depends_on:** 10-01 (hard; the 07-03 fixture is reached through it).
- **Files to create:**
  - `src/frontend/src/i18n/{en.ts, vi.ts, I18nProvider.tsx, format.ts, review.ts, safetyTexts.ts, LanguageToggle.tsx, LanguageReviewNotice.tsx, index.ts, i18n.test.tsx}`;
  - `src/frontend/src/features/wsi-viewer/{heatmapLayer.ts, heatmapLayer.test.ts}`;
  - `src/frontend/src/components/{Tabs.tsx, Tabs.test.tsx}`;
  - `src/frontend/src/features/screening/{ScreeningTab, ScreeningOutput, ModelCard, HeatmapControls, TopPatchGallery, OverviewThumbs, AboutData, UnverifiedMark}.tsx`;
  - `src/frontend/src/features/screening/{screeningState, useScreening, useModelCard, useAttentionSummary, useHeatmap, useAboutData}.ts`;
  - tests `ScreeningOutput.test.tsx`, `ModelCard.test.tsx`, `HeatmapControls.test.tsx`, `TopPatchGallery.test.tsx`, `OverviewThumbs.test.tsx`, `AboutData.test.tsx`, `screeningState.test.ts`;
  - `src/frontend/src/styles/screening.css`.
- **Files to modify:**
  - `WSIViewer.tsx` and `WSIViewer.test.tsx`. The OSD mock gains:
    - `addOverlay`/`removeOverlay`/`clearOverlays` spies;
    - `getItemAt` with `getContentSize`/`imageToViewportRectangle`/`viewportToImageRectangle`;
    - `getBounds`, `getRotation` and `fitBounds`;
    - a stubbed `getContext` that records `drawImage`.
  - `App.tsx` (tabs, language toggle, review notice), `AnalysisPanel.tsx`, `AnalysisPanel.test.tsx`.
  - `services/{api.ts, api.test.ts}`:
    - TS types for D-13/14/20/21/46/57;
    - `fetchScreening`, `fetchModelCard`, `fetchAttentionSummary`, `fetchAttentionCells`, `fetchSafetyTexts`, `fetchAboutData`;
    - `heatmapPngUrl`, `overviewUrl`, `patchImageUrl`;
    - `INFERENCE_ID_RE` validation that throws `ApiError("invalid_id", "invalid_id", 0)`.
  - `styles/global.css`, `main.tsx` (provider + CSS), `tests/browser/viewer.spec.ts` (tab click).
- **Ordered tasks:**
  1. i18n core + `fetchSafetyTexts`/`useSafetyTexts` (D-41, D-43, D-44, D-46 frontend). *Verify:* `i18n.test.tsx`.
  2. `heatmapLayer.ts` (D-32). *Verify:* pure tests.
  3. WSIViewer refactor (D-25..D-27, D-29, the D-53 perf hook with the `viewport.update` wrapper). *Verify:* the existing 2 tests plus the new ones; the production-only `clearOverlays` grep = 0.
  4. Heatmap, caption, highlight, focus and hover props (D-24, D-28, D-30, D-31). *Verify:* drawImage, caption and fitBounds assertions.
  5. `api.ts` additions. *Verify:* `api.test.ts`.
  6. Tabs + App restructure + `onSelectionChange` + language toggle (D-33, D-34, D-41) + the `viewer.spec.ts` tab click. *Verify:* Tabs tests and the AnalysisPanel callback test.
  7. `screeningState.ts` + hooks (D-36, D-39). *Verify:* one state test per row plus the precedence test.
  8. Components (D-35, D-37, D-38, D-40, D-57), then `npx tsc --noEmit && npx vite build`. *Verify:* component tests.
- **Tests to add:**
  - `i18n.test.tsx`:
    - `key parity en/vi at runtime`, `no empty values`, `all NFC`, `no untranslated EN outside allowlist`;
    - `formatPercent matches the shared confidence fixture` (EN and VI, exact strings, D-43), `formatPercent does not use raw Intl rounding` (0.6785, 0.1235), `formatPercent rejects non-finite and out-of-range values`, `toggle sets html lang and persists`, `review notice shown for UNVERIFIED vi`, `useT defaults to EN without provider`;
    - `useSafetyTexts accepts a payload with only lang/texts/unverified_keys`.
  - `heatmapLayer.test.ts`: `visibleCellRect whole grid`, `clamps sub-cell view at extreme zoom`, `null outside grid`, `cellAt edges exclusive`, `overlap grid uses stride area`, `buildCellLookup empty = -1`, `cullRects level-0 filter`, `expandRect x4 clamped`.
  - `WSIViewer.test.tsx`:
    - `never calls clearOverlays; replaces only tissue overlay`;
    - `draws heatmap sub-rect with smoothing off and globalAlpha`;
    - `redraws on update-viewport using current=true`;
    - `canvas sized with devicePixelRatio`;
    - `hover over drawn cell shows tooltip with rank and attention`;
    - `focusRegion nonce triggers fitBounds(expanded)`;
    - `dense grid shows hint instead of silent truncation`;
    - `heatmap caption shown whenever heatmap is set, absent otherwise`;
    - `perf hook records frame_main and overlay durations`.
  - `Tabs.test.tsx`: `aria roles and keyboard`, `persists active tab`, `inactive panels stay mounted but hidden`.
  - `screeningState.test.ts`: one case per D-36 row (≥ 15) plus `precedence order`.
  - `ScreeningOutput.test.tsx`:
    - one render assertion per row;
    - `forbidden terms absent (EN, VI) with a Phase-7-shaped card, data terms allowlisted`;
    - `scope text comes from screening.scope_text, never card.scope_statement`;
    - `no percent without inference`;
    - `calibrated tag and raw details`;
    - `synthetic banner first`;
    - `renders independently of assistantSlot`.
  - `ModelCard.test.tsx`: `held-out not yet evaluated`, `honesty badge`, `sha prefix only`, `NC licence badge`, `evaluated metrics rendered generically`, `card scope statement only inside the card`.
  - `HeatmapControls.test.tsx`: `default off`, `contribution option only when available`, `opacity/top%/layer callbacks`, `legend stops and near-uniform note`.
  - `TopPatchGallery.test.tsx`: `8 tiles lazy with correct URLs`, `least-attended collapsed`, `show in viewer emits rect`, `contribution tabs`, `gallery note carries the association caption`.
  - `OverviewThumbs.test.tsx`: `heatmap thumbnail carries the association caption`.
  - `AboutData.test.tsx`: `renders fetched acknowledgement and citation verbatim with lang=en`.
  - `AnalysisPanel.test.tsx`: `reports selection to parent`.
  - `api.test.ts`: `screening/summary/cells URLs`, `invalid inference id rejected without fetch`.
- **Verification commands:**
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`. This uses the pre-existing single-project config: `viewer.spec.ts` with the tab click. There is no `--project` flag, because the projects are created in 10-03.
  - `grep -rn clearOverlays src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'`: 0 hits.
  - `grep -rn 'style: *"percent"' src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'`: only `src/frontend/src/i18n/format.ts`; `find src/frontend -name 'confidence_format_cases*'`: no copy.
- **Done when:**
  - all vitest tests are green, including the shared-fixture `formatPercent` test (not skipped);
  - `viewer.spec.ts` is green with the tab click;
  - a manual `npm run dev` against a backend seeded with `seed_e2e_fixture.py --root <tmp>` (and `WSI_ALLOW_SYNTHETIC_MODELS=1`) shows the heatmap following pan/zoom without lag, with the HUD caption.
- **Wave:** 2.

### 10-03: i18n migration + attention sanity-check scripts + perf/E2E tests + real verification
- **Objective:** bilingual chrome everywhere, the attention-check implementation, and the E2E, perf and real evidence for the phase.
- **Requirements:** XAI-05 (migration and E2E), XAI-06, plus the evidence for XAI-01..04 (perf, E2E, R).
- **depends_on:** 10-01, 10-02, 05-04 (hard). Real gate: task 7 needs 07-03 complete (registered V0 and one real dev-slide inference). Soft: the V4 addendum needs 09-02/09-03. Tasks 1–6 are synthetic and never wait for the real gate.
- **Files to create:**
  - `src/ai/wsi_ai/evaluation/attention_checks.py`, `src/ai/wsi_ai/inference/attention_probes.py`, `src/ai/tests/test_attention_checks.py`;
  - `experiments/attention_checks.py`, `experiments/tests/test_attention_checks_cli.py`;
  - `experiments/benchmarks/heatmap_overhead.py`;
  - `src/frontend/tests/browser/{screening.spec.ts, screening-clean.spec.ts, heatmap-perf.spec.ts}`;
  - `src/backend/tests/test_phase10_real_heatmap.py`.
- **Files to modify:**
  - every existing component (D-42), `src/frontend/src/i18n/{en,vi}.ts` (their keys), and `src/frontend/index.html` (neutral title);
  - `src/frontend/{vite.config.ts, playwright.config.ts, tests/browser/global.setup.ts}`;
  - `docs/{ARCHITECTURE,DEV_GUIDE,TODO,DECISIONS}.md`, `AGENTS.md`;
  - no backend `main.py`, `deps.py` or `config.py` edits.
- **Ordered tasks:**
  1. Migrate the existing strings (D-42) + the `index.html` title. *Verify:* all 16 existing vitest tests unchanged and green; VI toggle test on the existing chrome.
  2. Attention checks (D-47..D-49), with no test-unlock branch (R-49). *Verify:* synthetic tests, a CLI run on a synthetic bag set, `test_cli_refuses_test_split_without_grant`, and the no-grant grep (§exit_checklist).
  3. Playwright harness (D-52): env proxy targets, backend B + preview :4174, the `clean`/`seeded` projects. *Verify:* `npx playwright test --project clean` (viewer.spec still green).
  4. Specs for the D-36 rows, captions and D-53 (`screening-clean`, `screening`, `heatmap-perf`). *Verify:* `npx playwright test`.
  5. `heatmap_overhead.py` on CMU-1 + dense (D-54) → JSON; copy the frame-time JSON. *Verify:* both gates, the drift fields and the per-entry honesty labels in the JSON.
  6. Docs/ADRs (D-56).
  7. After Phase 7 (07-03): the real test + UAT (D-55). *Verify:* the real test passes (not skipped) on a dev-split inference.
- **Tests to add:**
  - `test_attention_checks.py`:
    - `test_spearman_basic_and_constant_none`;
    - `test_randomize_cascade_changes_only_target_layers`;
    - `test_randomized_attention_decorrelates` (tiny ABMIL trained on a planted signal);
    - `test_deletion_top_beats_random_on_planted_signal`;
    - `test_stability_identical_models_rho_one`;
    - `test_summaries_have_ci_and_method` (the CI comes from the Phase 5 cluster bootstrap);
    - `test_attention_library_split_agnostic_no_lock_import` (subprocess: importing `wsi_ai.evaluation.attention_checks` and `wsi_ai.inference.attention_probes` loads no Phase 5 test-lock module; R-49).
  - `test_attention_checks_cli.py`:
    - `test_cli_synthetic_run_writes_json_labelled_synthetic`;
    - `test_cli_refuses_test_split_without_grant` (R-49): (a) `--split test` exits 4 before any file is opened; (b) `--new-test-access --reason x` exits 2 (unknown flags); (c) a dev run whose inference list holds a test-split patient exits 4 and writes no run directory. In every case a monkeypatched spy on the Phase 5 test-lock acquire function is never called, and the tmp eval-locks directory (R-40) stays byte-identical;
    - `test_cli_refuses_trained_without_labels`;
    - `test_cli_paths_resolve_from_repo_root_not_cwd` (R-25);
    - `test_cli_gpu_lease_off_requires_cpu` (R-26);
    - `test_cli_output_passes_privacy_scan` (R-27/R-28).
  - `screening-clean.spec.ts`: `no slide and no patch data rows` (`no_patch_data` precedes `no_model` on backend A).
  - `screening.spec.ts`:
    - `synthetic ready row: banner, class list, scope text, confidence label, card`;
    - `heatmap toggle/opacity alpha at peak centre via getImageData`;
    - `hover tooltip shows rank 1 and attention`;
    - `top 10% hides least-attended cell`;
    - `gallery show-in-viewer pans to peak`;
    - `tissue overlay and heatmap coexist`;
    - `heatmap caption visible in viewer HUD after switching to Processing`;
    - `overview heatmap caption`;
    - `About data shows the acknowledgement and citation`;
    - `EN↔VI changes chrome, html lang and persists`;
    - `stale, no-inference, card missing/invalid and heatmap-unavailable rows`;
    - `loading/load_error, no_model, inference_running, screening_error and texts_unavailable rows via page.route`;
    - `ready evaluated via card fixture route`;
    - `right column resizes`.
  - `heatmap-perf.spec.ts`: `frame_main p95 < 16 ms at DPR 1 and 2 (heatmap on), heatmap-off baseline recorded`.
- **Verification commands:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `cd src/backend && .venv/bin/python -m pytest -q`
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`. This runs both projects; `--project clean|seeded` is valid from task 3 on.
  - `src/backend/.venv/bin/python experiments/benchmarks/heatmap_overhead.py --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --output experiments/benchmarks/heatmap_overhead.json` (paths relative to the repo root, R-25)
  - `cd src/backend && .venv/bin/python -m pytest tests/test_phase10_real_heatmap.py -q -rs`
- **Done when:**
  - the toggle switches all chrome and `<html lang>`;
  - VI shows UNVERIFIED markers;
  - both perf gates are recorded with their operationalisation. Criterion 2 is marked met only if `frame_main_ms` p95 < 16 ms and the tile ratio holds; otherwise the exact D-53/D-54 status is recorded;
  - every Playwright project is green;
  - the attention-check CLI writes a `SYNTHETIC-TESTED` JSON and refuses `--split test` without acquiring a grant;
  - both committed benchmark JSON files pass `scan_public_payload(..., forbid_internal_ids=True)` (R-43);
  - after 07-03 is complete (real gate), the real test passes and the cropped UAT screenshots exist.
- **Wave:** 3. The R part of task 7 is blocked on the real gate (07-03 complete).

</plan_breakdown>

<specifics>
## Specific Ideas

- **Paper elements reproduced (PAPER §6, Fig. 8):**
  - the "AI Screening Output" badge and panel;
  - the fixed class list;
  - "Original + Heatmap" (the overview thumbnails; Grad-CAM → ABMIL attention);
  - the non-diagnostic disclaimer line.

  The "Detected Disease: <class>" header becomes "Model-predicted subtype" (P9). The AI Insight, follow-up box and Download Report come in Phase 15.
- **Deviations:**
  - **P6:** Grad-CAM on a 224² CT image becomes gated-ABMIL softmax attention over level-0 patch cells.
    - There is also an optional *exact* per-class logit decomposition `a_i·(W_c h_i + b_c)`. It is exact because the head is linear and Σa = 1 (REPORT-UI F6).
    - It keeps the paper's "association, not causal localisation" caveat, now on every heatmap surface.
    - It adds a concentration statistic and deletion/randomisation checks that the paper lacks.
  - **P9:** non-diagnostic wording everywhere, and "model confidence (not severity or stage)".
  - **P11:** EN/VI chrome and safety texts. Evidence stays in its source language (D4); that is not relevant until Phase 15.
  - **P1:** WSI gigapixel scale, which drives the server-rendered cell PNG instead of per-patch client drawing.
- **Reference values:**
  - CMU-1 is 46000×32914 with a 256 px stride and 4,524 patches.
    - The D-06 grid is origin (2560, 1024), 164×118 = 19,352 cells, 4,524 of them filled. This was verified 2026-09-29 from `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74/patch_manifest.json`; the grid is aligned.
    - 179×128 = 22,912 is only the full-slide upper bound, as is REPORT-UI's "≈180×129".
  - The dense fixture has 31,329 cells.
  - Uniform attention gives N_eff = N and top10_mass = 0.10.
  - Viridis endpoints are #440154 and #FDE725.
  - The tile p95 baseline is 11.4 ms idle and 17.6 ms during extraction (`docs/phase3-report.md:234-235`).
  - PNG, cells and render sizes and times are UNVERIFIED until D-54.
- **Honest-UI principle:** heatmap **off** by default, the caption "association, not localisation" on every heatmap surface, a least-attended row, a near-uniform note, no confidence bands without card thresholds, a synthetic watermark, one backend source for the scope text, and output hidden when the safety texts cannot load.

</specifics>

<canonical_refs>
## Canonical References

### Decisions and requirements
- `.planning/research/SUMMARY.md`:
  - R-01, R-08 (single version bump), R-16, R-19 (heatmap, captions), R-21 (i18n and backend texts), R-23, R-24;
  - the cross-phase interface decisions R-25 (paths), R-26 (GPU order), R-27 (`patient_key`), R-28 (`scan_public_payload`), R-30 (`model_confidence`), R-36 (one statistics implementation), R-37 (plan-level waves), R-39 (acknowledgement source), R-40 (test isolation);
  - the contract reconciliation of 2026-09-29 (these win): R-41 (exit-code table, adopted by the attention CLI), R-42 (`paths.data_root()`), R-43 (committed JSON without internal IDs), R-44 (confidence format; D-43), R-47 (pipeline-version gate, applied by Phases 14/15 after D-08), R-49 (single path to held-out attention; D-47/D-48).
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` and `10-REVIEWS.md`: XR-11, XR-15, XR-17 and XR-18 are resolved here (D-43; D-47/D-48; the header and §plan_breakdown gates; §plan_breakdown ownership).
- `.planning/REQUIREMENTS.md` §XAI (XAI-01..06), DATA-06 (About data), and the honesty levels.
- `.planning/ROADMAP.md` §Phase 10 (goal, success criteria 1–4, plans 10-01..03).
- `.planning/PROJECT.md` (constraints, core value).
- `.planning/config.json` (`parallelization.task_level: false`).

### Design research
- `.planning/research/REPORT-UI.md`: §0 (U1–U6, U12), §1 (F1–F13), §2 (heatmap: options, geometry, layers, API, viewer, performance, gallery), §3 (panel, content rules, screening API, state matrix §3.4), §8 (i18n), §9.1–9.3 (tests).
- `.planning/research/EVALUATION.md` §3.9 (attention checks) and §3.8 (small-n wording).
- `.planning/research/CODEBASE-INTEGRATION.md`: §0 F9/F10, §1 (invariants), §2.5 (`result.json`/`attention.h5`), §2.8 (frontend; superseded where D-03 says so), §5 (compatibility).
- `.planning/research/PAPER.md` §6 and §8 (P1, P6, P9, P11).

### Neighbouring phase contracts (D-numbers as of 2026-09-29)
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`:
  - D-32 (`public_dataset_summary`);
  - D-49/D-50 (redaction, leak test);
  - D-51 (`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`, attribution text);
  - scope line 23 ("About data" UI → Phase 10);
  - `wsi_ai/privacy.py` per R-28.
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md`:
  - D-04 (app-verification dev slide);
  - D-29 (`calibration.method: "temperature"`);
  - D-30 (`model-card/1.0`, `model_card.py`, `SCOPE_STATEMENT_EN`, `load_model_card` returning None for missing or invalid cards);
  - D-32 (calibrated inference output);
  - D-33/D-34 (ModelInfo fields, minimal AnalysisPanel);
  - D-35 (real verification);
  - 07-03 code tasks (model card, `model_confidence()`, `format_confidence_percent` + `confidence_format_cases.json`; R-44), the code gate of 10-01;
  - the fold checkpoint layout (§C).
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`: D-10 (calibration keys), D-12 (bump to 1.1.0), D-14 (`attention.h5` v1.1), D-15/D-17 (`result.json`/schema fields), the "one `attention.h5` reader" rule (`load_attention_arrays` vs `load_attention`, D-06).
- `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md`: D-22..D-26 (held-out attention through the D-47 library under its own subject), D-33 (`model-card/1.2`, `HeldOutTestView` extending D-20).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` D-42 (safety texts v1, `tasks.<task_id>.{class_display, scope}`, loader API, ownership rule).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`:
  - D-17 (test isolation);
  - D-27 (routes; the safety-texts path is kept);
  - D-28 (uses the staleness check);
  - D-32 (safety-texts handler switch and merged shape);
  - D-33 (schemas in `schemas/assistant.py`);
  - D-39 (`AssistantStatusPanel` mounted in the Screening tab);
  - 14-02 (creates `routes/assistant.py` and `schemas/assistant.py`, now "create or extend").
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md`: D-01/D-02 (consumed Phase 10 routes), D-11 (slot inside the Screening tab), D-33..D-37 (i18n use; D-36: the PDF `format_percent` delegates to the R-44 formatter and the web uses D-43), D-05h/D-64 (reuses the seed/harness; `--only`, `processed_dir`).

### Project docs and ADRs
- `docs/DECISIONS.md`: ADR-7 (canvas drawer), ADR-8 (flexbox), ADR-13, ADR-17 (no torch in the API), ADR-21, ADR-22 (registry hides synthetic models), ADR-24 (deterministic IDs, honest unavailable).
- `docs/ARCHITECTURE.md` (API contracts, on-disk artifacts), `docs/DEV_GUIDE.md`, `docs/phase3-report.md` §12 (tile latency), `AGENTS.md`.

### Code (read before changing)
- Frontend:
  - `src/frontend/src/{App.tsx, services/api.ts, styles/global.css}`;
  - `src/frontend/src/features/wsi-viewer/{WSIViewer.tsx, WSIViewer.test.tsx}`;
  - `src/frontend/src/features/analysis/AnalysisPanel.tsx`;
  - `src/frontend/tests/browser/{global.setup.ts, viewer.spec.ts}`;
  - `src/frontend/{vite.config.ts, playwright.config.ts}`.
- Backend:
  - `src/backend/app/api/routes/{tissue,patches,analysis}.py`;
  - `src/backend/app/services/{patch_service,analysis_service,slide_manager,slide_registry,tissue_service}.py`;
  - `src/backend/app/{errors,main}.py`, `src/backend/app/core/config.py`;
  - `src/backend/tests/{conftest.py, test_analysis_api.py}` (the isolated Settings builders).
- AI package:
  - `src/ai/wsi_ai/inference/{pipeline,results}.py` (`DISCLAIMER` at `pipeline.py:55-58`; `task_id` at `:162`);
  - `src/ai/wsi_ai/imaging/{patch_manifest,patch_extraction,patch_sampling,tissue_detection}.py` (`EXTRACTION_ID_PATTERN` at `patch_manifest.py:53`);
  - `src/ai/wsi_ai/models/{abmil,checkpoint,model_registry}.py`.
- `experiments/benchmarks/viewer_responsiveness.py`.
- `src/frontend/node_modules/openseadragon/build/openseadragon/openseadragon.js`: 4.1.1, with `updateOnce` at :11301-11339 (`viewport.update` → `world.update` → `viewport-change`), `drawWorld` at :11414-11428 (`world.draw` → `update-viewport`), `pixelFromPoint` at :21222-21226, `resize` at :21029.
- Created by earlier phases (read once they exist):
  - `src/ai/wsi_ai/models/model_card.py` and `model_confidence()` (Phase 7);
  - `src/ai/wsi_ai/privacy.py` and `src/ai/wsi_ai/datasets/tcga_nsclc.py` (Phase 6);
  - `src/ai/wsi_ai/runtime/{paths,gpu_lease}.py`, `src/ai/wsi_ai/evaluation/stats.py`, the test-lock/run-manifest modules (Phase 5; names per 05-SUMMARY);
  - `05-*/06-*/07-*/09-*` SUMMARY files.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **Manifest I/O:**
  - `patch_manifest.py:305-370` (`load_patch_manifest`), `:272-289` (`patch_record`), `:255-270` (`read_config`), `:119-123` (`original_dimensions`, `footprint`, `stride` in JSON; `stride`/`footprint` are dicts), `:149-157` (`atomic_publish_dir`), `:53` (`EXTRACTION_ID_PATTERN`).
  - `patch_sampling.py:191-226` generates the grid row-major from the region origin in stride steps, so the cell mapping is integer.
- **Pixels:** `patch_extraction.py:263-299` (`read_patch`), `tissue_detection.py:287` (`read_thumbnail`, which reads one pyramid level).
- **Results:**
  - `results.py:21-25` (constants; `INFERENCE_PIPELINE_VERSION="1.0.0"`), `:38-48` (`load_inference_result`), `:51-63`.
  - `pipeline.py:204-212` (`attention.h5` datasets), `:156-188` (`result.json` keys, including `task_id` at `:162` and `class_names` at `:173`), `:55-58` (`DISCLAIMER`).
- **Models:**
  - `model_registry.py:32` (`MODEL_UNAVAILABLE_MESSAGE`), `:80-94` (`resolve_dir`/`load_contract`, synthetic models hidden).
  - `checkpoint.py:220-232` (`read_contract` validates the contract without reading weights).
  - `abmil.py:73-81` (`instance_encoder`, `attention_v/u/w`, `classifier`: the randomisation targets).
  - `analysis_service.py:272-277` (`CheckpointError` → `model_unavailable` in `submit_prediction`).
- **PNG route pattern:** `routes/tissue.py:50-76`. The thumbnail read under `entry.lock` in the API process at `tissue_service.py:86-93` is a precedent.
- **Test fixtures:**
  - `src/ai/tests/conftest.py:31-45` (`make_textured_tiff`), `:48-90` (`build_manifest`);
  - `src/backend/scripts/make_synthetic_wsi.py` (used at `global.setup.ts:36-43`);
  - `test_analysis_api.py:67-94` (synthetic checkpoint), `:56-64` (`ai_settings`); `conftest.py` `settings` fixture (every dir in tmp);
  - `AnalysisPanel.test.tsx:60` (`mockFetch`), `WSIViewer.test.tsx:6-30` (OSD mock).
- **Frontend:**
  - `api.ts:36-50` (`jsonOrThrow`), `:52-61` (`ApiError`), `:392-398` (`postJson`);
  - `AnalysisPanel.tsx:302-320` (`JobProgress`), `:95-96` (`active_jobs` → `activeInferenceJob`);
  - `global.css:2-14` (tokens; AA contrast per REPORT-UI F9) and the `.analysis-probs` bars (`:226-232`);
  - `viewer_responsiveness.py:30` (`sample_tiles`).

### Established Patterns
- **Errors:** `WsiError` plus a code and a status (`errors.py:23-31`), handled at `:144-157`. Error bodies are `{error: {code, detail}}` with no paths.
- **Torch-free API:** subprocess guard at `test_analysis_api.py:178-196`. Heavy work runs in workers (ADR-17/21). Phase 10 adds no worker job.
- **Opaque IDs:** regex-validated before disk access (`analysis_service.py:168, 314`, `results.py:24`).
- **Tolerant readers:** `_result_fields` drops unknown keys (`analysis_service.py:386-387`), so optional Phase 7/9 fields are safe.
- **Per-slide locking:** every OpenSlide call on a slide takes `entry.lock` (`slide_manager.py:80-86, 99-103`). An API-side thumbnail read therefore blocks that slide's tiles (D-15, D-54).
- **Freshness:**
  - `FileVersion.__str__ = size:mtime_ns:inode` (`slide_registry.py:44-52`); `file_version` at `:111-113`; `resolve` at `:98-110`.
  - There is currently **no** staleness check on inference reads (`analysis_service.py:313-332`), so D-08 is new.
- **Settings:**
  - `WSI_` prefix with `extra="ignore"` (`config.py:22-27`); the AI block is at `:51-68`.
  - The data dirs are `data_dir`, `processed_dir`, `models_dir`, `encoder_weights_dir` and `jobs_dir`; R-40 isolates all of them in tests.
- **Frontend:** lifted state in App (`App.tsx:19-26`), 1 s polling (`AnalysisPanel.tsx:21, 70-76`), `data-testid` everywhere, flexbox layout (ADR-8), canvas OSD drawer (ADR-7).

### Integration Points (verified by reading)
- **`WSIViewer.tsx`:**
  - `:70-112`: the init effect registers only `zoom`/`pan` (`:102-103`). Its handler calls the `redrawOverlay` captured on the first render (`:99`; defined at `:301`, deps `[]`). A pan that leaves the zoom unchanged therefore redraws with the initial props. This was found by reading; runtime reproduction is UNVERIFIED. Fix: D-25.
  - `:157`: `viewer.clearOverlays()` inside the tissue effect (`:150-180`). Replaced by D-26.
  - `:310-311`: the canvas is resized every frame, with no DPR.
  - `:318-321`: `pixelFromPoint` without `current`, which in OSD 4.1.1 defaults to the target location (`openseadragon.js:21222-21226`).
  - `:341-355`: an O(N) walk of the patch grid capped at `MAX_RENDER=2000`.
  - `:359-361`: the redraw effect.
  - `:386`: the overlay canvas `data-testid="wsi-overlay"`.
  - `:387`: the HUD `data-testid="wsi-hud"`, where the D-28 caption goes.
- **`App.tsx`:** `:44-46` (tissue overlay URL), `:65-76` (WSIViewer props), `:78-100` (the stacked right column becomes tabs), `:98` (AnalysisPanel gains `onSelectionChange`).
- **`AnalysisPanel.tsx`:** `:78-102` (extraction/model/result derivation lifted by D-34), `:83` (`encoders[0]`, which Phase 8 changes; Phase 10 leaves it alone), `:322-369` (`PredictionView` stays as the engineering view), `:366` (disclaimer).
- **`api.ts`:** `:278-291` (`ModelInfo`) and `:333-361` (`InferenceResult`) mirror the Phase 7/9 optional fields. New types and functions are appended after `:418-424`.
- **`global.css`:** `:104` (`.app__main` relative), `:107-112` (overlay canvas, z-index 10), `:132-138` (`.app__right` 340 px → 380 px, D-33), `:272-275` (≤ 980 px breakpoint). `index.html:2` (`lang="en"`), `main.tsx:6-10` (the StrictMode root the provider wraps).
- **Build and test config:**
  - `vite.config.ts:13, :22` (hard-coded proxy targets → env, D-52);
  - `playwright.config.ts` (single `baseURL` 4173, no projects until 10-03);
  - `viewer.spec.ts:25` (metadata assertion, Processing tab) and `:65-71` (analysis assertions need the tab click; backend A asserts `analysis-no-patch-data`);
  - `global.setup.ts:47-55` (isolated `WSI_*` env), `:56-65` (spawns).
- **Backend routes and services:**
  - `routes/analysis.py:93-95` (`get_inference`; untouched);
  - `routes/patches.py:94-125` (in-memory preview route; untouched) and `patch_service.py:237-255` (`_find_patch`, cache-only, the root of F4), `:278-283` (minimal read config);
  - `main.py:11` (router imports), `:61-72` (service wiring), `:89` (CORS GET/HEAD/OPTIONS/POST suffices; Phase 14 adds DELETE), `:92-96` (`include_router`);
  - `deps.py:40-41`;
  - `schemas/analysis.py:60-72, 134-161, 181` (`AnalysisStatusResponse.models`).

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Heatmap read as tumour localisation, or confidence read as severity | Misleading clinical impression | Default off; the caption on every heatmap surface (HUD, thumbnail, controls, gallery); least-attended row; near-uniform note; forbidden-term tests; no bands | `ScreeningOutput` forbidden-term test; caption tests; UAT |
| Heatmap stays visible without a caption (hidden Screening tab, overview thumbnail) | Violates R-19 | HUD caption whenever `heatmap` is set (required prop, D-24/D-28); thumbnail caption (D-40) | `WSIViewer.test` / `OverviewThumbs.test`; E2E "caption after switching to Processing" |
| Scope statement or class names differ between the Screening tab, the Insight and the PDF | Contradictory safety text | One backend source (D-23); card statement only inside ModelCard; ScreeningService shares the texts object that Phase 14 switches | `test_screening_scope_text_from_safety_texts`; `ScreeningOutput` scope test |
| Forbidden-term rule fires on legitimate TCGA or disclaimer text | False failures, or rule loosened ad hoc | Two scopes; YAML `allowed_data_terms` (TCGA "diagnostic slides", exact `DISCLAIMER`); Phase-7-shaped fixture card | `test_allowed_data_terms_include_pipeline_disclaimer`; component tests |
| API-side overview thumbnail read holds the slide lock and slows tiles | Tile p95 regression (criterion 2) | Thumbnail LRU; route-level gzip only; `max_size` ≤ 2048 | D-54 gate in `heatmap_overhead.json` |
| Tile idle p95 drifts from 11.4 ms | "Unchanged vs baseline" cannot be claimed | Same-run ratio gate; ±20 % comparability check; re-run ×2; `baseline_comparable: false` wording | `heatmap_overhead.json` |
| Overlay misaligned during animation or at extreme zoom | Wrong visual association | `update-viewport` + `current=true`; sub-rect `drawImage`; rotation guard | WSIViewer tests; E2E `getImageData` at the peak; UAT at 3 zoom levels |
| Headless Chromium renders in software, so OSD alone may exceed 16 ms | Criterion 2 unattainable, or overclaimed | Gate on `frame_main_ms` (all synchronous frame work), not overlay-only time; ≥ 300 frames; DPR 1 and 2; heatmap-off baseline; "NOT MET, environment-limited" label; never claimed met | `heatmap_frame_time.json` (`t0_source`, on/off p95) |
| Two backends plus two previews in E2E exhaust RAM (≈ 4–5 GiB free) | OOM or flaky E2E | Base-2048 fixtures; `workers: 1`; no encoder weights; RSS logged by global setup | global-setup RSS log |
| Phase 8/9 edit AnalysisPanel/api.ts concurrently | Merge conflicts | Phase 10 changes are additive (callback prop, `t()` calls, new functions); rebase on the 08/09 SUMMARY | CI suites |
| Phase 10 and Phase 13 both own the safety-texts loader | Drifting texts | D-45 branch: no second loader if Phase 13 landed first; all 12 v0 keys in v1 spelling; same method names | `test_v0_keys_preserved` (Phase 13) |
| Phase 14 switches the safety-texts response shape | Frontend hook breaks | The TS type requires only `lang`/`texts`/`unverified_keys` (D-46) | `i18n.test.tsx` payload test; 14 `test_safety_texts_merged_sets_single_route` |
| `model_card.py` / `model_confidence()` built twice (Phase 7 and 10) | API mismatch | D-19: Phase 10 creates none of them; hard `depends_on` 07-03 (code gate); a missing symbol blocks 10-01 | 10-01 task 3 import check; no Phase 7 module in the 10-01 file list |
| Confidence strings differ between Screening, Insight and PDF, or bare `Intl` rounds the shortest decimal (0.1235 → 12.4 %) | Contradictory numbers across surfaces; Phase 17 C5 fails | R-44 contract; `toFixed` pre-quantisation (D-43); vitest against Phase 7's shared fixture, which pytest (Phases 7, 13, 15, 17) also asserts | `i18n.test.tsx` fixture and pre-quantisation tests; the `style: "percent"` grep |
| PuOr hex or OpenCV viridis are wrong | Wrong colours | Checked against sources; tolerance tests; UNVERIFIED notes in the SUMMARY | `test_viridis_endpoints`; manual check |
| A stale inference is shown after the slide file is replaced | Wrong result displayed | D-08 on every route; 304 only after the fresh check; stale row in the UI | `test_stale_inference_409_all_routes`; E2E `stale.tif` |
| A stale card or old texts served from the browser cache | "Not yet evaluated" shown after Phase 16 | Content-hash ETags for screening/card/texts (D-12) | `test_screening_etag_changes_when_card_replaced` |
| Attention checks accidentally run on held-out test slides, or a second held-out access is recorded | Test contamination; a competing access path next to Phase 16 | `--label-csv` is mandatory for trained models; the CLI accepts only `--split dev`, refuses test with exit 4 and has no grant path; Phase 16 uses the library under its own subject (R-49) | `test_cli_refuses_test_split_without_grant`; `test_attention_library_split_agnostic_no_lock_import`; the no-grant grep |
| Barcodes leak through payloads, experiment JSON or UAT screenshots | Privacy defect (R-27/R-28) | `scan_public_payload` in tests; `patient_key` in outputs; cropped screenshots checked before commit | privacy-scan tests; screenshot review |
| VI medical wording is wrong | Unsafe or incorrect VI UI | Every VI string marked UNVERIFIED; notice banner; review is a Phase 15 gate | `i18n` tests; Q-F |

</risks>

<user_actions>
## User Actions & Approvals

- **Defaults applied** (the user can override them):
  1. The heatmap is off by default.
  2. No confidence bands until a model card carries thresholds.
  3. The phase closes at R-level with the Phase 7 V0 model. The contribution layer stays SYNTHETIC-TESTED until Phase 9 V4 exists, and is then re-verified as a 10-VERIFICATION addendum.
  4. Language defaults to EN.
  5. When the Screening tab is hidden, the heatmap stays visible with the HUD caption. It is not auto-disabled.
- **No installs or downloads.** There are no new pip or npm packages (axe-core arrives in Phase 15), no weights and no models. The CMU-1 slide and manifest used by D-54 are already local.
- **Manual steps:**
  - add `WSI_EXPLAIN_CACHE_BYTES=67108864` to `.env.example` (agents are blocked by a deny rule);
  - run or review the D-55 UAT on a TCGA dev slide, and check the cropped screenshots for barcodes before they are committed;
  - decide what to do if criterion 2 is "NOT MET, environment-limited" (D-53).
- **Blocked until others finish:**
  - 10-01 needs 05-02, 06-01 (`wsi_ai.privacy`, the acknowledgement constants) and the 07-03 code gate (model card, `model_confidence()`, `format_confidence_percent` + fixture); 10-03 needs 05-04;
  - the R-level exit (D-55) is blocked until 07-03 is complete: V0 registered and one real TCGA dev-slide inference exists;
  - contribution-layer R is blocked until Phase 9 09-02/09-03.
- **Consuming-phase amendments.** Record these in the 10-0x SUMMARY and apply them when those phases are planned:
  - **13 D-42 / 13-01:** v1 keeps **all 12** v0 keys with the same dotted names and meaning:
    - `banner`, `scope_note`, `confidence_label`, `confidence_note`;
    - `model_confidence_meaning.{uncalibrated,calibrated}`;
    - `heatmap_note`, `heatmap_caption`, `contribution_note`, `gallery_note`;
    - `encoder_note_imagenet`, `synthetic_watermark`;
    - plus `allowed_negations`/`allowed_data_terms`.

    If Phase 13 lands first, Phase 10 extends its loader and creates no second one.
  - **14 D-32 / D-27 / 14-02 / 14-03:**
    - the safety-texts source switch also switches ScreeningService's texts (the same `app.state` object);
    - the merged response keeps `lang`/`texts`/`unverified_keys`;
    - 14-02 changes from "create" to "create or extend" for `routes/assistant.py` and `schemas/assistant.py`;
    - the 14-03 import-guard extension keeps Phase 10's GETs;
    - the R-40 builder and guard apply to Phase 10 tests.
  - **14 D-39:** `AssistantStatusPanel` mounts through `assistantSlot` (`screening-assistant-slot`).
  - **07-03:** create `model_card.py`, `model_confidence()`, `format_confidence_percent` and `confidence_format_cases.json` with the D-19 names (07 D-37). Phase 10 no longer lands stand-ins, so the "or extend" wording in 07-03 tasks 1–2 is moot. Order the code tasks before the user-approved real refit so that the 10-01 code gate can open early. Keep the ICU trap rows (0.0015, 0.6785, 0.8755, -0.0) in the fixture, because D-43's vitest depends on them.
  - **Orchestrator (SUMMARY R-44):** the sentence "this equals ICU `halfExpand` for values ≥ 0" is false for raw `Intl` (counterexamples 0.6785, 0.8755, 0.1235, measured on Node 24.18/ICU 78.3, and corroborated by 07 D-37). It holds only after the D-43 `toFixed` pre-quantisation, which Phase 10 adopts. Amend the sentence.
  - **16 D-22..D-26 / 16-02:** held-out attention goes only through the D-47 library under Phase 16's subject (R-49); this CLI has no `--new-test-access` path. **16 D-33:** `HeldOutTestView` extends `ModelCardView` additively (D-20).
  - **Phase 15:**
    - heatmap figures in the Insight and the PDF carry `heatmap_caption` (R-19);
    - the PDF scope and class names use the same keys (`tasks.<task_id>.scope` → `scope_note`);
    - D-64 extends `seed_e2e_fixture.py` through `--root`;
    - About-data constants per R-39.
  - **Phase 6 06-01:** `wsi_ai.privacy.scan_public_payload` and `tcga_nsclc.{TCGA_ACKNOWLEDGEMENT, GDC_CITATION}` must be importable torch-free in the API process.
- **Q-F** (native VI medical reviewer) stays open. It does not block Phase 10, whose VI strings are UNVERIFIED by design; it gates Phase 15 UI-05.

</user_actions>

<exit_checklist>
## Exit Checklist

- **XAI-01 (I, S, R):**
  - I/S: the `test_visualization_heatmap.py::*` and `test_explainability_api.py::*` suites are green, including `test_stale_inference_409_all_routes`, `test_hidden_synthetic_404_before_stale_check`, `test_png_etag_304_after_fresh_check` and `test_visualization_import_is_torch_free`.
  - R: `test_phase10_real_heatmap.py` passes (not skipped) on the V0 TCGA **dev-split** inference.
- **XAI-02 (I, S, R):**
  - I/S: `test_patch_image_after_restart` (MAE < 3 against the same JPEG pipeline) and `test_patch_image_out_of_range_404` pass.
  - R: in the real test, the patch image matches `read_patch` (MAE < 3), and the UAT gallery screenshot exists.
- **XAI-03 (I, S, R):**
  - I/S:
    - `heatmapLayer.test.ts` and the WSIViewer tests pass, including `never calls clearOverlays` (spy not called) and the caption test;
    - `grep -rn clearOverlays src/frontend/src --exclude='*.test.ts' --exclude='*.test.tsx'` gives 0 hits.
  - Perf:
    - `experiments/benchmarks/heatmap_frame_time.json` shows `frame_main_ms` p95 < 16 ms at DPR 1 and 2 on 31,329 cells with the heatmap on, plus the heatmap-off baseline, `t0_source` and the overlay-only diagnostic. Otherwise it records "NOT MET, environment-limited" and criterion 2 stays open with the user's decision.
    - `experiments/benchmarks/heatmap_overhead.json` shows tile p95 during heatmap traffic ≤ 1.10 × the same-run idle p95, with `baseline_comparable` against 11.4 ms and per-entry `honesty_level`.
  - The `screening.spec.ts` toggle, opacity, threshold, hover, pan, coexistence and caption tests pass.
  - R: UAT screenshots at 3 zoom levels, plus the hover step.
- **XAI-04 (I, S, R):**
  - I/S:
    - every D-36 row passes in `screeningState.test.ts` and `ScreeningOutput.test.tsx`, including the precedence test;
    - every row passes in Playwright (clean, seeded or `page.route`) except the justified exceptions: `ready` real not evaluated (D-55 real test + UAT) and the assistant rows (Phase 15);
    - the ModelCard, gallery, OverviewThumbs and AboutData tests pass.
  - R: the real test asserts `TRAINED-ON-REAL`, "Held-out test: not yet evaluated" and the safety-text `scope_text`.
- **XAI-05 (I, S):**
  - `i18n.test.tsx::*`, `test_safety_texts_v0.py::*` and `test_safety_texts_api.py::*` pass;
  - the E2E EN↔VI test sets `html[lang=vi]`, persists across a reload and shows UNVERIFIED markers.
- **XAI-06 (I, S):**
  - `test_attention_checks.py::*` and `test_attention_checks_cli.py::*` pass, including the R-25/R-26/R-28 tests;
  - a synthetic `experiments/runs/<stamp>_attention-checks_<sha8>/attention_checks.json` exists with `honesty_level: "SYNTHETIC-TESTED"`.
- **Cross-phase review resolutions (2026-09-29):**
  - **XR-11 / R-44:** `i18n.test.tsx::formatPercent matches the shared confidence fixture` passes (not skipped) against `src/ai/tests/fixtures/confidence_format_cases.json`, the 07-03 file that pytest also asserts, in EN and VI with exact strings (`87.4%` / `87,4%`, no space). This includes the 07 D-37 trap rows 0.0015, 0.6785, 0.8755 and -0.0. `formatPercent does not use raw Intl rounding` (0.6785 → `67.8%`, 0.1235 → `12.3%`) and the `RangeError` test pass. The `style: "percent"` grep hits only `i18n/format.ts`, and no fixture copy exists under `src/frontend`.
  - **XR-15 / R-49:** `test_cli_refuses_test_split_without_grant` and `test_attention_library_split_agnostic_no_lock_import` pass. `grep -rnE "new[-_]test[-_]access|TestLock|test_lock|acquire_test" experiments/attention_checks.py src/ai/wsi_ai/evaluation/attention_checks.py src/ai/wsi_ai/inference/attention_probes.py` gives 0 hits.
  - **XR-17:** 10-01's SUMMARY records 06-01 and the 07-03 code gate as met before its first task (with commit hashes). 10-03's SUMMARY records that task 7 ran only after 07-03 was complete. No Phase 7 module appears in any 10-0x file list.
  - **XR-18:** the 10-01 SUMMARY lists the safety-texts backend (library, v0 YAML, route, schema), and the 10-02 SUMMARY lists the i18n core. The 10-03 SUMMARY states that it created neither; its only i18n change is the D-42 migration.
  - **R-43:** `experiments/benchmarks/heatmap_overhead.json` and `heatmap_frame_time.json` pass `scan_public_payload(..., forbid_internal_ids=True)` and use only the role labels `cmu1`/`dense`.
- **Cross-phase rules:**
  - R-19: caption tests on the HUD, thumbnail, controls and gallery.
  - R-21/D-23: the scope text comes from the safety texts.
  - R-28: `test_public_payloads_pass_privacy_scan` and the About-data scan.
  - R-30: `test_screening_calibrated_uses_model_confidence`.
  - R-39: `test_about_data_equals_constants_and_passes_privacy_scan` and the frontend no-copy grep = 0.
  - R-40: every new backend test uses an isolated builder.
  - R-37: each 10-0x SUMMARY records its `depends_on` and wave.
- **Suites:** all suites are green. Record the new counts in `AGENTS.md`, starting from the pre-phase counts (after Phases 4–9), plus about 35 wsi_ai, 45 backend, 5 experiments, 70 vitest and 22 Playwright tests. The exact numbers go into the SUMMARY.
- **Invariants:**
  - `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` gives exactly one hit, unchanged by this phase;
  - the extended import guard passes (every D-11 route, including safety texts and About data).
- **Docs:** `docs/ARCHITECTURE.md` (routes, modules), `docs/DEV_GUIDE.md` (setting, harness, i18n and caption rules), `docs/TODO.md`, `AGENTS.md`.
- **ADRs:** three new entries (D-56 a/b/c), with the next free numbers after the Phase 7/8/9 ADRs; ADR-25 is not reused.

</exit_checklist>

<deferred>
## Deferred Ideas

- AI Insight, evidence drawer, Q&A, the PDF report (which reuses `compose_overview`, the endpoints and `heatmap_caption`), axe WCAG scans, VI sign-off (UI-05): **Phase 15**.
- `/api/assistant/status`, the safety-texts v1 source switch, `assistant.status.*` keys: **Phase 14**. Safety texts v1 content: **Phase 13**.
- Attention randomisation, deletion and stability on the held-out test (through the D-47 library under Phase 16's own frozen subject and access count; never this CLI, R-49), the channel-gate/branch-weight summary for V4, and model-card test metrics: **Phase 16**.
- Confidence bands (they need card-defined thresholds from a calibration analysis): **Phase 16 / v2**.
- **v2:**
  - SSE streaming;
  - an OSD 5/6 upgrade (WebGL drawer; re-verify ADR-7 alignment and the D-53 frame hook);
  - heatmap DZI tiles (rejected, REPORT-UI §2.1);
  - a drag-handle column resizer beyond CSS `resize`;
  - pathology foundation encoders.

</deferred>

---
*Phase: 10-explainability-screening-output-ui*
*Context gathered: 2026-09-28 (revised 2026-09-29)*
