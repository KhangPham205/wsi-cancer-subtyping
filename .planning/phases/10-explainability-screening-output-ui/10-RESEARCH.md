# Phase 10: Explainability & screening output UI - Research

**Researched:** 2026-10-17
**Domain:** torch-free heatmap rendering + FastAPI read endpoints + OpenSeadragon canvas overlay + React/TypeScript Screening UI + in-house EN/VI i18n + Playwright/vitest verification
**Confidence:** HIGH for in-repo facts and contracts (every discrete value below was read from the file this session); MEDIUM for performance outcomes (one proxy measurement, not the D-53 instrument); LOW only where tagged `[ASSUMED]`.

<user_constraints>
## User Constraints (from CONTEXT.md)

`10-CONTEXT.md` is the authority and is not re-typed here: its `<decisions>` block is ~630 lines (D-01..D-58) and a second copy would drift. The planner MUST read `<decisions>`, `<plan_breakdown>`, `<exit_checklist>` and `<user_actions>` of `10-CONTEXT.md` directly. The digest below is **not verbatim**; the two sections after it are verbatim.

### Locked Decisions (digest, one line per decision)
- **A. Scope/honesty:** D-01 honesty labels (`honesty_level` on every output; tile-latency entries labelled per entry); D-02 no artifact-format changes (never edit `INFERENCE_PIPELINE_VERSION`, the `result.json` writer or the `attention.h5` writer; read v1.1 datasets only when present); D-03 superseded proposals (no `overlay.png`/`top-patches`/OSD `addOverlay <img>` heatmap; canvas `drawImage` wins).
- **B. Heatmap library:** D-04 `wsi_ai/visualization/{__init__,colormaps,heatmap}.py`, imports limited to stdlib/numpy/h5py/Pillow/cv2(LUT only), never torch/timm/scipy, `HEATMAP_RENDERER_VERSION = "heatmap-1.0.0"`; D-05 frozen dataclasses `HeatmapGrid`/`AttentionData`, `HeatmapError(.reason)`; D-06 pure functions (`load_attention`, `grid_from_manifest`, `check_alignment`, `cell_indices`, `normalize`, `descending_rank`, `concentration`, `layer_values`, `top_pct_mask`, `render_rgba`, `encode_png`, `top_k`/`bottom_k`, `legend`, `compose_overview`) and the single-`attention.h5`-reader rule; D-07 viridis from OpenCV, PuOr-11 stops, never jet/rainbow, contribution layers always symmetric-linear.
- **C. Backend:** D-08 `AnalysisService.require_fresh_inference` (order: id regex, slide lookup, load result, provenance-first synthetic hiding, `registry.resolve`, version compare -> 409, `extraction_id` regex); D-09 five new `WsiError` classes; D-10 `ExplainabilityService`/`ScreeningService`/`ByteLRU`, only 10-01 edits `main.py`/`deps.py`/`config.py`; D-11 nine routes; D-12 ETags (`hm1-`, `sc1-`, `mc1-`), 304 only after the fresh check, per-route gzip for `cells`, no global `GZipMiddleware`; D-13/D-14 `attention-summary/1`, `attention-cells/1`; D-15 overview via `read_thumbnail` under lease+lock; D-16 manifest-backed patch image; D-17 `WSI_EXPLAIN_CACHE_BYTES = 67_108_864` (user adds to `.env.example`); D-18 extended import guard in 10-01.
- **D. Screening/card:** D-19 consume (never create) `model_card.py`, `model_confidence`, `format_confidence_percent` + fixture; D-20 `model-card-view/1` projection and lookup rules; D-21 `screening/1`; D-22 confidence rules (only `model_confidence()` decides calibrated-ness; no bands in v1); D-23 scope text and class names from backend safety texts (card statement only inside ModelCard).
- **E. Viewer:** D-24 optional props with required `caption`; D-25 `drawRef` + `update-viewport` + `current = true`; D-26 keyed DOM overlays, no `clearOverlays` in production sources; D-27 ResizeObserver + DPR canvas sizing; D-28 draw order, sub-rect `drawImage`, HUD caption, synthetic badge; D-29 culling, `MAX_RENDER = 4000` + dense hint; D-30 rAF-throttled hover tooltip; D-31 focus/highlights; D-32 pure `heatmapLayer.ts`.
- **F. Right column:** D-33 WAI-ARIA tabs, all panels mounted, 380 px resizable column; D-34 `onSelectionChange`; D-35 ScreeningTab composition order; D-36 honest state matrix with precedence; D-37 content rules and two-scope forbidden-term tests; D-38 ModelCard; D-39 HeatmapControls (default OFF); D-40 gallery + overview thumbs.
- **G. i18n/safety texts:** D-41 `src/frontend/src/i18n/*`, flat dotted keys; D-42 migrate existing chrome with byte-identical EN; D-43 `formatPercent` with `toFixed(digits+2)` pre-quantisation, tested against the shared fixture; D-44 VI `UNVERIFIED` markers; D-45 safety texts v0 (12 keys) + loader created in 10-01; D-46 `GET /api/assistant/safety-texts`.
- **H. Attention checks:** D-47 split-agnostic library, no lock import; D-48 CLI is `--split dev` only, `--split test` exits 4 with no grant, no `--new-test-access`/`--reason` flags; D-49 `attention-checks/1` output.
- **I. Fixtures/perf:** D-50 `write_synthetic_inference`; D-51 `seed_e2e_fixture.py`; D-52 two-backend Playwright harness with `clean`/`seeded` projects; D-53 `frame_main_ms` gate (< 16 ms p95, DPR 1 and 2, heatmap-off baseline, "NOT MET, environment-limited" label); D-54 tile-latency gate (ratio <= 1.10 same-run, +/-20 % comparability, role-label JSON).
- **J. Real/docs:** D-55 real verification on a registered `trained_on_labeled_data` model and a development-split inference; D-56 docs + three ADRs; D-57 About data from `TCGA_ACKNOWLEDGEMENT`/`GDC_CITATION`; D-58 test isolation, privacy scanning, CLI path rules.

### Claude's Discretion (verbatim from CONTEXT.md)
- CSS details (`src/frontend/src/styles/screening.css`), badge colours from the existing tokens (`global.css:2-14`), outline styling and the tooltip offset.
- Internal module split of the backend services, as long as the routes, schemas and error codes stay exactly as above.
- The LRU eviction policy details and the thumbnail cache size inside the `WSI_EXPLAIN_CACHE_BYTES` budget.
- Whether `synthetic_fixture` also replaces the `build_manifest` test helper.
- The exact VI draft wording (always marked UNVERIFIED), and extra i18n keys beyond those required.
- Whether the viewer tooltip also shows `patch_id`.
- How `page.route` holds a response for the `loading` row (a deferred promise or a timed delay), as long as the assertion happens while the request is held.

### Deferred Ideas (OUT OF SCOPE) (verbatim from CONTEXT.md)
- AI Insight, evidence drawer, Q&A, the PDF report (which reuses `compose_overview`, the endpoints and `heatmap_caption`), axe WCAG scans, VI sign-off (UI-05): **Phase 15**.
- `/api/assistant/status`, the safety-texts v1 source switch, `assistant.status.*` keys: **Phase 14**. Safety texts v1 content: **Phase 13**.
- Attention randomisation, deletion and stability on the held-out test (through the D-47 library under Phase 16's own frozen subject and access count; never this CLI, R-49), the channel-gate/branch-weight summary for V4, and model-card test metrics: **Phase 16**.
- Confidence bands (they need card-defined thresholds from a calibration analysis): **Phase 16 / v2**.
- **v2:** SSE streaming; an OSD 5/6 upgrade (WebGL drawer; re-verify ADR-7 alignment and the D-53 frame hook); heatmap DZI tiles (rejected, REPORT-UI §2.1); a drag-handle column resizer beyond CSS `resize`; pathology foundation encoders.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| XAI-01 | torch-free `wsi_ai.visualization.heatmap` + `attention/summary`, `heatmap.png`, `attention/cells`, `overview.jpg`, ETags, 409 `stale_inference` | Real-slide grid/alignment verified (186x172, stride 507, aligned); viridis endpoints verified; PNG/cells sizes measured; Phase 9 reader-ordering rule; freshness-order pitfalls; ETag pattern from `tiles.py` |
| XAI-02 | manifest-backed patch thumbnail endpoint that survives restart | `load_patch_manifest`/`patch_record`/`read_config`/`read_patch` exist (anchors drifted, see Drift Register); thumbnail/patch reads queue behind `entry.lock` |
| XAI-03 | viewer heatmap layer: opacity, top-% threshold, hover, keyed overlays, culling, DPR; 30k-patch p95 < 16 ms; tile p95 unchanged | OSD 4.1.1 event order read; defect anchors still match; empirical heatmap-off baseline (DPR 1 vs DPR 2) shows criterion 2 is at risk at DPR 2; harness gaps (`@types/node`, jsdom) |
| XAI-04 | Screening tab: predicted subtype, class list, scope, confidence "not severity", card, banner, honest state matrix, gallery with least-attended row | Real V0 card/result shapes read; projection pitfalls (`vi_review` sibling key, `n_slides` null, top-level `held_out_test`); forbidden-term gaps on the real card; existing AnalysisPanel overlap |
| XAI-05 | in-house typed EN/VI i18n, `Intl` formatting, `<html lang>`, backend safety texts v0 | `formatPercent` pre-quantisation verified against all 13 shared-fixture rows in EN and VI on Node 24.18; fixture import without `@types/node`; PyYAML is a core dependency; v0 text vs forbidden-regex scan |
| XAI-06 | attention sanity checks: randomisation (Spearman), deletion vs random, fold stability; CLI dev-only | `cluster_bootstrap` signature, `run_manifest`, `paths`, `GpuLease` verified; label CSV `split` vocabulary is `train/val/test` (no `dev`); `ABMIL` module names verified |
</phase_requirements>

## Summary

Phase 10 is a pure consumer phase: it adds read-only endpoints, one torch-free rendering library, a canvas layer and a tabbed Screening UI on top of artifacts Phases 3-8 already write. The upstream surface it needs is **almost entirely present today**: `wsi_ai.privacy`, the Phase 6 acknowledgement constants, `model_card.py`, `model_confidence`, `format_confidence_percent` with the shared fixture, the Phase 5 stats/run-manifest/GPU-lease/paths modules, the Phase 3 viewer with its measured baseline, and, unusually for a Phase 10 plan, **a registered real V0 model with one completed real inference** (19,462 patches, a 186x172 aligned grid). The only genuinely missing pieces are things Phase 10 itself creates (`wsi_ai.visualization`, `wsi_ai.generation`) and the Phase 9 `attention.h5` v1.1 reader (planned only).

CONTEXT.md is consistent with the reconciled review findings (XR-11/15/17/18 wording matches ROADMAP, REQUIREMENTS and SUMMARY R-44/R-49/R-47; no remaining disagreement found). What it does **not** know, because it was written before Phases 7-8 landed, is listed in "Key Findings" below. The most plan-relevant: `tsc` breaks on any `node:fs`/`process` use in `src/` (no `@types/node`), the label CSV has no `dev` split value, the real V0 card differs from D-20's assumed shape in several places, `test_benchmark_json_hygiene.py` will reject an unregistered benchmark `schema`, and a heatmap-off proxy measurement already exceeds 16 ms at DPR 2 on this machine, so success criterion 2 will probably close as "NOT MET, environment-limited" at DPR 2 regardless of how good the heatmap code is.

**Primary recommendation:** Execute CONTEXT.md as written, with the 14 corrections in "Key Findings" folded into the plans: fixture import by relative JSON path (not `node:fs`), `loadEnv` in `vite.config.ts` (not `process.env`), `dev` = patient split in `{train, val}` and fail-closed otherwise, a Phase-7-shaped test card copied from the real V0 card strings, register the new benchmark schemas in the hygiene test, add jsdom shims to `src/test/setup.ts`, and get the user's decision on the DPR 2 gate before 10-03 task 5 rather than after.

## Key Findings That Change Planning (read first)

Each item is a delta against CONTEXT.md or its assumptions. IDs are used as cross-references below.

**F1. `@types/node` is not installed, so `tsc --noEmit` (part of `npm run build`) rejects `node:fs` and `process`.** [VERIFIED: ran `tsc --noEmit -p` on a scratch copy of the project `tsconfig.json` with `src/a.ts`; output: `error TS2307: Cannot find module 'node:fs'` and `error TS2591: Cannot find name 'process'`]. `npm ls @types/node` prints `(empty)` and `src/frontend/node_modules/@types` has no `node` directory [VERIFIED: ls]. Two CONTEXT decisions collide with this:
- D-43 says `i18n.test.tsx` reads the shared fixture "with `node:fs`". `i18n.test.tsx` lives under `src/`, which `tsconfig.json` includes, so the build would fail. **Use a relative JSON import instead** (`import cases from "../../../ai/tests/fixtures/confidence_format_cases.json"`). [VERIFIED: with `resolveJsonModule: true` (already set) the import type-checks cleanly, and a vitest 2.1.9 run in a scratch project loaded the outside-root JSON and passed all fixture rows]. This still satisfies "never copied into `src/frontend`" and "a missing file fails the test instead of skipping it" (an unresolved import is a hard failure). The user said no new npm packages, so adding `@types/node` is not an option.
- D-52 says `vite.config.ts:13,22` become `process.env.WSI_API_PROXY_TARGET ?? ...`. `vite.config.ts` is in the tsconfig `include`, so `process` fails the same way. **Use `loadEnv` imported from `vite`** (it is not re-exported by `vitest/config`): `export default defineConfig(({ mode }) => { const env = loadEnv(mode, ".", "WSI_"); const target = env.WSI_API_PROXY_TARGET ?? "http://localhost:8000"; ... })`. [VERIFIED: a scratch config of this form passes `tsc --noEmit` under the project tsconfig and resolves the proxy target from the environment; also: Vite 5.4.21 `loadEnv` copies `process.env` keys that start with the given prefixes (`const processEnv = { ...process.env }` ... `prefixes.some((prefix) => key.startsWith(prefix))`, `node_modules/vite/dist/node/chunks/dep-BK3b2jBa.js:34896-34925`)]. Files under `tests/browser/` already use `node:*` imports but are outside the tsconfig `include`, so they are fine.

**F2. The label CSV has no `dev` split.** `VALID_SPLITS = ("train", "val", "test")` [VERIFIED: `src/ai/wsi_ai/tasks/labels.py:41`], and the loader accepts a blank split (`split is not None and split not in VALID_SPLITS` is the only check, `labels.py:214`). D-48 and D-55 speak of `split == "dev"` as if it were a column value. Define **dev := patient split in `{"train", "val"}`** and make the CLI **fail closed**: any other value, including blank or a slide absent from the CSV, exits 4 (not 2) before a bag is opened. Test it (`test_cli_refuses_test_split_without_grant` case (c) plus a blank-split case). The `--split` flag keeps the literal `dev` (CONTEXT) but its meaning is "not test".

**F3. The real V0 model card differs from D-20/D-21 in five places the projection must tolerate.** Read from `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/model_card.json` this session:
1. `task.class_display_names` is `{'LUAD': {'en': 'Lung adenocarcinoma (LUAD)', 'vi': '...'}, 'LUSC': {...}, 'vi_review': 'UNVERIFIED'}`. The class dict has a **string-valued sibling key `vi_review`**. The projection and D-23's `class_display_names[cls][lang]` lookup must iterate `class_names` (not `.items()`), and must treat `vi_review` as the source of `class_display_unverified`, not as a class. (D-23 currently keys unverified-ness off `vi_status == "UNVERIFIED"`; the card has both `task.vi_status` and this inner `vi_review`.)
2. `held_out_test` is a **top-level** card key: `{'status': 'not_yet_evaluated', 'text': 'Held-out test: not yet evaluated', 'test_access_count': 0}`. D-20's `metrics{cv, held_out_test{...}}` is the *view* shape, so the projection reads `card["held_out_test"]` and `card["metrics"]["cv"]`. The existing `_card_public_fields` already reads `section("held_out_test")` at top level [VERIFIED: `src/backend/app/services/analysis_service.py`, `_card_public_fields`].
3. `confidence_bands` is a **top-level** card key (`None` in V0; `build_model_card` writes `"confidence_bands": None`) [VERIFIED: model_card.py `build_model_card`]. D-22 says bands come from `calibration.confidence_bands`. Pick one location and read both defensively (top-level first, `calibration.confidence_bands` second); keep `band = null` otherwise.
4. `training_data.n_patients` is a dict `{'LUAD': 75, 'LUSC': 75}` and `training_data.n_slides` is `None`, `n_institutions` is `28`. The view type must allow `dict | int | None` and the UI must render "n/a" for null, never 0.
5. `cv_estimate` is the CV summary (`mean 0.7393518518518517`, `ci95 [0.6236093907542966, 0.8550943129494069]`, `label 'model-selection estimate'`), separate from `metrics.cv`. D-21's `cv_roc_auc{mean, ci95, label}` maps from `cv_estimate`.

Also: `calibration.qualification` is a generated sentence stating the cross-fitted Brier went from 0.214 to 0.218 (calibration did not improve Brier) and that the temperature is applied to a different refit model. The ModelCard must render `calibration.qualification` (and `note`/`transfer_note` when present) verbatim next to the calibrated tag; otherwise "calibrated" oversells.

**F4. The forbidden-term check will fire on the real card, and D-37's v0 `allowed_data_terms` does not cover it.** I ran the D-37 EN regex over the real card [VERIFIED: scan of `model_card.json`]: hits in `task.task_name` ("TCGA diagnostic FFPE H&E WSIs" - not matched by the D-37 pattern `\bdiagnostic(\s*\([^)]*\))?\s+slides?\b` because of "FFPE H&E WSIs"), `training_data.label_source` ("diagnoses", "diagnosis", "diagnosis_is_primary_disease" - GDC field names), `training_data.attribution` and `limitations[1]` ("diagnostic ... slides", covered), `task.scope_statement.en` ("diagnostic slides", covered). Note the EN regex's `diagnos\w*` also matches "diagnostic". Against the 12 v0 authored texts only three need `allowed_negations` fragments: `banner` ("diagnosis"), `confidence_label` ("severity", "stage"), `confidence_note` ("severity", "stage", "risk") [VERIFIED: ran the D-37 regex over the CONTEXT text]. Plan consequences: (a) the vitest fixture card must copy the real `task_name` and `label_source` strings so the test reflects reality; (b) either extend `allowed_data_terms.en` (`\bdiagnoses\b`, `\bdiagnosis_is_primary_disease\b`, `\bdiagnostic\s+FFPE\b`) or render `label_source` inside an explicitly `lang="en"` `<details data-testid="modelcard-label-source">` that the rendered-tab check excludes by test id; recommend the `<details>` + allowlist-by-pattern so the rule stays global. D-55 does not run the forbidden check on the real card, so this is a latent test-vs-reality gap, not a current failure.

**F5. `experiments/tests/test_benchmark_json_hygiene.py` scans every `experiments/benchmarks/*.json` and rejects an unregistered `schema`.** [VERIFIED: file read.] If `heatmap_overhead.json` or `heatmap_frame_time.json` has a top-level `schema` key that is not `spike-result/1.0`, `estimates-ledger/1.0` or in `MEASUREMENT_SCHEMAS`, the suite fails with "unknown schema". Files without a `schema` key skip the envelope check but still run `spikelib.sanitize(..., forbid_internal_ids=True)`, which also rejects paths, URLs, host names and user names (so the hardware snapshot must hold CPU/GPU model and RAM only, no hostname, no Playwright browser path). 10-03 must either omit `schema` or add `heatmap-overhead/1.0` and `heatmap-frame-time/1.0` to `MEASUREMENT_SCHEMAS` (a test-file edit absent from CONTEXT's 10-03 file list; recommend registering, as Phase 8 did).

**F6. Success criterion 2 is probably not attainable at DPR 2 on this machine; decide before building.** Proxy measurement (see "Success Criterion 2: empirical baseline"): with **no heatmap code at all**, wrapped `requestAnimationFrame` callback duration in headless Chromium at DPR 2 had p95 25.0 ms and 29.6 ms (two runs), max 45-49 ms; at DPR 1 p95 2.1 ms both runs. D-53 already says a heatmap-off p95 >= 16 ms means "NOT MET, environment-limited"; this finding says that outcome is likely for the DPR 2 half of the gate. Surface it to the user at plan time (D-53 forbids silently re-scoping the criterion) and have 10-02 record the heatmap-off baseline **before** the layer exists.

**F7. A real V0 inference already exists, and it is in-sample.** `data/processed/slide_00e926eeeac0623b/inference/inf_c76f1579b7631355/` holds `result.json` and `attention.h5` for model `tcga_nsclc_v0_abmil_resnet50trunc_v1`, `model_provenance: trained_on_labeled_data`, `pipeline_version: 1.0.0`, calibrated (`temperature 1.2048365282436644`; raw LUAD 0.883, calibrated 0.843) [VERIFIED: read]. Its manifest: `original_dimensions 101591x88406`, `footprint 507x507`, `stride {x: 507, y: 507}`, 19,462 patches, `output 256x256`, `target_mpp 0.5`. Grid derived from the real arrays: origin (4056, 1014), 186 cols x 172 rows = 31,992 cells, every `(x - origin) % 507 == 0`, so `grid_from_manifest` will not raise `grid_misaligned`. Attention: sum 1.0, max 0.00775 (151x uniform), effective patches 3,322 (17 % of N), top-10 % mass 0.325, so `near_uniform` is false. Phase 7's real test states the D-04 slide is **in-sample for the refit** (its docstring), so a confident prediction there is plumbing evidence only; Phase 10's UAT and `test_phase10_real_heatmap.py` must say "alignment/plumbing verification, not model evidence". Whether `slide_00e926...` is the D-04 slide must be checked against the label CSV in memory at execution (R-27); do not print TCGA names.

**F8. The existing AnalysisPanel formats confidence on the backend in EN only, so D-42's VI migration has an inconsistency to resolve.** `_display_percents` calls `format_confidence_percent(value, "en")` [VERIFIED: `analysis_service.py`], and `ProbabilityList` renders those strings verbatim with the comment "Phase 7 adds no TypeScript formatter (D-37)". Under VI the AnalysisPanel would show `87.4%` while the Screening tab (via `formatPercent`) shows `87,4%`. Decide in 10-03 task 1 whether the AnalysisPanel switches to `formatPercent(numeric, lang)` (R-44 now provides the TS twin; keep the backend display fields for compatibility and for Phase 13/15) or keeps EN with a documented exception. Related non-percent gaps D-42 will meet: `ProcessingPanel.tsx:332` renders a tissue fraction with `toFixed(1)%`, `MetadataPanel.tsx:21-22` uses `toLocaleString()` (browser locale, not UI language), several `toFixed` numerics. D-43's grep (`style: "percent"`) will not catch these.

**F9. jsdom 24.1.3 lacks the browser APIs D-27/D-39/D-40 use.** [VERIFIED: vitest probe in a scratch project: `ResizeObserver`, `IntersectionObserver`, `HTMLImageElement.prototype.decode`, `createImageBitmap` and `matchMedia` are all `undefined`; `canvas.getContext("2d")` returns `null` and logs "Not implemented: HTMLCanvasElement.prototype.getContext"; `localStorage` and `requestAnimationFrame` exist; `Intl` vi-VN gives `87,4%`.] `src/test/setup.ts` currently holds one line (`import "@testing-library/jest-dom/vitest"`) and is not in CONTEXT's file list. Add shims there (no-op `ResizeObserver`, a recording canvas-context stub, `Image.prototype.decode`), and make production code feature-detect (`typeof img.decode === "function" ? img.decode() : onload`) as D-27 already does for ResizeObserver. `@testing-library/user-event` is **not** installed (devDependencies read), so keyboard and hover tests use `fireEvent`.

**F10. Phase 9 plan IDs differ from CONTEXT, and the reader signatures do not match.** CONTEXT D-06 refers to Phase 9's reader as `load_attention_arrays` "(09-02)". The Phase 9 plan that creates it is **09-06** (`.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-06-PLAN.md:27,108`; the ROADMAP consumer map at `ROADMAP.md:489` renumbered it), and its signature is `load_attention_arrays(processed_dir, slide_id, inference_id, datasets=None) -> dict | None`, whereas D-06's `load_attention(path)` takes a path. Both phases state "one reader, never two" and handle either landing order (09-CONTEXT D-17), but a wrapper around the 09-06 reader cannot be built from a bare path. Today the reader is MISSING (`grep h5py.File` shows only `feature_store.py`, `patch_manifest.py`, `pipeline.py`), so 10-01 will most likely be the first to land: then `load_attention` is the reader (exposing an `(processed_dir, slide_id, inference_id)`-shaped entry point alongside `(path)`), and 09-06 extends it. Plan 10-01 to give `load_attention` a thin id-based wrapper so 09-06 can reuse it unchanged.

**F11. Phase 9's class-contribution is in raw (pre-temperature) logit space.** 09-CONTEXT D-20: `class_contribution` carries attrs `definition = "a_i*(W_c h_i + b_c); column sums equal the logits"` and `logit_space = "raw (pre-temperature)"`. The `contribution_note` safety text says "model's {class_a}-vs-{class_b} logit"; keep it, and do not scale contributions by the calibration temperature. The Phase 9 file attrs `schema_version`, `pipeline_version` and `class_names` (JSON) are what D-06 `load_attention` reads. [CITED: 09-CONTEXT.md D-20; PLANNED-ONLY.]

**F12. CONTEXT's baseline counts and file anchors are stale (Phase 8 has landed since).** Collected today: backend 196, ai 1587, experiments 475, vitest 28 (api 4, WSIViewer 2, SlideBrowser 4, AnalysisPanel 18), Playwright 1 [VERIFIED: `pytest --collect-only`, `npx vitest run`]. CONTEXT says "16 existing vitest tests" (D-42, 10-03 task 1), `AGENTS.md` says 24, `docs/DEV_GUIDE.md:241` says 16. Use "all existing vitest tests unchanged and green (28 at research time)". Phase 8 is still executing (STATE: plan 17 of 18), so re-measure at execution start. See the Drift Register for line anchors.

**F13. `INFERENCE_PIPELINE_VERSION = "1.0.0"` is at `results.py:28`** (CONTEXT says `:25`) [VERIFIED: grep]. The exit grep `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` currently returns exactly one hit; keep it that way.

**F14. Real-data test pattern is already established by Phase 7; follow it.** `src/backend/tests/test_phase7_real_tcga.py` resolves real locations through `data_root()` (because the autouse `_isolate_wsi_env` fixture in `src/backend/tests/conftest.py` points every `WSI_*` directory at tmp), skips with a named reason when a prerequisite is missing, and **copies** the pinned manifest, feature cache and V0 directory into tmp rather than reading `data/` in place [VERIFIED: file read]. D-55 says the real `data_dir`/`processed_dir`/`models_dir` are "read-only"; reading them directly is workable for Phase 10 (no write path), but copy-to-tmp is the proven pattern and avoids any accidental write.

### Smaller verified facts the plans can rely on
- **Viridis endpoints are verified, not UNVERIFIED:** `cv2.applyColorMap(arange(256), COLORMAP_VIRIDIS)` reversed to RGB gives `lut[0] = [68 1 84]`, `lut[255] = [253 231 37]` (OpenCV 5.0.0 in the backend venv). Equality of the *interior* with matplotlib's data (e.g. `[33 145 140]` at index 128 vs matplotlib `#21918c`) is `[ASSUMED]`; keep D-07's endpoint tolerance test and drop "UNVERIFIED" only for the endpoints.
- **PuOr-11 hex values are verified** against d3-scale-chromatic: `#2d004b #542788 #8073ac #b2abd2 #d8daeb #f7f7f7 #fee0b6 #fdb863 #e08214 #b35806 #7f3b08` (purple to brown/orange). [CITED: github.com/d3/d3-scale-chromatic `src/diverging/PuOr.js`]. D-07 lists the same eleven colours in the **reverse** order (`#7f3b08` first). The planner/UI-SPEC must fix the sign convention (which class direction is purple) once, put it in the legend text, and test it. ColorBrewer's colour-vision-deficiency rating of PuOr is `[ASSUMED]` (training knowledge; D-07 asks the executor to check colorbrewer2.org).
- **Measured payload sizes (indicative, not the D-54 gate):** real slide (N = 19,462): `attention/cells` JSON 437 KB raw, 163 KB gzip level 6, 41 ms to compress; synthetic dense N = 31,329 with random attention: 709 KB raw, 280 KB gzip; a 186x172 RGBA PNG with worst-case random colours: 64 KB, 15 ms. Compressing per request costs ~40 ms of API-process CPU, so cache the **compressed** body in `ByteLRU`, not just the render. [VERIFIED: ran numpy/gzip/Pillow on the real `attention.h5` this session.]
- **The 304 pattern already exists** in `app/api/routes/tiles.py` (exact-string compare of `If-None-Match`, `Response(status_code=304, headers={ETag, Cache-Control})`); reuse it. Exact compare means a browser sending `W/"..."` or a list never gets a 304; acceptable, but tests should send the exact ETag.
- **`D-12`'s `max-age=3600` on images is safe in practice:** the UI revalidates the `no-cache` screening/summary JSON on every load, and a 409 `stale_inference` there hides the heatmap before any image URL is requested. State this in the ADR so nobody "fixes" it.
- **`wsi_ai.datasets.tcga_nsclc`, `wsi_ai.privacy`, `wsi_ai.models.model_card` and `wsi_ai.inference.results` import without torch, cv2, h5py, PIL, yaml, scipy or timm** [VERIFIED: `python -I -c` import then inspected `sys.modules`: empty list]. So D-57/D-18 hold today.
- `PyYAML>=6.0` and `scipy>=1.11` are already core dependencies of `wsi-ai` [VERIFIED: `src/ai/pyproject.toml`]. The safety-texts loader needs only `yaml.safe_load`; `scipy` is available but D-04/D-47 forbid it in these modules.

## Upstream Interface Status

Verified by reading code this session (not by trusting plans). **EXISTS** = in the tree and read; **PLANNED-ONLY** = a plan or CONTEXT exists, no code; **MISSING** = no plan produces it before Phase 10 (Phase 10 creates it or it is out of scope).

| Interface (consumer) | Status | Evidence / note |
|---|---|---|
| `wsi_ai.privacy.scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False)`, `assert_public_payload_clean`, `scan_committed_json`, `assert_committed_json_clean` (06-01; all of 10-01) | **EXISTS** | `src/ai/wsi_ai/privacy.py:240,270,327,339`; torch-free import verified |
| `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` (06-01; D-57) | **EXISTS** | `src/ai/wsi_ai/datasets/tcga_nsclc.py:34,39`; `GDC_CITATION = "Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591."` (contains a DOI, so scan with `url_fields=("acknowledgement","gdc_citation")`) |
| `model_card.py`: `load_model_card`, `validate_model_card(card, *, contract=None)`, `HELD_OUT_NOT_EVALUATED = "Held-out test: not yet evaluated"` (07-03; D-19, D-20) | **EXISTS** | `src/ai/wsi_ai/models/model_card.py:527,434,43`; also `HELD_OUT_NOT_EVALUATED_STATUS = "not_yet_evaluated"`, `HELD_OUT_EVALUATED_STATUS = "evaluated"`, `HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"`, `HONESTY_TRAINED = "TRAINED-ON-REAL"`, `SCOPE_STATEMENT_EN`, `MODEL_CARD_FILE = "model_card.json"`. Note `load_model_card` also returns `None` when the card's `weights_sha256` differs from `checkpoint.json`'s |
| `model_confidence(result) -> (float, bool)` (07-03; D-22) | **EXISTS** | `src/ai/wsi_ai/inference/results.py:31`; calibrated iff `calibrated_class_probabilities` is non-null |
| `format_confidence_percent(value, lang)` + `src/ai/tests/fixtures/confidence_format_cases.json` (07-03; D-43) | **EXISTS** | `results.py:45`; fixture schema `confidence-format-cases/1.0`, 13 rows including 0.874, 0, 1, 0.8745, 0.9995, 0.00049, 0.05, and the ICU traps 0.0015, 0.6785, 0.8755, -0.0 |
| `INFERENCE_PIPELINE_VERSION = "1.0.0"` | **EXISTS** | `results.py:28` |
| Registered real V0 + one real inference (07-03/07-22; D-55) | **EXISTS** | see F7. Real gate for 10-03 task 7 is open today |
| Phase 5: checkpoint 1.1 (`CHECKPOINT_FORMAT_VERSION = "1.1"`), `check_features_compatibility`, `stats.cluster_bootstrap`, `run_manifest.write_run_manifest`, `GpuLease`, `unload_ollama_models`, `check_cuda_headroom`, `runtime/paths.py`, `evaluation/test_lock.py` | **EXISTS** | `checkpoint.py:40,308`; `stats.py:133`; `run_manifest.py:306`; `gpu_lease.py:133,303,416`; `paths.py` (`repo_root`, `data_root`, `experiments_runs_dir`, `assert_run_dir_allowed`, `resolve_run_dir`); `test_lock.py` (`TestAccessRefused.error_code = "test_access_refused"`). `HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")` (`run_manifest.py:36`). No Spearman exists in `stats.py` (grep), so D-47's local average-rank Pearson fallback applies |
| `tasks.labels.patient_key(task_id, patient_id)`; `VALID_SPLITS` | **EXISTS** | `labels.py:48,41` (see F2) |
| Phase 3 viewer + baseline | **EXISTS** | `WSIViewer.tsx` anchors match CONTEXT (see Drift Register); `perf_results/phase3_viewer_responsiveness.json`: idle `p95_ms: 11.4`, during extraction `17.57` |
| Phase 8 AnalysisPanel/`api.ts` changes (per-encoder rows, `encoder_ids`) | **EXISTS** (Phase 8 still executing) | `AnalysisPanel.tsx` now 573 lines; `requiredEncoderIds`, `allFeaturesCached` replace the single-cache assumption in D-34's `featureCacheReady` |
| Phase 9 `load_attention_arrays`, `verify_inference_artifacts`, `attention.h5` v1.1, pipeline 1.1.0 | **PLANNED-ONLY** | 09-06 (reader) and 09-02 (bump) plans exist; no code. See F10/F11 |
| `wsi_ai.visualization` (10-01) | **MISSING** (Phase 10 creates) | directory absent |
| `wsi_ai.generation` + safety texts v0 (10-01 creates; Phase 13 later extends) | **MISSING** | directory absent; Phase 13 has no plans; 13-CONTEXT D-42 and 10 D-45 agree on the 12 v0 keys |
| Phase 14 shared R-40 builder/guard | **MISSING** | no code. `_isolate_wsi_env` autouse in `src/backend/tests/conftest.py` (07-19) already points `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR` and `WSI_OLLAMA_HOST` at tmp/closed port. Note `ai_settings(...)` in `test_analysis_api.py` still passes `encoder_weights_dir=REAL_WEIGHTS`; Phase 10's builder must use a tmp dir (D-58) |

**Partial-phase gate placement (XR-17).** Because the 07-03 code, 06-01 and Phase 5 items are all EXISTS, **both the 10-01 code gate and the 10-03 real gate are open today**. The only real ordering risk is Phase 8/9 concurrently editing `AnalysisPanel.tsx`, `api.ts`, `analysis_service.py` and `schemas/analysis.py` (Phase 8 until plan 18; Phase 9 plans 09-06..09-09 later). 10-02 and 10-03 should rebase on the then-current 08/09 SUMMARY files; the changes CONTEXT prescribes there are additive (callback prop, `t()` calls, new functions).

## CONTEXT vs review reconciliation check

Verified against the sources, not just the markers in `10-REVIEWS.md`:
- **XR-11 / R-44:** `SUMMARY.md` R-44 (line 218) states the pre-round `toFixed(3)` rule, EN `87.4%`, VI `87,4%`, no space, `-0 -> 0.0%`, and the shared fixture path. CONTEXT D-43 and the exit checklist say the same. Consistent. I reproduced the claim: bare `Intl` gives `67.9%`/`12.4%`/`-0.0%` for 0.6785/0.1235/-0, and `Number(v.toFixed(3))` before `Intl` passes all 13 fixture rows in EN and VI (Node 24.18).
- **XR-15 / R-49:** SUMMARY R-49 (line 223), D-47/D-48 and the exit checklist agree: CLI `--split test` exits 4, no grant, library holds no lock. One refinement from F2 (the `dev` vocabulary and blank-split fail-closed) is not a disagreement but an unstated gap.
- **XR-17:** ROADMAP line 81 and Phase 10's `Depends on` text carry the partial-plan gate; CONTEXT `<plan_breakdown>` matches.
- **XR-18:** the ROADMAP Phase 10 bullets (lines ~523-525) match CONTEXT's ownership table (safety-texts backend in 10-01, i18n core in 10-02, migration in 10-03).
- **Disagreements still open:** none between CONTEXT and the review. Two stale cross-references inside CONTEXT itself: "09-02" as the reader owner (it is 09-06; F10) and the evidence line numbers in `10-REVIEWS.md` (463/520/531), which no longer point at the cited text; harmless.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Heatmap geometry, normalisation, concentration stat, PNG/overview rendering | API / Backend (`wsi_ai.visualization` called by the API process) | CDN / Static (HTTP cache headers only) | Heavy numerics stay out of the browser; library is torch-free so the API process may import it (ADR-17); the PDF in Phase 15 reuses it |
| Freshness / staleness decision | API / Backend (`require_fresh_inference`) | Browser (maps 409 to the `stale` row) | One decision point; slide file version is only knowable server-side |
| Model card projection, confidence kind, scope text, class display names | API / Backend (`ScreeningService`) | Browser (renders) | R-21/R-30: one backend source so Screening, Insight and PDF cannot drift |
| Percent/date/number formatting, UI strings, `<html lang>` | Browser / Client (`i18n/`) | API (numeric JSON; safety texts) | Numbers stay numeric in contracts (R-44); display is client-side `Intl`; safety texts are backend-owned |
| Heatmap drawing, hover, focus, outlines, DPR/culling | Browser / Client (`WSIViewer` canvas) | API (PNG, cells) | Pixel-aligned with OSD's viewport; per-frame |
| State matrix derivation (`deriveScreeningState`) | Browser / Client | API (error codes) | Pure function over fetched states; Playwright fault-injects at the network boundary |
| Patch thumbnails, overview thumbnail | API / Backend (OpenSlide under `entry.lock`) | Browser (`<img loading="lazy">`) | Needs the slide handle; contends with tiles (D-15/D-54) |
| Attention sanity checks | Experiments / CLI (library in `wsi_ai`, probes in worker/experiments) | — | Needs torch; never in the API process; dev-split only |
| Safety texts v0 | API / Backend (YAML, versioned, hashed) | Browser (hook with per-language cache) | R-21; output hidden when they fail to load |
| Static persisted state (tab, language) | Browser / Client (`localStorage`, try/catch) | — | Allowlist-validated on read |

## Standard Stack

No new packages (CONTEXT `<user_actions>`: "no new pip or npm packages"). Everything below is **already installed**; versions read from `node_modules/*/package.json` and the backend venv this session.

### Core (existing)
| Library | Version | Purpose | Why Standard here |
|---------|---------|---------|-------------------|
| React / react-dom | 18.3.1 | UI | Existing; `StrictMode` root (`main.tsx`) |
| TypeScript | 5.9.3 | Types; `satisfies Record<MessageKey, string>` for i18n parity | Existing; `strict`, `noUnusedLocals`, `noUnusedParameters` on |
| Vite | 5.4.21 | Build/dev/preview; `loadEnv` for proxy target | Existing |
| OpenSeadragon | 4.1.1 | Deep Zoom viewer, canvas drawer | Existing (ADR-7); `update-viewport` raised after `world.draw()` (`openseadragon.js:11414-11428`) |
| Vitest / jsdom / @testing-library/react / jest-dom | 2.1.9 / 24.1.3 / 15.0.7 / ^6.4.5 (range; installed version not queried) | Unit and component tests | Existing; no `user-event` |
| @playwright/test | 1.63.0 (chromium-1243 + headless shell installed) | Browser E2E, perf, fault injection via `page.route` | Existing |
| Python / FastAPI / pydantic | 3.12.3 / 0.141.1 / 2.13.5 | API | Existing |
| Pillow | 12.3.0 | PNG/JPEG encode, overview composite | Existing core dep |
| OpenCV (headless) | 5.0.0 (as reported by `cv2.__version__`) | `applyColorMap` viridis LUT only (D-04) | Existing core dep |
| NumPy / h5py / PyYAML | 2.5.3 / 3.16.0 / 6.0.3 | Arrays, `attention.h5`, safety-texts YAML (`yaml.safe_load`) | Existing core deps |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| SciPy | 1.18.1 | Core dependency of `wsi-ai` | **Not** to be used in `visualization` or `attention_checks` (D-04, D-47 lock) |
| `wsi_ai.evaluation.stats.cluster_bootstrap` | in-repo | CI for `summarize_deletion` | Statistic is a callable over row indices plus a `clusters` sequence (patient keys); no `cluster_key` kwarg exists, so build the callable |
| `wsi_ai.evaluation.run_manifest` / `runtime.paths` / `runtime.gpu_lease` | in-repo | Attention CLI run directory, paths, GPU order | R-25/R-26 |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `node:fs` fixture read (D-43) | relative `import ... .json` | The import needs no `@types/node` and is tsc-checked; locked decision text said `node:fs`, intent (read the shared file, never copy, hard-fail if missing) is preserved |
| `process.env` in `vite.config.ts` (D-52) | `loadEnv(mode, ".", "WSI_")` | Same behaviour for `WSI_*`, no `@types/node` |
| react-i18next / formatjs | in-house typed i18n | Locked (D-41); adds dependency and loses `satisfies` parity |
| `GZipMiddleware` | per-route gzip for `cells` | Locked (D-12): JPEG tiles would pay CPU and tile p95 would move |

**Installation:** none.

**Version verification:** versions above were read from installed `package.json` files and by importing the packages in `src/backend/.venv`; no registry query was needed because nothing is installed.

## Package Legitimacy Audit

> No external packages are installed by this phase.

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| (none) | — | — | — | — | — | — |

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** none
`@types/node` was considered and **rejected** (user constraint: no new npm packages); F1 gives the no-install alternatives.

## Frontend Stack Record (input for `/gsd-ui-phase 10`)

All read from the source this session.

- **Framework/build:** React 18.3.1 + TypeScript 5.9.3 + Vite 5.4.21, ES2020 target, `jsx: react-jsx`, `strict`. Entry `src/main.tsx` renders `<StrictMode><App/></StrictMode>` and imports `./styles/global.css`. `index.html` has `<html lang="en">`, `<meta name="color-scheme" content="light dark">` and the title "WSI Viewer — Cancer Subtyping (Phase 1)" (10-03 changes it to a neutral title). Vite dev port 5173 (`strictPort`), preview port 4173, both proxy `/api` to `http://localhost:8000`.
- **Styling approach:** one hand-written stylesheet `src/styles/global.css` (275 lines), plain CSS with BEM-like names (`wsi-viewer__hud`, `analysis-probs__bar`, `processing-section`, `slide-item--selected`), **no CSS framework, no CSS modules, no CSS-in-JS, no icon or component library, no web fonts, no CDN assets**. Phase 10 adds `src/styles/screening.css` (imported in `main.tsx`).
- **Design tokens (`:root`, `global.css:2-14`):** `--bg #0f1115`, `--bg-elev #161a21`, `--bg-elev2 #1d222b`, `--border #2a313c`, `--text #e6e8eb`, `--muted #8a93a3`, `--accent #4aa3df`, `--error #e5656b`, `--ok #5bcf8a`, `--font` (system stack), `--mono`. **Dark theme only** (the `color-scheme` meta advertises light too, but no light variables exist). Base `body` 14 px / line-height 1.4; panel headings `h2` 13 px uppercase, letter-spacing 0.05em, `--muted`; section headings `h3` 12 px; most panel text 12 px; meta/disclaimer 11 px.
- **Contrast (computed this session, WCAG relative luminance):** `--text` on `--bg-elev` 14.21:1; `--muted` on `--bg-elev` 5.63:1 and on `--bg-elev2` 5.15:1; `--accent` on `--bg-elev` 6.31:1; `--error` on `--bg-elev` 5.32:1 and on `--bg-elev2` 4.87:1 (both pass AA 4.5:1 for small text; `--error` on `--bg-elev2` is the closest to the limit); `--ok` on `--bg-elev` 8.92:1; black on `--accent` 7.6:1; `--border` on `--bg-elev` 1.33:1 (decorative only). **Viridis low end `#440154` has 1.38:1 against black (the viewer background) and 1.14:1 against `--bg-elev`**, so the legend gradient needs a visible border and the lowest-attention cells will nearly vanish over dark tissue; the "least attended" row and tooltips, not colour, carry that information.
- **Existing layout:** `.app` is a column (`100vh`): `.app__header` 44 px, `.app__body` flex row (`.slide-browser` 264 px, `.app__main` flex-grow relative black viewer, `.app__right` 340 px column), `.status-bar` 28 px. `@media (max-width: 980px)` shrinks the slide browser to 220 px and hides `.metadata-panel`. D-33 changes `.app__right` (`global.css:132-138`) to a resizable 380 px flexbox column; ADR-8 requires flexbox.
- **Existing components to match visually:** `.processing-panel`/`.analysis-panel` (bg `--bg-elev`, 12x14 padding, `border-left`), `.processing-btn`, `.analysis-badge` (10 px pill, muted border), `.analysis-unavailable` (dashed border box), `.analysis-probs` bars (grid `90px 1fr 48px`, accent for the top class, muted otherwise), `.analysis-details` (`<details>` with muted summary), `.muted`, `.error`, `.icon-btn`. D-39/D-40 reuse `.analysis-probs`.
- **How the viewer renders overlays today:** OSD canvas drawer for tiles (child `div.wsi-viewer__canvas`); a sibling `<canvas class="wsi-viewer__overlay" data-testid="wsi-overlay">` absolutely positioned (`inset: 0`, `pointer-events: none`, `z-index: 10`) for ROI rectangle and patch grid (resized every frame, no DPR, `MAX_RENDER = 2000`); the tissue mask is an OSD DOM overlay `<img>` added with `viewer.addOverlay` after a `viewer.clearOverlays()` (which would wipe a second DOM overlay); a HUD `div.wsi-viewer__hud` (`z-index: 20`, bottom-left, black 55 % background, `data-testid="wsi-hud"`) shows zoom and click coordinates; OSD's own navigator sits bottom-right. The two real defects D-25/D-26/D-27 fix are all still present (`WSIViewer.tsx:99,157,310-311,318-321,343`).
- **Test tooling:** vitest (jsdom, `globals: true`, `css: true`, setup `src/test/setup.ts`, excludes `tests/browser/**`), 28 tests today; OSD is mocked in `WSIViewer.test.tsx` (`world.getItemCount: () => 0`, no `getItemAt`/`getBounds`/`getContentSize`, `viewport` has only `getZoom` and `pointFromPixel`), so 10-02 must extend that mock substantially. Playwright: one `viewer.spec.ts` against backend A (:8000, synthetic 4096 px `sample.tif`, `WSI_OLLAMA_HOST=http://127.0.0.1:9`) plus `vite preview` on :4173 serving **`dist/`** (so `npx vite build` must run before `npx playwright test`); `workers: 1`, timeout 45 s. `data-testid` is used throughout and is the selector convention.
- **i18n today:** none; all strings are inline English literals. `AnalysisPanel` exports `PHASE7_UI_STRINGS` (the Phase 7 wording set the wording test reads), so migrating it must keep that export working or update the test with it.

## Architecture Patterns

### System Architecture Diagram

```
                        BROWSER (React 18, Vite)
  ┌────────────────────────────────────────────────────────────────────────────┐
  │ I18nProvider(lang from localStorage "wsi.lang" -> <html lang>)             │
  │  App ── lifted state: selectedId, tissue overlay, patchGrid, selection,     │
  │  │      useHeatmap{enabled,layer,norm,topPct,opacity,showOutlines}          │
  │  ├─ WSIViewer(props: heatmap{image,grid,opacity,caption}, highlights,       │
  │  │     focusRegion, heatmapTooltip)                                         │
  │  │     OSD update-viewport ─► drawRef.current() ─► overlay canvas (DPR):    │
  │  │     heatmap drawImage(sub-rect) → patch grid(culled) → outlines → ROI    │
  │  │     DOM overlays (keyed Map): "tissue" only        HUD: caption, badge   │
  │  └─ right column Tabs (all panels mounted, inactive = hidden)               │
  │       processing │ analysis(AnalysisPanel polls status 1 s,                  │
  │                  │          onSelectionChange ─► App) │ screening          │
  │       ScreeningTab: banner → synthetic banner → ScreeningOutput →           │
  │         OverviewThumbs → HeatmapControls → TopPatchGallery → ModelCard →    │
  │         AboutData → assistantSlot?   (deriveScreeningState picks the row)   │
  └───────┬─────────────────────────────────────────────────────────────────────┘
          │ GET (same-origin /api): screening?lang, attention/summary, heatmap.png,
          │ attention/cells, overview.jpg, patches/{i}/image, models/{id}/card,
          │ assistant/safety-texts?lang, about/data           [ETag / 304 / 409]
  ┌───────▼─────────────────────────────────────────────────────────────────────┐
  │ FASTAPI (torch-free; main.py lifespan wires services)                       │
  │  routes explainability / screening / assistant                              │
  │    └► AnalysisService.require_fresh_inference (D-08, FIRST on every route)  │
  │         id regex → slide lookup → load result → synthetic-hidden 404 →      │
  │         registry.resolve → file_version ≠ result.slide_version → 409 →      │
  │         extraction_id regex                                                 │
  │    ├► ExplainabilityService ─► wsi_ai.visualization (load_attention,        │
  │    │     grid_from_manifest, normalize, render_rgba, encode_png,            │
  │    │     compose_overview) ─► ByteLRU(WSI_EXPLAIN_CACHE_BYTES)              │
  │    │     overview/patch image: SlideManager.lease + entry.lock (OpenSlide)  │
  │    └► ScreeningService ─► model_registry.load_contract, model_card.json     │
  │          read+validate, model_confidence, app.state.safety_texts, About     │
  └───────┬─────────────────────────────────────────────────────────────────────┘
          │ read-only
  ┌───────▼─────────────────────────────────────────────────────────────────────┐
  │ DISK  processed/<slide>/inference/<inf>/{result.json, attention.h5}         │
  │       processed/<slide>/<ext>/{patch_manifest.json, patches.h5}             │
  │       models/<id>/{checkpoint.json, model_card.json}   raw slide (OpenSlide)│
  └─────────────────────────────────────────────────────────────────────────────┘
  Heavy/torch work is not here: attention checks run as `experiments/attention_checks.py`
  (dev split only, no lock import) and Phase 16 calls the same library under its own subject.
```

### Recommended Project Structure
```
src/ai/wsi_ai/
├── visualization/{__init__,colormaps,heatmap}.py     # D-04..D-07, torch-free
├── generation/{__init__,safety_texts}.py + texts/safety_texts.v0.yaml   # D-45 (package-data entry in pyproject)
├── evaluation/attention_checks.py                    # D-47 numerics (torch-free, split-agnostic)
└── inference/{synthetic_fixture,attention_probes}.py # fixture torch-free; probes need torch
src/backend/app/
├── services/{explainability_service,screening_service,render_cache}.py
├── schemas/{explainability,assistant}.py
├── api/routes/{explainability,screening,assistant}.py
└── (errors.py, main.py, api/deps.py, core/config.py edited by 10-01 only)
src/backend/scripts/seed_e2e_fixture.py
src/frontend/src/
├── i18n/{en,vi,I18nProvider,format,review,safetyTexts,LanguageToggle,LanguageReviewNotice,index}.ts(x)
├── components/Tabs.tsx
├── features/wsi-viewer/heatmapLayer.ts               # pure, canvas-free
├── features/screening/*                              # ScreeningTab, ScreeningOutput, ModelCard, ...
└── styles/screening.css
experiments/{attention_checks.py, benchmarks/heatmap_overhead.py}
```

### Pattern 1: Fresh-first route skeleton
**What:** every inference route calls `require_fresh_inference` before anything else, then validates params (422), then consults the cache, then handles `If-None-Match`.
**When to use:** all D-11 inference routes.
**Example:**
```python
# Source: existing pattern in src/backend/app/api/routes/tiles.py (304 handling), ordering per D-08/D-12
@router.get("/inference/{inference_id}/heatmap.png")
def heatmap_png(inference_id: str, layer: str = Query("attention", pattern=LAYER_RE), ...,
                if_none_match: str | None = Header(default=None, alias="If-None-Match"),
                svc: ExplainabilityService = Depends(get_explainability_service)) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)   # 404/409 here, before any 304
    params = svc.validate_layer(fresh, layer, norm, top_pct)     # unknown class -> 422 invalid_heatmap_params
    etag = svc.etag(inference_id, "heatmap.png", params)
    if if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
    body = svc.heatmap_png(fresh, params)                        # ByteLRU keyed only after validation
    return Response(body, media_type="image/png", headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
```

### Pattern 2: Pure geometry module + thin canvas shell (`heatmapLayer.ts`)
**What:** all coordinate math (`visibleCellRect`, `cellAt`, `buildCellLookup`, `cullRects`, `expandRect`, `formatHover`) is pure and unit-tested without a canvas; `WSIViewer` only converts level-0 to container pixels and calls `drawImage`.
**Example (9-argument sub-rectangle draw, per D-28):**
```ts
// Source: MDN CanvasRenderingContext2D.drawImage (9-arg form); sub-rect clamping keeps dest coordinates small at deep zoom
ctx.imageSmoothingEnabled = false;
ctx.globalAlpha = opacity;
ctx.drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh); // sx..sh in cell units (clamped to grid), dx..dh in CSS px via setTransform(dpr,...)
ctx.globalAlpha = 1;
```

### Pattern 3: `drawRef` refreshed every render + redraw on `update-viewport`
**What:** keep the draw function in a ref reassigned on each render so the one-time init effect never calls a stale closure (the verified defect at `WSIViewer.tsx:99`/`:301`); handlers use `getBounds(true)` and `pixelFromPoint(p, true)` (OSD 4.1.1 defaults to the *target* location, `openseadragon.js:21226`).

### Pattern 4: Tolerant projection
`ModelCardView` ignores unknown card keys and reads each field defensively (F3); `_read_card` distinguishes missing (404) from invalid (409) because `load_model_card` cannot (it returns `None` for both, and also for a stale-weights card).

### Pattern 5: One backend text source
`ScreeningService` and the safety-texts route share the same `app.state.safety_texts` object (D-10, D-23), so Phase 14's switch moves both.

### Pattern 6: State as a pure function
`deriveScreeningState(...) -> ScreeningView` with a precedence test; Playwright rows use `page.route` only to inject UI-visible faults (`route.fetch()` + `route.fulfill({ response, body, headers })` for patched real responses). [CITED: playwright.dev/docs/network "Modify responses"; the page shows `body`/`headers` overrides, not a `json` option, so patch via `body: JSON.stringify(...)` and set `content-type`.]

### Anti-Patterns to Avoid
- **Reading the card with `load_model_card` in the screening/card route:** cannot tell missing from invalid (and nulls stale-weights cards); use the D-20 `_read_card`.
- **`Object.entries(task.class_display_names)` as the class list:** includes `vi_review` (F3.1).
- **Formatting percents with bare `Intl` or `toFixed(1)`/`*100`:** breaks R-44 on ties (0.6785, 0.8755, 0.1235).
- **`process.env` / `node:*` in anything under `src/` or `vite.config.ts`:** breaks `tsc` (F1).
- **Putting the validated-or-not `layer` string into the cache key before validation:** unbounded key space; validate against `class_names` first.
- **Letting the CLI import `wsi_ai.evaluation.test_lock`** (even to "check"): violates R-49 and trips the exit grep (`TestLock|test_lock|acquire_test|new[-_]test[-_]access`).
- **`viewer.clearOverlays()` anywhere in production sources** (D-26 exit grep).
- **A second `attention.h5` reader** (F10; `grep -rn "h5py.File" src/ai/wsi_ai` must show no second reader).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Viridis colour table | a literal 256-row table or an interpolation | `cv2.applyColorMap(arange(256)[:,None], cv2.COLORMAP_VIRIDIS)` BGR -> RGB (endpoints verified) | D-07; never jet/rainbow |
| PNG/JPEG encoding, overview composite | manual byte writing | Pillow (`compress_level=6`, `Image.paste` with alpha mask, NEAREST resize) | deterministic PNG bytes (verified: two encodes of equal arrays hash equal) |
| Confidence formatting | any `*100`, `toFixed(1)`, bare `Intl` | `formatPercent` = `Intl` on `Number(v.toFixed(3))` (verified vs 13 fixture rows) | R-44 exact-binary half-up |
| Calibrated-or-not test | a `calibrated` flag or `method === "temperature"` branch | `model_confidence(result)` (Python) / `modelConfidence(result)` already in `api.ts` | R-30 single rule |
| Cluster-bootstrap CI | local resampling loop | `stats.cluster_bootstrap(statistic, clusters, n_boot=..., seed=...)` | R-36 |
| Privacy checks | ad-hoc substring checks | `privacy.scan_public_payload(obj, url_fields=..., forbid_internal_ids=...)` | R-28; findings carry pointer+kind only |
| Run directory, run id, honesty level | custom naming | `make_run_id`, `write_run_manifest`, `paths.experiments_runs_dir()`, `assert_run_dir_allowed` | R-25; `HONESTY_LEVELS` is validated |
| GPU arbitration in the CLI | `torch.cuda` first | `GpuLease` -> `unload_ollama_models` -> `check_cuda_headroom` -> `resolve_device` (R-26) | `gpu_busy` exit 5 |
| Safe YAML | `yaml.load` | `yaml.safe_load` | no object construction from a data file |
| Path resolution in CLIs | CWD-relative paths | `paths.repo_root()` / `data_root()` | R-25 |
| ETag/304 | a new helper style | the existing exact-compare pattern in `tiles.py` | consistency |
| i18n runtime | a library | in-house typed `en.ts`/`vi.ts` + `satisfies` | D-41 |

**Key insight:** every "obviously small" piece here (percent rounding, scope text, class names, staleness, held-out wording) has a second implementation elsewhere in the milestone that must agree to the byte; reuse the single owner or you create the cross-surface drift the reviews just closed.

## Common Pitfalls

### Pitfall 1: Build breaks on a Node-only import
**What goes wrong:** `npm run build` (`tsc --noEmit && vite build`) fails with TS2307/TS2591 after adding a fixture read or env lookup. **Why:** no `@types/node`; `tsconfig` `include` is `["src", "vite.config.ts"]`. **Avoid:** F1 (JSON import; `loadEnv`). **Warning sign:** the first `tsc --noEmit` after 10-02 task 1 or 10-03 task 3.

### Pitfall 2: "dev" split that does not exist
**What goes wrong:** a `split == "dev"` comparison silently matches nothing; a test-split slide passes a `!= "test"` check on a blank split. **Avoid:** F2 (explicit `{train, val}` allowlist, everything else exit 4). **Warning sign:** a CLI test that builds its CSV with `split=dev`.

### Pitfall 3: Projection assumes the synthetic-card shape
**What goes wrong:** works on the seeded fixture, crashes or shows nonsense on the real V0 card (`vi_review` key, `n_slides: null`, dict `n_patients`, top-level `held_out_test`/`confidence_bands`). **Avoid:** F3; add a backend test that projects a **copy of the real V0 card shape** (strip weights, keep strings). **Warning sign:** `ModelCardView` validation errors on `class_display_names`.

### Pitfall 4: Forbidden-term rule passes on fixtures, fails on reality
**What goes wrong:** F4. **Avoid:** copy real strings into the fixture card; widen `allowed_data_terms` or scope the `label_source` block; keep the authored-text scope strict. **Warning sign:** a UAT screenshot that shows "diagnoses.primary_diagnosis".

### Pitfall 5: Benchmark JSON rejected by the existing hygiene guard
**What goes wrong:** F5 - the experiments suite fails after 10-03 task 5. **Avoid:** register schemas or omit `schema`; keep keys `cmu1`/`dense`; no hostname/path/browser path in the hardware block; run `scan_public_payload(obj, forbid_internal_ids=True)` **and** `spikelib.sanitize(..., forbid_internal_ids=True)` before writing.

### Pitfall 6: jsdom missing APIs make component tests throw
**What goes wrong:** F9; `new ResizeObserver(...)` throws `ReferenceError`, `img.decode()` is not a function. **Avoid:** shims in `src/test/setup.ts` and feature detection in production code. The existing viewer tolerates a null context only because its mocked world has 0 items; the new draw path must also early-return on a null context.

### Pitfall 7: Overlay misalignment during animation / at extreme zoom
**What goes wrong:** using OSD defaults returns the *target* viewport (`pixelFromPoint(point, current)` default `false`), so overlays lead the tiles during zoom animation; drawing the whole cell image into a gigantic destination rect at deep zoom. **Avoid:** D-25 `current = true`, D-28 sub-rect clamp. `update-viewport` also fires for tile-load redraws (`world.needsDraw()`, `openseadragon.js:11365`), so the handler must be cheap and idempotent.

### Pitfall 8: DPR 2 frame budget is consumed before the heatmap draws
**What goes wrong:** F6. **Avoid:** measure heatmap-off first, per DPR; decide the gate with the user; keep `overlay_ms` as the diagnostic that proves the layer itself is cheap (a single `drawImage` of a <= 186x172 sub-rect plus <= 4000 outlines/grid rects).

### Pitfall 9: Recompressing `cells` on every request
**What goes wrong:** ~40 ms of API CPU per request at N ≈ 19k (measured), contending with tile serving. **Avoid:** cache the gzipped body in `ByteLRU` and serve it with `Content-Encoding: gzip`/`Vary: Accept-Encoding`; keep an uncompressed variant for clients without gzip.

### Pitfall 10: Thumbnail/patch reads queue tiles
**What goes wrong:** `read_thumbnail` (`tissue_detection.py:287`) decodes a whole pyramid level under `entry.lock` (`slide_manager.py` `lease` + lock); the first cold overview of a TCGA slide holds that slide's lock while its tiles wait. **Avoid:** thumbnail LRU keyed `(slide_id, slide_version, max_size)`; cold read measured in D-54; do not prefetch overviews for slides the user is not viewing.

### Pitfall 11: Two-language inconsistency in the existing panel
F8. **Avoid:** decide once, test both languages on the AnalysisPanel confidence list.

### Pitfall 12: Concurrent edits from Phase 8/9
**What goes wrong:** `AnalysisPanel.tsx`, `api.ts`, `analysis_service.py`, `schemas/analysis.py` are being edited by Phase 8 now and by 09-06..09-09 later. **Avoid:** additive edits; rebase; D-34's `featureCacheReady` = `allFeaturesCached` (Phase 8 semantic). Re-grep anchors at execution start.

### Pitfall 13: Real result vs card mismatch on legacy results
`result.json` of pipeline 1.0 has `calibration`/`calibrated_class_probabilities` only when the contract was calibrated; read with `.get()`; `model_confidence(result)` handles legacy results (verified: falls back to `class_probabilities` with `False`).

### Pitfall 14: ETag exact-compare
A browser may send `If-None-Match` unchanged only for the validator it received; weak or multi-value forms never match the exact compare. Tests must send the exact string; do not "fix" with a looser parser.

### Pitfall 15: Playwright serves a stale `dist/`
`vite preview` serves `dist/`. A spec run before `npx vite build` tests old code. Every verification command that runs Playwright must be preceded by the build (CONTEXT's commands do this; keep the order).

### Pitfall 16: Developer `.env` leaking into spawned backends
`Settings` has `env_file=".env"` relative to the backend CWD. `global.setup.ts` overrides the directory variables, but any `WSI_*` not overridden (including Phase 14's later directories) can be inherited. D-52/R-40: set **every** directory variable for backend B and log the resolved settings.

### Pitfall 17: `Intl` is verified on Node's ICU, not Chromium's
The pre-quantisation makes the result independent of tie-breaking, but only Node 24.18/ICU was measured. Add one Playwright check (or a `page.evaluate`) that formats the trap rows in real Chromium for EN and VI; cheap insurance. `[ASSUMED]` that Chromium's separator output is identical (`87,4%` for vi-VN).

### Pitfall 18: In-sample real slide read as evidence
F7. Every R-level artifact (UAT notes, SUMMARY) must say "alignment and plumbing verification on an in-sample development slide; not model performance".

### Pitfall 19: Cache-key and stale-check ordering leaks
D-08 puts synthetic-hidden 404 before the staleness 409 so a hidden synthetic result never reveals itself. Any new route that consults the cache or the ETag before `require_fresh_inference` reintroduces the leak.

### Pitfall 20: Duplicate or colliding grid cells
`grid_from_manifest` checks alignment but CONTEXT does not assert that `cell_indices` are unique. Two patches in one cell would silently overwrite each other in the RGBA image. Add the assertion (`grid_misaligned`) and a test (`test_grid_duplicate_cells_raise`); it costs one `np.unique`.

## Code Examples

### `formatPercent` (verified against all 13 shared-fixture rows, EN and VI)
```ts
// Source: scratch vitest run on Node 24.18 against src/ai/tests/fixtures/confidence_format_cases.json (13/13 pass); semantics D-43/R-44
export function formatPercent(v: number, lang: "en" | "vi", digits = 1): string {
  if (!Number.isFinite(v) || v < 0 || v > 1) throw new RangeError(`confidence must be in [0, 1], got ${v}`);
  return new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", {
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(v.toFixed(digits + 2)));
}
```
The same run showed bare `Intl` gives `67.9%` for 0.6785, `12.4%` for 0.1235 and `-0.0%` for `-0`; `(-0).toFixed(3)` is `"0.000"`.

### Shared-fixture test without `node:fs`
```ts
// Source: scratch tsc + vitest run (outside-root JSON import resolves; resolveJsonModule already true in tsconfig.json)
import cases from "../../../ai/tests/fixtures/confidence_format_cases.json";
it("formatPercent matches the shared confidence fixture", () => {
  expect(cases.schema).toBe("confidence-format-cases/1.0");
  for (const c of cases.cases) {
    expect(formatPercent(c.value, "en")).toBe(c.en);
    expect(formatPercent(c.value, "vi")).toBe(c.vi);
  }
});
```
(Adjust the relative depth to the final test file location; the fixture path is `src/ai/tests/fixtures/confidence_format_cases.json`.)

### `vite.config.ts` proxy target without `process`
```ts
// Source: scratch run: this config type-checks under the project tsconfig (TSC_OK) and, with WSI_API_PROXY_TARGET=http://localhost:8001
// in the environment, vite's resolveConfig returned {"/api":{"target":"http://localhost:8001","changeOrigin":true}}.
// Vite 5.4.21 loadEnv copies process.env keys matching the prefix (dep-BK3b2jBa.js:34920-34925).
import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";            // NOT re-exported by vitest/config (vitest/dist/config.d.ts re-exports only ConfigEnv, Plugin, UserConfig, mergeConfig)
import react from "@vitejs/plugin-react";
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, ".", "WSI_").WSI_API_PROXY_TARGET ?? "http://localhost:8000";
  return {
    plugins: [react()],
    server: { port: 5173, strictPort: true, proxy: { "/api": { target, changeOrigin: true } } },
    preview: { port: 4173, proxy: { "/api": { target, changeOrigin: true } } },
    test: { /* unchanged */ },
  };
});
```
The preview port is chosen by the CLI flag `--port` in `global.setup.ts` (the second preview uses `--port 4174 --strictPort`), which overrides the config's 4173.

### Heatmap-off frame baseline probe (the proxy used for F6)
```js
// Source: scratch probe (Playwright 1.63 chromium, DPR via newContext({deviceScaleFactor})); wraps rAF so each callback's duration is recorded
await page.addInitScript(() => {
  const orig = window.requestAnimationFrame.bind(window); window.__rafMs = [];
  window.requestAnimationFrame = (cb) => orig((t) => { const a = performance.now(); cb(t); window.__rafMs.push(performance.now() - a); });
});
```
OSD schedules `updateMulti` through `requestAnimationFrame`, so this captures the synchronous main-thread work of a frame (spring update, tile selection, canvas draw, overlay draw) without touching `WSIViewer`. It is a **proxy**; D-53's `frame_main_ms` (a `viewport.update` wrapper to `update-viewport`) remains the gate. DPR must be a context option (`newContext({ deviceScaleFactor: 2 })` or `test.use`), so the DPR 1 and DPR 2 runs need separate contexts.

### Cells and PNG sizing (measured, real slide)
See "Smaller verified facts". Ship `attention/cells` as parallel arrays exactly as D-14; the redundant `rank` array is permutation data and is the least compressible part (consider it only if the D-54 gzip size matters).

## Drift Register (CONTEXT anchors vs code today)

Re-grep every anchor before editing; Phase 8 (executing) and Phase 9 will move more.

| CONTEXT anchor | Today | Note |
|---|---|---|
| `results.py:25` `INFERENCE_PIPELINE_VERSION` | `results.py:28` | F13 |
| `results.py:38-48` `load_inference_result` | `results.py:95` | |
| `pipeline.py:195-217` writers; `:204-212` attention datasets | `_write_result` at `:215`; datasets `:225-232`; `pipeline.py:195` is the call | writer still unchanged (D-02) |
| `pipeline.py:55-58` `DISCLAIMER` | `:54-58` | text unchanged: "Research software output from a machine-learning model. Not a clinical diagnosis; attention values are not validated explanations." |
| `pipeline.py:162` `task_id`, `:173` `class_names` | `:166`, `:177` | |
| `patch_manifest.py:53` `EXTRACTION_ID_PATTERN` | `:54` (`^ext_[0-9a-f]{16}$`) | |
| `patch_manifest.py:119` `original_dimensions`, `:123` `stride` | `:128`, `:135` | `stride` is `{"x":..,"y":..}` in real manifests (verified) |
| `patch_manifest.py:255-270` `read_config`, `:272-289` `patch_record`, `:305-370` `load_patch_manifest` | `:303`, `:321`, `:354` | |
| `patch_extraction.py:263-299` `read_patch` | `:435` | LANCZOS resize to output size, RGBA -> RGB on white |
| `tissue_detection.py:287` `read_thumbnail` | `:287` | unchanged |
| `checkpoint.py:220-232` `read_contract` | `:377` | |
| `analysis_service.py:272-277` | `:337` (`except CheckpointError as exc`) | `submit_prediction` |
| `analysis_service.py:313-337` `get_inference` | `:378` | |
| `patch_service.py:237-255` `_find_patch`, `:278-283` config | `:250`, `:292` | |
| `main.py:61-72` wiring; `:92-96` routers; `:89` CORS | `:70` (`analysis_service`), `:96` (`include_router(analysis...)`), CORS at `:84-93` | |
| `errors.py:23-31` `WsiError`; `:144-157` handlers | `:23`; `:149-160` | |
| `config.py:51-68` AI block | `:51-68` | unchanged; `explain_cache_bytes` goes here |
| `test_analysis_api.py:178-196` import guard; `:67-94`; `:56-64` | guard at `:454`; `write_synthetic_checkpoint` ~`:68`; `ai_settings` ~`:56` | the guard already asserts `torch`, `torchvision`, `timm`, `safetensors.torch`, `qdrant_client`, `weasyprint` |
| `src/ai/tests/conftest.py:48-90` `build_manifest` | `:55` | |
| `WSIViewer.tsx` `:70-112,157,310-311,318-321,341-355,386,387` | identical | defects all present |
| `AnalysisPanel.tsx:78-102` derived values; `:83`; `:322-369`; `:366` | `selectedExtraction :101`, `selectedModel :110`, `allFeaturesCached :129`, `activeInferenceJob :131`, `result :134`; `PredictionView :483`; `ModelCardLine :446` | Phase 7/8 grew the file to 573 lines; lift per D-34 with `allFeaturesCached` |
| `api.ts:278-291` `ModelInfo`, `:333-361` `InferenceResult`, `:418-424` | `ModelInfo :292`, `InferenceResult :360`, `modelConfidence :403`, last export `:469` | new `ModelInfo` card fields already present (`variant`, `honesty_level`, `held_out_test_status`, `cv_estimate`, `calibration_method`, `scope_statement`) |
| vitest "16 existing tests" | 28 | F12 |
| `docs/phase3-report.md:234` baseline | same table present: idle p95 11.4 ms, n=100; during extraction p95 17.6 ms, n=624 | also in `perf_results/phase3_viewer_responsiveness.json` |
| OSD anchors `:11325-11339`, `:11414-11428`, `:21222-21226`, `:21029` | `updateOnce` `:11301`, `viewport.update()` `:11325`, `viewport-change` `:11339`, `drawWorld` `:11414`, `update-viewport` `:11428`, `pixelFromPoint` `:21226`, `resize` `:21029` | identical to CONTEXT (OSD 4.1.1) |

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| DOM `<img>` heatmap via OSD `addOverlay` | canvas `drawImage` into the existing overlay canvas with keyed DOM overlays | this phase (R-19, D-03) | `clearOverlays` no longer wipes the tissue mask |
| Per-patch client drawing | server-rendered 1 px/cell RGBA PNG | this phase | payload 64 KB at 31k cells (worst-case colours) |
| Raw `Intl` percent | `Intl` over `toFixed(3)` pre-rounding | R-44 (07-03) | identical to the Python formatter |
| Card statement as scope | backend safety-text `scope_note`/`tasks.<id>.scope` | R-21, D-23 | one source for Screening, Insight, PDF |
| OSD 4.1.1 canvas drawer | OSD 5/6 WebGL drawer | v2 | would require re-verifying alignment and the frame hook |

**Deprecated/outdated:** CODEBASE-INTEGRATION §2.7/§2.8 proposals (`overlay.png`, `top-patches`, `<img>` overlay) per D-03; the "create-if-absent" Phase 7 branch (withdrawn, D-19).

## Success Criterion 2: empirical baseline (heatmap OFF)

Measured this session, scratch only, nothing committed: Phase-3 viewer (no Phase 10 code) over `vite preview` and a local backend, one synthetic 4096x4096 pyramidal TIFF, headless Chromium (Playwright 1.63, chromium-1243), viewport 1440x900, 12 cycles of 6 wheel-zoom steps + 12-step drag + 6 zoom-out steps (~2,500 rAF callbacks, 770-990 of them busy, i.e. > 0.5 ms). Metric: duration of each wrapped `requestAnimationFrame` callback (proxy for `frame_main_ms`).

| DPR | busy callbacks | p50 ms | p95 ms | max ms | rAF interval p95 |
|---|---|---|---|---|---|
| 1 (run 1 / run 2) | 773 / 808 | 0.8 / 0.8 | **2.1 / 2.1** | 5.2 / 3.0 | 16.7 ms |
| 2 (run 1 / run 2) | 989 / 991 | 0.9 / 1.0 | **25.0 / 29.6** | 49.2 / 45.4 | 33.4 ms |

Reading: DPR 1 has ~14 ms of headroom (a single sub-rect `drawImage` plus a few thousand rects should fit). At DPR 2 the OSD canvas redraw alone exceeds the 16 ms budget and the display runs at ~30 fps, so D-53's rule ("heatmap-off p95 >= 16 ms => NOT MET, environment-limited") will trigger on the DPR 2 half. Caveats: proxy metric, one synthetic slide, software-rendered headless Chromium (GPU flags not tried; `[ASSUMED]` that they would not change this), machine under other load (about 4 GB of 15 GB RAM available, GPU in use). Recommendation: put the open question to the user now (see Open Questions 1) and have 10-02 capture this baseline with the real `frame_main_ms` hook before the layer lands, so the decision uses the real instrument.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | OpenCV's viridis interior equals matplotlib's (only the endpoints and one midpoint were checked against a remembered value) | Key Findings (smaller facts) | Slightly different colours than the legend claims; endpoint test would still pass |
| A2 | ColorBrewer rates PuOr colour-vision-deficiency safe | Key Findings | Contribution layer less accessible than assumed; D-07 already tasks the executor to check colorbrewer2.org |
| A3 | GPU-enabled Chromium flags would not rescue the DPR 2 budget | Success Criterion 2 | The "environment-limited" label might be avoidable; D-53 lets the executor retry with flags |
| A4 | Chromium's ICU renders vi-VN percent as `87,4%` the same as Node's | Pitfall 17 | EN/VI display differs from the fixture in the real browser; mitigated by one Playwright check |
| A5 | Headless Chromium rAF-callback duration is a fair proxy for `frame_main_ms` | Success Criterion 2 | Baseline could differ by a few ms; the real hook replaces it |
| A6 | `slide_00e926eeeac0623b` is the Phase 7 D-04 slide / a development-split slide | Key Findings F7 | If it is a test-split slide, D-55 must not use it (it skips instead); check at execution via the label CSV in memory |
| A7 | `--port` on the `vite preview` CLI overrides `preview.port` in the config (standard Vite behaviour; not run here; the existing `global.setup.ts` already relies on it for 4173) | Code Examples | Second preview would collide on 4173; the planner can drop the port from the config |
| A8 | The auto-generated `calibration.qualification` text always exists on trained cards | F3 | ModelCard must still render when absent (read defensively) |

## Open Questions

1. **Success criterion 2 at DPR 2.**
   - What we know: heatmap-off proxy p95 is 25-30 ms at DPR 2 and 2.1 ms at DPR 1 on this machine (F6).
   - What's unclear: whether the user wants the DPR 2 half to stay a hard gate (it will likely close "NOT MET, environment-limited") or to become informational with DPR 1 as the gate.
   - Recommendation: raise at plan approval; D-53 forbids the executor from changing the criterion on its own. Record the heatmap-off baseline in 10-02, before the layer exists.
2. **Who owns widening `allowed_data_terms` for the real card (F4)?**
   - What we know: D-37 lists two v0 entries; the real card needs more or a scoped `<details>`.
   - Recommendation: 10-01 (YAML) + 10-02 (ModelCard markup) decide together; prefer the `lang="en"` `<details>` for `label_source` with pattern entries for the GDC field names.
3. **AnalysisPanel confidence in VI (F8).**
   - Recommendation: switch its bars/labels to `formatPercent(numeric, lang)` in 10-03 task 1 and keep the backend display fields untouched for Phases 13/15; add a VI test.
4. **Which `confidence_bands` location is canonical (F3.3)?**
   - Recommendation: read top-level `confidence_bands` then `calibration.confidence_bands`; return `band = null` when neither has `[{label, min}]`.
5. **Phase 9 reader ordering (F10).**
   - Recommendation: give `load_attention` an id-based entry point at creation so 09-06 reuses it unchanged; if 09-06 lands first, wrap it per D-06.
6. **D-55 slide selection.**
   - Recommendation: the existing `inf_c76f1579b7631355` is the candidate; verify its patient is in `{train, val}` in memory only; record it in the SUMMARY by role label, not by ID (R-43 applies to committed JSON; UAT screenshots must be barcode-free).

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Node.js | frontend build/test, Playwright | yes | v24.18.0 | — |
| npm packages (React, Vite, Vitest, Playwright, OSD) | all frontend work | yes | see Standard Stack | — |
| `@types/node` | (would be needed for `node:fs`/`process` in `src/`) | **no** | — | JSON import; `loadEnv` (F1) |
| Playwright Chromium | E2E, perf, UAT | yes | chromium-1243, headless shell 1243 | — |
| Python backend venv | all backend/ai/experiments tests | yes | 3.12.3 | — |
| OpenSlide | thumbnails, patch image, tiles | yes | reported by `/api/health` as `1.4.6` (that is the string the health route returns) | — |
| PIL / OpenCV / NumPy / h5py / PyYAML | `wsi_ai.visualization`, safety texts | yes | 12.3.0 / 5.0.0 / 2.5.3 / 3.16.0 / 6.0.3 | — |
| PyTorch | attention probes (worker/CLI only) | yes in the backend venv (`import torch` succeeds) | not queried | — |
| CMU-1.svs + its manifest | D-54 | yes | `data/raw/CMU-1.svs`; `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74` present | — |
| Registered V0 + one real inference | D-55 | yes | see F7 | — |
| GPU | `--device cuda` attention CLI (optional) | yes | RTX 3050 Laptop 4 GB, ~1.7 GB in use | `--device cpu` (default) |
| RAM headroom | two backends + two previews + Chromium | tight | 15 GB total, ~4 GB available at probe time | `workers: 1`, base-2048 fixtures, RSS logging (already in D-52/risks) |
| `.env.example` write access | `WSI_EXPLAIN_CACHE_BYTES` | no (deny rule) | — | manual user step (already in `<user_actions>`) |

**Missing dependencies with no fallback:** none.
**Missing dependencies with fallback:** `@types/node` (F1).

## Validation Architecture

> `workflow.nyquist_validation` is `true` in `.planning/config.json`. This section feeds `10-VALIDATION.md`.

### Test Framework
| Property | Value |
|----------|-------|
| `wsi_ai` library | pytest 8, `src/ai/pyproject.toml` (`testpaths = ["tests"]`, `addopts = "-ra -q"`); 1587 tests collected today |
| Backend API | pytest + pytest-asyncio (`asyncio_mode = "auto"`), `fastapi.testclient.TestClient`; `src/backend/pyproject.toml`; 196 collected today; autouse `_isolate_wsi_env` in `conftest.py` |
| Experiments/CLIs | pytest, `experiments/pytest.ini` (loads `experiments/conftest.py`); 475 collected today |
| Frontend unit/component | Vitest 2.1.9 + jsdom 24.1.3 + @testing-library/react 15.0.7; `vite.config.ts` `test` block; 28 tests today; **jsdom has no canvas, ResizeObserver, `Image.decode`** (F9) |
| Browser E2E / perf / fault injection | Playwright 1.63.0, Chromium; single project today; `clean` + `seeded` projects from 10-03; needs `dist/` |
| Config files | `src/frontend/vite.config.ts`, `src/frontend/playwright.config.ts`, `src/frontend/src/test/setup.ts`, `experiments/pytest.ini` |
| Quick run (ai) | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_visualization_heatmap.py tests/test_synthetic_fixture.py tests/test_safety_texts_v0.py -q` |
| Quick run (backend) | `cd src/backend && .venv/bin/python -m pytest tests/test_explainability_api.py tests/test_screening_api.py tests/test_safety_texts_api.py tests/test_about_data_api.py -q` |
| Quick run (frontend) | `cd src/frontend && npx vitest run <changed test files>` |
| Full suites | `cd src/ai && ../backend/.venv/bin/python -m pytest` · `cd src/backend && .venv/bin/python -m pytest` · `cd experiments && ../src/backend/.venv/bin/python -m pytest tests` · `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| XAI-01 | grid/normalise/concentration/PNG/overview library; real-slide grid aligned | unit | `pytest tests/test_visualization_heatmap.py` (ai) | Wave 0 (10-01) |
| XAI-01 | endpoints, ETag/304 after fresh check, 409 stale, 404 hidden synthetic, privacy scan | API | `pytest tests/test_explainability_api.py` (backend) | Wave 0 (10-01) |
| XAI-01 (R) | real top-1 cell colour, summary grid equals manifest | real | `pytest tests/test_phase10_real_heatmap.py -rs` | Wave 0 (10-03 task 7) |
| XAI-02 | patch image after app restart, MAE < 3 vs `read_patch` -> LANCZOS 128 -> JPEG q85, 404 out of range | API | `pytest tests/test_explainability_api.py -k patch_image` | Wave 0 |
| XAI-03 | pure layer math; `drawImage` sub-rect, caption, hover, focus, no `clearOverlays` | unit/component | `npx vitest run src/features/wsi-viewer` | Wave 0 (10-02) |
| XAI-03 | toggle/opacity/threshold/hover/pan/coexistence on a real canvas | E2E | `npx playwright test --project seeded` (from 10-03; `npx playwright test` before) | Wave 0 (10-03) |
| XAI-03 | frame time p95 < 16 ms (DPR 1/2), tile p95 <= 1.10 x idle | perf | `heatmap-perf.spec.ts`; `python experiments/benchmarks/heatmap_overhead.py ...` | Wave 0 (10-03) |
| XAI-04 | screening/card projection incl. real-card shape, scope text from safety texts, calibrated via `model_confidence` | API | `pytest tests/test_screening_api.py` | Wave 0 (10-01) |
| XAI-04 | every D-36 row + precedence | unit/component + E2E | `npx vitest run src/features/screening`; `screening.spec.ts`, `screening-clean.spec.ts` | Wave 0 (10-02/10-03) |
| XAI-05 | key parity, NFC, fixture-driven `formatPercent`, html lang, UNVERIFIED markers | unit | `npx vitest run src/i18n` | Wave 0 (10-02) |
| XAI-05 | safety texts v0: 12 keys, parity, forbidden terms only negated, torch-free | unit + API | `pytest tests/test_safety_texts_v0.py` (ai); `tests/test_safety_texts_api.py` (backend) | Wave 0 (10-01) |
| XAI-06 | Spearman, randomisation cascade, deletion vs random, stability, no lock import | unit | `pytest tests/test_attention_checks.py` (ai) | Wave 0 (10-03) |
| XAI-06 | CLI refuses `--split test` (exit 4), blank split fail-closed, paths, GPU order, privacy scan | CLI | `cd experiments && pytest tests/test_attention_checks_cli.py` | Wave 0 (10-03) |
| SC1 | real alignment, toggle/fade/threshold/hover/gallery-pan/coexist | real UAT + E2E | UAT screenshots (cropped, barcode-checked) + `screening.spec.ts` | 10-03 task 7 |
| SC2 | 30k-cell frame/tile gates | perf | as XAI-03 perf row | 10-03 |
| SC3 | Screening content and state matrix | vitest + Playwright | as XAI-04 rows | 10-02/10-03 |
| SC4 | EN<->VI chrome and `<html lang>`, persisted, UNVERIFIED | vitest + Playwright | `i18n.test.tsx`; `screening.spec.ts` "EN<->VI" | 10-02/10-03 |
| R-44 | shared fixture, trap rows, `RangeError` | vitest | `npx vitest run src/i18n -t "shared confidence fixture"` | 10-02 |
| R-49 | no grant path | pytest + grep | `test_cli_refuses_test_split_without_grant`, `test_attention_library_split_agnostic_no_lock_import`, the exit grep | 10-03 |
| R-43 | committed benchmark JSON clean and schema-registered | pytest | `cd experiments && pytest tests/test_benchmark_json_hygiene.py` | exists; edit in 10-03 |
| Invariants | single `INFERENCE_PIPELINE_VERSION = ` hit; no `clearOverlays`; `style: "percent"` only in `format.ts`; no About-data copy; import guard | grep + pytest | the greps in CONTEXT's exit checklist; `pytest tests/test_analysis_api.py -k does_not_import_torch` | CONTEXT |

### Sampling Rate
- **Per task commit:** the layer's quick command above (ai/backend quick runs complete in seconds to tens of seconds; vitest per file well under 30 s).
- **Per plan (wave) merge:** the full suite of every layer the plan touched; 10-02 also `npx tsc --noEmit && npx vite build && npx playwright test` (rebuild before Playwright).
- **Phase gate:** all four suites green with new counts recorded, both benchmark JSONs scanned, real test not skipped, UAT screenshots present, before `/gsd-verify-work`.

### Wave 0 Gaps
- [ ] `src/frontend/src/test/setup.ts`: shims for `ResizeObserver`, canvas 2D context stub (records `drawImage`), `Image.prototype.decode` (not in CONTEXT's file list; F9).
- [ ] `experiments/tests/test_benchmark_json_hygiene.py`: register `heatmap-overhead/1.0` and `heatmap-frame-time/1.0` in `MEASUREMENT_SCHEMAS` or omit `schema` in the JSON (F5).
- [ ] A **real-card-shaped** fixture card (strings copied from the registered V0 card: `class_display_names` with `vi_review`, `n_slides: null`, dict `n_patients`, `label_source`, `task_name`, `calibration.qualification`) for `test_screening_api.py`, `ScreeningOutput.test.tsx`, `ModelCard.test.tsx` (F3/F4).
- [ ] `write_synthetic_inference` (D-50) is the dependency of nearly every other new test; schedule it first in 10-01 (CONTEXT task 2 already does).
- [ ] No test-framework installs are needed.

## Security Domain

> `security_enforcement` is enabled (`workflow.security_enforcement: true`, ASVS level 1, block on high).

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (local single-user research tool; no auth exists, `[ASSUMED]` per PROJECT scope) | — |
| V3 Session Management | no | — |
| V4 Access Control | partial | opaque IDs only; synthetic models hidden unless `allow_synthetic_models`; hidden-synthetic 404 precedes the staleness 409 (D-08) |
| V5 Input Validation | yes | FastAPI `Query(pattern=..., ge=, le=)`, `INFERENCE_ID_PATTERN`, `EXTRACTION_ID_PATTERN`, `MODEL_ID_PATTERN`, class-name validation for `contribution:<class>`; frontend `INFERENCE_ID_RE` before any fetch; `localStorage` values read against an allowlist |
| V6 Cryptography | no | sha256 is for ETag/content identity only, never a security control; no hand-rolled crypto |
| V7 Error handling / logging | yes | error bodies `{error:{code,detail}}` with no paths; card-validation messages pass `scan_public_payload` (max 3); the real exception text of a `CheckpointError` is never returned (D-20) |
| V8 Data protection | yes | `wsi_ai.privacy.scan_public_payload` on every JSON body, error body, committed benchmark JSON and attention-checks JSON; `patient_key` only; UAT screenshots checked for barcodes; `TCGA-` in the UI is a defect |
| V10 Malicious code / supply chain | yes | no new dependencies; `yaml.safe_load`; no `dangerouslySetInnerHTML` |
| V12 Files and resources | yes | no user-supplied paths; manifest/result/slide paths derived from validated IDs; `read_patch` and thumbnail only through leased handles |
| V13 API | yes | GET-only routes; CORS methods stay `GET, HEAD, OPTIONS, POST` (`main.py`); `Cache-Control: private` on JSON and images |
| V14 Configuration | yes | one new env setting (`WSI_EXPLAIN_CACHE_BYTES`); user adds it to `.env.example` |

### Known Threat Patterns for this stack
| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal via `inference_id`, `extraction_id`, `model_id` | Tampering / Info disclosure | regex validation before any disk access; `extraction_id` re-validated after reading `result.json` (D-08 step 7) |
| Resource exhaustion via many `layer`/`norm`/`top_pct`/`max_size` combinations | DoS | bounded enums and ranges; validate before keying the cache; `ByteLRU` byte budget; `max_size` <= 2048; `patch_index` bounds -> 404 |
| Overview/patch reads holding the slide lock | DoS (self-inflicted) | thumbnail LRU; D-54 gate; cold-read measurement |
| Leakage of TCGA barcodes/GDC UUIDs/paths/internal IDs through JSON, errors, benchmarks, screenshots | Info disclosure | `scan_public_payload` (+ `forbid_internal_ids=True` for committed JSON); role labels `cmu1`/`dense`; screenshot review |
| Stale or hidden result revealed through status-code ordering or a cached 304 | Info disclosure | D-08 order; 304 only after the freshness check; JSON `private, no-cache` |
| XSS through safety texts, card fields, acknowledgement strings | Tampering | React text nodes only; texts are packaged/validated data; render strings with `lang` attributes, never as HTML |
| Malformed YAML / hostile text file | Tampering | `yaml.safe_load`; startup error on load failure, UI hides screening output (`texts_unavailable`) |
| Held-out test contamination via the attention CLI | Tampering / Repudiation | CLI `--split dev` only, exit 4 on test or unknown split, no lock import, no new flags (R-49) |
| Prototype-pollution / dynamic key abuse in `t(key)` | Tampering | `MessageKey` is a closed union; interpolation values stringified, never evaluated |

## Project Constraints (from CLAUDE.md / AGENTS.md)

`CLAUDE.md` defers to `AGENTS.md`; there is no `.claude/skills` or `.agents/skills` directory in the repo. Actionable directives (the planner must verify compliance; none contradicts CONTEXT):
- IDs, never paths, in APIs (`slide_id`, `extraction_id`, `feature_id`, `model_id`, `inference_id`, `job_id`); coordinates are level-0 pixels, top-left origin; MPP/magnification from metadata only.
- One implementation: algorithms live in `wsi_ai`, the backend orchestrates, `experiments/` imports; **the FastAPI process must not import torch (tested)**; heavy work only in worker processes.
- Phase 2 manifests are read/written only through `wsi_ai/imaging/patch_manifest.py`.
- Models only from the trusted registry, `weights_only` loading, contract-checked; no trained model -> "Model unavailable — training/checkpoint required."
- Labels are explicit and validated; patient-grouped splits; **test set evaluated once**; synthetic fixtures never reported as performance.
- TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through `wsi_ai.privacy`; acknowledgement and citation texts come from the `wsi_ai.datasets.tcga_nsclc` constants, never retyped.
- Paths come from `WSI_*` (absolute only) or the repo root (`wsi_ai.runtime.paths`); never CWD-relative.
- Every GPU consumer holds the lease (`gpu_busy`, exit 5; never a silent CPU fallback).
- Verification commands per `AGENTS.md`; update `docs/TODO.md`, `AGENTS.md` and only affected docs after the milestone; never commit secrets, patient data, slides, embeddings or checkpoints.
- Agents cannot write `.env.example` (deny rule): the setting is a manual user step.

## Sources

### Primary (HIGH confidence; read or run this session)
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` (all 1,281 lines) and `10-REVIEWS.md`; `.planning/research/SUMMARY.md` (R-19, R-44, R-47, R-49); `.planning/ROADMAP.md` (Phase 10, track A); `.planning/REQUIREMENTS.md` (XAI-01..06); `.planning/STATE.md`; `.planning/config.json`.
- Code: `src/ai/wsi_ai/{privacy,inference/results,inference/pipeline,models/model_card,models/model_registry,models/abmil,models/checkpoint,imaging/patch_manifest,imaging/patch_extraction,imaging/tissue_detection,evaluation/stats,evaluation/run_manifest,evaluation/test_lock,runtime/paths,runtime/gpu_lease,tasks/labels,datasets/tcga_nsclc}.py`; `src/ai/pyproject.toml`; `src/backend/app/{main,errors}.py`, `app/api/deps.py`, `app/api/routes/{tiles,tissue,patches,analysis}.py`, `app/core/config.py`, `app/services/{analysis_service,slide_manager,slide_registry,tissue_service,patch_service}.py`, `src/backend/tests/{conftest,test_analysis_api,test_phase7_real_tcga}.py`; `src/frontend/{package.json,tsconfig.json,vite.config.ts,playwright.config.ts,index.html}`, `src/frontend/src/{App,main}.tsx`, `features/{wsi-viewer,analysis}/*`, `services/api.ts`, `styles/global.css`, `tests/browser/{global.setup,viewer.spec}.ts`; `experiments/tests/test_benchmark_json_hygiene.py`, `experiments/benchmarks/viewer_responsiveness.py`; `perf_results/phase3_viewer_responsiveness.json`; `docs/{DECISIONS,TODO,phase3-report}.md`; `.planning/phases/09-*/{09-CONTEXT,09-06-PLAN}.md`.
- `src/frontend/node_modules/openseadragon/build/openseadragon/openseadragon.js` 4.1.1 (`updateOnce`, `drawWorld`, `pixelFromPoint`) and `vite/dist/node/chunks/dep-BK3b2jBa.js` (`loadEnv`).
- Real artifacts (read-only): the registered V0 `model_card.json`, `inf_c76f1579b7631355/{result.json,attention.h5}` and its `patch_manifest.json`.
- Scratch experiments (this session): `tsc`/`vitest` probes for F1/F9 and the 13-row fixture check; Playwright rAF probe at DPR 1/2; numpy/gzip/Pillow size and determinism checks; WCAG contrast computation.

### Secondary (MEDIUM confidence)
- [CITED: github.com/d3/d3-scale-chromatic `src/diverging/PuOr.js`] PuOr-11 hex values.
- [CITED: playwright.dev/docs/network] `route.fetch()` + `route.fulfill({response, body, headers})`; the page gives no hold/delay example, so the `loading` row's held response (Claude's discretion) is by design a deferred promise resolved after the assertion.

### Tertiary (LOW confidence)
- Training knowledge only, tagged `[ASSUMED]` above: ColorBrewer CVD rating of PuOr (A2), matplotlib interior equality for viridis (A1), Chromium ICU parity (A4), effect of GPU flags (A3).

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH, all versions read from installed packages; no new packages.
- Architecture: HIGH, follows CONTEXT; every cited anchor re-read and drift recorded.
- Upstream status: HIGH, each interface opened this session; Phase 9 items correctly PLANNED-ONLY.
- Pitfalls: HIGH for F1-F5/F7/F9 (reproduced), MEDIUM for F6 (proxy measurement) and for Chromium-specific behaviour (A4).

**Research date:** 2026-10-17
**Valid until:** about 7 days or until Phase 8 plan 18 / any Phase 9 plan lands, whichever is first (the drift register and test counts move with them); the contract-level findings (F1-F5, F7, F9) are stable until the files they cite change.
