---
phase: 10-explainability-screening-output-ui
reviewed: 2026-10-20T00:00:00Z
depth: standard
files_reviewed: 120
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/TODO.md
  - experiments/attention_checks.py
  - experiments/benchmarks/heatmap_frame_time.json
  - experiments/benchmarks/heatmap_overhead.json
  - experiments/benchmarks/heatmap_overhead.py
  - experiments/benchmarks/record_frame_time.py
  - experiments/tests/test_attention_checks_cli.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_heatmap_overhead.py
  - experiments/tests/test_record_frame_time.py
  - src/ai/pyproject.toml
  - src/ai/tests/fixtures/model_card_v0_shape.json
  - src/ai/tests/test_attention_checks.py
  - src/ai/tests/test_safety_texts_v0.py
  - src/ai/tests/test_synthetic_fixture.py
  - src/ai/tests/test_visualization_heatmap.py
  - src/ai/wsi_ai/evaluation/attention_checks.py
  - src/ai/wsi_ai/generation/__init__.py
  - src/ai/wsi_ai/generation/safety_texts.py
  - src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml
  - src/ai/wsi_ai/inference/attention_probes.py
  - src/ai/wsi_ai/inference/synthetic_fixture.py
  - src/ai/wsi_ai/visualization/__init__.py
  - src/ai/wsi_ai/visualization/colormaps.py
  - src/ai/wsi_ai/visualization/heatmap.py
  - src/backend/app/api/deps.py
  - src/backend/app/api/routes/assistant.py
  - src/backend/app/api/routes/explainability.py
  - src/backend/app/api/routes/screening.py
  - src/backend/app/core/config.py
  - src/backend/app/errors.py
  - src/backend/app/main.py
  - src/backend/app/schemas/assistant.py
  - src/backend/app/schemas/explainability.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/explainability_service.py
  - src/backend/app/services/render_cache.py
  - src/backend/app/services/screening_service.py
  - src/backend/scripts/seed_e2e_fixture.py
  - src/backend/tests/test_about_data_api.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_explainability_api.py
  - src/backend/tests/test_fresh_inference.py
  - src/backend/tests/test_phase10_real_heatmap.py
  - src/backend/tests/test_safety_texts_api.py
  - src/backend/tests/test_screening_api.py
  - src/backend/tests/test_seed_e2e_fixture.py
  - src/backend/tests/test_tcga_redaction.py
  - src/frontend/index.html
  - src/frontend/playwright.config.ts
  - src/frontend/src/App.test.tsx
  - src/frontend/src/App.tsx
  - src/frontend/src/components/StatusBar.tsx
  - src/frontend/src/components/Tabs.test.tsx
  - src/frontend/src/components/Tabs.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.test.tsx
  - src/frontend/src/features/analysis/AnalysisPanel.tsx
  - src/frontend/src/features/processing/ProcessingPanel.tsx
  - src/frontend/src/features/screening/AboutData.test.tsx
  - src/frontend/src/features/screening/AboutData.tsx
  - src/frontend/src/features/screening/HeatmapControls.test.tsx
  - src/frontend/src/features/screening/HeatmapControls.tsx
  - src/frontend/src/features/screening/ModelCard.test.tsx
  - src/frontend/src/features/screening/ModelCard.tsx
  - src/frontend/src/features/screening/OverviewThumbs.test.tsx
  - src/frontend/src/features/screening/OverviewThumbs.tsx
  - src/frontend/src/features/screening/ScreeningOutput.test.tsx
  - src/frontend/src/features/screening/ScreeningOutput.tsx
  - src/frontend/src/features/screening/ScreeningTab.test.tsx
  - src/frontend/src/features/screening/ScreeningTab.tsx
  - src/frontend/src/features/screening/TopPatchGallery.test.tsx
  - src/frontend/src/features/screening/TopPatchGallery.tsx
  - src/frontend/src/features/screening/UnverifiedMark.tsx
  - src/frontend/src/features/screening/fixtures.ts
  - src/frontend/src/features/screening/screeningState.test.ts
  - src/frontend/src/features/screening/screeningState.ts
  - src/frontend/src/features/screening/useAboutData.ts
  - src/frontend/src/features/screening/useAttentionSummary.ts
  - src/frontend/src/features/screening/useHeatmap.test.ts
  - src/frontend/src/features/screening/useHeatmap.ts
  - src/frontend/src/features/screening/useKeyedResource.ts
  - src/frontend/src/features/screening/useModelCard.ts
  - src/frontend/src/features/screening/useScreening.test.tsx
  - src/frontend/src/features/screening/useScreening.ts
  - src/frontend/src/features/screening/useScreeningTabData.ts
  - src/frontend/src/features/slide-browser/SlideBrowser.tsx
  - src/frontend/src/features/slide-metadata/MetadataPanel.tsx
  - src/frontend/src/features/wsi-viewer/WSIViewer.test.tsx
  - src/frontend/src/features/wsi-viewer/WSIViewer.tsx
  - src/frontend/src/features/wsi-viewer/heatmapLayer.test.ts
  - src/frontend/src/features/wsi-viewer/heatmapLayer.ts
  - src/frontend/src/i18n/I18nProvider.tsx
  - src/frontend/src/i18n/LanguageReviewNotice.tsx
  - src/frontend/src/i18n/LanguageToggle.tsx
  - src/frontend/src/i18n/chrome.test.tsx
  - src/frontend/src/i18n/en.ts
  - src/frontend/src/i18n/format.ts
  - src/frontend/src/i18n/i18n.test.tsx
  - src/frontend/src/i18n/index.ts
  - src/frontend/src/i18n/review.ts
  - src/frontend/src/i18n/safetyTexts.ts
  - src/frontend/src/i18n/vi.ts
  - src/frontend/src/main.tsx
  - src/frontend/src/services/api.test.ts
  - src/frontend/src/services/api.ts
  - src/frontend/src/styles/global.css
  - src/frontend/src/styles/screening.css
  - src/frontend/src/test/safetyTerms.ts
  - src/frontend/src/test/setup.test.ts
  - src/frontend/src/test/setup.ts
  - src/frontend/tests/browser/global.setup.ts
  - src/frontend/tests/browser/heatmap-perf.spec.ts
  - src/frontend/tests/browser/screening-clean.spec.ts
  - src/frontend/tests/browser/screening.spec.ts
  - src/frontend/tests/browser/viewer.spec.ts
  - src/frontend/vite.config.ts
findings:
  critical: 3
  warning: 33
  info: 30
  total: 66
status: issues_found
---

# Phase 10: Code Review Report

**Scope:** the 120 files changed in Phase 10 execution (`5d89ecb..HEAD`, excluding `.planning/`), which matched the union of the 32 SUMMARY `key-files` exactly. The workflow's default diff base (oldest `(10)`-scoped commit, the pre-execution research commit `2560519`) would have pulled in 66 Phase 09 files already covered by 09-REVIEW.md, so the execution-start commit was used instead.

**Method:** standard depth, four parallel `gsd-code-reviewer` passes, one per area; finding ids carry the area prefix (`CR-AI-01`, `WR-BE-03`, ...).

| Area | Scope | Critical | Warning | Info |
|---|---|---|---|---|
| BE | Backend API, services, seeder, backend tests, and docs (AGENTS.md, docs/*) | 0 | 6 | 7 |
| AI | src/ai (visualization, safety texts, attention checks, synthetic fixture) and experiments (attention-check CLI, benchmarks) | 1 | 9 | 9 |
| FS | Frontend Screening feature (src/frontend/src/features/screening/*) | 0 | 8 | 6 |
| FE | Frontend core: viewer + heatmap layer, i18n runtime, API client, App wiring, other migrated panels, Playwright harness, Vite config | 2 | 10 | 8 |
| **Total** | 120 files | **3** | **33** | **30** |

**Known items not counted** (recorded elsewhere): D-54 tile gate (a) NOT MET (10-30; gap plan pending), duplicate ImageNet note in the model card, sticky banner overlap, HUD zoom readout lag, heatmap over the OSD mini-map, native resize grip untested with a real mouse, AnalysisPanel non-percent decimals, `.env.example` additions (user action).

## Summary

### Area BE

The backend explainability and screening API is in good shape on the focus areas. I traced each of them and found no blocker.

- **Freshness ordering:** `require_fresh_inference` is the first statement of every inference route and of `ScreeningService.screening`. Within it, the hidden-synthetic 404 comes before the stale 409. Both come before any cache lookup or `If-None-Match` compare.
- **Id guards:**
  - `INFERENCE_ID_PATTERN` is applied with `fullmatch`.
  - `EXTRACTION_ID_PATTERN` is re-checked before `manifest_dir` is built.
  - `MODEL_ID_PATTERN` plus `resolve_dir`'s parent check closes path traversal on the model-card route.
- **Privacy:**
  - Exception text never reaches public bodies. `HeatmapUnavailableError` carries only the `reason`, and card errors use fixed messages or privacy-scanned messages.
  - `validate_model_card` itself runs `scan_public_payload` over the whole card, so the pass-through blocks (`protocol`, `calibration`, `bias_checks`, `metrics.cv`) are covered.
- **Cache thread-safety:** the `ByteLRU` and `ObjectLRU` operations are all lock-guarded, and cache keys are built only from validated parameters.
- **Inference id reuse:** inference ids embed `slide_version` through the feature id, so a render cache keyed without `slide_version` cannot serve a stale render after a slide replacement.
- **Test count:** the 316 backend test count in the docs matches `pytest --collect-only`.

The problems below are mostly consistency and robustness gaps:
- one 304 path that does not confirm what the 200 path would validate;
- an incomplete screening ETag;
- unbounded cold-thumbnail cardinality made worse by the lack of a double-check under `entry.lock`;
- an unguarded destructive seeder;
- stale or contradictory documentation;
- a few tests that cannot fail.

The known items (D-54 gate (a), `.env.example`, pre-existing ruff I001/B905) are not re-reported. WR-BE-04 is distinct from D-54 but compounds it.

### Area AI

The heatmap numerics (`normalize`, `descending_rank`, `top_pct_mask`, `top_k`/`bottom_k`, LUT indexing, `render_rgba`, `compose_overview`) are largely sound. I traced them on ties, empty and single-element inputs and NaN. NaN is rejected rather than rendered. The LUT index `rint(clip(v) * 255)` stays in 0..255, and the grid derivation guards misalignment and duplicate cells. Torch-free import claims hold: I confirmed that `wsi_ai.evaluation.attention_checks` pulls in neither torch nor scipy. The committed benchmark JSONs and the card fixture carry no `slide_`/`ext_`/`inf_`/`job_` identifiers, paths or host names. `yaml.safe_load` is used and the version string cannot traverse paths.

The main concern is the dev-only CLI's held-out refusal (R-49, XR-15). It can be bypassed when the registered model is synthetic and a trained fold checkpoint is supplied without a label CSV (CR-AI-01). The other concerns:

- Cluster-bootstrap CIs are reported without a minimum-cluster guard.
- The first randomisation-cascade stage is a no-op by construction.
- The safety-text forbidden-term rule is much narrower than its documentation and is enforced only in tests.
- The frame-time "MET" status and the busy-fraction metric overstate what was measured.
- Several tests cannot fail or leave the XR-15 patient-leakage branch uncovered.

Known items (D-54 tile gate (a) NOT MET, negative heatmap-on/off frame delta, I001/UP031 ruff findings) are not re-reported.

### Area FS

Area: the Screening tab (React/TypeScript). I read every listed source file in full, skimmed the tests, and read `App.tsx`, `api.ts` and `i18n/safetyTexts.ts` for the cross-file facts.

The core honesty design holds up under adversarial reading.

- **D-36 matrix.** `deriveScreeningState` returns `ready` only when all of the following hold: texts present, slide selected, status loaded, a ready extraction, a model, no active job, a result, no screening error, and `screening.inference_id === result.inference_id`. Every other path returns `synthetic:false` and `heatmap:"hidden"`. `ScreeningOutput` renders the headline and the percentages only inside `ReadyCard`. `ScreeningTab` gates the overview, controls and gallery on `ready`. `App.tsx` independently gates the viewer heatmap on `ready`, `shown` and a non-empty `heatmap_caption`.
- **Stale and other-language responses.** `useKeyedResource` returns `loading` (never the old data) while the key differs from the settled key. Late responses are dropped by the cancelled flag. Screening is keyed by inference id and language, and the summary by inference id. `useHeatmap` also re-checks `summary.inference_id`.
- **XSS and unsafe style/URL.** No raw HTML anywhere. Every server string is a React text node. `SAFE_COLOUR_RE` is anchored, so a trailing newline cannot slip through, and the injection test is a real one. Image URLs are built only through the `INFERENCE_ID_RE`-guarded builders, and the layer is passed through `encodeURIComponent`.
- **Object URLs.** There are none. The heatmap PNG is a same-origin URL, so nothing needs revoking.

No BLOCKER-class defect was found. The warnings below are one place where a heatmap image can render without its caption, honesty qualifications that are conditional on other requests, no recovery from transient failures, a case-sensitive licence flag, and two test-adequacy gaps in the race-condition tests. Known items from the task description are not re-counted.

### Area FE

The frontend area was reviewed at standard depth: the WSIViewer canvas layer, the heatmapLayer geometry, the i18n runtime, the API client, App wiring, the Playwright harness and the Vite config. screening.css was only checked for the selectors the viewer depends on. The full text of the larger spec and test files was not read, only their structure, assertions and fixtures.

What holds up:
- heatmapLayer geometry is correct at its boundaries: floor/ceil culling, exclusive far edge, `cellAt` for negative fractions, stride-area cells for overlapping grids, `expandRect` clamping.
- `formatPercent` is correct, including the half-up pre-quantisation via `toFixed(digits+2)`, negative zero, and the 0.6785 and 0.9995 traps.
- The inference-id guard cannot be bypassed: `^inf_[0-9a-f]{16}$` has no multiline flag, and every URL builder goes through `guardInferenceId`.
- Tab persistence is allowlisted, and every panel stays mounted.
- EN/VI catalogues have 261 keys each with identical placeholder sets (checked by script).
- No Vietnamese forbidden term appears in vi.ts outside the allowed negation.

Two defects need fixing before ship:
- **CR-FE-01:** the App's stale-selection guard can be bypassed on a slide switch, because AnalysisPanel stamps the previous slide's status with the new slide id.
- **CR-FE-02:** the viewer pins rank labels of off-screen outlines to the canvas edges. This happens in the main "Show in viewer" flow.

The remaining findings are viewer lifecycle leaks, a stale tooltip, a defeated memo, harness isolation gaps and test-reliability issues.

## Critical Issues

### CR-AI-01: Held-out guard can be skipped when the main model is synthetic and a fold model is trained

**File:** `experiments/attention_checks.py:351-352` (also `364-368`, `344-346`)
**Issue:** The only rule that forces `--label-csv` (and therefore the train/val proof) is `contract.provenance != PROVENANCE_SYNTHETIC`. That looks only at the registered model, not at the fold checkpoints. `provenances` (line 344) already holds the union, but it is not used for this rule.

Prerequisites:
1. The registered model is synthetic.
2. One or more `--fold-checkpoint` directories are trained models with the same `encoders` and `label_mapping`.
3. No `--label-csv` is given.

Result: `dataset` is `None`, `_require_dev_slides` is skipped, and `split_check` is `"not_performed"`. The trained fold models then run `attention_for_bag` and `deletion_probe` on whatever slide's feature cache the synthetic inference points at. That includes a held-out slide, because a synthetic model can be run on any slide through the API. No grant, lock or count is touched.

The run is also labelled `SYNTHETIC-TESTED` (line 371) although real model weights were exercised. The module docstring and the XR-15/R-49 claim ("a slide whose split is test, blank or missing exits 4") do not hold for this path. The prerequisites are deliberate misuse, but the fix is one line.
**Fix:**
```python
# a synthetic run is exempt from the split proof only when EVERY model involved is synthetic
if args.label_csv is None and provenances != {PROVENANCE_SYNTHETIC}:
    raise CliError(EXIT_CONFIG, "config", "a trained model needs --label-csv to prove the development split.")
```
Add a regression test with a synthetic main model, a trained fold and no CSV. It must exit 2 (or 4) and write no run directory. Consider also computing `honesty` as the least honest level over all models rather than `SYNTHETIC-TESTED` whenever any one is synthetic.

### CR-FE-01: Stale-selection guard is bypassed on slide switch, so slide A's prediction is rendered for slide B

**File:** `src/frontend/src/features/analysis/AnalysisPanel.tsx:172-190` (consumer: `src/frontend/src/App.tsx:59-65`)

**Issue:** App trusts `reportedSelection.slideId === selectedId` to drop stale selections. The comment says "a stale one is never used, so no old result leaks". The producer breaks that guarantee. On a slide switch A to B, AnalysisPanel renders once with `slideId = B` and `status` still holding A's `AnalysisStatusResponse`. The reset effect (`setStatus(null)`) only takes effect on the next render.

The report effect runs in the same commit, because `slideId` is in its deps. Its closure holds `slideId = B`, `status = A.status`, and A's `selectedExtraction`, `selectedModel` and `result`. It therefore calls `report({ slideId: B, status: A, result: A, ... })`. App's guard passes, since the ids match.

`useScreening`, `useAttentionSummary` and `useHeatmap` are keyed by `result.inference_id`, which is still A's. `useKeyedResource` returns the already-settled A data. `deriveScreeningState` can then reach `ready`, so for at least one committed render the Screening tab shows slide A's predicted subtype and confidence under slide B. A heatmap and outlines for A are also handed to the viewer. The next render (`status = null`) corrects it, but that render is a Default-lane update scheduled from a passive effect, so it can paint after the stale one.

The P6 / T-10-18-01 principle that output is never shown for a stale selection is violated. No test covers it: App.test has no slide-switch case and AnalysisPanel.test never switches slides mid-flight.

**Fix:** make the producer slide-consistent and add a regression test. Derive `status` for the current slide only:
```tsx
// AnalysisPanel.tsx: right after the status state
const statusForSlide = status !== null && status.slide_id === slideId ? status : null;
// ...use `statusForSlide` everywhere `status` is used to derive extractions, models, result, jobs
// and in the report effect (and in its dep list).
```
As defence in depth, make the App guard check the payload as well:
```tsx
reportedSelection !== null &&
  reportedSelection.slideId === selectedId &&
  (reportedSelection.status === null || reportedSelection.status.slide_id === selectedId)
```
Add an App-level test: render with slide A ready, select slide B, and assert `screening-output` is absent in every committed render.

### CR-FE-02: Rank labels of off-screen outlines are pinned to the canvas edges (ghost labels)

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:716-738` (clamp at 732-733)

**Issue:** The label loop only skips rects narrower than 24 px (`b.w < 24`). It never checks that the rect intersects the canvas. The label origin is then clamped into the canvas:
`px = clamp(b.x, 0, cssW - pw)`, `py = clamp(b.y, 0, cssH - ph)`.

An outline entirely off-screen has `w >= 24` whenever the user is zoomed in, so it gets a rank label glued to the nearest canvas edge or corner. This happens in the primary flow. After "Show in viewer", the view is fitted to a 4x region, so the other 35 outlines are off-screen but each is hundreds of px wide on screen. Up to 35 stacked "2", "3", ... chips appear along the edges, falsely suggesting patches at those positions. The "clamped inside the canvas" intent only makes sense for partially visible rects.

The unit test "outlines draw dual rings and a rank label" only uses on-screen boxes, so this is untested.

**Fix:** skip labels (and ideally the stroke passes) for boxes that do not intersect the canvas:
```ts
const visible = (b: Box) => b.x + b.w > 0 && b.y + b.h > 0 && b.x < cssW && b.y < cssH;
// in the label loop:
if (b.w < 24 || !visible(b)) continue;
```
Add a test with one on-screen and one off-screen outline asserting a single `fillText`.

## Warnings

### WR-BE-01: Summary route answers 304 without confirming the attention data still validates

**File:** `src/backend/app/api/routes/explainability.py:36-47`
**Issue:** `get_attention_summary` computes the ETag and compares `If-None-Match` right after `require_fresh_inference`. It never calls `svc.load_validated(fresh)`. The sibling routes (heatmap.png, cells, patches image, overview heatmap) validate the attention, manifest and alignment before the 304 compare, so a 304 there only confirms a body that would be served now.

For summary, a client that holds a cached summary ETag gets `304` even after `attention.h5` is deleted, corrupted or misaligned. That is exactly the case where the 200 path would answer `409 heatmap_unavailable`. The UI revalidates the summary first and uses it to hide heatmap images, so a stale 304 keeps the heatmap visible while the heatmap image routes answer 409. `ARCHITECTURE.md` also claims a 304 is "only ever for an inference that is fresh right now" and draws the flow as validate, then ETag, then 304, uniformly for the five routes.

No test covers 304 on summary at all (see IN-BE-05).
**Fix:**
```python
fresh = svc.analysis.require_fresh_inference(inference_id)
svc.load_validated(fresh)   # same guard as heatmap.png / cells / patches image
etag = svc.etag(inference_id, "attention/summary", {"k": k, "bottom": bottom})
```
Add a test: GET summary, remove `attention.h5`, then GET with `If-None-Match` and expect 409 `heatmap_unavailable`.

### WR-BE-02: `sc1-` screening ETag does not cover the heatmap block or the card failure reason

**File:** `src/backend/app/services/screening_service.py:430-432` (ETag), `:376-399` (heatmap block), `:289-296` (card reason); `src/backend/tests/test_screening_api.py:633-668`
**Issue:** The `sc1-` ETag hashes `inference_id | lang | card_sha256-or-"none" | texts_sha256 | schema`. The body also depends on two things the ETag does not capture:
- **Card reason.** `model_card.reason` is `model_card_not_found`, `model_card_invalid` or `model_unavailable`. All three map to `card_sha256 = None`, hence the same `"none"` ETag. A client holding the ETag from the "invalid card" state gets a 304 after the card is deleted or the model is hidden, and keeps showing the old reason.
- **Heatmap block.** `heatmap.available`, `reason`, `layers` and `patch_count` are recomputed per request from `attention.h5` and the manifest. They are not in the ETag. If the attention file is removed or repaired, the ETag is unchanged and the 304 confirms a body that is no longer accurate.

`test_screening_etag_changes_when_card_replaced` even asserts that the "no card" ETag stays stable, which pins the gap.
**Fix:** hash the variable parts of the body, for example `card_sha256 or f"none:{card_reason}"` plus `heatmap["available"]`, `heatmap["reason"]` and `heatmap["patch_count"]`. The simplest robust option is to derive the ETag from the serialized validated body (`sha256(json bytes)[:16]`) combined with the schema version, so it can never drift from the content. Extend the test to flip the heatmap and card-reason states and expect 200.

### WR-BE-03: `seed_e2e_fixture.py` silently deletes and overwrites files in whatever directory it is pointed at

**File:** `src/backend/scripts/seed_e2e_fixture.py:96-107` (`_write_slide`, `_reset_processed`), `:215-241` (`seed`), `:243-262`; claim in `docs/DEV_GUIDE.md` ("touches only its own slides")
**Issue:** For each of the seven names, `_write_slide` runs `path.unlink(missing_ok=True)` on `<data_dir>/<name>.tif`. `_reset_processed` runs `shutil.rmtree(processed_dir / slide_id, ignore_errors=True)`. There is no guard against the target being a real data directory. Typing `--data-dir data/raw --processed-dir data/processed --models-dir data/models/checkpoints --out ...` (the four-flag form is documented) would delete a real `sample.tif`, `dense.tif`, `stale.tif` and so on, together with that slide's real manifests and inference results. It would also write synthetic checkpoints into the real registry. `ignore_errors=True` hides partial failures. The DEV_GUIDE claim "touches only its own slides" is only true on a dedicated root.
**Fix:** refuse to run unless each target directory is empty, does not exist yet, or contains only previously seeded files. A simple form is a `.seed_e2e_fixture` marker file written on first seed and required on re-seed. Alternatively, refuse any target equal to or inside the configured `Settings.resolved_data_dir`, `resolved_processed_dir` or `resolved_models_dir`, and require `--force` otherwise. Add a negative test that a pre-existing unrelated `sample.tif` is not deleted without the override. Tighten the DEV_GUIDE wording to match.

### WR-BE-04: Arbitrary `max_size` values each force a cold slide read under `entry.lock`, with no re-check of the cache once the lock is held

**File:** `src/backend/app/services/explainability_service.py:380-394` (`_thumbnail`), `src/backend/app/api/routes/explainability.py:114` (`max_size` is any int in 256..2048)
**Issue:** This is separate from the known D-54 finding about cold overview renders holding `entry.lock` while tiles wait, but it makes that finding worse. Two points:
1. The thumbnail cache key is `(slide_id, slide_version, max_size)`, and `max_size` can be any of 1,793 integers, so there are about 1,793 distinct cold reads per slide. Any caller (or a UI slider) can force repeated lock-holding reads and churn the 16 MiB thumbnail budget. Reads of different sizes cannot reuse each other.
2. `_thumbnail` checks the cache before taking `lease` and `entry.lock`, and not again after. N concurrent cold requests for the same size queue on `entry.lock` and each repeat the full read in turn, instead of the first populating the cache for the rest.

**Fix:**
- Snap `max_size` to a small fixed set (for example 256, 512, 1024, 2048, enforced with a `Literal` or `AfterValidator` as for `top_pct`), or read one canonical 2048 thumbnail and derive smaller sizes with `Image.resize` outside the lock.
- Re-check the cache after acquiring `entry.lock`:
```python
with self.manager.lease(fresh.slide_id) as entry:
    with entry.lock:
        cached = self.caches.thumbnails.get(key)
        if cached is None:
            thumb = read_thumbnail(entry.osr, int(max_size))
```

### WR-BE-05: `TODO.md` and `DEV_GUIDE.md` are stale against AGENTS.md and the repository

**File:** `docs/TODO.md` (Phase 10 open items and suites line), `docs/DEV_GUIDE.md` (commands block and browser-harness table), `AGENTS.md`
**Issue:** The docs contradict one another and the tree.
- **Playwright:** AGENTS.md says `20 passed (2 clean + 18 seeded, incl. heatmap-perf.spec.ts)`. DEV_GUIDE and TODO say `19 passed (2 clean + 17 seeded)`. DEV_GUIDE also says `heatmap-perf.spec.ts` "lands with the frame-time plan (10-30)", and TODO says the 10-30 frame-time spec "is not part of it yet". `src/frontend/tests/browser/heatmap-perf.spec.ts` exists, and AGENTS.md records the 10-30 runs.
- **Experiments:** AGENTS.md says `663 passed (about 13 min)`. DEV_GUIDE and TODO say `648 passed`.
- **Open items:** TODO still says "Success criterion 2 has no recorded status yet ... no number exists" and lists the real-slide UAT (10-03) as undone. AGENTS.md records timed results (frame-time met, tile gate (a) NOT MET, cmu1 16.43, dense 1.63) and "UAT screenshots captured, user review pending".

A reader of TODO.md is told the opposite of the recorded state.
**Fix:** re-measure once and update all three files to the same snapshot. In TODO, change the success-criterion-2 item to the recorded status (gate (a) NOT MET, a gap plan open), update the UAT item, and fix the DEV_GUIDE harness row for `heatmap-perf.spec.ts`.

### WR-BE-06: ARCHITECTURE error table says an unknown layer gives `422 invalid_heatmap_params`, but that branch is unreachable

**File:** `docs/ARCHITECTURE.md` (status table, `invalid_heatmap_params` row); `src/backend/app/services/explainability_service.py:165-166`; `src/backend/app/schemas/explainability.py:17`
**Issue:** The docs say `invalid_heatmap_params` is returned for "a `contribution:<class>` layer whose class is not one of the result's classes, **or an unknown layer**". `LAYER_PATTERN` (`^(attention|contribution:[A-Za-z0-9_.\-]{1,64})$`) rejects every other layer string in FastAPI first, with the default list-shaped 422 body. The existing tests confirm this (`layer=nothing` and `layer=contribution:` give `detail: list`). So `raise InvalidHeatmapParamsError("Unknown layer.")` in `validate_layer` is dead code, and the documented contract is wrong for exactly the case the frontend might branch on (`error.code` versus `detail[]`). The FastAPI-default row also omits `layer` and `patch_index` (a negative index gives a default 422).
**Fix:** correct the table to "a `contribution:<class>` layer whose class is not one of the result's classes". Add `layer` and `patch_index` to the FastAPI-default 422 row. Either drop the unreachable branch or keep it with a comment `# defensive: the route pattern already guarantees a known prefix`.

### WR-AI-01: Cluster-bootstrap CI is reported as a 95 % interval with no minimum-cluster guard (degenerate `[v, v]` with `reason: None`)

**File:** `src/ai/wsi_ai/evaluation/attention_checks.py:174-196`
**Issue:** When all evaluated records belong to one patient cluster, every bootstrap replicate is the same sample. I reproduced this:
```
summarize_deletion(recs, (5,), groups=["a","a"], B=100)
-> ci95: [0.3, 0.3], n_clusters: 1, reason: None
```
A zero-width "95 % CI" with no reason is presented as if it were informative. The same happens, less visibly, with 2-5 clusters, where the percentile bootstrap is far too narrow. The module docstring's "undefined is None plus a reason" convention is not applied here. The CLI can legitimately be run with 1-3 inferences (the tests do), and nothing marks the result as under-powered.
**Fix:** Add a small policy constant such as `MIN_CLUSTERS_FOR_CI = 10`. If `len(set(clusters)) < 2`, set `ci95 = None` and `reason = "too_few_clusters"`. Otherwise keep the CI but set `reason = f"only {n_clusters} patient clusters"`. Add a test with `groups=["a", "a"]`.

### WR-AI-02: The `classifier` cascade stage cannot change attention, so its row is a guaranteed rho = 1

**File:** `src/ai/wsi_ai/evaluation/attention_checks.py:23`, `src/ai/wsi_ai/inference/attention_probes.py:35-47`, `experiments/attention_checks.py:257-264`
**Issue:** In `ABMIL`, attention is computed from `instance_encoder`, `attention_v`, `attention_u` and `attention_w` only (`abmil.py:100-106,128`). `classifier` is applied after pooling. Re-initialising the classifier therefore leaves attention identical, so rho is exactly 1.0 and `differs_heuristic.by_stage.classifier` is always `False`. The repo's own test asserts this (`test_randomized_attention_decorrelates`: `rho_same == 1.0`). The CLI and `attention-checks/1` output present it as the first stage of the Adebayo cascade. A reader can take "classifier: median_rho 1.0, differs False" as evidence about the attention mechanism. It carries none, and it costs a deep copy and a forward pass per slide.
**Fix:** Drop `classifier` from `CASCADE_STAGES` for attention (start at `attention_w`), or keep it but mark it in the output as `{"stage": "classifier", "attention_invariant": true}` and exclude it from the `differs_heuristic`. Document the rationale next to `CASCADE_STAGES`.

### WR-AI-03: The forbidden-term rule is far narrower than its documented scope and is enforced only in tests

**File:** `src/ai/wsi_ai/generation/safety_texts.py:11-14, 47-51`
**Issue:** The docstring promises that no authored text contains "diagnostic, detection, severity, stage, risk or certainty wording". The regex `\b(diagnos\w*|detected|severity|severe|stag(e|ing)|risk|certain\w*)\b` does not do that. I verified each of these returns no match:

| Text | Matched? |
|---|---|
| "detection of tumour" | no |
| "detects cancer" | no |
| "tumour stages" | no |
| "staged" | no |
| "risks" | no |
| "uncertainty" | no |

The `\b ... \b` wrapping defeats the plural and suffix forms (`stag(e|ing)` followed by `\b` rejects `stages`/`staged`, and `detected` is an exact word). The VI list has four literal phrases. It lacks `phát hiện` (detect), `chắc chắn` (certain), `rủi ro` (risk) and `nặng`. The substring match is also defeated by a double space or a non-breaking space inside `chẩn đoán`. In addition, `SafetyTexts.__init__` never applies the rule. Phase 13 can add texts, and unless it also adds tests, nothing stops a forbidden-term text from loading. The check lives only in `test_forbidden_terms_only_negated`.
**Fix:** Use stem patterns, for example `\b(diagnos\w*|detect\w*|severe?\w*|stag(e|es|ed|ing)|risk\w*|certain\w*|uncertain\w*)\b`. Normalise whitespace before the VI match (`re.sub(r"\s+", " ", text)`) and extend the VI list. Expose a `SafetyTexts.forbidden_hits(lang)` helper that the loader can call, so Phase 13 inherits the rule instead of copying it into tests. Add negative-control tests for `detection`, `stages` and `risks`.

### WR-AI-04: `review.vi: REVIEWED` can be asserted with a single string edit and no reviewer or date

**File:** `src/ai/wsi_ai/generation/safety_texts.py:99-106, 176-190`
**Issue:** The loader accepts any string for `review.vi` and does not check it against `{UNVERIFIED, REVIEWED}`. `reviewer` and `reviewed_at` are copied through unvalidated, and may be `null`. Changing one value to `"REVIEWED"` makes `unverified_keys("vi")` return `[]` and `review_status("vi")` return `"REVIEWED"`, which downstream UI and PDF would show as a clinically reviewed VI text (D-44). A typo such as `"REVEIWED"` is treated as not-unverified by `review_status` but still lists all keys as unverified, which is inconsistent. `review_status` and `unverified_keys` should agree.
**Fix:**
```python
status = review["vi"]
if status not in ("UNVERIFIED", "REVIEWED"):
    raise SafetyTextsError("review.vi must be UNVERIFIED or REVIEWED")
if status == "REVIEWED" and not (_nonempty_str(review.get("reviewer"), "review.reviewer")
                                 and _nonempty_str(review.get("reviewed_at"), "review.reviewed_at")):
    raise SafetyTextsError("a REVIEWED vi status needs reviewer and reviewed_at")
```

### WR-AI-05: `frame_half_status: "MET"` rests on a metric that excludes paint, composite and tile decode, and the status string carries no qualifier

**File:** `experiments/benchmarks/record_frame_time.py:57-63, 108-111`, `experiments/benchmarks/heatmap_frame_time.json:14-15`
**Issue:** The gate is `frames.p95 < 16 ms`, where `frames` is `frame_main_ms`. The committed JSON itself says `"excludes": "style/paint/composite and asynchronous tile decode"`. The headline string `"frame_half_status": "MET at DPR 1 and DPR 2"` drops that qualification. Anyone who quotes the status (report, ROADMAP exit table) would claim that the 16 ms frame budget is met for a 31k-cell overlay. What was measured is JS main-thread time of about 0.4 ms. Related oddities are not validated:
- The heatmap-off baseline recorded only 1 `tile_only_frames` sample against 12 for heatmap-on.
- `overlay_painted_samples_after` (135) is below `..._before` (165) for the heatmap-on run. `_validate` only checks `after > 0`.

**Fix:** Make the status self-qualifying, for example `"MET (main-thread JS only; excludes paint/composite and tile decode)"`. Have `_validate` also require `overlay_painted_samples_after >= overlay_painted_samples_before` (or document why not) and a comparable `tile_only_frames.n` between the on and off runs.

### WR-AI-06: `record_frame_time` builds the committed JSON by denylist, so privacy rests on the scan alone

**File:** `experiments/benchmarks/record_frame_time.py:49-50, 95`
**Issue:** The docstring says the script "keeps the role label only" and adds "no browser path, host or user". The implementation copies every key of the spec output except the single entry in `_RAW_ONLY_KEYS` (`schema_note`). Anything the Playwright spec later adds (user agent, `launch_flags` with `--user-data-dir=...`, host or user names, a URL) flows into the committed JSON. `scan_public_payload` catches ids and path-like strings, but not host names, user names or free text. Also, `write_result` prints `finding.pointer`, and a pointer contains key names, so a leaking key would be echoed to stderr.
**Fix:** Whitelist the top-level and per-DPR keys that the schema defines (`cells`, `chromium_version`, `competing_load`, `excludes`, `launch_flags`, `min_frames`, `per_dpr[*]`, `role`, `t0_source`, `viewport`). Reject unknown keys with `InvalidMeasurement`, and reject `launch_flags` values that contain `=` with a path.

### WR-AI-07: `busy_fraction` is racy and clamped, and both committed values are a saturated 1.0

**File:** `experiments/benchmarks/heatmap_overhead.py:458-520, 543-550`; `experiments/benchmarks/heatmap_overhead.json:30, 101`
**Issue:**
- (a) `worker.busy_s -= busy_at_start` runs in the main thread while the traffic thread executes `self.busy_s += ...`. Neither operation is atomic, so an update can be lost.
- (b) A request in flight at `window_start` is counted in full, even though it began before the window.
- (c) A request that finishes after the window ends is added after the subtraction.
- (d) `min(busy / window_s, 1.0)` clamps the result.

Both roles report exactly 1.0, so the figure carries no information. The dense run also shows `cycles: 1, requests: 21`, which is too few to represent sustained traffic. The metric is supposed to show "a heatmap request was in flight nearly the whole time". It cannot show that, and it cannot tell a saturated window from an over-count.
**Fix:** Record `(start, end)` intervals per request under a lock. Compute the busy fraction as the length of the intersection of those intervals with `[window_start, window_end]`, divided by the window length, without clamping. Alternatively, drop the field and report only the number of requests that overlapped the window.

### WR-AI-08: XR-15 patient-level leakage and the provenance bypass are untested

**File:** `experiments/tests/test_attention_checks_cli.py:232-278`
**Issue:** `_require_dev_slides` also refuses a slide whose patient has another slide with `split == test` (`dataset.patient_group_id(sample) in test_patients`). That branch is never exercised. `write_label_csv` gives every slide a unique patient (`P{i}`), so the refused slide in case (c) is refused by its own `split == "test"`, not by the patient rule. Deleting `or dataset.patient_group_id(sample) in test_patients` leaves the suite green. The CR-AI-01 bypass is also untested.
**Fix:** Add a case with two slides of the same `patient_id`, one `train` and one `test`. Running on the train slide alone must exit 4. Add the synthetic-main/trained-fold/no-CSV case from CR-AI-01.

### WR-AI-09: `test_cli_never_overwrites_an_existing_run` cannot fail

**File:** `experiments/tests/test_attention_checks_cli.py:436-445`
**Issue:** The assertions run only inside `if cli.main(argv) == cli.EXIT_INTEGRITY:`. If the second run returns anything else, the test passes without asserting. A minute rollover legitimately gives a new run id, but a regression that overwrites in place (exit 0) would also be accepted. The run id contains a minute-resolution timestamp, so the "same minute" premise is not controlled.
**Fix:** Pin the clock or the id, for example `monkeypatch.setattr(cli, "make_run_id", lambda kind, sha: f"20260101-0000_{kind}_{sha[:8]}")`. Then assert unconditionally that the second call returns `EXIT_INTEGRITY` and that the file is unchanged.

### WR-FS-01: OverviewThumbs renders the heatmap image even when the `heatmap_caption` safety text is missing

**File:** `src/frontend/src/features/screening/OverviewThumbs.tsx:87-95,103,131-134`
**Issue:** `App.tsx` withholds the viewer heatmap when `heatmap_caption` is null ("a heatmap can never appear without its caption", R-19/D-28). `OverviewThumbs` has no such gate. `ready` only requires that the `texts` payload exists, not that every key is present. If `texts.texts` lacks `heatmap_caption`, `caption` is null. The heatmap `<img>` still renders, with the generic "texts unavailable" line instead of "association, not localisation". The controls and gallery behave the same way but show no heatmap pixels. The two surfaces apply different policies to the same R-19 rule. The tests treat a partial payload as realistic: the `confidence_label` test deletes the key.
**Fix:** Mirror `App.tsx`. Do not render the heatmap slot's `<img>` when `caption === null`; show the unavailable box with the texts-unavailable line instead.
```tsx
const caption = safetyText(texts, "heatmap_caption");
const heatmapUrl = heatmapAvailable && caption !== null ? safeUrl(inferenceId, { ... }) : null;
```
Add a test: `texts` without `heatmap_caption` leaves no `img` in `overview-heatmap`.

### WR-FS-02: A "calibrated" confidence can be shown without its qualification when the model card is loading, missing or invalid

**File:** `src/frontend/src/features/screening/ScreeningOutput.tsx:349-360,374-379`
**Issue:** `prediction.calibration` (type `{method, temperature, source}`) carries no qualification. The only qualification sentence ("approximation, not a measured property of the registered model") comes from `card?.calibration?.qualification`. When `cardStatus` is `loading`, `missing` or `invalid`, a `confidence_kind === "calibrated"` result renders the "calibrated"/"temperature-calibrated (T = …)" tag and the percentages with no caveat. The test at `ScreeningOutput.test.tsx:376` pins "no qualification -> omit the note". That makes the weaker presentation deliberate, but a calibrated tag that depends on a separate request succeeding overstates the confidence exactly when the card cannot be checked. The card-invalid path is the one where the calibration claim is least trustworthy.
**Fix:** When `calibrated` and no qualification is available, show a fallback line, for example `t("screening.calibration_unqualified")`. Otherwise drop the `calibrated` tag back to the neutral "calibration not verified" wording when `view.cardStatus !== "ok"`. At minimum, never present the calibrated tag while `cardStatus` is `invalid` or `missing`.

### WR-FS-03: ReadyCard does not guard `scope_text` / `disclaimer`; the headline can render with an empty scope label

**File:** `src/frontend/src/features/screening/ScreeningOutput.tsx:436-443`
**Issue:** The percentages are withheld when `confidence_label` is absent (`ConfidenceBlock`). The predicted-subtype headline, the "this model only distinguishes X and Y" scope sentence and the disclaimer come straight from the screening payload, with no check. An empty or whitespace `scope_text` renders as an empty `<p>` and the headline stands alone. The "not severity or stage" label is exactly this server-supplied text, so the guarantee is only as strong as the backend. `deriveScreeningState` never checks these fields either.
**Fix:** Treat a ready response with empty `scope_text` or `disclaimer` as a `screening_error` or `texts_unavailable` row, in `deriveScreeningState`:
```ts
if (!screening.scope_text.trim() || !screening.disclaimer.trim()) {
  return row("texts_unavailable", "screening.texts_unavailable", cardStatus);
}
```
Add a derive test and an output test.

### WR-FS-04: No recovery path for a transient failure; a failed key is never refetched, and a stale error can flash back

**File:** `src/frontend/src/features/screening/useKeyedResource.ts:36-56` (consumers `useScreening.ts`, `useAttentionSummary.ts`, `useModelCard.ts`, `ScreeningOutput.tsx:541-552`)
**Issue:** The effect depends only on `[key]`. A 500 or network error for `inf|en` is cached as `settled` and stays in the error state, with nothing to trigger a refetch except a key change (switching language or inference). `AboutData` works around this with an `attempt` counter. The other hooks do not, and the `screening_error` row, the invalid/missing card box and the "heatmap unavailable" box have no retry control.
- A single dropped request leaves the user stuck on `screening.error` with no action.
- Because the summary error maps to `heatmap: "unavailable"`, a transient summary failure removes the controls and the gallery for the whole session.
- Separately, with key A errored, a switch to B, then a switch back to A before B settles, `settled` still holds A's error. The hook returns that error immediately while the effect refetches (the effect proceeds because `current.error !== null`), so a stale error row flashes instead of `loading`.

**Fix:** Expose a `retry` (an attempt counter folded into the effect deps and the returned key) and give the `screening_error` row a "Try again" button. Return `loading` while the key equals the settled key but a refetch is in flight:
```ts
const [attempt, setAttempt] = useState(0);
useEffect(() => { /* ... */ }, [key, attempt]);
// in the reuse check, treat error as non-reusable and also clear settled when refetching
```

### WR-FS-05: Non-commercial licence detection is case-sensitive and misses common spellings

**File:** `src/frontend/src/features/screening/ModelCard.tsx:28,59-61`
**Issue:** `NC_LICENCE = /(^|[-_ ])NC([-_ ]|$)/` has no `i` flag and needs separators on both sides. `cc-by-nc-4.0`, `CC BY NC`, `CC-BY-NC4.0`, `noncommercial`, `Non-Commercial` and `non-commercial research use only` are not flagged. The test only covers `CC-BY-NC-4.0`. The badge is the user's only signal on the licence (compliance) constraint, so a silent miss is the wrong failure direction.
**Fix:**
```ts
const NC_LICENCE = /(^|[^a-z])nc([^a-z]|$)|non[-_ ]?commercial/i;
```
Add cases for lowercase, `NC4.0` and `Non-Commercial` to `ModelCard.test.tsx`.

### WR-FS-06: The "late response is dropped" test in `useScreening.test.tsx` passes vacuously

**File:** `src/frontend/src/features/screening/useScreening.test.tsx:48-61`
**Issue:** `resolveEn(screening("en"))` runs outside `act`, followed by a single `await Promise.resolve()`. If the `cancelled` guard were deleted, the late `setSettled` would only be scheduled. React flushes it on its scheduler, not within one microtask, so `result.current` would still hold the previous render (`vi`) and the assertion would pass. This is the central T-10-15-02/D-34 race guarantee for the tab, and the test does not exercise it. (Judged by reading the scheduling, not by mutation-testing the guard.)
**Fix:** Settle inside `act` so a regression would actually fail:
```ts
await act(async () => { resolveEn(screening("en")); });
expect(result.current.screening?.language).toBe("vi");
```
Also assert that `setSettled` did not change the returned `loading`/`error`.

### WR-FS-07: The race handling that the file headers promise has no direct tests (`useKeyedResource`, `useHeatmap` image effect)

**File:** `src/frontend/src/features/screening/useKeyedResource.ts` (no test file); `src/frontend/src/features/screening/useHeatmap.test.ts:209-370`; `useHeatmap.ts:126-163`
**Issue:** The `useHeatmap` header says "Late responses are dropped by cancelled flags". The suite never keeps a decode pending, changes `topPct` or `layer`, and then resolves the old decode. It also never unmounts with a pending decode. There is no test that:
- an old URL's decode result is ignored,
- the `loaded.url === url` guard hides a stale `loaded` for a new URL,
- the cells fetch result for layer A is not used after switching to layer B,
- `useKeyedResource` returns `loading` rather than reusing the previous key's data, or drops a response after unmount.

Those tests are the substance of the race guarantees. The existing tests mostly cover the happy path, and the `useScreening` language case (see WR-FS-06) is the only race test.
**Fix:** Add `useKeyedResource.test.ts` (key change mid-flight, unmount mid-flight, null key, reuse after null key, error then retry). Add two `useHeatmap` tests that use a deferred `decodeImpl` and resolve the first decode after `setTopPct`/`setLayer`, asserting `imageStatus` and `image` track only the latest URL.

### WR-FS-08: The ImageNet "not a pathology foundation model" caveat disappears silently when its safety text is missing, and the model card keeps showing metrics in the `texts_unavailable` row

**File:** `src/frontend/src/features/screening/ModelCard.tsx:184,207-212`; `ScreeningTab.tsx:105`
**Issue:** `EncoderList` renders the ImageNet note only when `encoder_note_imagenet !== null`. Every other surface substitutes a visible "texts unavailable" line for a missing safety text (heatmap note, gallery note, banner). Here the encoder row, the CV ROC-AUC and the held-out row stay visible, but the caveat is dropped without any placeholder. In the `texts_unavailable` row (`texts === null`) this is the normal case. D-36 row 1 says nothing the model produced may be shown, and `ModelCard` is rendered regardless of row. The card figures are model facts, not slide predictions, so this is a policy inconsistency rather than a direct leak. It still contradicts the "safety content is never silently dropped" principle stated in `HeatmapControls`.
**Fix:** Render `t("screening.texts_unavailable")` in place of the ImageNet note when `isImageNet(encoder)` and the text is null. Decide explicitly whether `ModelCard` should collapse or hide its metrics rows in the `texts_unavailable` row, and pin that decision in `ScreeningTab.test.tsx`.

### WR-FE-01: `removeHandler` on `addOnceHandler` handlers is a no-op in OSD 4.1.1, so stale once-handlers accumulate

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:392-411`

**Issue:** The code was already like this before Phase 10, but Phase 10 added `installPerfWrapper` to `onOpen` and relies on this lifecycle. OSD 4.1.1 `addOnceHandler` registers a wrapper function (`onceHandler`), not the caller's function. The cleanup `viewer.removeHandler("open", onOpen)` therefore removes nothing.

Consequences:
- Every successful open leaves an `open-failed` once-handler behind.
- Every failed open leaves an `open` once-handler behind.
- After N successful slide opens, one failing slide fires N+1 `onOpenFailed` handlers: `onError` is called N+1 times and `setStatus("error")` is repeated.
- Switching slides during a pending open leaves slide A's handlers alive, so a later open or failure of slide B also runs A's handlers.

The test mock (`WSIViewer.test.tsx:57-60`) hides this. Its `removeHandler` deletes once-handlers by the original function reference, unlike real OSD.

**Fix:** use persistent handlers that the cleanup can really remove:
```ts
const onOpen = () => { viewer.removeHandler("open", onOpen); ... };
const onFailed = (e) => { viewer.removeHandler("open-failed", onFailed); ... };
viewer.addHandler("open", onOpen);
viewer.addHandler("open-failed", onFailed);
// cleanup removes both unconditionally
```
Make the mock mimic OSD: `addOnceHandler` stores a wrapper, so `removeHandler(fn)` does not match.

### WR-FE-02: Hover tooltip goes stale on wheel-zoom, pan animation and fit, and does not follow the pointer

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:782-841`, `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:293-301`

**Issue:** The tooltip is resolved only on `pointermove`. Nothing clears or re-resolves it when the viewport changes under a stationary pointer: scroll-wheel zoom, animated `fitBounds`, kinetic pan.

After a wheel zoom the tooltip still shows the rank and attention of the cell that used to be under the cursor. That is a different cell now, so the text is wrong. `setTooltip((prev) => prev && prev.text === text ? prev : ...)` also keeps the old x/y while the pointer moves inside one cell, so D-30 "8 px right, 16 px below the pointer" is not honoured. The pointer also hits OSD's navigator and controls, which are children of the container. The tooltip is offered for the main viewport coordinates under the mini-map.

**Fix:**
- Clear the tooltip, or re-resolve it with the last pointer position, in the throttled `onViewportChange` / `update-viewport` path.
- Clear it on `wheel`.
- Ignore events whose target is inside `.navigator` or `.openseadragon-container > div[class*="navigator"]`.
- Update x/y on every resolve and keep only the text-equality guard for avoiding re-renders:
  `setTooltip((p) => p && p.text === text && p.x === x && p.y === y ? p : {...})`.

### WR-FE-03: `viewerHeatmap` / `viewerHighlights` memoisation is defeated, so the overlay is redrawn on every App render (every zoom frame)

**File:** `src/frontend/src/App.tsx:78-101` and `106-119`; cause in `src/frontend/src/features/screening/useScreeningTabData.ts:38-47`

**Issue:** `useScreeningTabData` calls `deriveScreeningState(...)` in the render body with no memoisation, and `row()` builds a new object each time. `screeningView` is a dep of the `viewerHeatmap` `useMemo`, so it is recomputed on every App render. `viewerHighlights` depends on `viewerHeatmap`, so it is recomputed too. `WSIViewer` receives new `heatmap` and `highlights` identities each render, and its "redraw when data changes" effect runs a full `draw()` plus `setHeatmapNote`.

`onZoom={setViewerZoom}` re-renders App on every rAF-throttled zoom/pan, so each zoom frame pays one extra full overlay draw. That path is the one D-53 gates. This also contradicts the stated intent of the memo ("rebuilt only when ...").

**Fix:** memoise the view in `useScreeningTabData`, with deps on the real inputs:
```ts
const view = useMemo(() => deriveScreeningState({...}),
  [selection, screening, screeningError, summaryError, card, cardError, texts, textsError]);
```
Alternatively, depend in App on primitive fields only (`screeningView.state`, `screeningView.heatmap`, `screeningView.synthetic`).

### WR-FE-04: The Playwright harness never checks that its fixed ports are free, so it can silently run against a foreign (developer) backend

**File:** `src/frontend/tests/browser/global.setup.ts:97-109`, `128-140`, `142-145`

**Issue:** Ports 8000, 8001, 4173 and 4174 are hard-coded. The only guard is `waitFor(url)`, which succeeds if anything answers. If the developer's real backend or `npm run dev` stack is on :8000 (its default), uvicorn A fails to bind (stdio is ignored, so the failure is invisible). `waitFor("http://localhost:8000/api/health")` then passes against the developer's backend, using the real `data/` tree. Vite previews use `--strictPort` and exit on conflict, but `waitFor` still passes against whatever holds the port.

The result is false isolation: the file header promises R-40, "the repository's real data/ tree can[not] leak in or be written". It is also a vacuous or false-failing run, and an orphan from a previous crashed run (teardown never executed) causes the same thing: stale data from a deleted temp dir.

**Fix:** pre-flight each port before spawning and fail fast with a clear message, and verify that each spawned child is still alive during `waitFor`:
```ts
async function assertPortFree(port: number) {
  await new Promise<void>((res, rej) => {
    const s = net.createServer().once("error", () => rej(new Error(`port ${port} is already in use`)))
      .once("listening", () => s.close(() => res())).listen(port, "127.0.0.1");
  });
}
```
Also race `waitFor` against `child.once("exit")`. Use a `/api/health` payload check (for example the data-dir path) to confirm it is the intended backend.

### WR-FE-05: The developer environment leaks into both backends and into preview A

**File:** `src/frontend/tests/browser/global.setup.ts:91-96`, `105-108`, `121-127`, `135-139`

**Issue:** Both backends are spawned with `...process.env` and only the directory variables plus a few others overridden. Any other exported `WSI_*` variable (for example `WSI_ALLOW_SYNTHETIC_MODELS=1` in a dev shell) reaches backend A. That breaks the "no model" premise of the clean project, or silently changes behaviour. Preview A is spawned with no `env`, so it inherits `WSI_API_PROXY_TARGET` from the developer shell or a `WSI_`-prefixed `.env` (vite's `loadEnv`). Preview A would then proxy to the wrong backend. `isolatedDirEnv` is documented as complete only for directory variables.

**Fix:** start from a scrubbed copy and set the needed values explicitly:
```ts
const base = Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith("WSI_")));
const envA = { ...base, ...isolatedDirEnv(rootA, rootA), WSI_MAX_OPEN_SLIDES: "4", ... };
const viteA = spawn(VITE_BIN, [...], { cwd: FRONTEND, env: { ...base, WSI_API_PROXY_TARGET: "http://localhost:8000" }, stdio: "ignore" });
```

### WR-FE-06: The previews serve a pre-built `dist/` that nothing builds or checks, so e2e can pass or fail against stale code

**File:** `src/frontend/tests/browser/global.setup.ts:105`, `135`; `src/frontend/playwright.config.ts:10-33`

**Issue:** Both `vite preview` servers serve `dist/`. The only protection is a prose note ("build first") in AGENTS.md and the dev guide. If `dist/` is older than `src/`, the whole suite exercises old code. A stale pass is worse than a failure, for example after the Phase 10 gap-closure plan. If `dist/` is missing, `vite preview` exits and the harness reports a generic 40 s "Timed out waiting for http://localhost:4173/" with no hint.

**Fix:** in `globalSetup`, either run `vite build` (or `npm run build`), or compare the newest mtime under `src/` against `dist/index.html` and throw "dist/ is stale or missing: run npm run build". At minimum, check that `dist/index.html` exists with a clear error.

### WR-FE-07: "Chromium Intl renders the trap rows" re-implements `formatPercent` inside `page.evaluate` instead of testing it

**File:** `src/frontend/tests/browser/screening.spec.ts:458-489`

**Issue:** The test copies the algorithm (`toFixed(digits + 2)` plus Intl) into the browser callback and compares that copy to the fixture. It never imports or calls `src/i18n/format.ts`. If `formatPercent` regresses (for example someone drops the pre-quantisation), this test still passes, so it proves nothing about the shipped code. The unit tests exercise `formatPercent` under jsdom's Node ICU, not Chromium's.

**Fix:** drive the real code in the browser. Either assert on rendered UI for a fixture case, or bundle `formatPercent` into the page, for example with `page.addScriptTag` of a vite-built entry, or by importing it in a small test page. Failing that, rename the test to say it checks Intl behaviour only, and add a unit test for the production function against the same JSON fixture.

### WR-FE-08: `useSafetyTexts` never retries after a failure within a session, so a transient error disables Screening until reload

**File:** `src/frontend/src/i18n/safetyTexts.ts:47-71`; consumer `src/frontend/src/features/screening/useScreeningTabData.ts:38`

**Issue:** The cache evicts a failed request, but the hook only re-runs its effect when `lang` changes. If the backend is not ready when the SPA loads (first request fails, or a slow start), `settled` holds the error. App keeps `useScreeningTabData` mounted forever, so `textsError` stays set and the Screening state is stuck on `texts_unavailable` for the whole session. The user must reload or toggle the language twice. The doc comment ("a later mount retries") is not true in this app, because the hook is never remounted. A successful payload is also cached forever, so backend safety-text changes are not picked up.

**Fix:** retry on demand or on a timer. Add a `retry()` returned by the hook (and expose it in the `texts_unavailable` row), or re-fetch when the status panel polls. Also consider tying the cache to the `version` or `sha256` returned by the backend.

### WR-FE-09: `formatNumber` and `formatInteger` throw RangeError on non-finite input in render paths, with no error boundary

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:913-915`, `src/frontend/src/components/StatusBar.tsx:18-20`, `src/frontend/src/features/slide-metadata/MetadataPanel.tsx` (`fmtNum`, `formatInteger`); `src/frontend/src/main.tsx`

**Issue:** The old code used `Number.prototype.toFixed`, which renders NaN/Infinity benignly. The new code calls `formatNumber(zoom, ...)` and `formatNumber(metadata.mpp_x, ...)` during render, and these throw on any non-finite value. `main.tsx` has no error boundary, so one throw unmounts the entire React tree (blank page). OSD zoom is normally finite, but metadata values come from the backend and degenerate zoom can occur. The conversion changed a cosmetic glitch into a crash for these call sites.

**Fix:** add an `ErrorBoundary` at the root, and/or give the render-path call sites a safe wrapper that returns an em dash or `String(v)` for non-finite values, for example `formatNumberSafe`. Keep the throwing variants for the contexts that want strictness.

### WR-FE-10: `screening.spec.ts` loads the fixture at module scope, with a stale-file fallback

**File:** `src/frontend/tests/browser/screening.spec.ts:29-38`; same fallback in `heatmap-perf.spec.ts:49-57`

**Issue:** `const FIXTURE = loadFixture()` runs at import time. If `WSI_E2E_FIXTURE_JSON` is not set yet (for example `playwright test --list` or any run that loads spec files before `globalSetup` has run), the code falls back to `test-results/e2e-fixture-path.txt`. That file is left behind by the previous run and points to a deleted temp dir, so `readFileSync` throws ENOENT and the whole spec file fails to load. The first run on a clean checkout, `--list`, or `--project=clean` combined with that file all break or misbehave in confusing ways. `global.setup.ts` also writes the fallback file but never deletes it on teardown.

**Fix:** load the fixture lazily inside a helper called from each test, or via a `test.beforeAll`. Delete `e2e-fixture-path.txt` in the teardown. Validate that the path exists before use, with a message that points to globalSetup.

## Info

### IN-BE-01: `attention/cells` serves the same strong ETag for the gzip and identity representations

**File:** `src/backend/app/api/routes/explainability.py:83-103`
**Issue:** The gzip and identity bodies share one ETag (the test asserts it, `test_explainability_api.py:342`). A strong validator should differ per content-coding. `Vary: Accept-Encoding` makes this mostly benign, but an intermediary that does not honour `Vary` can answer a gzip client's `If-None-Match` with a validator for the other representation.
**Fix:** append `-gz` to the ETag inside the quotes when the response is gzip-encoded, and compare against whichever form the client's `Accept-Encoding` selects. Or emit a weak validator (`W/"hm1-..."`) for this route, with the compare accepting it.

### IN-BE-02: `LAYER_PATTERN` cannot express every class name the summary advertises

**File:** `src/backend/app/schemas/explainability.py:17`, `src/backend/app/services/explainability_service.py:260`
**Issue:** The summary lists `layers` and `contribution_top` keys as `contribution:<class_name>` for every class in `att.class_names`. The `layer` parameter only accepts class names matching `[A-Za-z0-9_.\-]{1,64}`. A class name with a space or a non-ASCII character, or one longer than 64 characters, is advertised but can never be requested (FastAPI answers 422 for the exact string the API returned). LUAD and LUSC are fine, but nothing validates this assumption when the result is stored or served.
**Fix:** either drop non-conforming names from `layers` and `contribution_top` in `summary()` (and in `ScreeningService._heatmap_block`), or have `load_inference_attention` reject class names outside the pattern with `attention_invalid`.

### IN-BE-03: `_bounded_message` truncates before it scans

**File:** `src/backend/app/services/screening_service.py:222-225`
**Issue:** `text = message[:_MAX_MESSAGE_CHARS]` runs first, then `scan_public_payload(text)`. If a leaking token (a TCGA barcode, a path or a GDC UUID) straddles character 300, the cut fragment may no longer match and passes the scan. Validator messages are short, so this is theoretical today.
**Fix:** scan the full message and cap afterwards: `return INVALID_CARD_MESSAGE if scan_public_payload(message) else message[:_MAX_MESSAGE_CHARS]`.

### IN-BE-04: Heatmap-availability validation is duplicated between `ScreeningService` and `ExplainabilityService`

**File:** `src/backend/app/services/screening_service.py:376-399` versus `src/backend/app/services/explainability_service.py:128-162`
**Issue:** `_heatmap_block` re-implements `load_validated` (manifest, attention, `check_alignment`, `grid_from_manifest`). It bypasses the render caches, so every screening request re-reads `attention.h5`. The `available: true` claim ("the heatmap routes will answer") now holds only while the two copies stay in step. The next edit to one (for example a new validation step) will silently desynchronise them.
**Fix:** have `ScreeningService` call `ExplainabilityService.load_validated(fresh)` (or a shared helper in `AnalysisService`) and map `HeatmapUnavailableError.detail` to the `reason`.

### IN-BE-05: Several tests cannot fail, or leave gaps

**File:** `src/backend/tests/test_explainability_api.py:630-643`, `src/backend/tests/test_screening_api.py:301-309`, `src/backend/tests/test_explainability_api.py` (304 coverage)
**Issue:**
- `test_overview_is_cached_by_slide_version_and_size` is named for caching by slide version and size, but it only compares byte equality and ETags. The renders are deterministic, so the test passes with caching removed. It never spies on `read_thumbnail` and never changes the slide version. Compare `test_cells_payload_and_gzip`, which does spy on `gzip.compress`.
- `test_card_unknown_model_404_model_unavailable` loops over `("no_such_model", "..", "a b")` and only asserts status 404. httpx normalises `/api/models/../card` to `/api/card`, so the `..` case is answered by the router's not-found, not by the model-id guard. Only `no_such_model` is checked for the error code. The same normalisation means `"inf_../../x"` in `test_screening_rejects_bad_ids_and_languages` is rewritten to `/api/inference/x/...`, so it exercises the id `x` and not the traversal string.
- There is no positive 304 test for the summary, cells or patch-image routes, and no 304-after-corruption test for any route (the gap behind WR-BE-01). The 304 tests cover heatmap.png, overview and screening only.
**Fix:**
- Spy on `read_thumbnail` and the encoders to assert a second call does not re-read; change `os.utime` and assert a re-read.
- Send raw traversal ids via a client that does not normalise (for example percent-encoded `%2e%2e`, or call the service directly) and assert the error code for each.
- Add 304 and corrupt-then-304 cases for summary, cells and patch image.

### IN-BE-06: `explain_cache_bytes` accepts any integer, and the cache sizing fails silently

**File:** `src/backend/app/core/config.py:70`, `src/backend/app/services/render_cache.py:114-124`
**Issue:** There is no lower bound on the setting. A negative or zero value is clamped to 0, so every `put` returns `False`. The service then renders every request cold: the overview reads the slide under `entry.lock` each time, and cells recompute and recompress each time. Nothing warns that caching is effectively off. `OBJECT_CACHE_ENTRIES = 8` is not configurable.
**Fix:** declare `explain_cache_bytes: int = Field(67_108_864, ge=0)`. Log a warning at startup when the budget is below the largest allowed thumbnail (2048x2048x3, about 12.6 MB for the thumbnail share of 25 percent).

### IN-BE-07: A stored `result.json` without `predicted_class` or `class_probabilities` produces a bare 500 from the screening route

**File:** `src/backend/app/services/screening_service.py:434-436`, `:480` (`result["predicted_class"]`), `src/ai/wsi_ai/inference/results.py:53-57` (`model_confidence`)
**Issue:** The screening body reads `result["predicted_class"]` and `model_confidence` indexes `result["class_probabilities"][predicted]`. A completed-looking but malformed result (hand-edited, a partial write or a future pipeline) raises `KeyError`, which the catch-all handler turns into `500 internal_error`. The doc says the result "is read with `.get()` defaults", which is true for everything except these two keys.
**Fix:** wrap the prediction block in `try/except (KeyError, TypeError, ValueError)` and raise a typed 409 or 404 (for example `InferenceNotFoundError`, which the freshness check already uses for a bad `extraction_id`), or validate the keys inside `require_fresh_inference`.

---

_Reviewed: 2026-10-20_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_

### IN-AI-01: `_VERSION_RE` accepts a trailing newline

**File:** `src/ai/wsi_ai/generation/safety_texts.py:53, 203`
**Issue:** `re.match(r"^v[0-9]+$", "v0\n")` matches because `$` accepts a trailing newline (verified). The file lookup then fails with `SafetyTextsError`, so there is no traversal. The validation is still looser than intended.
**Fix:** Use `_VERSION_RE.fullmatch(version)` with pattern `v[0-9]+`.

### IN-AI-02: `near_uniform` cannot fire for small N and misfires for N = 11..13

**File:** `src/ai/wsi_ai/visualization/heatmap.py:477-514`
**Issue:** `top_n = max(1, ceil(0.1 N))`. For N <= 6 the top-1 mass of even a perfectly uniform vector is at least 1/6 = 0.167, which is above 0.15. For N = 11..13, `top_n = 2` gives 0.15 to 0.18, so uniform attention is reported as not flat. For N = 7..10, uniform attention is flagged because 1/N < 0.15. The behaviour is documented as a heuristic, but it is not monotone in N.
**Fix:** Compare `top10_mass` against `0.10 + tolerance`, or compare `effective_fraction` against a threshold. Or skip the warning when `n < 20`.

### IN-AI-03: Overlapping grids draw each patch at its top-left stride cell, which is offset by (footprint - cell) / 2

**File:** `src/ai/wsi_ai/visualization/heatmap.py:352-362, 591-631`
**Issue:** A cell is placed at `(origin + col * cell_w)` with size `cell_w`. For `overlap=True` grids (stride < footprint), the patch's true footprint is centred (footprint - cell) / 2 right and down of that cell. The overlay is therefore biased toward the top-left by up to half the overlap. This is visible only for overlapping grids (the dense fixture), but the `attention-summary` grid block exposes `overlap` and `footprint_*`, so consumers could correct for it.
**Fix:** Either document the convention in the legend and caption, or draw the cell at `origin + (footprint - cell) / 2` for overlap grids.

### IN-AI-04: `OLLAMA_HOST` is passed to `urlopen` unvalidated

**File:** `experiments/benchmarks/heatmap_overhead.py:236-246`
**Issue:** A host that already contains `://` is used as-is, so `OLLAMA_HOST=file:///...` or `ftp://...` is accepted by `urllib`. The value comes from the developer's own environment and only a count is recorded, so the risk is small.
**Fix:** Require `host.startswith(("http://", "https://"))`; otherwise return `None`.

### IN-AI-05: Small input-validation gaps in the CLI

**File:** `experiments/attention_checks.py:330, 214-216`
**Issue:** `Path("..").name == ".."`, so `--model-id ..` passes the single-name check and resolves to the models directory's parent. It then fails cleanly in `read_contract`, which is harmless. `feature_id` comes from `result.json` and is joined with `features_root(...) / str(feature_id)` without an `feat_` pattern check, so a tampered result could point outside the feature root. This is a local dev tool and the data is trusted.
**Fix:** Reject `.` and `..` explicitly. Validate `feature_id` against the feature-cache id pattern before joining.

### IN-AI-06: Uncaught torch and IO errors give a traceback instead of a table exit code, and the CLI never chunks

**File:** `experiments/attention_checks.py:470-482, 253-255`
**Issue:** `main` maps only `CliError` and `GpuBusyError`. A CUDA out-of-memory error on a large real bag (no `--instance-chunk-size`; `chunk=None` is hard-coded although the probes accept one), `EmptyBagError`, or a malformed `result.json` ends the process with a traceback and exit 1. That is not one of the documented exit codes, and for OOM it happens after the GPU lease. The run directory is not created, so nothing is half-written.
**Fix:** Add `--instance-chunk-size`, pass it to the probes, and catch `torch.cuda.OutOfMemoryError` and `RuntimeError` into a `CliError(EXIT_INTEGRITY, ...)`.

### IN-AI-07: `record_frame_time.py` imports the backend app only to reach shared helpers

**File:** `experiments/benchmarks/record_frame_time.py:36-39`
**Issue:** `import heatmap_overhead` runs `from app.main import create_app` and `from fastapi.testclient import TestClient`, so recording a JSON file requires the whole backend stack. It also needs `sys.path.insert` at import time. The helpers it needs (`resolve_path`, `hardware_block`, `write_result`, `PrivacyRefusal`) are generic.
**Fix:** Move those helpers to a small `benchmarks/_common.py` that both scripts import.

### IN-AI-08: The viridis table depends on the installed OpenCV build, but the renderer version does not

**File:** `src/ai/wsi_ai/visualization/colormaps.py:42-45, 56`, `heatmap.py:45`
**Issue:** `VIRIDIS_RGB` is generated by `cv2.applyColorMap` at import. The docstring already admits the interior entries are unverified (research A1). The tests check only the endpoints, within +/-2. The PNG byte-identity and ETag logic keyed on `HEATMAP_RENDERER_VERSION` would silently change with a different OpenCV build. Importing the FastAPI-side renderer also loads cv2 solely for this table.
**Fix:** Commit the 256 x 3 viridis table as a constant (or a data file). Assert a checksum in the test, and drop the cv2 import from the API process.

### IN-AI-09: Card fixture and test comments overstate "synthetic placeholder", and a few test gaps remain

**File:** `src/ai/tests/fixtures/model_card_v0_shape.json`, `src/ai/tests/test_synthetic_fixture.py:263-266`, `src/ai/tests/test_visualization_heatmap.py`, `src/ai/tests/test_attention_checks.py:156`
**Issue:**
- (a) The test asserts that "every hash, commit and run id is the synthetic placeholder (T-10-09-01)", but it only checks `weights_sha256`, `git_commit` and `cv_run_id`. `cohort_id` (`coh_753356f030c51ef1`) is the real cohort id. It is already public in `experiments/configs`, so it is not a leak. The fixture also carries real-looking CV metrics, per-site counts and `honesty_level: "TRAINED-ON-REAL"`, which could be quoted as results.
- (b) The heatmap tests do not cover: the `attention < 0` branch with a sum of 1, the `MAX_GRID_CELLS` guard, `normalize`/`render_rgba` rejecting NaN, or a `compose_overview` grid that extends past the canvas.
- (c) `test_deletion_top_beats_random_on_planted_signal` (`wins >= 8` of 10) depends on torch numerics and platform. It is seeded, so it is deterministic per platform, but it is a statistical assertion.
- (d) `wsi_ai.evaluation.attention_checks` is documented as "no torch, no SciPy", but only the absence of the lock module is tested.

**Fix:**
- (a) Assert the full placeholder set, or state in the fixture note that the metric values are illustrative only.
- (b) Add the missing cases.
- (c) Relax or document the statistical test.
- (d) Extend the subprocess test to assert that torch and scipy are absent from `sys.modules` after importing `wsi_ai.evaluation.attention_checks`.

---

_Reviewed: 2026-10-20_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_

### IN-FS-01: A failed per-cell fetch is swallowed, so the heatmap tooltip silently never works

**File:** `src/frontend/src/features/screening/useHeatmap.ts:169-170`
**Issue:** `const { data: cells } = useKeyedResource(...)` discards `error`. If `fetchAttentionCells` fails, hovering shows no tooltip and nothing tells the user or the developer. The PNG image error has its own status and message, but the cells error does not.
**Fix:** Surface a `cellsError`/`tooltipAvailable` flag from the controller, or log it. The controls could show a small "hover details unavailable" caption.

### IN-FS-02: The in-flight heatmap image request is not aborted on cleanup

**File:** `src/frontend/src/features/screening/useHeatmap.ts:155-161`
**Issue:** The cleanup nulls the handlers and sets `cancelled`, but the browser keeps downloading the PNG for the abandoned URL. Toggling the layer or top-% quickly queues several full-size PNG downloads, each of which also takes backend CPU.
**Fix:** Set `img.src = ""` in cleanup (after nulling the handlers, so the resulting error event is ignored).

### IN-FS-03: A legend with fewer than two safe stops renders a silent, empty bar

**File:** `src/frontend/src/features/screening/HeatmapControls.tsx:40-42,109-132`
**Issue:** `gradient()` returns `undefined` when fewer than two stops pass `SAFE_COLOUR_RE`. The `aria-hidden` bar is then drawn with no colours, but the low/high labels still appear as if the legend were valid. The viewer gets the same filtered stops from `safeStops`.
**Fix:** When `safeStops(spec).length < 2`, render `t("heatmap.legend.unavailable")` instead of the bar.

### IN-FS-04: Every "Show in viewer" button has the same accessible name

**File:** `src/frontend/src/features/screening/TopPatchGallery.tsx:273-275`
**Issue:** Up to 8 + 4 + 4×classes buttons all read "Show in viewer". A screen-reader user in a buttons list cannot tell which patch each one targets (the rank is only in a sibling `div`).
**Fix:** `aria-label={t("gallery.show_in_viewer_rank", { rank: entry.rank })}`, or `aria-describedby` pointing at the tile's rank element.

### IN-FS-05: ModelCard says "no card registered" when no model is selected

**File:** `src/frontend/src/features/screening/screeningState.ts:91-93`; `ModelCard.tsx:443-447`
**Issue:** `deriveCardStatus` returns `missing` whenever `!selection.model`. In `no_slide`, `no_model` and `no_patch_data`, the collapsed card section therefore carries the "unknown" honesty badge and, once opened, "no card registered". That is a different fact from "no model is selected", and it is wrong for a model that does have a card.
**Fix:** Add a `none` card status (or do not render `ModelCard` when `selection.model === null`).

### IN-FS-06: Minor state-reset gaps

**File:** `src/frontend/src/features/screening/OverviewThumbs.tsx:81-101`
**Issue:** `aspect` is latched on the first loaded image and never reset when `inferenceId` changes. This does not happen today because the tab unmounts the component while the new screening loads. A caller that keeps it mounted would show the previous slide's aspect box. `useHeatmap.setShowOutlines(false)` also makes `highlights` empty, so the focused-only outline that "Show in viewer" is meant to show (D-31) disappears when outlines are off.
**Fix:** Key `OverviewThumbs` on `inferenceId` in `ScreeningTab`. Return the focused highlight even when `showOutlines` is false.

### Known items (not counted)

- The ImageNet note appears twice in the card (already known). A new point is in WR-FS-08: the note is dropped entirely when its text is missing.
- `screening.error` followed by `error.unknown` reads as a repeat (already known).

---

_Reviewed: 2026-10-20_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_

### IN-FE-01: `__WSI_PERF__` is trusted blindly and the wrapper is never removed

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:248-267`, `304-327`

**Issue:** Any object assigned to `window.__WSI_PERF__` is accepted. A partial or malformed recorder (missing `overlay` or `frames`) makes `perf.overlay.push(...)` throw inside the OSD `update-viewport` handler. That would likely halt OSD's animation loop, so the viewer freezes. The recorder arrays also grow without bound while enabled, and the instance-level `viewport.update` wrapper stays installed after the recorder is deleted. It is harmless in production (nothing sets the global), but a cheap shape check is safer.

**Fix:** guard with `Array.isArray(perf.frames) && Array.isArray(perf.tileOnlyFrames) && Array.isArray(perf.overlay)`, and wrap the timing branch in `try/catch` so a bad recorder can never break drawing.

### IN-FE-02: A devicePixelRatio change without a container resize is not handled

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:229-243`, `350-372`

**Issue:** The canvas backing store is sized from `devicePixelRatio` only when the container resizes. Moving the window between monitors with different DPR, or changing browser zoom without a container size change, leaves the old backing size. The overlay is then scaled by CSS and blurry. The outline snapping, which does use the current DPR, no longer matches the buffer.

**Fix:** listen to `matchMedia("(resolution: " + dpr + "dppx)")` change events and re-run `sizeCanvas()`, or read `devicePixelContentBoxSize` in the ResizeObserver.

### IN-FE-03: Query-string builders interpolate `norm`, `topPct`, `variant`, `maxSize`, `size` and `k` without runtime validation

**File:** `src/frontend/src/services/api.ts:556-562` (`heatmapQuery`), `572-576`, `590-596`

**Issue:** Only the inference id (guarded) and `layer` (encoded) are protected at runtime. The other values are restricted by TypeScript types only. Any untyped caller or a future refactor can inject `&` or `#` into a same-origin URL. The impact is low (same origin, backend validates), but it is inconsistent with the guard applied to ids and patch indices.

**Fix:** validate against allowlists, or `encodeURIComponent(String(x))` them, and check `Number.isInteger` for numeric ones.

### IN-FE-04: User-facing subtitle still says "Phase 3"

**File:** `src/frontend/src/i18n/en.ts` (`app.subtitle`: "Phase 3 · Tissue, Patches & AI Analysis"), `src/frontend/src/i18n/vi.ts`

**Issue:** The app now has a Screening tab (Phase 10), and `index.html` was already cleaned of its "(Phase 1)" title. The header text is stale. The "byte-identical to pre-Phase-10" EN rule (D-42) explains it, but the product text is now misleading.

**Fix:** change the subtitle in both catalogues, for example "Tissue, Patches, AI Analysis & Screening", and update the tests that pin it.

### IN-FE-05: Tissue and patch fractions slightly above 1.0 now render "n/a" instead of a percent

**File:** `src/frontend/src/features/processing/ProcessingPanel.tsx` (`fractionText`)

**Issue:** `formatPercent` throws for `v > 1`, and `fractionText` maps that to the n/a label. A mean of mask pixels or a ratio that lands at `1.0000000000000002` through float drift used to display "100.0%". It now shows "n/a", which hides a valid value.

**Fix:** clamp near-boundary values before formatting, for example `Math.min(1, Math.max(0, v))` when `v` is within 1e-9 of the range, or keep `n/a` only for values clearly out of range.

### IN-FE-06: `focusRegion` with zero, negative or non-finite size reaches `fitBounds` unguarded

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:761-775`, `src/frontend/src/features/wsi-viewer/heatmapLayer.ts:150-159`

**Issue:** `expandRect` validates only `factor`. A region with `width` or `height` equal to 0 (or NaN), for example from a malformed top-k entry, yields a zero-size rect. `viewport.fitBounds` then computes an infinite or NaN zoom and the viewer is left in a broken state. The nonce is also marked as handled, so a retry is ignored.

**Fix:** in the effect, return early (without consuming the nonce) unless `Number.isFinite` and `> 0` hold for `width` and `height`.

### IN-FE-07: Unhandled `spawn` `error` event in `global.setup.ts` leaks temp dirs

**File:** `src/frontend/tests/browser/global.setup.ts:80-87`, `112-118`

**Issue:** Only the `close` event of `make` and `seed` is awaited. If the venv Python is missing (ENOENT), the child emits `error` with no listener, which throws an uncaught exception outside the try/catch. `cleanup()` is skipped and `wsi-browser-*` temp dirs are leaked. `close` with a null code (killed by signal) is reported as "exited null".

**Fix:** wrap each spawn in a promise that also handles `error`, and report `signal` as well as `code`. Keep the work inside the existing try so `cleanup()` runs.

### IN-FE-08: `drawRef.current = draw` is assigned during render

**File:** `src/frontend/src/features/wsi-viewer/WSIViewer.tsx:751`, plus `tRef.current = t` and the other ref writes at lines 186-192 and 206

**Issue:** Publishing the new closure in the render body is a render-phase side effect. Under concurrent rendering, a discarded or suspended render could publish props that are never committed, and an OSD frame would draw them. It is fine under React 18 non-concurrent updates and StrictMode, but fragile.

**Fix:** assign the refs in a `useLayoutEffect` without deps, which runs before the redraw effect, or in `useEffect` placed before it.

---

_Reviewed: 2026-10-20_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_

