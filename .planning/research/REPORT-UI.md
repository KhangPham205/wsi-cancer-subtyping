# Research — REPORT-UI: user-facing layer (paper Figs 8–9) for the WSI app

**Area:** REPORT-UI · **Date:** 2026-09-28 · **Status:** planning research, nothing implemented.
**Inputs read:** `.planning/research/PAPER.md` (§6 Figs 8–9, §8 P6/P9/P11), `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (ADR-7/8/9/13/17/21/22/24), `docs/phase3-report.md`, `src/frontend/src/**` (App, WSIViewer, AnalysisPanel, api.ts, global.css, tests), `src/backend/app/api/routes/*`, `src/ai/wsi_ai/models/abmil.py`, `inference/pipeline.py`, `workers/job_store.py`, `imaging/patch_manifest.py`.

This file specifies the heatmap overlay, the "AI Screening Output" panel, the "AI Insight" rendering with citations, follow-up Q&A, the PDF "AI Screening Support Report", persistence, i18n and the test strategy. It defines the **UI ↔ API contract**; retrieval, prompting, the safety rule engine and the LLM provider internals belong to other research areas and are only referenced here as interfaces.

---

## 0. Decisions at a glance

| # | Topic | Decision |
|---|-------|----------|
| U1 | Heatmap rendering | **Server-rendered cell PNG** (1 px per grid cell, RGBA) drawn into the **existing overlay canvas** with `drawImage`, smoothing off; opacity via `globalAlpha`. Not DZI heatmap tiles, not per-patch `fillRect`, not an OSD `addOverlay` element. |
| U2 | Colour map | `viridis` (CC0, perceptually uniform, CVD-friendly) for attention; blue–orange diverging for the optional signed class-contribution layer. Never jet/rainbow. |
| U3 | Normalisation | Default **rank within slide** (percentile), plus an "attention concentration" statistic so a flat attention map is not mistaken for a focal one; `linear` optional. |
| U4 | Per-class maps | Optional **exact logit decomposition** `a_i · (W_c h_i + b_c)` (ABMIL head is linear) stored by the worker; default view stays class-agnostic attention. |
| U5 | Top-k gallery | 8 highest-attention patches (+4 lowest, collapsed) via a new **manifest-backed** thumbnail endpoint addressed by `inference_id` + `patch_index`. |
| U6 | Screening panel | New right-column tab "Screening"; "model-predicted subtype", fixed class list, "model confidence (not severity)", model card, persistent non-diagnostic banner, explicit state matrix (§3.4). |
| U7 | Answer format | Backend returns **structured blocks/segments with citation numbers**; the UI never parses or HTML-renders raw LLM text (no `dangerouslySetInnerHTML`, no markdown renderer). |
| U8 | Q&A transport | **Job + polling** (reuse the 1 s polling pattern) with honest stage + token-count progress; answer text appears only after the safety filter and citation validator pass. SSE (FastAPI native `fastapi.sse`) is a later, flag-gated enhancement. |
| U9 | Follow-up context | Each follow-up is answered **statelessly** from (prediction, confidence, retrieved evidence, question) — paper's grounded-only interface; history is displayed and stored, not fed back to the LLM. |
| U10 | PDF | **WeasyPrint 70.0** (BSD-3) + Jinja2 templates, run in a **torch-free report worker job**, vendored **Noto Sans** (OFL-1.1), snapshot `report.json` + `report.pdf` under `data/`. |
| U11 | Persistence | Separate SQLite `data/assistant/assistant.sqlite3` (WAL): `insights`, `conversations`, `qa_turns`, `reports`; opaque IDs `ins_/conv_/qa_/rep_` + 16 hex; keep until the user deletes. |
| U12 | i18n | In-house typed dictionaries (`en.ts` / `vi.ts`, compile-time key parity) + `Intl` formatting; **safety-critical texts come from the backend**, never duplicated in the frontend. |
| U13 | Tests | vitest component + pure-function tests, axe-core in vitest (contrast rule off in jsdom), backend pytest with fake LLM + fixture retriever, Playwright E2E with a seeded synthetic result, `@axe-core/playwright` scans, PDF text/font checks with `pdftotext`/`pdffonts`/pypdf. |

---

## 1. What the current code gives us (inspection findings)

| # | Finding | File | Consequence for this area |
|---|---------|------|---------------------------|
| F1 | Viewer overlays: tissue mask is an OSD `addOverlay` `<img>`; ROI + patch grid are drawn into one `<canvas class="wsi-viewer__overlay">` (z-index 10) redrawn on every `zoom`/`pan` via rAF, using `imageToViewportCoordinates → pixelFromPoint`. | `features/wsi-viewer/WSIViewer.tsx` | Heatmap reuses the canvas layer and its `imgToContainer` transform, so it stays in level-0 alignment. |
| F2 | The tissue-overlay effect calls `viewer.clearOverlays()` before re-adding its image. | `WSIViewer.tsx` | Any heatmap added through `addOverlay` would be wiped whenever the tissue overlay changes. Another reason for U1 (canvas). |
| F3 | `redrawOverlay` resets `canvas.width/height` on each frame, ignores `devicePixelRatio`, and walks the **whole** patch array every frame (stops only after 2 000 drawn). | `WSIViewer.tsx` | Fine at 4.5k patches. At 30k it costs about 120k OSD point conversions per frame. Fix with grid-range culling and DPR scaling (§2.6). |
| F4 | `GET /slides/{id}/patches/{extraction_id}/preview/{patch_id}` resolves patches only from the **in-memory** preview-grid cache (lost on restart; linear scan). | `app/services/patch_service.py::_find_patch` | Top-k thumbnails need a new endpoint backed by the persisted manifest (`load_patch_manifest(...).patch_record(index)`). |
| F5 | `attention.h5` already stores `attention[N]` float32 + `patch_index, x/y/width/height_level0`, rows aligned with the manifest. The manifest stores `stride {x,y}`. | `wsi_ai/inference/pipeline.py::_write_result`, `imaging/patch_manifest.py` | The grid geometry (origin, stride, cols, rows) is derivable without torch. |
| F6 | The ABMIL head is linear: `logits = W_c z`, with `z = Σ a_i h_i` and `Σ a_i = 1`. | `wsi_ai/models/abmil.py` | Exact per-patch class contribution `a_i (W_c h_i + b_c)` sums to the slide logit. This gives a cheap, honest per-class map (U4). With AGDPF fusion before ABMIL the identity still holds, provided the head stays linear. |
| F7 | `PredictionView` shows probability bars with `%` and "Predicted class"; the disclaimer is the pipeline's `DISCLAIMER` constant; synthetic checkpoints get a red warning. | `features/analysis/AnalysisPanel.tsx` | Keep this as the engineering view. The new Screening tab relabels the values as model confidence and adds the model card. |
| F8 | Right column: fixed 340 px, stacked Processing + AI Analysis + Metadata, scrolls as a whole. There is no tab system, no i18n, and all strings are hard-coded English. | `App.tsx`, `styles/global.css` | Add tabs (§3.1). Add the i18n layer before writing new strings. |
| F9 | Theme contrast on `--bg-elev` (#161a21), computed: text 14.2:1, muted 5.6:1, accent 6.3:1, error 5.3:1, ok 8.9:1. All pass WCAG AA for normal text. | `styles/global.css` | New badges can use the existing tokens. |
| F10 | The backend has no streaming/SSE code. FastAPI 0.141 is installed, and FastAPI ≥ 0.135 ships `fastapi.sse.EventSourceResponse` with 15 s keep-alive pings, `Cache-Control: no-cache` and `X-Accel-Buffering: no` ([FastAPI SSE docs](https://fastapi.tiangolo.com/tutorial/server-sent-events/)). | `src/backend/app` | SSE is possible later without a new dependency (`sse-starlette` 3.4.11 not needed). |
| F11 | Playwright `globalSetup` spawns uvicorn :8000 and `vite preview` :4173, isolates every `WSI_*` dir in a temp dir, and uses a synthetic 4096² TIFF. | `tests/browser/global.setup.ts` | Extend it with a seeding script, a fake LLM provider and a fixture retriever (§9). |
| F12 | Environment (measured read-only): **Pango 1.52.1**, HarfBuzz, fontconfig present (`ldconfig -p`). `import weasyprint` → `ModuleNotFoundError`. reportlab, fpdf2 and matplotlib are not installed. Jinja2 3.1.6, Pillow 12.3.0, numpy 2.5.3, h5py 3.16.0 and httpx 0.28.1 are in the venv. Noto Sans/Serif/Mono and DejaVu have Vietnamese coverage (`fc-list :lang=vi`). `pdffonts`/`pdftotext` present. Ubuntu 24.04.4. | system | WeasyPrint is installable with no new system packages (needs Pango ≥ 1.44, [docs](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html)). |
| F13 | Frontend versions installed: React 18.3.1, OSD 4.1.1, Vite 5.4.21, vitest 2.1.9, @testing-library/react 15.0.7, jsdom 24.1.3, TS 5.9.3, @playwright/test 1.63.0 (Chromium build 1243 cached). | `node_modules` | Stay on OSD 4.1.1 this milestone. OSD 5.0.0 (2024-08-14) made WebGL the default drawer; 6.0.0 (2026-02-18) reworked the tile cache/drawer pipeline; latest is 6.1.1 (2026-09-09) ([releases](https://github.com/openseadragon/openseadragon/releases), npm registry times). Upgrading means re-verifying the canvas-overlay alignment (ADR-7) and is not needed here. |

---

## 2. (a) Attention heatmap overlay in OpenSeadragon

### 2.1 Options

| Option | How | Pros | Cons | Verdict |
|--------|-----|------|------|---------|
| A. Client per-patch canvas `fillRect` | Fetch N values + rects; colour each rect per frame | Fully interactive | O(N) per frame (30k rects + coordinate conversions); duplicates colour logic in TS | Reject |
| B. **Server cell PNG → `drawImage` into overlay canvas** | API renders a `cols×rows` RGBA PNG (1 px = 1 grid cell); client draws the visible source sub-rect into the canvas, `imageSmoothingEnabled=false` | O(1) per frame whatever N is; ≤ ~150 KB; **same renderer as the PDF**; reuses F1 transform; unaffected by F2 | Changing colour map or normalisation re-fetches a small PNG | **Adopt** |
| C. PNG as OSD `addOverlay` `<img>` at thumbnail scale (like the tissue mask) | Same PNG, placed via viewport rect | Proven path for the tissue mask | Removed by `clearOverlays()` (F2); the DOM element grows to ~92k CSS px at max zoom; CSS `image-rendering: pixelated` needed | Fallback only |
| D. Server heatmap DZI tiles as a 2nd `TiledImage` | Tile pyramid + OSD `opacity` | Native OSD layering | The information content is ≤ 30k cells, so a tile pyramid adds a tile service, cache and invalidation for nothing | Reject |

### 2.2 Grid geometry (torch-free, `wsi_ai/visualization/heatmap.py`)

- `origin_x = min(x_level0)`, `origin_y = min(y_level0)`, `cell_w = stride.x`, `cell_h = stride.y` (from the Phase 2 manifest), `col = (x − origin_x) / cell_w` (assert integer), same for rows.
- `cols = max(col)+1`, `rows = max(row)+1`. Cells without a patch are transparent (alpha 0).
- If `stride < footprint` (overlap), the cell is the stride area and gets the value of the patch anchored in it. The legend says "cell = stride area".
- Example: CMU-1 (46000×32914, 256 px footprint) gives ≈180×129 cells, 4524 filled. A 30k-patch slide gives ≲ 400×320 cells. PNG size is tens of KB (UNVERIFIED exact; measure in the phase).
- Colour LUT: 256-entry uint8 tables in Python (viridis data is CC0, [bids.github.io/colormap](https://bids.github.io/colormap/)). The API returns the legend as 9 hex stops, so the frontend holds no colour table.

### 2.3 Layers and normalisation

| Layer | Values | Colour map | Legend text (EN) |
|-------|--------|-----------|------------------|
| `attention` (default) | ABMIL softmax weight `a_i` | viridis, low→high | "Relative attention (rank within this slide). Shows regions that most influenced the model's pooled slide representation — association, not tumour localisation." |
| `contribution:<class>` (optional, U4) | `a_i · (W_c h_i + b_c)`, or for 2 classes the signed margin `a_i · ((W_LUAD − W_LUSC) h_i + Δb)` | diverging blue–orange centred at 0 (e.g., ColorBrewer PuOr; CVD safety per colorbrewer2.org — UNVERIFIED here) | "Signed contribution of each region to the model's LUAD-vs-LUSC logit. Internal model decomposition, not ground truth." |

- **Normalisation:** `rank` (default: percentile rank, robust to the heavy-tailed softmax) and `linear` (min–max). A "show top X %" threshold (100/50/20/10 %) makes lower cells transparent.
- **Concentration statistic** shown next to the legend: effective patches `1/Σa_i²` and "top 10 % of patches carry Y % of attention". Rank normalisation always looks spatially varied, so this number is what tells the user whether attention is actually focal.
- Storage: the worker adds `class_contribution [N, C]` float32 to `attention.h5` and bumps `INFERENCE_PIPELINE_VERSION`. Results from older pipelines show attention only (`has_class_contribution: false`).

### 2.4 API (all torch-free, served by the API process; disk-cached per params)

| Method | Path | Returns |
|--------|------|---------|
| GET | `/api/inference/{inference_id}/attention/summary` | `{grid:{origin_x,origin_y,cell_w,cell_h,cols,rows,level0_width,level0_height}, patch_count, layers, stats:{effective_patches, top10_mass}, top_k:[{rank,patch_index,patch_id,x_level0,y_level0,width_level0,height_level0,attention,rank_pct}], bottom_k, legend:{cmap, stops[9], norm}, stale:false}` |
| GET | `/api/inference/{inference_id}/heatmap.png?layer=attention&norm=rank&top_pct=100` | RGBA PNG, 1 px per cell, `ETag` = hash(inference_id, params, renderer version), `Cache-Control: private, max-age=3600` |
| GET | `/api/inference/{inference_id}/attention/cells?layer=attention` | `{cell:int[], rank_permille:int[], value:float[]}` for hover. About 360 KB raw for 30k patches; enable Starlette `GZipMiddleware(minimum_size=1000)` for this route (≈3× smaller, UNVERIFIED) |
| GET | `/api/inference/{inference_id}/overview.jpg?variant=original|heatmap&max_size=1024` | Slide thumbnail, or the thumbnail with the heatmap composited (nearest-neighbour upscale, α 0.5). Used by the web mini-view and the PDF (paper Fig 8 "Original + Heatmap") |
| GET | `/api/inference/{inference_id}/patches/{patch_index}/image?size=128|256` | JPEG q85, read from the **persisted** manifest via `SlideManager.lease` + Phase 2 `read_patch` (fixes F4). 404 if `patch_index ∉ [0,N)`. Stable cache headers (inference_id is content-addressed) |

All responses return `409 stale_inference` if the slide's `FileVersion` no longer matches `result.slide_version`. The UI then hides the heatmap and says why.

### 2.5 Viewer integration (`WSIViewer` new props)

```ts
heatmap?: { image: HTMLImageElement | ImageBitmap; grid: HeatmapGrid; opacity: number } | null;
highlights?: Array<{ rank: number; x: number; y: number; w: number; h: number }>; // top-k outlines
focusRegion?: ROISpec | null;            // viewport.fitBounds(rect expanded ×4)
onHeatmapHover?: (cell: number | null) => void;
```

- Draw order per frame: heatmap → patch grid → top-k outlines (rank labels) → ROI.
- Heatmap draw: compute the visible level-0 rect → source sub-rect in cell units (clamped) → `drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh)`. This avoids giant destination rects at max zoom.
- Hover: `pointermove`, throttled via rAF → `viewportToImageCoordinates` → cell index → tooltip "Rank 12 / 4 524 (top 0.3 %) · attention 0.0041 · (x, y) px". O(1) lookup using a `Int32Array(cols*rows)` cell→row map.
- Clicking a gallery tile sets `focusRegion` and a pulsing outline.
- Pure helpers go in `features/wsi-viewer/heatmapLayer.ts` (grid↔level-0, visible sub-rect, cell lookup), unit-tested without a canvas.

### 2.6 Performance plan for 10k–30k patches

| Concern | Measure |
|---------|---------|
| Per-frame heatmap cost | One `drawImage` of ≤ 400×320 source px: sub-millisecond, independent of N |
| Patch-grid overlay (F3) | Compute visible col/row ranges from the grid and iterate only those; set the canvas size only on resize (`ResizeObserver`); scale by `devicePixelRatio` |
| Hover | O(1) cell lookup; tooltip updates at most once per frame |
| Network | PNG tens of KB; cells JSON ~120 KB gzipped at 30k (UNVERIFIED); summary < 10 KB; thumbnails lazy-loaded, 8 visible |
| API CPU | numpy LUT + Pillow PNG encode for ≤ 128k cells: expected tens of ms (UNVERIFIED); cached on disk under `inference/<id>/render/` |
| Budget to verify | Pan/zoom p95 frame time < 16 ms with heatmap + grid on a synthetic 30k-patch manifest; tile p95 unchanged vs Phase 3 baseline (11.4 ms) |

### 2.7 Top-k patch gallery

- 8 highest-attention tiles (128 px, 2×4 grid). Each shows the rank, `rank_pct` and level-0 coordinates, and has a "Show in viewer" button. A collapsed "4 least-attended patches" row discourages over-reading the top tiles (the same practice as CLAM-style heatmap reports).
- When `contribution` is available: tabs "Most LUAD-supporting / Most LUSC-supporting" (top 4 each).
- Caption: "Patches ranked by model attention. Not annotated tumour regions; a pathologist must review the full slide."

---

## 3. (b) "AI Screening Output" panel

### 3.1 Layout

The right column becomes tabbed: **Processing · AI Analysis · Screening** (≥ 380 px, resizable). The existing Phase 2/3 panels move unchanged into the first two tabs. The Evidence drawer (§4) slides over the viewer from the right edge (420 px; full width ≤ 980 px).

```
┌ Screening ───────────────────────────────────────────────┐
│ [!] AI screening support — not a diagnosis. Findings must │  ← persistent banner, role="note"
│     be reviewed by a qualified pathologist.  EN | VI      │
│ AI SCREENING OUTPUT                     [model: abmil_…]  │
│ Model-predicted subtype:  LUAD — Lung adenocarcinoma      │
│ This model distinguishes only:  • LUAD  • LUSC            │
│ Model confidence (not severity or stage)                  │
│   LUAD ███████████░░  87.4 %   LUSC ██░░░░░░  12.6 %      │
│   uncalibrated softmax output  ⓘ                          │
│ Overview:  [original thumb] [heatmap thumb]               │
│ Heatmap: [on] layer[attention▾] opacity[──●──] top[100%▾] │
│   legend ▁▂▃▅▇ low→high (rank)  · top 10% hold 41% attn   │
│ Top patches: [▣][▣][▣][▣][▣][▣][▣][▣]  ▸ least attended   │
│ ▸ Model card                                              │
│ AI INSIGHT — what typically happens next   [Generate]     │
│ …text…[1] …text…[2]                         badges        │
│ ASK A FOLLOW-UP QUESTION  (suggested chips) [input][Ask]  │
│ [Download AI Screening Support Report (PDF)]  ▸ history   │
└───────────────────────────────────────────────────────────┘
```

### 3.2 Content rules

- Wording is **"model-predicted subtype"** (VI: "phân nhóm do mô hình dự đoán"), never "diagnosis"/"detected disease" (paper P9). Class display names come from the checkpoint task block: `class_display_names: {LUAD: {en: "Lung adenocarcinoma (LUAD)", vi: "Ung thư biểu mô tuyến phổi (LUAD)"}, LUSC: {en: "Lung squamous cell carcinoma (LUSC)", vi: "Ung thư biểu mô tế bào vảy phổi (LUSC)"}}`. The **VI terms are UNVERIFIED** and need review by a Vietnamese clinician/pathologist before use.
- **Fixed class list + scope statement** (always shown): "This model only distinguishes LUAD from LUSC on H&E diagnostic slides. It will output one of these two for any slide, including normal lung, other tumour types, metastases or non-lung tissue."
- **Confidence:** shown as a percentage with the label "model confidence". Tagged "uncalibrated" unless the checkpoint carries a calibration artifact (method, ECE on validation). A low/moderate/high band is shown **only** when calibrated, with thresholds from the model card. Never use the words severity, stage, risk or certainty.
- **Model card** (collapsible; from `GET /api/models/{model_id}/card`, written by `register_model.py` from `report.json`):

| Field | Example / source |
|-------|------------------|
| Model | `model_id`, version, created_at, weights SHA-256 (12-char prefix) |
| Architecture | "ConvNeXtV2 + Swin (frozen, ImageNet) → channel-attention fusion → gated ABMIL" or the resnet50 baseline, plus fusion variant from the ablation |
| Encoders | ids, "ImageNet-pretrained, not a pathology foundation model", licences |
| Training data | TCGA-LUAD/LUSC diagnostic (DX, FFPE) slides, GDC open access, data release, n slides / n patients per class, label source "GDC metadata" |
| Protocol | patient-grouped stratified k-fold CV + held-out patient-disjoint test (evaluated once, date) |
| Metrics | CV mean ± SD (accuracy, macro-F1, AUROC); test metrics with 95 % CI; or "Held-out test: not yet evaluated" |
| Honesty level | `TRAINED-ON-REAL` / `SYNTHETIC-TESTED` / `BLOCKED` badge with a one-line meaning |
| Limitations | single public cohort, no external validation, attention ≠ localisation, calibration status |
| Provenance | git commit, software versions, task config hash, split hash |

### 3.3 Screening API

`GET /api/inference/{inference_id}/screening?lang=en|vi` → `{prediction:{predicted_class, class_names, class_display_names, probabilities, calibrated, calibration}, scope_text, model_card_summary, honesty_level, synthetic, heatmap:{available, has_class_contribution}, safety_texts:{banner, confidence_note, scope_note}, stale}`.
`GET /api/assistant/status` → `{llm:{provider, model, state: ready|offline|model_missing|busy}, index:{state: ready|missing|empty|stale, index_version, doc_count}, safety:{filter_version}, languages:[en,vi]}`. The API checks Ollama with a GET on `/api/tags` (1 s timeout, 10 s cache) and reads the index manifest JSON. Neither loads a model into the API process.

### 3.4 Honest state matrix

| State | Screening output | Heatmap | AI Insight | Q&A | PDF |
|-------|------------------|---------|-----------|-----|-----|
| No slide / no patch data / no features | Hidden, pointer to AI Analysis tab | — | disabled | disabled | disabled |
| **No model** (`model_unavailable`) | "Model unavailable — training/checkpoint required." (the existing text, unchanged) | — | disabled "requires a model prediction" | disabled | disabled |
| Model present, no inference yet | "Run prediction in AI Analysis" | — | disabled | disabled | disabled |
| Inference stale (slide changed) | Hidden, "Result is stale — re-run prediction" | hidden | disabled | history read-only | disabled |
| **Synthetic model** | Hidden in normal runs (registry hides it; ADR-22). With `WSI_ALLOW_SYNTHETIC_MODELS=1` (tests only), red "SYNTHETIC TEST FIXTURE — outputs are meaningless" banner above everything | shown, watermarked | allowed only with the fake provider; every block labelled synthetic | same | "SYNTHETIC — TEST ONLY" diagonal watermark on every page |
| Real model, test not yet evaluated | shown; model card "Held-out test: not yet evaluated" | shown | enabled | enabled | enabled (states it) |
| **LLM offline / model not pulled** | shown (vision still works) | shown | "Language model unavailable (local service not reachable / model not installed)"; admin hint in `<details>`: `ollama pull …` | disabled with the same reason | allowed, Insight section says "not available" |
| **Evidence index missing / empty / stale** | shown | shown | "Evidence index not built — grounded insight unavailable". **No ungrounded fallback generation.** | disabled | allowed, Insight section says "not available" |
| Job queued behind GPU work | — | — | "Queued — waiting for the GPU" | input locked, "queued" | queued |
| Generation failed / timeout | — | — | error code + message, Retry | per-turn error, Retry | — |

---

## 4. (c) "AI Insight" rendering, citation chips and the evidence drawer

### 4.1 Structured answer contract (backend → UI; shared by Insight, Q&A turns and PDF)

```json
{
  "language": "vi",
  "outcome": "generated | repaired | fallback | refused",
  "blocks": [
    {"type": "paragraph", "segments": [{"text": "…"}, {"cite": [1, 3]}]},
    {"type": "bullets", "items": [[{"text": "…"}, {"cite": [2]}]]},
    {"type": "callout", "variant": "emergency | safety", "segments": [{"text": "…"}]}
  ],
  "evidence": [{
    "n": 1, "evidence_id": "ev_…", "source_id": "src_…", "title": "…", "publisher": "…",
    "year": 2024, "section": "…", "guideline_context": "…", "url": "https://…",
    "licence": "CC BY 4.0", "language": "en", "snippet": "verbatim chunk text",
    "doc_id": "…", "chunk_id": "…",
    "retrieval": {"rank": 2, "score": 0.81, "method": "dense | kg_expansion"},
    "kg_path": ["LUSC", "confirmatory_test", "IHC p40"]
  }],
  "safety": {"filter_version": "…", "rules_applied": [{"rule_id": "…", "action": "removed | replaced | appended", "message_key": "…"}], "fallback_reason": null},
  "grounding": {"sentences_total": 9, "sentences_cited": 8, "citation_validation": "passed"},
  "provenance": {"llm_provider": "ollama", "llm_model": "qwen2.5:7b-instruct", "llm_model_digest": "…", "prompt_template": "insight_v1", "embedding_model": "…", "index_version": "…", "generated_at": "…Z", "latency_ms": 41200, "tokens_out": 312}
}
```

- The backend converts the LLM's `[n]` markers into `cite` segments. It drops markers that reference no retrieved evidence (counted in `grounding`) and NFC-normalises all text.
- The UI renders `text` segments as React text nodes (auto-escaped) and `cite` as chips. It has no HTML/markdown renderer (U7), so XSS from model output is impossible by construction.
- `raw_output_text` is kept in the DB for audit/evaluation and is **never** returned by the API.

### 4.2 Citation chip

`<button class="cite-chip" aria-label="Evidence 2: <title>, <year> — opens evidence panel">[2]</button>`. Adjacent numbers merge (`[1][3]` → `[1, 3]`, each number focusable). Clicking or pressing Enter/Space opens the drawer scrolled to item n and highlights it. Chips referring to evidence missing from `evidence` cannot occur (the backend validates this); the component still renders them as plain text and logs a console warning.

### 4.3 Evidence drawer

A non-modal `<aside role="complementary" aria-label="Evidence">`. Focus moves to its heading on open; Esc closes it and returns focus to the invoking chip. Each item shows:

| Line | Content |
|------|---------|
| Header | `[n]` title — publisher, year |
| Context | section · guideline context · licence badge |
| Snippet | verbatim, `lang` attribute = source language (e.g. `lang="en"` inside a VI answer so screen readers switch voice); note "Evidence shown in original language" when it differs from the answer language |
| Source | URL as a link, `target="_blank" rel="noopener noreferrer"`. The backend allows only `https:` URLs from the source registry |
| Retrieval | rank, similarity score, method; KG path (breadcrumbs) when evidence arrived via KG expansion |
| IDs | `doc_id` / `chunk_id` (monospace, copyable) |

Fixture evidence (tests) carries `source_id: "FIXTURE"` and licence "test fixture — not medical guidance". The drawer shows it with a warning badge.

### 4.4 Insight generation UX

- Insight is **user-initiated** ("Generate AI Insight") so it never takes GPU time by surprise. It is cached by a deterministic `insight_id = hash(inference_id, language, prompt_template_version, llm_model_digest, index_version, safety_filter_version)`, so a cached insight shows instantly.
- Heading: EN "AI Insight — what typically happens next"; VI "Nhận định của AI — các bước thường diễn ra tiếp theo" (UNVERIFIED wording). The paper's "Treatment Plan" title is not used.
- Footer line: "Generated by <llm_model> from <n> evidence passages · <date> · Grounding 8/9 sentences cited".

---

## 5. (d) Follow-up Q&A

### 5.1 Transport options

| Option | Fits current architecture? | Safety gating | Complexity | Verdict |
|--------|----------------------------|---------------|-----------|---------|
| **Job + polling `GET /api/qa/{qa_id}`** (1 s, as AnalysisPanel does) | Yes. The job store/worker pattern is unchanged; the LLM job runs in the GPU lane (max 1) | Text returned only when validated | Lowest; reuses test infrastructure | **Adopt (v1)** |
| SSE `EventSource` on `GET /api/qa/{qa_id}/events` via `fastapi.sse.EventSourceResponse` | The API tails `llm_stream_events` rows written by the worker (asyncio + `to_thread(sqlite3)`) | Needs sentence-level filtering before emission, and the final validator may still replace the answer | Medium. EventSource is GET-only and limited to 6 connections per browser+domain on HTTP/1.1 ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/EventSource)); auto-reconnect with `Last-Event-ID` = seq | Later, behind `WSI_ASSISTANT_STREAM_SENTENCES`, only after the safety evaluation shows zero leaks from per-sentence filtering on the red-team set |
| `fetch` + `ReadableStream` on POST (NDJSON) | Same tailing | Same as SSE | No auto-reconnect; manual parsing | Reject |

Rationale: Ollama `/api/chat` streams NDJSON deltas ([Ollama docs](https://docs.ollama.com/api/chat)), but showing raw deltas would display text before the dosage/prescription filter and citation validator run, which contradicts the paper's post-generation governance. v1 streams **progress, not text**: `stage` ∈ {queued, waiting_gpu, loading_model, retrieving, generating, validating, completed, failed} and the live `tokens_out` count during `generating`. That is honest liveness without unvalidated content. Latency on the 4 GB GPU with partial offload is UNVERIFIED (the LLM area measures it). The UI never shows a percentage for generation.

### 5.2 Conversation model

- One **conversation per (inference_id, language)**. Because `inference_id` is deterministic, re-running the same prediction reopens the same history. A new model gives a new inference and an empty history.
- **Stateless answering (U9):** each turn gets only the prediction, confidence, freshly retrieved evidence and the question. The UI states this under the input: "Each question is answered independently from the screening result and evidence; earlier answers are not used."
- Limits: question ≤ 500 chars (live counter), ≤ 30 turns per conversation, one active turn at a time.

### 5.3 Suggested questions (keys served by `GET /api/assistant/suggested-questions?lang=`)

| key | EN (paper examples first) | VI (UNVERIFIED — needs native clinical review) |
|-----|---------------------------|---------------------------------------------|
| `next_steps` | What should I do right now? | Tôi nên làm gì ngay bây giờ? |
| `tests` | What tests or evaluations might the doctor recommend? | Bác sĩ có thể đề nghị những xét nghiệm hoặc đánh giá nào? |
| `subtype_meaning` | What is the difference between LUAD and LUSC? | LUAD và LUSC khác nhau như thế nào? |
| `heatmap_meaning` | What do the highlighted regions on the heatmap mean? | Các vùng được làm nổi bật trên bản đồ nhiệt có ý nghĩa gì? |
| `reliability` | How reliable is this screening result? | Kết quả sàng lọc này đáng tin cậy đến mức nào? |
| `specialist` | Which specialists should review this result? | Những chuyên gia nào nên xem xét kết quả này? |

The `key` is stored with the turn (`suggested_key`) so the evaluation area can benchmark fixed prompts.

### 5.4 Disabled / special states

| Condition | UI |
|-----------|----|
| No valid inference, synthetic model (prod), LLM offline, model missing, index missing | Input and chips disabled; one reason line from §3.4 |
| Turn in progress | Input locked; stage line in `aria-live="polite"`. No cancel in v1 (the job store has no cancel API); add one later |
| Empty / too long / turn limit | Ask disabled; counter or "conversation limit reached — start a new one" |
| **Outcome `repaired`** | Amber badge "Safety-edited" / "Đã được bộ lọc an toàn chỉnh sửa". Expander lists rule messages (e.g. "Removed a medication dosage statement", "Added the mandatory screening disclaimer"). **Removed text is never shown.** |
| **Outcome `fallback`** | Grey badge "Standard safety response". Text: "The generated answer did not pass validation (<reason>). A pre-written response is shown instead; it is not generated from evidence." No citation chips |
| **Outcome `refused`** (dosage, prescriptions, start/stop treatment) | Badge "Out of scope". Template with the "what typically happens next" framing and a clinician referral |
| Emergency symptoms detected (EN+VI patterns, owned by the safety area) | Red `callout variant="emergency"` placed **first** in the answer |

Badges always pair colour with text/icon (not colour alone). The same badges print in the PDF.

---

## 6. (e) PDF "AI Screening Support Report"

### 6.1 Options (versions/licences verified on PyPI/npm 2026-09-28)

| Option | Version · licence | Vietnamese | Layout effort | Runtime cost / deps | Verdict |
|--------|-------------------|-----------|---------------|---------------------|---------|
| **WeasyPrint** | 70.0 (2026-09-08) · BSD-3 · Python ≥ 3.10; deps pydyf, cffi, tinyhtml5, tinycss2, cssselect2, Pyphen, Pillow, fontTools ([PyPI](https://pypi.org/project/weasyprint/)) | Pango/HarfBuzz shaping; fonts embedded and **subset by default**; `@font-face` supported ([API ref](https://doc.courtbouillon.org/weasyprint/stable/api_reference.html)) | HTML + CSS Paged Media (`@page` margin boxes, page counters, running elements) with Jinja2 (already in venv) | Needs **Pango ≥ 1.44**: present, 1.52.1. Pure CPU, no browser. PDF/UA and PDF/A variants available but "not guaranteed valid" | **Adopt** |
| ReportLab | 5.0.1 (2026-08-20) · BSD · extras `shaping` (uharfbuzz), `accel` | TTF embedding with UTF-8 ([user guide ch. 3](https://docs.reportlab.com/reportlab/userguide/ch3_fonts/)); NFC Vietnamese works since all Vietnamese letters exist precomposed | Programmatic Platypus flowables: 2–3× more layout code, and the templates can't be shared with web previews | Pure Python, no system deps | Fallback if Pango is unavailable |
| fpdf2 | 2.8.8 · **LGPL-3.0-only** | Unicode TTF; optional shaping via uharfbuzz since 2.7.5 ([docs](https://py-pdf.github.io/fpdf2/TextShaping.html)) | Limited `write_html` | Light | Reject |
| Headless Chromium (Playwright `page.pdf`) | playwright (Python) 1.63.0 · Apache-2.0; only the Node package is installed, as a frontend dev dependency | Excellent | Reuses web print CSS; header/footer templates with `pageNumber`/`totalPages` ([docs](https://playwright.dev/python/docs/api/class-page#page-pdf)) | Adds a ~150 MB+ browser runtime to the backend and a few hundred MB RAM per render (UNVERIFIED) with ~4–5 GiB free; a runtime dependency on a dev tool | Reject |
| Client print CSS (`window.print`) | — | Browser-dependent | Low | None | Reject as the report (no server snapshot or hash, output varies by browser) |
| jsPDF (+ html2canvas) | jsPDF 4.2.1 · MIT; html2canvas 1.4.1 · MIT | Standard fonts lack Vietnamese, so a TTF must be embedded into its VFS | High | Rasterised text (not searchable/accessible) | Reject |

### 6.2 Where it runs

- **Worker, not the API process.** WeasyPrint layout is CPU-bound pure Python and would hold the GIL in the API process for seconds while tiles are served (Phase 3 tile p95 11.4 ms is the budget). New job type `report_pdf`, entrypoint `python -m wsi_ai.workers.report_worker --job-id …`, **torch-free**; it opens its own OpenSlide handle for the thumbnail (ADR-13).
- **Job lanes (recommended JobService change):** `gpu` lane (feature_extraction, inference, llm_generation; max 1) and `cpu` lane (report_pdf; max 1), so a report does not queue behind a 45 s LLM job. If the architecture area declines lanes, reports just queue.
- Packaging: new extra `wsi-ai[report]` = `weasyprint>=70,<71` (installed explicitly). Rendering code in `wsi_ai/reporting/` (templates `report.html.j2`, `report.css`). Heatmap/thumbnail rendering in `wsi_ai/visualization/` is shared with the API routes of §2.4.
- Extend the import-guard test: the API process must import neither `torch` nor `weasyprint`.
- Hardening: Jinja2 `autoescape=True`. A custom WeasyPrint URL fetcher allows only an internal scheme for the pre-rendered images and the vendored font directory, so there is no network or `file://` access. The exact v70 fetcher API is UNVERIFIED.

### 6.3 Fonts

- Vendor **Noto Sans** Regular/Bold/Italic/BoldItalic + **Noto Sans Mono** Regular static TTFs (SIL OFL 1.1, Vietnamese coverage, [notofonts](https://notofonts.github.io/latin-greek-cyrillic/)) in `src/ai/wsi_ai/reporting/fonts/` with `OFL.txt` and a `fonts.sha256` manifest. There is precedent in vendored OSD images (ADR-9). The worker fails loudly on a checksum mismatch, with no silent system-font fallback. System copies (`/usr/share/fonts/truetype/noto/NotoSans-*.ttf`, fonts-noto-core 20201225) are a dev convenience only.
- All text is NFC-normalised before templating. The same applies in the UI.

### 6.4 Contents (in order)

1. Header: "AI Screening Support Report" / VI "Báo cáo hỗ trợ sàng lọc bằng AI" (UNVERIFIED wording); badge "Screening support — not a diagnosis"; `report_id`, generated-at (UTC ISO + local), language.
2. Safety banner (the backend safety text, same as the UI banner).
3. Slide: opaque `slide_id`, slide version (short hash), dimensions, MPP, vendor; Original | Attention heatmap side by side (from `overview.jpg`, max 1600 px, JPEG q85) + legend + caption "association, not localisation"; concentration statistic.
4. Top-k patches: 8 tiles with rank and level-0 coordinates.
5. Screening output: model-predicted subtype, fixed class list + scope statement, model confidence per class (+ calibrated/uncalibrated).
6. Model card summary (§3.2 fields, compact) + honesty-level badge.
7. AI Insight — what typically happens next, with numbered citations [n] and outcome badges.
8. Follow-up questions: "User question / AI reply" pairs (paper Fig 9) with badges and citations. By default all turns; the user can untick turns.
9. References: numbered list — title, publisher, year, section, URL, licence, doc/chunk ID. The numbering is report-global (the backend renumbers across Insight and Q&A).
10. Provenance appendix: inference_id, feature_id, model_id + weights SHA prefix, encoder ids + weights SHA prefix, LLM provider/model/digest, prompt template versions, embedding model, index version, safety filter version, app git commit, `content_sha256` of `report.json`.
11. Closing safety statement (backend template).
- Footer on every page: "Page X of Y · report_id · Not for diagnostic use" (CSS `counter(page)` / `counter(pages)`).
- **Never included:** filesystem paths, host names, raw LLM output, slide file names (the display name is optional, default off).

### 6.5 API

| Method | Path | Notes |
|--------|------|-------|
| POST | `/api/inference/{inference_id}/reports` `{language, insight_id?, conversation_id?, qa_ids?}` | Snapshots content into `report.json` synchronously (cheap DB reads), then 202 + job; returns 200 if an identical `content_sha256` report exists |
| GET | `/api/reports/{report_id}` | status, stage, pages, size, `content_sha256`, `pdf_sha256` |
| GET | `/api/reports/{report_id}/pdf` | `application/pdf`, `Content-Disposition: attachment; filename="AI-Screening-Support-Report_<report_id>.pdf"` |
| GET | `/api/inference/{inference_id}/reports` · DELETE `/api/reports/{report_id}` | history, delete |

Files: `data/processed/<slide_id>/reports/<report_id>/{report.json, report.pdf}`, written atomically (reuse `atomic_publish_dir`). Budget to measure: ≤ 5 s wall for a 5-page report (UNVERIFIED).

---

## 7. (f) Persistence and history

`data/assistant/assistant.sqlite3` (env `WSI_ASSISTANT_DB`, WAL, busy timeout, short-lived connections — the same pattern as `job_store.py`). The worker writes, the API reads. The job store keeps only pointers (`result = {"insight_id": …}`).

```sql
CREATE TABLE insights (
  insight_id TEXT PRIMARY KEY,              -- ins_<16hex>, deterministic (§4.4)
  inference_id TEXT NOT NULL, slide_id TEXT NOT NULL,
  language TEXT NOT NULL CHECK (language IN ('en','vi')),
  status TEXT NOT NULL,                     -- queued|running|completed|failed
  job_id TEXT, stage TEXT, error_code TEXT, error_message TEXT,
  outcome TEXT,                             -- generated|repaired|fallback|refused
  answer_json TEXT, provenance_json TEXT,
  raw_output_text TEXT,                     -- audit only; never served
  synthetic INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, finished_at TEXT
);
CREATE TABLE conversations (
  conversation_id TEXT PRIMARY KEY,         -- conv_<16hex>, random
  inference_id TEXT NOT NULL, slide_id TEXT NOT NULL, language TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE (inference_id, language)
);
CREATE TABLE qa_turns (
  qa_id TEXT PRIMARY KEY,                   -- qa_<16hex>, random
  conversation_id TEXT NOT NULL REFERENCES conversations ON DELETE CASCADE,
  turn_index INTEGER NOT NULL,
  question_text TEXT NOT NULL, suggested_key TEXT,
  status TEXT NOT NULL, job_id TEXT, stage TEXT, tokens_out INTEGER,
  error_code TEXT, error_message TEXT,
  outcome TEXT, answer_json TEXT, provenance_json TEXT, raw_output_text TEXT,
  synthetic INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, finished_at TEXT,
  UNIQUE (conversation_id, turn_index)
);
CREATE TABLE reports (
  report_id TEXT PRIMARY KEY,               -- rep_<16hex> = hash(content_sha256)
  inference_id TEXT NOT NULL, slide_id TEXT NOT NULL, language TEXT NOT NULL,
  insight_id TEXT, conversation_id TEXT, qa_ids_json TEXT NOT NULL,
  content_sha256 TEXT NOT NULL, pdf_sha256 TEXT, pdf_bytes INTEGER, pages INTEGER,
  status TEXT NOT NULL, job_id TEXT, error_code TEXT, error_message TEXT,
  synthetic INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, finished_at TEXT
);
CREATE INDEX idx_insights_inf ON insights (inference_id, language);
CREATE INDEX idx_qa_conv ON qa_turns (conversation_id, turn_index);
CREATE INDEX idx_reports_inf ON reports (inference_id, created_at);
```

- ID patterns validated at the API (`^(ins|conv|qa|rep)_[0-9a-f]{16}$`), like `JOB_ID_PATTERN`.
- Retention: single-user local research app. Records are kept until the user deletes them (`DELETE /api/conversations/{id}` cascades turns; `DELETE /api/reports/{id}` removes the files). CLI `python -m app.maintenance prune --older-than 90d` is optional. Stale inferences keep their history read-only.
- Privacy: questions may contain patient information typed by the user. They are stored locally only, never written to worker logs (IDs and stage only), and never sent anywhere but the local LLM. UI note: "Questions are stored on this machine."
- Schema migrations: `PRAGMA user_version` + an idempotent migration list (no ORM in the project).

---

## 8. (g) i18n for UI strings (EN/VI)

| Option | Version · licence | Fit |
|--------|-------------------|-----|
| **In-house typed dictionaries** | — | ~200–300 strings, 2 languages, Vietnamese has no plural forms and English plurals are trivial. `vi.ts` is typed `satisfies Record<keyof typeof en, string>`, so a missing key fails `tsc`. Zero dependencies |
| i18next + react-i18next | 26.4.2 · MIT / 17.0.15 · MIT (peer i18next >= 26.2, TS ≥ 5) ([docs](https://www.i18next.com/overview/getting-started)) | Namespaces, lazy backends, plurals. Not needed for 2 bundled languages |

Adopt in-house:

- `src/i18n/{en.ts, vi.ts, I18nProvider.tsx, format.ts}`. `useT()` returns `t(key, vars)` with `{name}` interpolation. `format.ts` wraps `Intl.NumberFormat(locale, {style:"percent", maximumFractionDigits:1})` (vi-VN uses a decimal comma) and `Intl.DateTimeFormat`.
- One header toggle `EN | VI` sets the UI language and the default generation language. It is persisted in `localStorage` and updates `<html lang>`. Generated content keeps its own language. After switching, an existing EN insight stays EN with a "Generate in Tiếng Việt" action (a new cached record). Nothing is machine-translated on the fly.
- Safety-critical texts (banner, scope note, confidence note, emergency guidance, fallback templates, closing statement) come from `GET /api/assistant/safety-texts?lang=`. That is the same versioned source the safety filters and the PDF use, so the three cannot drift. The frontend dictionaries hold UI chrome only.
- Tests: key parity (runtime too), no empty values, all VI strings NFC, no untranslated EN left in `vi.ts` (allowlist for acronyms such as LUAD/LUSC/ABMIL). A native-speaker review of `vi.ts` and the safety texts is a phase exit criterion.

---

## 9. (h) Test strategy

### 9.1 Frontend unit/component (vitest 2.1.9, jsdom 24, @testing-library/react 15)

| Suite | Asserts |
|-------|---------|
| `heatmapLayer.test.ts` (pure) | grid↔level-0 mapping, visible sub-rect clamping at extreme zoom, cell lookup, overlap/stride cases |
| `ScreeningOutput.test.tsx` | Every row of the §3.4 matrix. "model confidence" label present. "diagnosis"/"severity" absent (EN and VI). No `%` rendered when there is no inference. Synthetic banner |
| `ModelCard.test.tsx` | "not yet evaluated" test state, honesty badge, SHA prefix only |
| `AnswerRenderer.test.tsx` | Segments → text + chips; malicious `<img onerror>` text renders literally; merged chips; `lang` attributes |
| `EvidenceDrawer.test.tsx` | Opens at item n, Esc returns focus to the chip, external link rel, fixture badge |
| `QAChat.test.tsx` | Disabled reasons, suggested chips fill the input, 500-char limit, polling to completion (fake timers), stage live region, repaired/fallback/refused/emergency rendering, removed text never shown |
| `ReportButton.test.tsx` | Disabled states, queued → ready → download link, error |
| `i18n.test.ts` | Parity, NFC, formatting (0.874 → "87,4 %" in vi) |
| `a11y.test.tsx` | `axe-core` 4.13.0 (MPL-2.0) `axe.run(container)` on each new component with `color-contrast` disabled (jsdom has no layout); contrast covered in E2E |

Canvas drawing is not exercised in jsdom (no canvas implementation). The logic sits in pure helpers, and `WSIViewer` tests assert that the helper was called with the expected source/destination rects, using a stub 2D context.

### 9.2 Backend (pytest)

- Fake LLM provider (`WSI_LLM_PROVIDER=fake`). Deterministic scenarios: `normal`, `dosage` (→ repaired), `bad_citation` (→ fallback), `timeout`, `offline`, `model_missing`, `emergency`, plus a VI variant of each.
- Fixture retriever (`WSI_RETRIEVER=fixture`). A 5–10 chunk JSONL with provenance `FIXTURE`, so no embedding model or Qdrant is needed in tests.
- Heatmap renderer: PNG size == cols×rows, alpha 0 on empty cells, rank-1 cell colour == LUT[255], contribution sums to the logit (tolerance 1e-4).
- Thumbnail endpoint: correct `read_patch` pixels for a manifest row after an API restart (regression for F4).
- Report worker: PDF produced. `pdftotext` output contains the safety banner, closing statement, report_id, and a Vietnamese probe "Ung thư biểu mô tế bào vảy — ệ ở ữ ỹ Đ" round-trips. `pdffonts` shows only embedded NotoSans subsets. A regex finds no absolute paths (`/(home|media|mnt|tmp|usr)/`, `data/processed`). The synthetic watermark is present when synthetic. Tests skip with a reason if the poppler tools are missing; pypdf 6.19.0 (BSD-3) is the dev-only fallback.
- Import guard: API process imports neither torch nor weasyprint.
- API: ID pattern validation, 409 stale, 404 unknown IDs, no `raw_output_text` in any response (schema test).

### 9.3 Playwright E2E (@playwright/test 1.63.0, Chromium)

- `globalSetup` additions: `WSI_ALLOW_SYNTHETIC_MODELS=1`, `WSI_LLM_PROVIDER=fake`, `WSI_RETRIEVER=fixture`, `WSI_ASSISTANT_DB=<tmp>`. The seeding script `src/backend/scripts/seed_e2e_fixture.py` writes a synthetic manifest, a `synthetic_test_fixture` checkpoint, and a precomputed `result.json` + `attention.h5` with a planted attention peak at known level-0 coordinates. No GPU or encoder weights are needed. Everything is labelled synthetic.
- Specs: (1) the existing no-model honest state stays green (separate project without seeding). (2) The Screening tab shows the synthetic banner, class list and "model confidence". (3) Heatmap on: after `fitBounds` to the planted peak, `getImageData` on `wsi-overlay` at its centre has α > 0; the opacity slider changes α; the gallery "Show in viewer" pans there. (4) Generate Insight → chips → drawer with FIXTURE provenance. (5) Suggested question → answer; dosage question → "Safety-edited" badge. (6) VI toggle → VI chrome, answer lang=vi, evidence lang=en. (7) Offline and index-missing scenarios → disabled with reasons. (8) PDF: `page.waitForEvent("download")`, then the saved file is checked with the backend venv's `pdftotext` helper.
- Accessibility: `@axe-core/playwright` 4.13.0 (MPL-2.0) `new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).exclude(".openseadragon-canvas")` on the Screening tab, drawer open and chat states, expecting zero violations ([Playwright a11y guide](https://playwright.dev/docs/accessibility-testing)). Automated checks catch only part of the issues, so do a manual keyboard-only pass (Tab order, Esc, chip activation) as UAT.
- The SSE spec is added only when the SSE flag lands. It must verify that `vite preview`'s proxy does not buffer the stream (UNVERIFIED).

---

## 10. Risks

| Risk | Mitigation |
|------|------------|
| Users read the attention heatmap as tumour localisation | Caption on the heatmap, gallery and PDF; least-attended row; concentration statistic; no "tumour" wording |
| Model confidence read as severity or probability of cancer | Fixed wording, "uncalibrated" tag, scope statement, bands only when calibrated |
| Unvalidated LLM text shown during streaming | v1 streams progress only; the SSE flag is gated on a safety-evaluation result |
| VI medical terminology or safety texts wrong | Native clinical review is an exit criterion; terms centralised in backend safety texts + task config |
| WeasyPrint system dependency (Pango) on another OS | ReportLab 5.0.1 fallback documented; renderer behind a `ReportRenderer` interface |
| GPU contention (LLM vs feature extraction) makes Q&A slow | Honest waiting_gpu/loading_model stages; job lanes; the LLM area owns the arbitration policy |
| Canvas accuracy at extreme zoom | Sub-rect drawImage; E2E pixel test at max zoom |
| Right column too crowded | Tabs + resizable column; drawer over the viewer |

---

## 11. Unverified items

- Heatmap PNG and cells-JSON sizes and gzip ratio at 30k patches; API render time.
- WeasyPrint wall time and RSS for a 5-page report on this machine; exact v70 URL-fetcher API.
- Chromium page.pdf memory (only relevant if the decision is revisited).
- Qwen2.5-7B tokens/s with partial offload on the RTX 3050 (LLM area), which sets the Q&A latency UX.
- Vietnamese wording of class names, report title, headings, suggested questions and safety texts.
- CVD safety of the chosen diverging palette (colorbrewer2.org not fetched).
- Whether vite preview's proxy buffers SSE (only if SSE is enabled).

---

## Recommendations for the roadmap

| Phase (suggested) | What it should do for REPORT-UI | Exit criteria |
|-------------------|---------------------------------|---------------|
| Vision phase (AGDPF/ABMIL training + inference) | Worker writes `class_contribution [N,C]` to attention.h5 (pipeline version bump). `register_model.py` emits `model_card.json` (§3.2) from report.json, incl. `class_display_names` (EN/VI) and calibration info if present | Contribution sums to logits in a test; model card served by GET /api/models/{id}/card |
| UI-1: Heatmap & Screening Output (can start on synthetic fixtures before real training) | `wsi_ai/visualization/heatmap.py` (grid, LUT, PNG, overview composite). Endpoints §2.4 + /screening. Manifest-backed patch thumbnail (fixes F4). WSIViewer heatmap/highlight/focus props + culling/DPR fixes (F3). Right-column tabs. ScreeningOutput, ModelCard, HeatmapControls, TopPatchGallery. i18n scaffolding before any new strings. Safety-texts endpoint (static v0 texts) | §3.4 vision rows pass in vitest + E2E; pan/zoom p95 < 16 ms with a 30k-patch synthetic heatmap; tile p95 unchanged; axe clean |
| Assistant backend phases (KB/RAG/LLM/safety — other areas) | Must deliver: the §4.1 structured answer contract, GET /api/assistant/status, the fake provider + fixture retriever, job stages {waiting_gpu, loading_model, retrieving, generating, validating} with tokens_out progress, backend-owned bilingual safety texts + suggested-question keys | Contract JSON-schema test shared by backend and frontend (`answer.schema.json`) |
| UI-2: AI Insight + Evidence + Q&A | assistant.sqlite3 schema + migrations (§7). Insight/conversation/QA endpoints. AnswerRenderer, CitationChip, EvidenceDrawer, QAChat with polling, suggested questions, badges for repaired/fallback/refused/emergency. Disabled-state matrix. Delete endpoints | Vitest + E2E specs 4–7 green with the fake provider; no raw output in any API response; native VI review of UI strings |
| UI-3: PDF report | `wsi_ai/reporting/` (Jinja2 + WeasyPrint 70, vendored Noto Sans with sha256), report_worker job, optional cpu job lane, report endpoints + history UI, synthetic watermark, provenance appendix, url-fetcher lockdown, import guard for weasyprint | PDF tests (§9.2) + E2E download spec green; ≤ 5 s render measured and recorded; pdffonts shows embedded subsets only |
| Evaluation phase | Uses stored suggested_key turns and raw_output_text for grounding/safety metrics; decides whether per-sentence streaming is safe | Red-team leak rate reported; SSE flag decision recorded as an ADR |
| UI-4 (optional): SSE streaming | fastapi.sse.EventSourceResponse tailing llm_stream_events, Last-Event-ID resume, a "draft — checking" style, swap-to-final notice when the validator replaces text | Only if the evaluation phase shows zero prohibited-content leaks from sentence-level filtering |
| Docs | New ADRs: U1 (heatmap rendering), U8 (no unvalidated streaming), U10 (WeasyPrint in worker), U11 (assistant DB), U12 (backend-owned safety texts). Update the ARCHITECTURE API table and DEV_GUIDE (`pip install -e "../ai[ml,report,dev]"`) | Docs match code |
