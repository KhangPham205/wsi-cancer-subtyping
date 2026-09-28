# Phase 10: Explainability & screening output UI - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** XAI-01, XAI-02, XAI-03, XAI-04, XAI-05, XAI-06 · **Honesty target:** XAI-01..XAI-04 are IMPLEMENTED + SYNTHETIC-TESTED (seeded synthetic fixtures and a synthetic 31k-patch heatmap). They become REAL-VERIFIED on a real prediction from the registered TRAINED-ON-REAL V0 model on a TCGA **development** slide (Phase 7). The class-contribution layer stays SYNTHETIC-TESTED until Phase 9's V4 writes `attention.h5` v1.1; it is then re-verified. XAI-05 and XAI-06 are IMPLEMENTED + SYNTHETIC-TESTED. This phase makes no performance claims. Attention is always captioned "association, not localisation". · **Depends on:** Phase 5 to start (checkpoint 1.1, run-manifest writer, patient-cluster bootstrap, test lock, GpuLease); Phase 7 to finish (registered V0, `wsi_ai.models.model_card`, `calibrated_class_probabilities`); Phase 9 soft (`attention.h5` v1.1 `class_contribution`); Phase 4 (HYG-01 `data/*` ignore). Phases 13, 14, 15 and 16 consume its outputs.

<domain>
## Phase Boundary

**Delivers.** The paper's Fig. 8 screening output, adapted honestly to WSI (PAPER §6; deviations P6, P9, P11):
1. **Heatmap library (XAI-01).** A torch-free `wsi_ai.visualization` package. It provides grid geometry from the Phase 2 manifest, viridis/PuOr LUTs, rank/linear normalisation, a concentration statistic, a 1 px/cell RGBA PNG, top/bottom-k selection, optional signed class-contribution layers and an overview composite. The Phase 15 PDF reuses it.
2. **Endpoints (XAI-01).** Torch-free, ETag-cached endpoints in the API process: `attention/summary`, `heatmap.png`, `attention/cells` and `overview.jpg`. A shared freshness check returns 409 `stale_inference`.
3. **Patch thumbnails (XAI-02).** The manifest-backed endpoint `/api/inference/{id}/patches/{patch_index}/image`. It works after an API restart, which fixes CODEBASE F9 / REPORT-UI F4.
4. **Viewer heatmap layer (XAI-03).** The heatmap is drawn with `drawImage` into the existing overlay canvas, with opacity, a top-% threshold, hover, top-k outlines and focus-to-patch. DOM overlays are keyed, so the tissue mask and the heatmap coexist. The phase also adds culling, DPR scaling, and a fix for the verified redraw defects (§code_context).
5. **Screening tab (XAI-04).** The right column gets tabs (Processing · AI Analysis · Screening). The Screening tab shows:
   - a persistent non-diagnostic banner;
   - the model-predicted subtype, the fixed class list and the scope statement;
   - "model confidence (not severity or stage)" with a calibrated/uncalibrated tag;
   - the model card (`GET /api/models/{id}/card`);
   - heatmap controls and legend;
   - a top-k gallery with a "least attended" row;
   - original and heatmap overview thumbnails.

   Every row of the honest state matrix (D-36) is tested.
6. **i18n (XAI-05).** In-house typed `en.ts`/`vi.ts` with key parity, `Intl` formatting and a persisted EN|VI toggle that sets `<html lang>`. Backend-owned safety texts v0 are served from versioned YAML at `GET /api/assistant/safety-texts`, with VI marked UNVERIFIED.
7. **Attention sanity checks (XAI-06).** Implemented in `wsi_ai` plus the CLI `experiments/attention_checks.py`: model randomisation (Spearman), deletion vs random removal, and fold stability. Synthetic-tested only here.
8. **Harness and measurements.** A seeded synthetic E2E harness, a frame-time measurement and a tile-latency benchmark (success criteria 2 and 3).

**Not in this phase:**

| Item | Owner |
|---|---|
| `class_contribution`/`logits` in `attention.h5`, the single `INFERENCE_PIPELINE_VERSION` bump, multi-encoder result fields | Phase 9 (consumed; Phase 10 never bumps the version) |
| Writing `model_card.json` (`build_model_card`, `register_model.py`); calibration fields in `result.json` | Phase 7 (consumed) |
| AI Insight, evidence drawer, Q&A chat, PDF report, axe WCAG scans, native VI sign-off (UI-05) | Phase 15 |
| `/api/assistant/status`, insight/follow-up APIs, safety-texts v1 source switch (`texts_version`), `assistant.status.*` i18n keys | Phase 14 |
| Safety texts v1 (`safety_texts.v1.yaml`, rule engine, fixed blocks) | Phase 13 (keeps every v0 key) |
| Attention checks on the held-out test, model-card test metrics, channel-gate/branch-weight summary | Phase 16 |
| SSE streaming, OSD upgrade, confidence bands without card thresholds, pathology encoders | v2 |

</domain>

<decisions>
## Implementation Decisions

### A. Scope, honesty and invariants
- **D-01 Honesty labels.** These outputs record `honesty_level` and are never described as performance:
  - seeded fixtures: checkpoint provenance `synthetic_test_fixture`, model card `SYNTHETIC-TESTED`;
  - the E2E and perf JSON (`SYNTHETIC-TESTED`);
  - the tile-latency benchmark: `REAL-VERIFIED` (a systems measurement on the real CMU-1 slide with synthetic attention).

  R-level claims need the Phase 7 V0 real prediction (D-57). R-23.
- **D-02 No artifact-format changes.** Phase 10 never edits `INFERENCE_PIPELINE_VERSION` (`results.py:25`), the `result.json` writer or the `attention.h5` writer (`pipeline.py:195-217`). It reads v1.1 datasets only when they are present (R-08; 09-CONTEXT D-12/D-14). An exit grep asserts a single `INFERENCE_PIPELINE_VERSION = ` hit.
- **D-03 Superseded proposals.** CODEBASE-INTEGRATION §2.7/§2.8 proposed:
  - `overlay.png`, `top-patches` and `/slides/{id}/patch-extractions/{ext}/patches/{row}.jpeg`;
  - drawing the heatmap as an OSD `addOverlay` `<img>`.

  These are replaced by the R-19 / REPORT-UI §2.4 design used below (canvas `drawImage`, since `clearOverlays` wipes DOM overlays). SUMMARY R-19 wins.

### B. Torch-free heatmap library (`src/ai/wsi_ai/visualization/`)
- **D-04 Layout and import rule.**
  - Files: `__init__.py`, `colormaps.py` and `heatmap.py`.
  - Allowed imports: stdlib, numpy, h5py, Pillow, and cv2 (for the LUT only; already a core `wsi-ai` dependency). Never torch, timm or scipy.
  - `HEATMAP_RENDERER_VERSION = "heatmap-1.0.0"`.
  - Test `test_visualization_import_is_torch_free` runs in a subprocess.
- **D-05 Types** (frozen dataclasses):
  - `HeatmapGrid(origin_x, origin_y, cell_w, cell_h, cols, rows, level0_width, level0_height, footprint_w, footprint_h)` with the property `overlap = cell_w < footprint_w or cell_h < footprint_h` and `to_dict()`.
  - `AttentionData(attention f32[N], x_level0, y_level0, width_level0, height_level0 i64[N], class_contribution f32[N,C] | None, logits f32[C] | None, class_names list[str] | None, pipeline_version str | None)`.
  - `class HeatmapError(ValueError)` has `.reason` ∈ {`attention_missing`, `attention_invalid`, `manifest_missing`, `manifest_mismatch`, `grid_misaligned`, `no_class_contribution`}.
- **D-06 Functions** (all pure except the I/O helpers):
  - `load_attention(path) -> AttentionData`. It reads the v1.0 datasets (`pipeline.py:204-212`). If present, it also reads `class_contribution` (attr `class_names` as a JSON list), `logits` and the file attr `pipeline_version`. It asserts `patch_index == arange(N)`, finite values, and a sum of 1 ± 1e-3.
  - `grid_from_manifest(manifest) -> HeatmapGrid`:
    - the stride comes from `metadata["stride"]` (`patch_manifest.py:123`), else `extraction_config.stride_x/y`, else the footprint;
    - `origin = min(x), min(y)`;
    - it raises `grid_misaligned` unless `(x − origin_x) % cell_w == 0` (the grid is row-major in stride steps from the region origin, `patch_sampling.py:191-226`);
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
- **D-07 Colour maps and contribution normalisation.**
  - `VIRIDIS_RGB` = `cv2.applyColorMap(arange(256)[:,None], cv2.COLORMAP_VIRIDIS)`, BGR converted to RGB. A test checks the endpoints (68,1,84) and (253,231,37) within ±2; that OpenCV's viridis equals the matplotlib/CC0 data is UNVERIFIED.
  - `PUOR_RGB` is linearly interpolated from the ColorBrewer PuOr-11 stops `#7f3b08 #b35806 #e08214 #fdb863 #fee0b6 #f7f7f7 #d8daeb #b2abd2 #8073ac #542788 #2d004b`. These hex values and the CVD safety are UNVERIFIED; the executor checks them against colorbrewer2.org and records the result in the SUMMARY.
  - Never use jet or rainbow (REPORT-UI U2).
  - Contribution layers always use a symmetric-linear scale: `0.5 + 0.5·v/max|v|`. The request `norm` is ignored and echoed as `symmetric_linear`.

### C. Backend endpoints (all torch-free, served by the API process)
- **D-08 Freshness check (shared with Phase 14).** `AnalysisService.require_fresh_inference(inference_id) -> FreshInference(slide_id, record, result: dict, inference_dir, manifest_dir)`:
  1. Validate `INFERENCE_ID_PATTERN`; otherwise 404 `inference_not_found`.
  2. Find the slide from `jobs.latest(inference_id)`, else by scanning `_slide_dirs()` (the `get_inference` logic at `analysis_service.py:313-337`). The inference→slide map is cached in memory.
  3. Load the result with `load_inference_result`; none → 404.
  4. `registry.resolve(slide_id)`; a missing file → 404 `slide_not_found`.
  5. If `str(registry.file_version(abs_path)) != result["slide_version"]` → 409 `stale_inference`.
  6. If `result["model_provenance"] == "synthetic_test_fixture"` and `settings.allow_synthetic_models` is false → 404 `model_unavailable` with `MODEL_UNAVAILABLE_MESSAGE`. This matches the registry hiding synthetic models (ADR-22).
  7. `manifest_dir = processed_dir/slide_id/result["extraction_id"]`.

  Phase 14 D-24 step 3 calls this method.
- **D-09 New `WsiError` classes** (`app/errors.py`, pattern `:23-31`):

  | Class | Code | HTTP |
  |---|---|---|
  | `StaleInferenceError` | `stale_inference` | 409 |
  | `HeatmapUnavailableError` | `heatmap_unavailable` (detail = reason) | 409 |
  | `InvalidHeatmapParamsError` | `invalid_heatmap_params` | 422 |
  | `ModelCardNotFoundError` | `model_card_not_found` | 404 |
  | `InvalidModelCardError` | `model_card_invalid` | 409 |

  Existing codes are reused: `inference_not_found`, `slide_not_found`, `model_unavailable`, `patch_not_found`. Literal/range query validation keeps FastAPI's default 422 body, as the existing `test_request_validation` expects.
- **D-10 Services.**
  - `app/services/explainability_service.py::ExplainabilityService(settings, analysis_service, manager, cache)` provides `summary`, `heatmap_png`, `cells`, `overview` and `patch_image`.
  - `app/services/screening_service.py::ScreeningService(settings, analysis_service)` provides `screening` and `model_card`.
  - `app/services/render_cache.py::ByteLRU(max_bytes)` is thread-safe (`threading.Lock`), keyed by `(inference_id, kind, params, HEATMAP_RENDERER_VERSION)`. Next to it sit an `AttentionData`/manifest LRU (8 entries) and a thumbnail LRU keyed by `(slide_id, slide_version, max_size)`.
  - Everything is wired in the lifespan (`main.py:61-72`) plus `deps.py`, and the routers are included next to `:92-96`.
- **D-11 Routes** (`app/api/routes/explainability.py`, `screening.py`; opaque IDs only):

  | Route | Query | 200 |
  |---|---|---|
  | `GET /api/inference/{inference_id}/attention/summary` | `k` 1–32 (default 8), `bottom` 0–16 (default 4) | `attention-summary/1` (D-13) |
  | `GET …/heatmap.png` | `layer` matching `^(attention\|contribution:[A-Za-z0-9_.\-]{1,64})$` (default `attention`), `norm` `rank\|linear` (default `rank`), `top_pct` ∈ {100, 50, 20, 10} (default 100) | RGBA PNG, cols×rows |
  | `GET …/attention/cells` | `layer` | `attention-cells/1` (D-14) |
  | `GET …/overview.jpg` | `variant` `original\|heatmap`, `max_size` 256–2048 (default 1024), plus the heatmap params | JPEG q85 (D-15) |
  | `GET …/patches/{patch_index}/image` | `patch_index` int ≥ 0 (path), `size` 128\|256 (default 128) | JPEG q85 (D-16) |
  | `GET /api/inference/{inference_id}/screening` | `lang` en\|vi | `screening/1` (D-21) |
  | `GET /api/models/{model_id}/card` | — | `model-card-view/1` (D-20) |

  Error behaviour:
  - every inference route runs D-08 first;
  - a heatmap-only failure gives 409 `heatmap_unavailable`;
  - `contribution:<unknown class>` gives 422 `invalid_heatmap_params`;
  - `patch_index ≥ N` gives 404 `patch_not_found`.
- **D-12 Caching headers.**
  - ETag = `"hm1-" + sha256(inference_id|route|sorted params|renderer version)[:16]`. `If-None-Match` returns 304, but only **after** D-08 has passed.
  - Images use `Cache-Control: private, max-age=3600`; JSON uses `private, no-cache`.
  - `cells` is gzip-compressed inside the route (`gzip.compress(level 6)`, `Content-Encoding: gzip`, `Vary: Accept-Encoding`) when the client accepts gzip. There is **no** global `GZipMiddleware`, so JPEG tiles pay no CPU and tile p95 is protected.
  - Budget: `WSI_EXPLAIN_CACHE_BYTES` (D-17).
- **D-13 `attention-summary/1`:**
  ```json
  {"schema_version":"attention-summary/1","inference_id":"inf_…","slide_id":"slide_…","pipeline_version":"1.0.0",
   "patch_count":4524,"grid":{"origin_x":0,"origin_y":0,"cell_w":256,"cell_h":256,"cols":179,"rows":128,
   "level0_width":46000,"level0_height":32914,"footprint_w":256,"footprint_h":256,"overlap":false},
   "layers":["attention"],"has_class_contribution":false,
   "stats":{"n":4524,"effective_patches":0.0,"effective_fraction":0.0,"top10_mass":0.0,"max_attention":0.0,"uniform_attention":0.0,"near_uniform":false},
   "top_k":[{"rank":1,"patch_index":0,"patch_id":"p000123","x_level0":0,"y_level0":0,"width_level0":256,"height_level0":256,"attention":0.0,"rank_pct":0.02}],
   "bottom_k":[…],"contribution_top":{"LUAD":[…4],"LUSC":[…4]} | null,
   "legend":{"attention":{"cmap":"viridis","stops":["#440154",…],"norm":"rank"},"contribution":{"cmap":"puor","stops":[…],"norm":"symmetric_linear"} | null},
   "renderer_version":"heatmap-1.0.0","synthetic":false}
  ```
  - `patch_id` comes from the manifest, because `attention.h5` has none.
  - `rank_pct = 100·rank/N`.
  - `has_class_contribution` = the dataset is present.
  - The response contains no paths.
- **D-14 `attention-cells/1`:** `{schema_version, layer, n, cols, rows, cell: int[], rank: int[], value: float[]}`. The arrays are in manifest-row order, so the index is the `patch_index`. `value` is the attention (or the signed contribution) rounded to 6 significant digits. The gzipped size at 30k is UNVERIFIED and is measured in D-56.
- **D-15 Overview.**
  - The thumbnail is read with `read_thumbnail(osr, max_size)` (`tissue_detection.py:287`) under `manager.lease(slide_id)` + `entry.lock`, the same pattern as `tissue_service.py:86-93`, and it is cached (D-10).
  - `variant=heatmap` composites via `compose_overview`, with α = 0.5.
  - A synthetic result gets the watermark `SYNTHETIC TEST FIXTURE`.
  - The first cold read holds the slide lock, so tiles of that slide queue behind it. This is measured in D-56.
- **D-16 Patch image (fixes F4).**
  - The manifest is loaded with `load_patch_manifest(manifest_dir)` and cached per `(extraction_id, slide_version)`.
  - The patch is read with `read_patch(osr, manifest.patch_record(i), manifest.read_config())` (`patch_extraction.py:263-299`, `patch_manifest.py:255-289`) under lease + lock. This replaces the minimal `_get_config_for_patch` (`patch_service.py:278-283`).
  - `size=128` downsizes with LANCZOS.
  - The existing in-memory `/preview/{patch_id}` route (`patches.py:94-125`) is left unchanged.
- **D-17 Setting.** `explain_cache_bytes: int = 67_108_864` (`WSI_EXPLAIN_CACHE_BYTES`) in the AI block (`config.py:51-68`). There are no other new settings. The user adds it to `.env.example` (deny rule).
- **D-18 Import guard.** `test_api_process_does_not_import_torch` (`test_analysis_api.py:178-196`) is extended:
  - it seeds a synthetic inference (D-52) with `allow_synthetic_models=True`;
  - it GETs every D-11 route plus `/api/assistant/safety-texts?lang=vi`;
  - it asserts that none of `torch`, `timm`, `qdrant_client`, `weasyprint` or `transformers` is in `sys.modules`.

### D. Screening and model card
- **D-19 Model-card module ownership.** Phase 10 consumes Phase 7 `src/ai/wsi_ai/models/model_card.py` (`load_model_card(model_dir) -> dict | None`, `validate_model_card(card) -> list[str]`, `HELD_OUT_NOT_EVALUATED`, schema `model-card/1.0`; 07-CONTEXT D-28). If 07-03 task 1 has not landed when 10-01 runs, 10-01 creates only these three symbols with the same signatures and the D-28 validation rules. Phase 7 then adds `build_model_card` without renaming anything.
- **D-20 `GET /api/models/{model_id}/card` → `model-card-view/1`.** An explicit pydantic projection (`app/schemas/explainability.py::ModelCardView`) that ignores unknown keys; the raw file is never served (07-CONTEXT D-31). Fields:
  - `model_id`, `model_version`, `created_at`, `weights_sha256_prefix` (12 chars), `variant`;
  - `architecture{name, description}`;
  - `encoders[{encoder_id, encoder_version, license, category, note}]`;
  - `task{task_id, task_name, class_names, class_display_names, vi_status, scope_statement{en, vi}}`;
  - `training_data{dataset, source, gdc_data_release, label_source, n_patients, n_slides, n_institutions}`;
  - `protocol: dict`, `metrics{cv: dict | None, held_out_test{status, text, test_access_count, …}}`;
  - `calibration: dict | None`, `bias_checks: dict | None`;
  - `honesty_level`, `honesty_note`, `limitations[]`;
  - `provenance{git_commit, git_dirty, cv_run_id, refit_run_id, task_config_sha256}`.

  Lookup: `model_registry.load_contract` → a missing or hidden-synthetic model gives 404 `model_unavailable`. A missing card gives 404 `model_card_not_found`. Validation errors give 409 `model_card_invalid` with at most 3 messages and no paths.
- **D-21 `GET /api/inference/{id}/screening?lang=` → `screening/1`:**
  ```json
  {"schema_version":"screening/1","inference_id":"inf_…","slide_id":"slide_…","model_id":"…","language":"en","synthetic":false,
   "honesty_level":"TRAINED-ON-REAL|SYNTHETIC-TESTED|null",
   "prediction":{"predicted_class":"LUAD","class_names":["LUAD","LUSC"],"class_display_names":{"LUAD":"Lung adenocarcinoma (LUAD)","LUSC":"…"},
     "class_display_unverified":false,"confidence":{"LUAD":0.874,"LUSC":0.126},"confidence_kind":"calibrated|uncalibrated",
     "raw_probabilities":{…},"calibration":{"method":"temperature_scaling","temperature":1.3} ,"band":null},
   "scope_text":"… | null","scope_source":"model_card | null",
   "model_card":{"available":true,"reason":null,"summary":{"model_version":"…","architecture_description":"…","encoders":[{"encoder_id":"…","license":"…","note":"…"}],
     "held_out_test_text":"Held-out test: not yet evaluated","cv_roc_auc":{"mean":0.0,"ci95":[0.0,0.0],"label":"model-selection estimate"},"calibrated":true}},
   "heatmap":{"available":true,"reason":null,"has_class_contribution":false,"layers":["attention"],"patch_count":4524},
   "pipeline_version":"1.0.0","disclaimer":"<result.json disclaimer>"}
  ```
  - `honesty_level` comes from the card. Without a card it is `SYNTHETIC-TESTED` for a synthetic model and null otherwise; the UI shows null as "UNKNOWN — no model card".
  - Heatmap problems never fail the screening response; they show up as `heatmap.available=false` with a `reason`.
  - The result dict is read with `.get()` defaults, so pipeline 1.0 and 1.1 results both work.
- **D-22 Confidence rules** (REPORT-UI §3.2).
  - `confidence_kind = "calibrated"` iff the result has `calibrated_class_probabilities` and `calibration.method` (Phase 7 D-30 / Phase 9 D-15). Then `confidence` = the calibrated values and `raw_probabilities` = `class_probabilities`.
  - Otherwise `confidence` = raw softmax, tagged uncalibrated.
  - `band` is always null unless the card has `calibration.confidence_bands: [{label: low|moderate|high, min}]`. Phase 7 cards define none, so **no bands in v1**; thresholds are never invented.
  - The wording is "model confidence"; the words severity, stage, risk, certainty and "probability of disease" appear only inside the negated safety texts.
- **D-23 Sources.**
  - Class display names come from `card.task.class_display_names[cls][lang]`, else the raw class name. `class_display_unverified` is set when `lang == "vi"` and `vi_status == "UNVERIFIED"`.
  - `scope_text` = `card.task.scope_statement[lang]`, else null. In that case the UI renders the safety text `scope_note` with `{class_list}`.

### E. Viewer heatmap layer (`WSIViewer.tsx` + `heatmapLayer.ts`)
- **D-24 New props** (all optional, so existing callers and tests are unchanged):
  ```ts
  heatmap?: { image: CanvasImageSource; grid: HeatmapGrid; opacity: number; synthetic?: boolean } | null;
  highlights?: Array<{ rank: number; x: number; y: number; w: number; h: number; focused?: boolean }>;
  focusRegion?: { x: number; y: number; width: number; height: number; nonce: number } | null;
  heatmapTooltip?: (level0: { x: number; y: number }) => string | null;
  ```
- **D-25 Redraw wiring (fixes verified defects).**
  - The draw function is held in `drawRef.current` and refreshed on every render, so the init effect no longer calls the first-render closure (`WSIViewer.tsx:92-103` captures the `redrawOverlay` of `:301`).
  - Redraw happens synchronously on OSD `update-viewport` (raised after each world draw, `openseadragon.js:11428`) and on `resize` (`:21029`). The `zoom`/`pan` handlers only update the HUD, throttled with rAF.
  - All conversions pass `current = true`: `pixelFromPoint(p, true)` and `getBounds(true)`. The OSD 4.1.1 default is the *target* location (`openseadragon.js:21222-21226`), which today misplaces overlays during animations (`WSIViewer.tsx:320-321`).
- **D-26 Keyed DOM overlays.** `overlaysRef: Map<"tissue", HTMLElement>`. `viewer.clearOverlays()` (`:157`) is removed: the tissue effect removes only its own element. A grep of `src/frontend/src` for `clearOverlays` must return zero hits. The heatmap, patch grid, outlines and ROI are canvas layers.
- **D-27 Canvas sizing.**
  - `ResizeObserver` on the container (falling back to window `resize` in jsdom) sets `canvas.width = round(cssW·dpr)` and the same for height, then `ctx.setTransform(dpr, 0, 0, dpr, 0, 0)`.
  - The canvas is no longer resized every frame (`:310-311`). Each frame calls `clearRect` only.
- **D-28 Draw order and heatmap draw.**
  - Order: heatmap → Phase 2 patch grid → top-k outlines (rank labels) → ROI (REPORT-UI §2.5).
  - Heatmap: `visible = tiled.viewportToImageRectangle(viewport.getBounds(true))` → `visibleCellRect(grid, visible)` → `{sx, sy, sw, sh}` in cell units, clamped. The destination is `imgToContainer(origin + s·cell)`. Then `imageSmoothingEnabled = false`, `globalAlpha = opacity` and `drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh)`.
  - The heatmap is skipped (with a HUD note) when `getRotation() !== 0`, or when `img.naturalWidth/Height ≠ cols/rows` (with a `console.warn`).
  - A synthetic heatmap shows the HUD badge `data-testid="heatmap-synthetic-watermark"`.
- **D-29 Patch-grid culling.**
  - Each frame converts the visible rect to level-0 once and filters the patches by 4 comparisons in level-0 space; only visible rects are converted to screen space.
  - `MAX_RENDER` (`:343`) becomes 4000 drawn rects. Hitting it shows a HUD hint `viewer-grid-dense-hint` ("zoom in to see all patches") instead of silently stopping.
- **D-30 Hover.**
  - In navigate mode, `pointermove` is throttled with rAF: pixel → image coordinates → `heatmapTooltip(level0)`.
  - The result renders in `<div class="wsi-viewer__tooltip" data-testid="heatmap-tooltip">` next to the pointer, with no `aria-live`. The gallery and stats are the accessible alternative.
  - The lookup is O(1) through `buildCellLookup`.
  - A tooltip appears only for drawn cells (inside `top_pct`).
- **D-31 Focus and highlights.**
  - When `focusRegion.nonce` changes: `viewport.fitBounds(tiled.imageToViewportRectangle(expandRect(r, 4, slideSize)))`.
  - The focused highlight is drawn with a 3 px accent stroke plus a dashed outer ring; the others use a 1.5 px stroke with a rank label.
- **D-32 `heatmapLayer.ts`** (pure and unit-tested, with no canvas):
  - `visibleCellRect(grid, rect) -> {sx, sy, sw, sh} | null`;
  - `cellAt(grid, x, y) -> number | null` (the far edge is exclusive);
  - `cellToLevel0(grid, cell)`;
  - `buildCellLookup(cells: number[], cols, rows) -> Int32Array` (−1 = empty);
  - `cullRects(rects, level0View) -> number[]`;
  - `expandRect(r, factor, bounds)`;
  - `formatHover(...)`.

### F. Right column, Screening tab and state matrix
- **D-33 Tabs.**
  - `src/frontend/src/components/Tabs.tsx` follows the WAI-ARIA tabs pattern (`role=tablist/tab/tabpanel`, `aria-selected`, `aria-controls`, arrow/Home/End keys, roving `tabIndex`).
  - Tab ids: `processing` (ProcessingPanel + MetadataPanel), `analysis` (AnalysisPanel) and `screening`. The default is `processing`, persisted in `localStorage["wsi.rightTab"]` inside try/catch.
  - **All panels stay mounted.** Inactive panels get the `hidden` attribute, so AnalysisPanel polling and selections survive tab switches.
  - Test ids: `right-tab-<id>` and `right-panel-<id>`.
  - `.app__right` changes from 340 px (`global.css:132-138`) to `flex: 0 0 380px; min-width: 380px; max-width: 50vw; resize: horizontal`, using flexbox (ADR-8).
  - `viewer.spec.ts:65-71` gains a click on the "AI Analysis" tab before its assertions; no other change.
- **D-34 Selection lifting.**
  - `AnalysisPanel` gains an optional `onSelectionChange?: (s: AnalysisSelection) => void`, called from an effect keyed on `[slideId, status, extraction_id, model_id, result?.inference_id, activeInferenceJob?.job_id, loadError]`.
  - Type: `AnalysisSelection {slideId, status, loadError, extraction, model, result, activeInferenceJob, featureCacheReady}`, where `extraction`, `model` and `result` are the values derived at `AnalysisPanel.tsx:78-102`.
  - `App` stores the selection. The Screening tab reuses AnalysisPanel's single polling loop, so nothing is fetched twice.
- **D-35 ScreeningTab composition** (`src/frontend/src/features/screening/ScreeningTab.tsx`), in order:
  1. `screening-banner` (`role="note"`, safety text `banner`, always rendered);
  2. `screening-synthetic-banner` (red; first when synthetic);
  3. `ScreeningOutput`;
  4. `OverviewThumbs`;
  5. `HeatmapControls`;
  6. `TopPatchGallery`;
  7. `ModelCard` (collapsed `<details>`);
  8. `assistantSlot?: ReactNode`, rendered inside `data-testid="screening-assistant-slot"` only when given.

  Phase 14's `AssistantStatusPanel` and Phase 15's `AssistantSection` mount in that slot; there is no separate "AI Insight" tab.
- **D-36 Honest state matrix.**
  - `screeningState.ts::deriveScreeningState({selection, screening, screeningError, summaryError, card, cardError, textsError}) -> ScreeningView`.
  - `ScreeningView = {state, synthetic, heatmap: "shown"|"hidden"|"unavailable", cardStatus: "ok"|"missing"|"invalid"|"loading", reasonKey}`.
  - Each row below has one vitest case in `screeningState.test.ts` and one render assertion in `ScreeningOutput.test.tsx`.

  | state | Trigger | Screening UI | Heatmap | Playwright |
  |---|---|---|---|---|
  | `no_slide` | no slide | banner + "Select a slide" | none | clean, before selection |
  | `loading` / `load_error` | status null / loadError | spinner line / error code | none | — |
  | `no_patch_data` | no ready extraction and none stale | pointer to Processing/AI Analysis | none | clean |
  | `stale` | (no ready extraction and ≥ 1 `stale`) or a 409 `stale_inference` from screening/summary | "Result is stale — re-run processing and prediction" | hidden | seeded `stale.tif` |
  | `no_model` | 0 available models | EN: the backend `model_unavailable_message` verbatim; VI: `vi.ts` text | none | clean |
  | `inference_running` | active inference job | "Prediction queued/running · {stage}" | none | — |
  | `no_inference` | model + extraction, no result (plus "Extract features first" without a cache) | pointer to AI Analysis | none | seeded `noinfer.tif` |
  | `ready` + synthetic | provenance synthetic (test mode only) | synthetic banner first, then the output | shown + watermark | seeded `sample.tif` |
  | `ready` real, not evaluated | card `held_out_test.status = not_yet_evaluated` | output + "Held-out test: not yet evaluated" | shown | R: D-57 |
  | `ready` real, evaluated | card status `evaluated` (Phase 16) | output + test metrics with CIs and the access count | shown | — |
  | card missing / invalid | card 404 / 409 | output + "No model card registered — performance unknown" / error, honesty "UNKNOWN" | shown | — |
  | heatmap unavailable | summary 409 `heatmap_unavailable` | output | "Heatmap unavailable ({reason})" | seeded `noattn.tif` |
  | `screening_error` | any other error | error code + message | hidden | — |
  | `texts_unavailable` | safety texts failed | "Safety texts could not be loaded — screening output hidden" | hidden | — |
  | LLM offline, index missing, queued LLM job, generation failed | assistant rows | unchanged (independent of `assistantSlot`) | unchanged | the Insight/Q&A/PDF columns belong to Phase 15 UI-04 |
- **D-37 Content rules.**
  - The wording is "Model-predicted subtype", never "diagnosis", "detected" or "disease" (P9).
  - The class list is always shown once a model is known, from `ModelInfo.class_names` or the screening response. The scope uses `scope_text`, else `scope_note`.
  - The confidence label is the safety text `confidence_label` ("Model confidence (not severity or stage)"). Bars reuse `.analysis-probs`. The tag shows "uncalibrated softmax output" or "temperature-calibrated (T = x)", and raw softmax values go in `<details>` when calibrated. No `%` is rendered without an inference.
  - Forbidden-term test: after removing the YAML `allowed_negations[lang]` fragments, no EN `\b(diagnos\w*|detected|severity|severe|stag(e|ing)|risk|certain\w*)\b` and no VI list (`chẩn đoán`, `giai đoạn`, `mức độ nặng`, `nguy cơ`; the VI list itself is UNVERIFIED) may remain in the rendered Screening tab.
- **D-38 ModelCard.**
  - Renders the D-20 fields: the SHA prefix only (a test asserts that no 64-hex string appears), the honesty badge with a one-line meaning, the held-out text, CV ROC-AUC with CI and the label "model-selection estimate", calibration, limitations, encoders, and the licence badge "Non-commercial licence: CC-BY-NC-4.0" for NC encoders. `encoder_note_imagenet` comes from the safety texts.
  - Everything is rendered from the card; the protocol wording is never hard-coded.
  - Evaluated test metrics (Phase 16) are rendered generically: every numeric entry with a `ci95`.
- **D-39 HeatmapControls.**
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
  - `useHeatmap(inferenceId, summary)` in `App` holds `{enabled, layer, norm, topPct, opacity, showOutlines}`. It resets `enabled` and `layer` when the inference changes. It decodes the PNG (`img.decode()`) and loads cells only while enabled.
- **D-40 TopPatchGallery and OverviewThumbs.**
  - Gallery: 8 tiles in a 2×4 grid, `<img loading="lazy">` from D-16 with `size=128` and alt "Patch rank {r} of {N}". Each tile shows rank, `rank_pct` and level-0 coordinates, and has a "Show in viewer" button that sets `focusRegion`. A collapsed `<details data-testid="gallery-least">` holds the 4 least-attended patches. When `contribution_top` exists, there are also tabs "Most {A}-supporting / Most {B}-supporting" (4 each). The caption is `gallery_note`.
  - OverviewThumbs: `overview.jpg`, variants original and heatmap, `max_size=512`.

### G. i18n and safety texts v0
- **D-41 Files and API.** `src/frontend/src/i18n/`:
  - `en.ts` (`export const en = {...} as const; export type MessageKey = keyof typeof en`);
  - `vi.ts` (`export const vi = {...} satisfies Record<MessageKey, string>`, so a missing or extra key fails `tsc`);
  - `I18nProvider.tsx` (`useT(): (key: MessageKey, vars?: Record<string, string | number>) => string` with `{name}` interpolation, and `useLang(): [Lang, (l: Lang) => void]`);
  - `format.ts`, `review.ts`, `safetyTexts.ts`, `LanguageToggle.tsx`, `index.ts`.
  - Without a provider the context defaults to EN, so existing tests that render components bare keep passing.
  - `main.tsx:6-10` wraps `<App/>`.
  - The language is persisted in `localStorage["wsi.lang"]`, default `en`. An effect sets `document.documentElement.lang`, replacing the static `lang="en"` of `index.html:2` at runtime.
  - Keys are flat and dotted, with namespaces `app.*`, `tabs.*`, `lang.*`, `viewer.*`, `processing.*`, `slides.*`, `metadata.*`, `status.*`, `analysis.*`, `screening.*`, `heatmap.*`, `gallery.*`, `modelcard.*` and `error.<code>`. Phase 14 adds `assistant.status.*`; Phase 15 adds `assistant.*`, `evidence.*`, `qa.*` and `report.ui.*`.
- **D-42 Migration.** Every visible string in App, StatusBar, SlideBrowser, MetadataPanel, ProcessingPanel, AnalysisPanel, WSIViewer HUD and the new components goes through `t()`. The EN values are byte-identical to today's strings, so the 16 existing vitest tests and `viewer.spec.ts` assertions keep passing. Strings added later by Phases 8 and 9 follow the same rule (DEV_GUIDE).
- **D-43 `format.ts`.**
  - `formatPercent(v, lang, digits = 1)` uses `Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", {style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1})`.
  - `formatNumber`, `formatInteger` and `formatDateTime(iso, lang)` follow the same pattern.
  - Test: 0.874 gives `/87\.4\s?%/` in EN and `/87,4\s?%/` in VI (the exact ICU spacing is UNVERIFIED).
- **D-44 VI review markers.**
  - `review.ts` exports `VI_REVIEW = {status: "UNVERIFIED", reviewer: null, reviewed_at: null, en_sha256: null}`. Phase 15 UI-05 replaces it with a hash-bound record.
  - When `lang === "vi"` and the status is not `REVIEWED`, `LanguageReviewNotice` (`lang-review-notice`) is shown under the header.
  - `<UnverifiedMark/>` (`unverified-marker`, text "UNVERIFIED", with a title) follows every backend safety text listed in `unverified_keys` and every VI class name with `class_display_unverified`.
  - Tests:
    - key parity at runtime as well as in `tsc`;
    - no empty values;
    - all values NFC;
    - no VI value identical to EN outside the allowlist `{LUAD, LUSC, ABMIL, ID, PNG, EN, VI, …}`.
- **D-45 Safety texts v0** (`src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml` + `src/ai/wsi_ai/generation/safety_texts.py`; `generation/__init__.py` stays import-light).
  - Schema `safety-texts/0`, `texts_version: "texts-0.1.0"`, `review: {vi: UNVERIFIED, reviewer: null, reviewed_at: null}`, `texts.<key>.{en, vi}`, `allowed_negations.{en, vi}: [str]`.
  - Loader: `load_safety_texts(version: str = "v0") -> SafetyTexts` with `.get(key, lang, **vars)`, `.as_dict(lang)`, `.keys()`, `.version`, `.sha256` (16 hex of the file bytes), `.review_status(lang)` and `.unverified_keys(lang)`. These are the Phase 13 D-42 method names; Phase 13 adds v1 and must keep every v0 key (`test_v0_keys_preserved`).
  - Add `[tool.setuptools.package-data] "wsi_ai.generation" = ["texts/*.yaml"]` to `src/ai/pyproject.toml`.
  - v0 keys and EN text:

    | Key | EN text (from REPORT-UI §2.3, §2.7, §3.2, §3.4) |
    |---|---|
    | `banner` | "AI screening support — not a diagnosis. Findings must be reviewed by a qualified pathologist." |
    | `scope_note` | "This model only distinguishes {class_list}. It will output one of these for any slide, including normal lung, other tumour types, metastases or non-lung tissue." |
    | `confidence_label` | "Model confidence (not severity or stage)" |
    | `confidence_note` | "Model confidence is the model's output score for each class. It is not a probability of disease, severity, stage or risk." |
    | `model_confidence_meaning_uncalibrated` | "Uncalibrated softmax output." |
    | `model_confidence_meaning_calibrated` | "Temperature-calibrated on out-of-fold predictions (model-selection estimate)." |
    | `heatmap_note` | "Relative attention (rank within this slide). Shows regions that most influenced the model's pooled slide representation — association, not tumour localisation. Attention is not an explanation." |
    | `contribution_note` | "Signed contribution of each region to the model's {class_a}-vs-{class_b} logit. Internal model decomposition, not ground truth." |
    | `gallery_note` | "Patches ranked by model attention. Not annotated tumour regions; a pathologist must review the full slide." |
    | `encoder_note_imagenet` | "ImageNet-pretrained encoder, not a pathology foundation model." |
    | `synthetic_watermark` | "SYNTHETIC TEST FIXTURE — outputs are meaningless." |

    Every VI value is drafted by the executor and marked UNVERIFIED (Q-F). The REPORT-UI VI drafts are reused where they exist. Every fixed text must pass the D-37 forbidden-term check once its `allowed_negations` are removed.
- **D-46 Endpoint.** `GET /api/assistant/safety-texts?lang=en|vi`.
  - New `src/backend/app/api/routes/assistant.py` and `src/backend/app/schemas/assistant.py::SafetyTextsResponse` (`extra="forbid"`). Phase 14 extends both files.
  - Response: `{schema_version: "safety-texts/0", version: "texts-0.1.0", sha256, lang, texts: {key: str}, unverified_keys: [str], review: {status, reviewer, reviewed_at}}`, with `Cache-Control: private, no-cache` and an ETag.
  - The texts are loaded once at startup into `app.state.safety_texts`.
  - Frontend: `fetchSafetyTexts(lang)` in `api.ts`, and `useSafetyTexts(lang)` (in `i18n/safetyTexts.ts`) caches per language for the session. Phase 15 reuses this hook rather than creating `features/assistant/useSafetyTexts.ts`, reconciled through its D-01 seam.

### H. Attention sanity checks (XAI-06; EVALUATION §3.9)
- **D-47 Placement** (one implementation).
  - `src/ai/wsi_ai/evaluation/attention_checks.py` (torch-free numerics):
    - `spearman(a, b) -> tuple[float | None, str | None]` (None + reason when an input is constant);
    - `summarize_randomization(per_slide) -> dict`;
    - `summarize_deletion(records, qs, *, groups, B = 2000, seed = 1337) -> dict`, using the Phase 5 patient-cluster bootstrap (EVL-01; name per 05-SUMMARY, UNVERIFIED);
    - `stability(attn_by_model: dict[str, np.ndarray]) -> dict`.
  - `src/ai/wsi_ai/inference/attention_probes.py` (torch; workers and experiments only):
    - `randomize_cascade(model, stage, seed) -> nn.Module` (deep copy; re-initialises `classifier` → `attention_w` → `attention_u`/`attention_v` → `instance_encoder`, the modules at `abmil.py:73-81`; a dual-path model's fusion lives inside `instance_encoder`);
    - `attention_for_bag(model, bag, chunk)`;
    - `deletion_probe(model, bag, attention, target_index, qs = (1, 5, 10, 20), n_random = 20, seed = 1337) -> DeletionRecord`.
- **D-48 CLI `experiments/attention_checks.py`.**
  - Flags: `--models-dir DIR --model-id ID`, `--processed-dir DIR`, `--inference-id inf_…` (repeatable) or `--inference-list FILE`, `--checks randomization,deletion,stability`, `--fold-checkpoint DIR` (repeatable; Phase 7 `cv/fold_{k}_rep_{r}/checkpoint/…`), `--label-csv PATH`, `--split dev`, `--device cpu|cuda` (default cpu; cuda holds the GpuLease), `--allow-synthetic`, `--out-root experiments/runs`.
  - Bags are loaded from `result.json` `feature_cache_ids` (else `feature_cache_id`), concatenated in contract order after the Phase 5 compatibility check.
  - Guards:
    - a trained model requires `--label-csv`;
    - slides with `split == test` are refused (exit code 3) unless `--split test --new-test-access --reason …` passes the Phase 5 test lock. Phase 10 never runs that; Phase 16 does.
- **D-49 Output.**
  - Location: `experiments/runs/<UTC-stamp>_attention-checks_<sha8>/{attention_checks.json, run_manifest.json}` (Phase 5 writer).
  - Schema `attention-checks/1`: `{honesty_level, model_id, n_slides, split, split_check: "label_csv|not_performed", randomization: {cascade: [{stage, median_rho, iqr, per_slide}], differs_heuristic: median_rho < 0.5}, deletion: {qs, n_random, per_q: [{q, mean_drop_top, mean_drop_random, mean_diff, ci95, ci_method, B}]}, stability: {models, pairwise_median_rho, per_slide}, caveat}`.
  - The caveat reads "attention is not explanation (Jain & Wallace 2019); association, not localisation".
  - The drop is measured in the predicted class's raw softmax probability.

### I. Fixtures, E2E and performance
- **D-50 Synthetic fixture.** `src/ai/wsi_ai/inference/synthetic_fixture.py::write_synthetic_inference(*, slide_path, data_dir, processed_dir, models_dir, output_size = 128, stride = None, model_id = "synthetic_fixture_abmil", class_names = ("LUAD", "LUSC"), task_id = "synthetic_fixture_task", peak_cell = None, with_class_contribution = True, calibrated = False, write_card = True, write_attention = True, seed = 1337) -> SyntheticInferenceFixture(slide_id, extraction_id, model_id, inference_id, patch_count, peak_patch_index, low_patch_index, grid)`. Torch-free. It writes:
  - the manifest, following the `conftest.py:48-90` pattern;
  - `checkpoint.json` plus a placeholder `model_weights.pt` (`read_contract` never reads weights, `checkpoint.py:220-232`), provenance `synthetic_test_fixture`;
  - a `SYNTHETIC-TESTED` card validated by D-19;
  - `result.json` with every `InferenceResult` field;
  - `attention.h5` with a Gaussian peak (σ = 1.5 cells, floor 1e-4, sum 1), and optionally `class_contribution`/`logits` with rows summing to logits.

  `write_synthetic_inference_for_manifest(manifest_dir, …)` reuses an existing manifest (CMU-1 benchmark). The ai tests' `build_manifest` switches to this helper only if that is trivial; otherwise it is left alone.
- **D-51 Seed CLI** `src/backend/scripts/seed_e2e_fixture.py`.
  - Invocation: `--data-dir D --processed-dir P --models-dir M --out FIXTURE_JSON`.
  - It creates these slides with `make_synthetic_wsi.py`:

    | Slide | Base | Setup | Patches |
    |---|---|---|---|
    | `sample.tif` | 2048 | footprint 128 | 16×16 = 256; peak and low patch |
    | `dense.tif` | 4096 | output 32, stride 23 (overlap) | 177×177 = 31,329 |
    | `stale.tif` | 2048 | result, then the file mtime is bumped (so both manifest and result are stale) | — |
    | `noinfer.tif` | 2048 | manifest only | — |
    | `noattn.tif` | 2048 | result without `attention.h5` | — |

  - It writes the fixture JSON `{slides: {name: {slide_id, extraction_id, inference_id, peak_patch_index, low_patch_index, patch_count}}}`.
  - Phase 15 reuses it. If the extraction config rejects output 32 or stride 23, the executor picks the nearest accepted values, ≥ 30k patches with overlap, and records them.
- **D-52 Playwright harness.**
  - `vite.config.ts:13,22` targets become `process.env.WSI_API_PROXY_TARGET ?? "http://localhost:8000"`.
  - `global.setup.ts` keeps backend A on :8000 with preview on :4173, unchanged. It adds backend B on :8001 (`WSI_ALLOW_SYNTHETIC_MODELS=1`, its own temp `WSI_*` dirs, seeded by D-51) with a second `vite preview` on :4174 (`WSI_API_PROXY_TARGET=http://localhost:8001`). It sets `process.env.WSI_E2E_FIXTURE_JSON` for the specs; that the variable propagates to workers is UNVERIFIED, and the fallback is a fixed path under `test-results/`.
  - `playwright.config.ts` defines the projects `clean` (baseURL 4173, `viewer.spec.ts`, `screening-clean.spec.ts`) and `seeded` (baseURL 4174, `screening.spec.ts`, `heatmap-perf.spec.ts`), with `workers: 1`.
- **D-53 Frame-time metric** (XAI-03; success criterion 2).
  - When `window.__WSI_PERF__` exists (installed by `page.addInitScript`), `WSIViewer` pushes the `performance.now()` duration of each overlay draw (heatmap + outlines + grid) into `__WSI_PERF__.overlay`.
  - **Gate:** overlay-draw p95 < 16 ms on `dense.tif` (31,329 cells), with the heatmap and outlines on, over ≥ 300 frames of scripted wheel-zoom and drag, at DPR 1 and DPR 2 (`deviceScaleFactor: 2`).
  - Informational: rAF-interval p95 and long-animation-frame counts. rAF deltas are always ≈ 16.7 ms at 60 Hz, so they are not a gate.
  - The spec writes `test-results/heatmap-perf.json`, and the executor copies it to `experiments/benchmarks/heatmap_frame_time.json` with a hardware snapshot.
- **D-54 Tile-latency gate.** `experiments/benchmarks/heatmap_overhead.py`:
  - flags `--data-dir data/raw --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --tiles 100 --output experiments/benchmarks/heatmap_overhead.json`;
  - reuses `sample_tiles` from `viewer_responsiveness.py:30`, running in-process with TestClient as Phase 3 did;
  - seeds synthetic attention over a copy of the CMU-1 manifest, plus the `dense` fixture;
  - measures 100 distinct uncached tiles idle, then again while a thread cycles through summary, png, cells, overview (cold, then warm) and the 12 thumbnails;
  - records cold/warm endpoint latencies, PNG bytes, and cells bytes raw and gzip.
  - **Gate:** tile p95 during heatmap traffic ≤ 1.10 × the same-run idle p95. The report also compares against the Phase 3 baseline of 11.4 ms (`docs/phase3-report.md:234`) and flags drift beyond ±20 %.

### J. Real verification, docs and ADRs
- **D-55 Real verification (R).**
  - `src/backend/tests/test_phase10_real_heatmap.py` is skipped unless the configured `data/` holds a registered `trained_on_labeled_data` model and one completed real inference.
  - It asserts:
    - the summary grid equals the manifest (`x_level0 == origin_x + col·cell_w` for the top 8);
    - the PNG pixel at the top-1 cell equals `VIRIDIS[255]`;
    - `patch_image` equals `read_patch`, with mean absolute JPEG difference < 3;
    - the screening `honesty_level == "TRAINED-ON-REAL"` and `held_out_test_text == HELD_OUT_NOT_EVALUATED`;
    - no response contains `TCGA-`, `/home`, `/media` or `data/raw`.
  - Manual UAT on the TCGA dev slide, with screenshots in `.planning/phases/10-explainability-screening-output-ui/uat/`:
    - toggle, fade and threshold at 3 zoom levels;
    - the top-1 outline sits over the brightest cell;
    - the tissue overlay and the heatmap are both visible;
    - the gallery "Show in viewer" works;
    - EN↔VI.
  - After Phase 9, repeat on V4 with a `contribution:*` layer and record the result as an addendum to 10-VERIFICATION.
- **D-56 Docs and ADRs.**
  - Update `docs/ARCHITECTURE.md`: API table, `wsi_ai.visualization`, `wsi_ai.generation` (texts only), frontend `i18n/`, `screening/`, tabs.
  - Update `docs/DEV_GUIDE.md`: `WSI_EXPLAIN_CACHE_BYTES`, the two-backend Playwright setup, the seed script, i18n rules, UNVERIFIED VI.
  - Update `docs/TODO.md`, and `AGENTS.md` (test counts, repo map).
  - Add ADRs in `docs/DECISIONS.md` with the next free numbers (ADR-25 is reserved for 14-03):
    - (a) "Server-rendered 1 px/cell heatmap PNG drawn into the overlay canvas; keyed DOM overlays; update-viewport/current=true redraw";
    - (b) "Backend-owned safety texts v0 + in-house typed i18n; VI UNVERIFIED until reviewed";
    - (c) "Attention sanity-check protocol and 'association, not localisation' wording; no confidence bands without card thresholds".

### Claude's Discretion
- CSS details (`src/frontend/src/styles/screening.css`, imported in `main.tsx`), badge colours from the existing tokens (`global.css:2-14`), outline styling and the tooltip offset.
- Internal module split of the backend services, as long as the routes, schemas and error codes stay exactly as above.
- The LRU eviction policy details and the thumbnail cache size inside the `WSI_EXPLAIN_CACHE_BYTES` budget.
- Whether `synthetic_fixture` also replaces the `build_manifest` test helper.
- The exact VI draft wording (always marked UNVERIFIED), and extra i18n keys beyond those required.
- Whether the viewer tooltip also shows `patch_id`.

</decisions>

<plan_breakdown>
## Plan Breakdown

**Execution order.**
1. Wave 1: 10-01 ∥ 10-03 tasks 1–4.
2. Wave 2: 10-02.
3. Wave 3: 10-03 tasks 5–8. Task 8's R part runs after Phase 7 (07-03).

If the GSD executor cannot split a plan across waves, the planner moves 10-03 tasks 1–3 to the front of 10-02 (as tasks 0a–0c) and records the move in both SUMMARY files. The ROADMAP lines stay as they are.

### 10-01: `wsi_ai.visualization.heatmap` + torch-free endpoints + screening/model-card endpoints
- **Objective:** a tested, torch-free renderer plus every inference-scoped read endpoint, including the freshness check, the manifest-backed thumbnail and the screening/card projections.
- **Requirements:** XAI-01, XAI-02, and XAI-04 (backend half).
- **Files to create:**
  - `src/ai/wsi_ai/visualization/{__init__,colormaps,heatmap}.py`;
  - `src/ai/wsi_ai/inference/synthetic_fixture.py`;
  - `src/ai/wsi_ai/models/model_card.py` (only if Phase 7 has not landed it; D-19);
  - `src/ai/tests/{test_visualization_heatmap,test_synthetic_fixture}.py`;
  - `src/backend/app/services/{explainability_service,screening_service,render_cache}.py`;
  - `src/backend/app/schemas/explainability.py`;
  - `src/backend/app/api/routes/{explainability,screening}.py`;
  - `src/backend/scripts/seed_e2e_fixture.py`;
  - `src/backend/tests/{test_explainability_api,test_screening_api}.py`.
- **Files to modify:**
  - `src/backend/app/{errors.py, main.py, api/deps.py, core/config.py}`;
  - `src/backend/app/services/analysis_service.py` (`require_fresh_inference`, `FreshInference`);
  - `src/backend/tests/test_analysis_api.py` (import guard).
- **Ordered tasks:**
  1. `colormaps.py` + `heatmap.py` core (D-04..D-07). *Verify:* unit tests.
  2. `load_attention` / `check_alignment` (v1.0 + v1.1 datasets) + `synthetic_fixture.py` (D-50). *Verify:* fixture tests.
  3. Model-card symbols (D-19). *Verify:* the Phase 7 tests pass, or `test_model_card_subset_*`.
  4. Errors, the setting, `ByteLRU`, `require_fresh_inference`, schemas (D-08, D-09, D-17). *Verify:* stale/404 tests.
  5. `ExplainabilityService` + routes (D-10..D-16). *Verify:* API tests, including restart and 304.
  6. `ScreeningService` + screening/card routes (D-20..D-23). *Verify:* screening tests.
  7. Seed CLI (D-51), import-guard extension (D-18), no-path scan. *Verify:* full backend suite.
- **Tests to add:**
  - `test_visualization_heatmap.py`:
    - `test_grid_from_manifest_basic`, `test_grid_overlap_stride_cell`, `test_grid_roi_origin`, `test_grid_misaligned_raises`;
    - `test_rank_norm_ties_and_single`, `test_linear_norm_constant`, `test_descending_rank_tiebreak`;
    - `test_concentration_uniform_and_peaked` (uniform → N_eff = N, top10 = 0.10);
    - `test_render_png_size_alpha_and_top_colour` (size == cols×rows, empty α = 0, rank-1 == LUT[255]);
    - `test_top_pct_mask`, `test_top_bottom_k_deterministic`;
    - `test_contribution_margin_binary_and_multiclass`, `test_unknown_contribution_class_raises`;
    - `test_legend_nine_stops`, `test_viridis_endpoints`;
    - `test_compose_overview_alignment` (the peak's thumbnail pixel differs from the original);
    - `test_load_attention_v10_and_v11`, `test_check_alignment_mismatch`;
    - `test_visualization_import_is_torch_free`.
  - `test_synthetic_fixture.py`: `test_fixture_loads_via_existing_readers` (manifest/contract/result via `load_patch_manifest`, `read_contract`, `load_inference_result`), `test_fixture_peak_is_rank1`, `test_fixture_contribution_sums_to_logits` (≤ 1e-4), `test_fixture_is_labelled_synthetic`.
  - `test_explainability_api.py`:
    - `test_summary_grid_topk_bottomk`;
    - `test_png_matches_renderer`, `test_png_etag_304_after_fresh_check`, `test_top_pct_threshold`;
    - `test_cells_payload_and_gzip`;
    - `test_contribution_layer_ok_and_409_without`, `test_invalid_params_422`;
    - `test_overview_original_and_heatmap`, `test_overview_synthetic_watermark`;
    - `test_patch_image_after_restart` (a new app instance; pixels equal `read_patch`), `test_patch_image_out_of_range_404`;
    - `test_stale_inference_409_all_routes` (`os.utime` on the slide);
    - `test_unknown_and_invalid_ids`, `test_synthetic_result_hidden_without_flag`, `test_no_paths_in_responses`.
  - `test_screening_api.py`:
    - `test_screening_uncalibrated`, `test_screening_calibrated_uses_calibrated_probs`;
    - `test_screening_vi_class_names_unverified`, `test_screening_without_card`, `test_screening_heatmap_unavailable_reason`;
    - `test_card_projection_prefix_only_no_paths`, `test_card_missing_404`, `test_card_invalid_409`, `test_card_synthetic_hidden_without_flag`.
- **Verification commands:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_visualization_heatmap.py tests/test_synthetic_fixture.py -q`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_explainability_api.py tests/test_screening_api.py tests/test_analysis_api.py -q`
  - `cd src/backend && .venv/bin/python -m pytest && cd ../ai && ../backend/.venv/bin/python -m pytest`
  - `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai`: one hit.
- **Done when:** every D-11 route returns the documented payloads on the seeded fixture; a touched slide gives 409 on all of them; the thumbnail survives a restart; the import guard passes.
- **Wave:** 1, in parallel with 10-03 tasks 1–4. No frontend dependency.

### 10-02: WSIViewer heatmap layer + right-column tabs + ScreeningOutput / ModelCard / HeatmapControls / TopPatchGallery
- **Objective:** the viewer draws an aligned, culled, DPR-correct heatmap with hover, outlines and focus; the right column is tabbed; the Screening tab renders the full state matrix.
- **Requirements:** XAI-03, XAI-04.
- **Files to create:**
  - `src/frontend/src/features/wsi-viewer/{heatmapLayer.ts, heatmapLayer.test.ts}`;
  - `src/frontend/src/components/{Tabs.tsx, Tabs.test.tsx}`;
  - `src/frontend/src/features/screening/{ScreeningTab, ScreeningOutput, ModelCard, HeatmapControls, TopPatchGallery, OverviewThumbs, UnverifiedMark}.tsx`;
  - `src/frontend/src/features/screening/{screeningState, useScreening, useModelCard, useAttentionSummary, useHeatmap}.ts`;
  - tests `ScreeningOutput.test.tsx`, `ModelCard.test.tsx`, `HeatmapControls.test.tsx`, `TopPatchGallery.test.tsx`, `screeningState.test.ts`;
  - `src/frontend/src/styles/screening.css`.
- **Files to modify:**
  - `WSIViewer.tsx`, `WSIViewer.test.tsx` (the OSD mock gains `addOverlay`/`removeOverlay`/`clearOverlays` spies, `getItemAt` with `getContentSize`/`imageToViewportRectangle`/`viewportToImageRectangle`, `getBounds`, `getRotation`, `fitBounds`, and a stubbed `getContext` that records `drawImage`);
  - `App.tsx`, `AnalysisPanel.tsx`, `AnalysisPanel.test.tsx`;
  - `services/{api.ts, api.test.ts}`: TS types for D-13/14/20/21, `fetchScreening`, `fetchModelCard`, `fetchAttentionSummary`, `fetchAttentionCells`, `heatmapPngUrl`, `overviewUrl`, `patchImageUrl`, and `INFERENCE_ID_RE` validation that throws `ApiError("invalid_id", "invalid_id", 0)`;
  - `styles/global.css`, `main.tsx`, `tests/browser/viewer.spec.ts` (tab click).
- **Ordered tasks:**
  1. `heatmapLayer.ts` (D-32). *Verify:* pure tests.
  2. WSIViewer refactor (D-25..D-27, D-29, the D-53 hook). *Verify:* the existing 2 tests plus the new ones; `grep clearOverlays` = 0.
  3. Heatmap, highlight, focus and hover props (D-24, D-28, D-30, D-31). *Verify:* drawImage and fitBounds assertions.
  4. `api.ts` additions. *Verify:* `api.test.ts`.
  5. Tabs + App restructure + `onSelectionChange` (D-33, D-34) + the `viewer.spec.ts` tab click. *Verify:* Tabs tests and the AnalysisPanel callback test.
  6. `screeningState.ts` + hooks (D-36, D-39). *Verify:* one state test per row.
  7. Components (D-35, D-37, D-38, D-40). *Verify:* component tests.
  8. `npx tsc --noEmit && npx vite build`.
- **Tests to add:**
  - `heatmapLayer.test.ts`: `visibleCellRect whole grid`, `clamps sub-cell view at extreme zoom`, `null outside grid`, `cellAt edges exclusive`, `overlap grid uses stride area`, `buildCellLookup empty = -1`, `cullRects level-0 filter`, `expandRect x4 clamped`.
  - `WSIViewer.test.tsx`: `never calls clearOverlays; replaces only tissue overlay`, `draws heatmap sub-rect with smoothing off and globalAlpha`, `redraws on update-viewport using current=true`, `canvas sized with devicePixelRatio`, `hover over drawn cell shows tooltip`, `focusRegion nonce triggers fitBounds(expanded)`, `dense grid shows hint instead of silent truncation`.
  - `Tabs.test.tsx`: `aria roles and keyboard`, `persists active tab`, `inactive panels stay mounted but hidden`.
  - `screeningState.test.ts`: one case per D-36 row (≥ 15).
  - `ScreeningOutput.test.tsx`:
    - one render assertion per row;
    - `forbidden terms absent (EN, VI) except allowed negations`;
    - `no percent without inference`;
    - `calibrated tag and raw details`;
    - `synthetic banner first`;
    - `renders independently of assistantSlot`.
  - `ModelCard.test.tsx`: `held-out not yet evaluated`, `honesty badge`, `sha prefix only`, `NC licence badge`, `evaluated metrics rendered generically`.
  - `HeatmapControls.test.tsx`: `default off`, `contribution option only when available`, `opacity/top%/layer callbacks`, `legend stops and near-uniform note`.
  - `TopPatchGallery.test.tsx`: `8 tiles lazy with correct URLs`, `least-attended collapsed`, `show in viewer emits rect`, `contribution tabs`.
  - `AnalysisPanel.test.tsx`: `reports selection to parent`.
  - `api.test.ts`: `screening/summary/cells URLs`, `invalid inference id rejected without fetch`.
- **Verification commands:** `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test --project clean`.
- **Done when:** all vitest tests are green; `viewer.spec.ts` is green with the tab click; a manual `npm run dev` against the seeded backend shows the heatmap following pan/zoom without lag.
- **Wave:** 2. It needs 10-01 (routes and schemas) and 10-03 tasks 1–3 (i18n, safety texts).

### 10-03: i18n scaffolding + safety-texts v0 endpoint + attention sanity-check scripts + perf/E2E tests
- **Objective:** bilingual chrome with backend-owned safety texts, the attention-check implementation, and the E2E, perf and real evidence for the phase.
- **Requirements:** XAI-05, XAI-06, plus the evidence for XAI-01..04 (perf, E2E, R).
- **Files to create:**
  - `src/frontend/src/i18n/{en.ts, vi.ts, I18nProvider.tsx, format.ts, review.ts, safetyTexts.ts, LanguageToggle.tsx, LanguageReviewNotice.tsx, index.ts, i18n.test.tsx}`;
  - `src/ai/wsi_ai/generation/{__init__.py, safety_texts.py, texts/safety_texts.v0.yaml}`;
  - `src/ai/tests/test_safety_texts_v0.py`;
  - `src/backend/app/api/routes/assistant.py`, `src/backend/app/schemas/assistant.py`, `src/backend/tests/test_safety_texts_api.py`;
  - `src/ai/wsi_ai/evaluation/attention_checks.py`, `src/ai/wsi_ai/inference/attention_probes.py`, `src/ai/tests/test_attention_checks.py`;
  - `experiments/attention_checks.py`, `experiments/tests/test_attention_checks_cli.py`;
  - `experiments/benchmarks/heatmap_overhead.py`;
  - `src/frontend/tests/browser/{screening.spec.ts, screening-clean.spec.ts, heatmap-perf.spec.ts}`;
  - `src/backend/tests/test_phase10_real_heatmap.py`.
- **Files to modify:**
  - `src/frontend/src/{main.tsx, App.tsx}`, every existing component (D-42), `src/frontend/index.html` (neutral title);
  - `src/frontend/{vite.config.ts, playwright.config.ts, tests/browser/global.setup.ts}`;
  - `src/ai/pyproject.toml` (package-data), `src/backend/app/main.py` (assistant router);
  - `docs/{ARCHITECTURE,DEV_GUIDE,TODO,DECISIONS}.md`, `AGENTS.md`.
- **Ordered tasks:**
  1. i18n core (D-41, D-43, D-44). *Verify:* `i18n.test.tsx`. [wave 1]
  2. Safety texts v0 library + YAML (D-45). *Verify:* `test_safety_texts_v0.py`. [wave 1]
  3. `/api/assistant/safety-texts` + `useSafetyTexts` (D-46). *Verify:* API test. [wave 1]
  4. Attention checks (D-47..D-49). *Verify:* synthetic tests plus a CLI run on a synthetic bag set. [wave 1]
  5. Migrate the existing strings (D-42). *Verify:* all 16 existing vitest tests unchanged and green; VI toggle test. [wave 3]
  6. Playwright harness + specs (D-52, D-53). *Verify:* `npx playwright test`. [wave 3]
  7. `heatmap_overhead.py` on CMU-1 + dense (D-54) → JSON; copy the frame-time JSON. *Verify:* both gates in the JSON. [wave 3]
  8. Docs/ADRs (D-56); then, after Phase 7, the real test + UAT (D-55). *Verify:* the real test passes (not skipped). [wave 3 / post-Phase 7]
- **Tests to add:**
  - `i18n.test.tsx`: `key parity en/vi at runtime`, `no empty values`, `all NFC`, `no untranslated EN outside allowlist`, `formatPercent en/vi`, `toggle sets html lang and persists`, `review notice shown for UNVERIFIED vi`, `useT defaults to EN without provider`.
  - `test_safety_texts_v0.py`: `test_schema_and_required_keys`, `test_en_vi_parity`, `test_vi_marked_unverified`, `test_get_interpolation_and_missing_var_error`, `test_sha_stable`, `test_nfc`, `test_forbidden_terms_only_negated`, `test_import_is_torch_free`.
  - `test_safety_texts_api.py`: `test_en_and_vi_payload`, `test_unverified_keys_vi`, `test_invalid_lang_422`, `test_response_schema_forbids_extra`.
  - `test_attention_checks.py`: `test_spearman_basic_and_constant_none`, `test_randomize_cascade_changes_only_target_layers`, `test_randomized_attention_decorrelates` (tiny ABMIL trained on a planted signal), `test_deletion_top_beats_random_on_planted_signal`, `test_stability_identical_models_rho_one`, `test_summaries_have_ci_and_method`.
  - `test_attention_checks_cli.py`: `test_cli_synthetic_run_writes_json_labelled_synthetic`, `test_cli_refuses_test_split_and_trained_without_labels`.
  - `screening-clean.spec.ts`: `no slide, no patch data, no model rows`.
  - `screening.spec.ts`:
    - `synthetic ready row: banner, class list, confidence label, card`;
    - `heatmap toggle/opacity alpha at peak centre via getImageData`;
    - `hover tooltip shows rank 1`;
    - `top 10% hides least-attended cell`;
    - `gallery show-in-viewer pans to peak`;
    - `tissue overlay and heatmap coexist`;
    - `EN↔VI changes chrome, html lang and persists`;
    - `stale, no-inference and heatmap-unavailable rows`.
  - `heatmap-perf.spec.ts`: `overlay p95 < 16 ms at DPR 1 and 2`.
- **Verification commands:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `cd src/backend && .venv/bin/python -m pytest -q`
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
  - `src/backend/.venv/bin/python experiments/benchmarks/heatmap_overhead.py --data-dir data/raw --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --output experiments/benchmarks/heatmap_overhead.json`
  - `cd src/backend && .venv/bin/python -m pytest tests/test_phase10_real_heatmap.py -q -rs`
- **Done when:**
  - the toggle switches chrome and `<html lang>`;
  - VI shows UNVERIFIED markers;
  - both perf gates pass and are recorded;
  - every Playwright project is green;
  - the attention-check CLI writes a `SYNTHETIC-TESTED` JSON;
  - after Phase 7, the real test passes and the UAT screenshots exist.
- **Wave:** tasks 1–4 in wave 1; tasks 5–8 in wave 3 (after 10-02). The R part of task 8 is blocked on Phase 7.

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
  - **P6:** Grad-CAM on a 224² CT image becomes gated-ABMIL softmax attention over level-0 patch cells, plus an optional *exact* per-class logit decomposition `a_i·(W_c h_i + b_c)`. The decomposition is exact because the head is linear and Σa = 1 (REPORT-UI F6). It keeps the paper's "association, not causal localisation" caveat, and adds a concentration statistic and deletion/randomisation checks that the paper lacks.
  - **P9:** non-diagnostic wording everywhere, and "model confidence (not severity or stage)".
  - **P11:** EN/VI chrome and safety texts. Evidence stays in its source language (D4); that is not relevant until Phase 15.
  - **P1:** WSI gigapixel scale, which drives the server-rendered cell PNG instead of per-patch client drawing.
- **Reference values:**
  - CMU-1 is 46000×32914 with a 256 px stride. That gives at most 179×128 cells (22,912), 4,524 of them filled (computed from `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74/patch_manifest.json`; REPORT-UI's "≈180×129" is an upper estimate).
  - The dense fixture has 31,329 cells.
  - Uniform attention gives N_eff = N and top10_mass = 0.10.
  - Viridis endpoints are #440154 and #FDE725.
  - The tile p95 baseline is 11.4 ms idle and 17.6 ms during extraction (`docs/phase3-report.md:234-235`).
  - PNG, cells and render sizes and times are UNVERIFIED until D-54.
- **Honest-UI principle:** default heatmap **off**, a least-attended row, a near-uniform note, no confidence bands without card thresholds, a synthetic watermark, and output hidden when the safety texts cannot load.

</specifics>

<canonical_refs>
## Canonical References

### Decisions and requirements
- `.planning/research/SUMMARY.md`: R-01, R-08 (single version bump), R-16, R-19 (heatmap), R-21 (i18n and backend texts), R-23, R-24.
- `.planning/REQUIREMENTS.md` §XAI (XAI-01..06) and the honesty levels.
- `.planning/ROADMAP.md` §Phase 10 (goal, success criteria 1–4, plans 10-01..03).
- `.planning/PROJECT.md` (constraints, core value).

### Design research
- `.planning/research/REPORT-UI.md`: §0 (U1–U6, U12), §1 (F1–F13), §2 (heatmap: options, geometry, layers, API, viewer, performance, gallery), §3 (panel, content rules, screening API, state matrix §3.4), §8 (i18n), §9.1–9.3 (tests).
- `.planning/research/EVALUATION.md` §3.9 (attention checks) and §3.8 (small-n wording).
- `.planning/research/CODEBASE-INTEGRATION.md`: §0 F9/F10, §1 (invariants), §2.5 (`result.json`/`attention.h5`), §2.8 (frontend; superseded where D-03 says so), §5 (compatibility).
- `.planning/research/PAPER.md` §6 and §8 (P1, P6, P9, P11).

### Neighbouring phase contracts
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md`: D-28 (`model-card/1.0`, `model_card.py`), D-30 (calibrated probabilities), D-31/D-32 (ModelInfo fields, minimal AnalysisPanel), fold checkpoint layout (§C).
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`: D-12 (bump to 1.1.0), D-14 (`attention.h5` v1.1), D-15/D-17 (`result.json`/schema fields).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` D-42 (safety texts v1, v0 ownership rule).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md`: D-23 (routes; safety-texts kept), D-24 (uses the staleness check), D-33 (status panel placement, `assistant.status.*`).
- `.planning/phases/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md`: D-01/D-02 (consumed Phase 10 routes), D-11 (slot inside the Screening tab), D-33..D-37 (i18n use), D-64 (reuses the seed/harness).

### Project docs and ADRs
- `docs/DECISIONS.md`: ADR-7 (canvas drawer), ADR-8 (flexbox), ADR-13, ADR-17 (no torch in the API), ADR-21, ADR-22 (registry hides synthetic models), ADR-24 (deterministic IDs, honest unavailable).
- `docs/ARCHITECTURE.md` (API contracts, on-disk artifacts), `docs/DEV_GUIDE.md`, `docs/phase3-report.md` §12 (tile latency), `AGENTS.md`.

### Code (read before changing)
- `src/frontend/src/{App.tsx, services/api.ts, styles/global.css}`, `src/frontend/src/features/wsi-viewer/WSIViewer.tsx`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `src/frontend/tests/browser/{global.setup.ts, viewer.spec.ts}`, `src/frontend/{vite.config.ts, playwright.config.ts}`.
- `src/backend/app/api/routes/{tissue,patches,analysis}.py`, `src/backend/app/services/{patch_service,analysis_service,slide_manager,slide_registry,tissue_service}.py`, `src/backend/app/{errors,main}.py`, `src/backend/app/core/config.py`.
- `src/ai/wsi_ai/inference/{pipeline,results}.py`, `src/ai/wsi_ai/imaging/{patch_manifest,patch_extraction,patch_sampling,tissue_detection}.py`, `src/ai/wsi_ai/models/{abmil,checkpoint,model_registry}.py`.
- `experiments/benchmarks/viewer_responsiveness.py`.
- `src/frontend/node_modules/openseadragon/build/openseadragon/openseadragon.js` (4.1.1: `pixelFromPoint` at :21222-21226, events at :11339, :11428, :21029).
- Created by earlier phases (read once they exist): `src/ai/wsi_ai/models/model_card.py` (Phase 7), the Phase 5 evaluation/test-lock/run-manifest modules (names per 05-SUMMARY), `05-*/07-*/09-*` SUMMARY files.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **Manifest I/O:** `patch_manifest.py:305-370` (`load_patch_manifest`), `:272-289` (`patch_record`), `:255-270` (`read_config`), `:119-123` (`original_dimensions`, `footprint`, `stride` in JSON), `:149-157` (`atomic_publish_dir`). `patch_sampling.py:191-226` generates the grid row-major from the region origin in stride steps, so the cell mapping is integer.
- **Pixels:** `patch_extraction.py:263-299` (`read_patch`), `tissue_detection.py:287` (`read_thumbnail`, which reads one pyramid level).
- **Results:** `results.py:21-25` (constants; `INFERENCE_PIPELINE_VERSION="1.0.0"`), `:38-48` (`load_inference_result`), `:51-63`. `pipeline.py:204-212` (`attention.h5` datasets), `:156-188` (`result.json` keys), `:55-58` (`DISCLAIMER`).
- **Models:** `model_registry.py:32` (`MODEL_UNAVAILABLE_MESSAGE`), `:80-94` (`resolve_dir`/`load_contract`, synthetic models hidden). `checkpoint.py:220-232` (`read_contract` validates the contract without reading weights). `abmil.py:73-81` (`instance_encoder`, `attention_v/u/w`, `classifier`: the randomisation targets).
- **PNG route pattern:** `routes/tissue.py:50-76`. The thumbnail read under `entry.lock` in the API process at `tissue_service.py:86-93` is a precedent.
- **Test fixtures:** `src/ai/tests/conftest.py:31-45` (`make_textured_tiff`), `:48-90` (`build_manifest`). `src/backend/scripts/make_synthetic_wsi.py` (used at `global.setup.ts:36-43`). `test_analysis_api.py:67-94` (synthetic checkpoint). `AnalysisPanel.test.tsx:60` (`mockFetch`). `WSIViewer.test.tsx:6-30` (OSD mock).
- **Frontend:** `api.ts:36-50` (`jsonOrThrow`), `:52-61` (`ApiError`), `:392-398` (`postJson`). `AnalysisPanel.tsx:302-320` (`JobProgress`). `global.css:2-14` (tokens; AA contrast per REPORT-UI F9) and `.analysis-probs` bars (`:226-232`). `viewer_responsiveness.py:30` (`sample_tiles`).

### Established Patterns
- **Errors:** `WsiError` plus a code and a status (`errors.py:23-31`), handled at `:144-157`. Error bodies are `{error: {code, detail}}` with no paths.
- **Torch-free API:** subprocess guard at `test_analysis_api.py:178-196`. Heavy work runs in workers (ADR-17/21). Phase 10 adds no worker job.
- **Opaque IDs:** regex-validated before disk access (`analysis_service.py:314`, `results.py:24`).
- **Tolerant readers:** `_result_fields` drops unknown keys (`analysis_service.py:386-387`), so optional Phase 7/9 fields are safe.
- **Per-slide locking:** every OpenSlide call on a slide takes `entry.lock` (`slide_manager.py:80-86, 99-103`). An API-side thumbnail read therefore blocks that slide's tiles (D-15, D-54).
- **Freshness:** `FileVersion.__str__ = size:mtime_ns:inode` (`slide_registry.py:44-52`); `file_version` at `:111-113`; `resolve` at `:98-110`. There is currently **no** staleness check on inference reads (`analysis_service.py:313-332`), so D-08 is new.
- **Settings:** `WSI_` prefix with `extra="ignore"` (`config.py:22-27`); the AI block is at `:51-68`.
- **Frontend:** lifted state in App (`App.tsx:19-26`), 1 s polling (`AnalysisPanel.tsx:21, 70-76`), `data-testid` everywhere, flexbox layout (ADR-8), canvas OSD drawer (ADR-7).

### Integration Points (verified by reading)
- **`WSIViewer.tsx`:**
  - `:70-112`: the init effect registers only `zoom`/`pan` (`:102-103`). Its handler calls the `redrawOverlay` captured on the first render (`:99`; defined at `:301`, deps `[]`). A pan that leaves the zoom unchanged therefore redraws with the initial props. This was found by reading; runtime reproduction is UNVERIFIED. Fix: D-25.
  - `:157`: `viewer.clearOverlays()` inside the tissue effect (`:150-180`). Replaced by D-26.
  - `:310-311`: the canvas is resized every frame, with no DPR. `:318-321`: `pixelFromPoint` without `current`, which in OSD 4.1.1 defaults to the target location (`openseadragon.js:21222-21226`). `:341-355`: an O(N) walk of the patch grid capped at `MAX_RENDER=2000`. `:359-361`: the redraw effect. `:386`: the overlay canvas `data-testid="wsi-overlay"`.
- **`App.tsx`:** `:44-46` (tissue overlay URL), `:65-76` (WSIViewer props), `:78-100` (the stacked right column becomes tabs), `:98` (AnalysisPanel gains `onSelectionChange`).
- **`AnalysisPanel.tsx`:** `:78-102` (extraction/model/result derivation lifted by D-34), `:83` (`encoders[0]`, which Phase 8 changes; Phase 10 leaves it alone), `:322-369` (`PredictionView` stays as the engineering view), `:366` (disclaimer).
- **`api.ts`:** `:278-291` (`ModelInfo`) and `:333-361` (`InferenceResult`) mirror the Phase 7/9 optional fields. New types and functions are appended after `:418-424`.
- **`global.css`:** `:104` (`.app__main` relative), `:107-112` (overlay canvas, z-index 10), `:132-138` (`.app__right` 340 px → 380 px), `:272-275` (≤ 980 px breakpoint). `index.html:2` (`lang="en"`), `main.tsx:6-10` (the StrictMode root the provider wraps).
- **Build and test config:** `vite.config.ts:13, :22` (hard-coded proxy targets → env, D-52). `viewer.spec.ts:25` (metadata assertion, Processing tab) and `:65-71` (analysis assertions need the tab click). `global.setup.ts:47-55` (isolated `WSI_*` env), `:56-65` (spawns).
- **Backend routes and services:**
  - `routes/analysis.py:93-95` (`get_inference`; untouched);
  - `routes/patches.py:94-125` (in-memory preview route; untouched) and `patch_service.py:237-255` (`_find_patch`, cache-only, the root of F4), `:278-283` (minimal read config);
  - `main.py:11` (router imports), `:61-72` (service wiring), `:89` (CORS GET/HEAD/OPTIONS/POST suffices; Phase 14 adds DELETE), `:92-96` (`include_router`);
  - `deps.py:40-41`;
  - `schemas/analysis.py:60-72, 134-161`.

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Heatmap read as tumour localisation, or confidence read as severity | Misleading clinical impression | Default off; `heatmap_note`/`gallery_note` captions; least-attended row; near-uniform note; forbidden-term tests; no bands | `ScreeningOutput` forbidden-term test; UAT |
| API-side overview thumbnail read holds the slide lock and slows tiles | Tile p95 regression (criterion 2) | Thumbnail LRU; route-level gzip only; `max_size` ≤ 2048 | D-54 gate in `heatmap_overhead.json` |
| Overlay misaligned during animation or at extreme zoom | Wrong visual association | `update-viewport` + `current=true`; sub-rect `drawImage`; rotation guard | WSIViewer tests; E2E `getImageData` at the peak; UAT at 3 zoom levels |
| Headless Chromium has no GPU, so frame times are noisy | Flaky perf gate | Gate on overlay-draw duration (our code), not rAF deltas; ≥ 300 frames; DPR 1 and 2 | `heatmap-perf.json` |
| Two backends plus two previews in E2E exhaust RAM (≈ 4–5 GiB free) | OOM or flaky E2E | Base-2048 fixtures; `workers: 1`; no encoder weights; RSS logged by global setup | global-setup RSS log |
| Phase 8/9 edit AnalysisPanel/api.ts concurrently | Merge conflicts | Phase 10 changes are additive (callback prop, `t()` calls, new functions); rebase on 08/09 SUMMARY | CI suites |
| Phase 10 and Phase 13 both own the safety-texts loader | Drifting texts | Phase 13 D-42 ownership rule; v0 keys preserved; same method names | `test_v0_keys_preserved` (Phase 13) |
| `model_card.py` built twice (Phase 7 and 10) | API mismatch | D-19: only the three symbols, with Phase 7's exact names | Phase 7 tests |
| PuOr hex, OpenCV viridis or VI percent format are wrong | Wrong colours or strings | Checked against sources; tolerance tests; UNVERIFIED notes in the SUMMARY | `test_viridis_endpoints`; manual check |
| A stale inference is shown after the slide file is replaced | Wrong result displayed | D-08 on every route; 304 only after the fresh check; stale row in the UI | `test_stale_inference_409_all_routes`; E2E `stale.tif` |
| Attention checks accidentally run on held-out test slides | Test contamination | `--label-csv` is mandatory for trained models; test split refused without the Phase 5 lock | `test_cli_refuses_test_split_and_trained_without_labels` |
| VI medical wording is wrong | Unsafe or incorrect VI UI | Every VI string marked UNVERIFIED; notice banner; review is a Phase 15 gate | `i18n` tests; Q-F |

</risks>

<user_actions>
## User Actions & Approvals

- **Defaults applied** (the user can override them):
  1. The heatmap is off by default.
  2. No confidence bands until a model card carries thresholds.
  3. The phase closes at R-level with the Phase 7 V0 model. The contribution layer stays SYNTHETIC-TESTED until Phase 9 V4 exists, and is then re-verified as a 10-VERIFICATION addendum.
  4. Language defaults to EN.
- **No installs or downloads.** There are no new pip or npm packages (axe-core arrives in Phase 15), no weights and no models. The CMU-1 slide and manifest used by D-54 are already local.
- **Manual steps:**
  - add `WSI_EXPLAIN_CACHE_BYTES=67108864` to `.env.example` (agents are blocked by a deny rule);
  - run or review the D-55 UAT on a TCGA dev slide.
- **Blocked until others finish:**
  - the R-level exit (D-55) is blocked until Phase 7 07-03 has registered V0 and one real TCGA dev-slide inference exists;
  - contribution-layer R is blocked until Phase 9 09-02/09-03.
- **Q-F** (native VI medical reviewer) stays open. It does not block Phase 10, whose VI strings are UNVERIFIED by design; it gates Phase 15 UI-05.

</user_actions>

<exit_checklist>
## Exit Checklist

- **XAI-01 (I, S, R):**
  - I/S: the `test_visualization_heatmap.py::*` and `test_explainability_api.py::*` suites are green, including `test_stale_inference_409_all_routes`, `test_png_etag_304_after_fresh_check` and `test_visualization_import_is_torch_free`.
  - R: `test_phase10_real_heatmap.py` passes (not skipped) on the V0 TCGA dev inference.
- **XAI-02 (I, S, R):**
  - I/S: `test_patch_image_after_restart` and `test_patch_image_out_of_range_404` pass.
  - R: in the real test, the patch image equals `read_patch` (MAE < 3), and the UAT gallery screenshot exists.
- **XAI-03 (I, S, R):**
  - I/S: `heatmapLayer.test.ts` and the WSIViewer tests pass; `grep -rn clearOverlays src/frontend/src` gives 0 hits.
  - Perf: `experiments/benchmarks/heatmap_frame_time.json` shows overlay p95 < 16 ms at DPR 1 and 2 on 31,329 cells; `experiments/benchmarks/heatmap_overhead.json` shows tile p95 during heatmap traffic ≤ 1.10 × idle p95 (with the value vs 11.4 ms).
  - The `screening.spec.ts` toggle, opacity, threshold, hover, pan and coexistence tests pass.
  - R: UAT screenshots at 3 zoom levels.
- **XAI-04 (I, S, R):**
  - I/S: every D-36 row passes in `screeningState.test.ts` and `ScreeningOutput.test.tsx`; the clean and seeded Playwright rows pass; the ModelCard and gallery tests pass.
  - R: the real test asserts `TRAINED-ON-REAL` and "Held-out test: not yet evaluated".
- **XAI-05 (I, S):** `i18n.test.tsx::*`, `test_safety_texts_v0.py::*` and `test_safety_texts_api.py::*` pass; the E2E EN↔VI test sets `html[lang=vi]`, persists across a reload and shows UNVERIFIED markers.
- **XAI-06 (I, S):** `test_attention_checks.py::*` and `test_attention_checks_cli.py::*` pass; a synthetic `experiments/runs/<stamp>_attention-checks_<sha8>/attention_checks.json` exists with `honesty_level: "SYNTHETIC-TESTED"`.
- **Suites:** all suites are green. Record the new counts in `AGENTS.md`, starting from the pre-phase counts (after Phases 4–9) plus about 30 wsi_ai, 30 backend, 2 experiments, 60 vitest and 8 Playwright tests. The exact numbers go into the SUMMARY.
- **Invariants:** `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` gives exactly one hit, unchanged by this phase. The extended import guard passes.
- **Docs:** `docs/ARCHITECTURE.md` (routes, modules), `docs/DEV_GUIDE.md` (setting, harness, i18n rules), `docs/TODO.md`, `AGENTS.md`.
- **ADRs:** three new entries (D-56 a/b/c), with the next free numbers after the Phase 7/8/9 ADRs; ADR-25 is not reused.

</exit_checklist>

<deferred>
## Deferred Ideas

- AI Insight, evidence drawer, Q&A, the PDF report (which reuses `compose_overview` and the endpoints), axe WCAG scans, VI sign-off (UI-05): **Phase 15**.
- `/api/assistant/status`, the safety-texts v1 source switch, `assistant.status.*` keys: **Phase 14**. Safety texts v1 content: **Phase 13**.
- Attention randomisation, deletion and stability on the held-out test, the channel-gate/branch-weight summary for V4, and model-card test metrics: **Phase 16**.
- Confidence bands (they need card-defined thresholds from a calibration analysis): **Phase 16 / v2**.
- SSE streaming, an OSD 5/6 upgrade (WebGL drawer; re-verify ADR-7 alignment), heatmap DZI tiles (rejected, REPORT-UI §2.1), a drag-handle column resizer beyond CSS `resize`, and pathology foundation encoders: **v2**.

</deferred>

---
*Phase: 10-explainability-screening-output-ui*
*Context gathered: 2026-09-28*
