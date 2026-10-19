---
phase: 10-explainability-screening-output-ui
verified: 2026-10-20T00:00:00Z
status: gaps_found
score: 5/9 must-haves verified
behavior_unverified: 0
overrides_applied: 0
gaps:
  - truth: "Success criterion 2 (XAI-03): with a 30k-patch synthetic heatmap, pan/zoom p95 frame time < 16 ms AND tile p95 is unchanged against the Phase 3 baseline (11.4 ms idle)"
    status: failed
    reason: "Frame half MET (DPR 1 and 2). Tile half NOT MET: D-54 gate (a) on cmu1 (REAL-VERIFIED) idle p95 11.98 ms vs 196.78 ms under heatmap traffic (ratio 16.43, limit 1.10); dense ratio 1.63 (also over 1.10); comparability (b) holds (11.98 inside 9.12..13.68). User decision, verbatim: 'Record; fix via gap plan'. Criterion text NOT changed; this is a gap, not an override."
    artifacts:
      - path: "src/backend/app/services/explainability_service.py"
        issue: "overview/_thumbnail (lines ~396-410) and patch_image (~370-390) read the slide under manager.lease + entry.lock, the same lock tile serving takes; a cold overview_heatmap render costs 228 ms in the committed benchmark and tiles queue behind it"
      - path: "src/backend/app/api/routes/explainability.py"
        issue: "max_size accepts any int in 256..2048 (1,793 distinct cold reads per slide; WR-BE-04), and _thumbnail does not re-check the cache after taking entry.lock"
      - path: "experiments/benchmarks/heatmap_overhead.json"
        issue: "gates.cmu1.ratio_met false (16.43 vs 1.10); gates.dense ratio 1.63"
    missing:
      - "Render the overview / thumbnail outside the tile lock (or off the shared OpenSlide handle), snap max_size to a small fixed set, and re-check the cache after acquiring entry.lock"
      - "Re-run experiments/benchmarks/heatmap_overhead.py on an idle machine; gate (a) ratio <= 1.10 on cmu1 and dense with comparability (b) still holding; re-commit heatmap_overhead.json"
      - "Then set XAI-03 to Complete in REQUIREMENTS.md"
  - truth: "XAI-06 / plan 10-11: the attention-check CLI can never touch held-out data (a trained model without --label-csv exits 2; a slide whose split is test, blank or absent exits 4 before any bag is loaded)"
    status: partial
    reason: "CR-AI-01 confirmed by reading experiments/attention_checks.py:351-352. The only rule forcing --label-csv is `contract.provenance != PROVENANCE_SYNTHETIC`, which looks at the registered model only. With a synthetic main model, one or more trained --fold-checkpoint models (same encoders and label_mapping) and no --label-csv, `dataset` is None, `_require_dev_slides` is skipped, split_check is 'not_performed', and the trained fold models run attention_for_bag and deletion_probe on whatever slide the synthetic inference points at (a synthetic model can be run on any slide through the API, including a held-out one). The run is also labelled SYNTHETIC-TESTED although trained weights were exercised. The module docstring and the 'XR-15 / R-49' claim therefore do not hold for this path. No grant or lock is touched, and the prerequisites are deliberate misuse, but the must-have is an absolute 'never'."
    artifacts:
      - path: "experiments/attention_checks.py"
        issue: "line 351: `if args.label_csv is None and contract.provenance != PROVENANCE_SYNTHETIC` ignores `provenances` (computed at line 344); honesty at lines 364-368 is SYNTHETIC-TESTED whenever any model is synthetic"
    missing:
      - "Change the guard to `if args.label_csv is None and provenances != {PROVENANCE_SYNTHETIC}` (exit 2)"
      - "Compute honesty as the least honest level over all models, not SYNTHETIC-TESTED when any one is synthetic"
      - "Regression test in experiments/tests/test_attention_checks_cli.py: synthetic main + trained fold + no --label-csv must exit 2 (or 4) and create no run directory"
  - truth: "XAI-04 honesty (plan 10-18 / T-10-18-01, P6): a predicted subtype, confidence or heatmap is never shown for a stale selection, so slide A's output never appears for slide B"
    status: partial
    reason: "CR-FE-01 confirmed by reading AnalysisPanel.tsx and App.tsx. On a switch A to B, AnalysisPanel renders once with slideId=B and status still A's (the reset effect's setStatus(null) lands on the next render). The report effect runs in that same commit (slideId is in its deps) and calls onSelectionChange({slideId: B, status: A, result: A, ...}). App's guard `reportedSelection.slideId === selectedId` then passes, useScreening / useAttentionSummary / useHeatmap are still keyed by A's inference_id (settled data is reused), so deriveScreeningState can reach `ready` and App hands A's heatmap and outlines to the viewer for at least one committed render. The next render (status null) corrects it. Not reproduced at runtime (code reading), no test covers a mid-flight slide switch (App.test and AnalysisPanel.test have none), and every per-row vitest/Playwright matrix test passes because each starts from a settled selection."
    artifacts:
      - path: "src/frontend/src/features/analysis/AnalysisPanel.tsx"
        issue: "lines 172-190: the selection is reported with status that does not belong to slideId; no `status.slide_id === slideId` check"
      - path: "src/frontend/src/App.tsx"
        issue: "lines 59-65: the guard trusts slideId equality only and does not check the payload's own slide_id"
    missing:
      - "Derive `statusForSlide = status !== null && status.slide_id === slideId ? status : null` in AnalysisPanel and use it for every derived value and the report effect"
      - "Defence in depth in App: also require `reportedSelection.status === null || reportedSelection.status.slide_id === selectedId`"
      - "App-level regression test: slide A ready, select slide B, assert `screening-output` and the viewer heatmap props are absent in every committed render"
  - truth: "SC1 / XAI-03 outline labels: rank-label chips mark only real top-k patch locations"
    status: partial
    reason: "CR-FE-02 confirmed in code (WSIViewer.tsx:716-738: only `b.w < 24` is skipped, the label origin is clamped into the canvas) AND visible in the user-approved UAT evidence: uat/07_z3_toggle_on.jpg shows chips '8' (top-left), '4' (bottom-left) and '2' (bottom-right, over the navigator) at canvas edges with no outline there, and uat/12_z2_toggle_on.jpg shows '8', '3', '6' down the left edge and '4', '2' at the bottom edge. These are the rank labels of off-screen outlines pinned to the nearest canvas edge, in the primary 'Show in viewer' flow; they falsely suggest top-ranked patches at those screen positions. The UAT README describes only the on-screen outlines (1 and 7) and did not flag the ghost chips."
    artifacts:
      - path: "src/frontend/src/features/wsi-viewer/WSIViewer.tsx"
        issue: "label loop at ~716-738 has no canvas-intersection test; unit test 'outlines draw dual rings and a rank label' uses only on-screen boxes"
    missing:
      - "Skip labels (and ideally strokes) for boxes that do not intersect the canvas: `b.x + b.w > 0 && b.y + b.h > 0 && b.x < cssW && b.y < cssH`"
      - "Unit test with one on-screen and one off-screen outline asserting a single fillText; re-capture UAT images 07, 10, 11, 12, 13, 14 for the README"
deferred: []
human_verification:
  - test: "Native resize grip of the right column (UAT step 4 / plan 10-31)"
    expected: "Dragging the bottom-right grip with a real mouse resizes the right column; the three-tab bar and Screening content stay usable"
    why_human: "A headless synthetic drag does not move a native resize grip; the user did not report on it at the 10-03 review, so it is still open"
  - test: "Outline contrast over the dark end of viridis"
    expected: "A top-k outline stays legible over dark cells"
    why_human: "Not exercisable in this product (outlines mark the 8 most-attended patches, which sit at the bright end); recorded as not covered by the UAT"
  - test: "V4 contribution layer and compact contribution-strip scroll (10-19), V4 real re-verification"
    expected: "On a deployed V4 result the `contribution:<class>` layer renders, the strip scrolls, and the same alignment checks hold"
    why_human: "V0 has no contribution layer; pending 09-02/09-03 and recorded as an addendum (D-55)"
  - test: "Vietnamese wording review"
    expected: "VI chrome and safety texts reviewed by a Vietnamese-speaking reviewer before the UNVERIFIED markers are removed"
    why_human: "Medical wording; by design every VI string carries an UNVERIFIED marker until reviewed (D-44)"
---

# Phase 10: Explainability & screening output UI Verification Report

**Phase Goal:** The user sees what the paper's Fig. 8 shows, adapted honestly to WSI: a model-predicted subtype with a fixed class list and scope statement; model confidence explicitly labelled "not severity"; a model card; an attention heatmap overlay with a legend and concentration statistic; a top-k patch gallery. Every unavailable state is honest. i18n scaffolding is in place for EN/VI.
**Verified:** 2026-10-20
**Status:** gaps_found
**Re-verification:** No (initial verification)

## Summary

The phase delivers the substantial part of its goal and I could falsify neither the core output nor the honesty design on the happy path: the Screening tab, the heatmap layer, the gallery, the model card, i18n and the backend routes all exist, are wired and are visibly working on the real V0 slide (I viewed UAT images 01, 07, 12 and 21 myself). But five items prevent a `passed` verdict:

1. Success criterion 2 is NOT MET (tile half). Known, user-decided, routed to gap closure (not an override).
2. CR-AI-01 defeats the absolute "can never touch held-out data" claim for XAI-06 on one (misuse) path.
3. CR-FE-01 violates the XAI-04 "never show output for a stale selection" invariant for at least one committed render on slide switch, and it is untested.
4. CR-FE-02 ghost rank labels are visible in the approved UAT screenshots, in the primary flow.

Items 2 to 4 are one- to few-line fixes with specified tests; they belong in the same gap-closure plan as item 1.

## Goal Achievement

### Observable Truths

| #  | Truth | Status | Evidence |
|----|-------|--------|----------|
| 1  | SC1: On a real TCGA prediction the heatmap aligns with level-0 patch coordinates; toggle, fade, threshold; hover shows rank and attention; gallery tile pans; tissue overlay and heatmap coexist | VERIFIED | Real backend test `test_phase10_real_heatmap.py` (ran, not skipped, per 10-26/10-03: top-8 cells equal manifest, top-1 pixel equals top viridis colour, patch image equals `read_patch`). UAT images 03-05, 07-09, 11, 15-16 (viewed 07 and 12): cells only on tissue, tooltip "Rank 1 of 19,462 - attention 0.00775", rank-1 cell matches gallery tile #1, tissue overlay and heatmap coexist (15/16 vs 17). Playwright `screening.spec.ts` has toggle/alpha at peak via getImageData, hover, top-10 %, gallery show-in-viewer, coexist tests. Caveat: in-sample development slide (alignment/plumbing, not performance), stated in the README. Ghost-label defect is tracked separately as truth 9 |
| 2  | SC2: 30k-patch synthetic heatmap pan/zoom p95 < 16 ms AND tile p95 unchanged against the Phase 3 baseline (11.4 ms) | FAILED | Frame half: `heatmap_frame_time.json` (31,329 cells, >= 300 frames, `frame_half_status` "MET at DPR 1 and DPR 2": frame_main_ms p95 on 0.4/0.5 ms, off 0.955/1.3 ms, gate 16 ms; rAF p95 16.7-16.8 ms, 0 long animation frames). Metric caveat (WR-AI-05): `frame_main_ms` excludes style/paint/composite and tile decode, so MET is a main-thread claim; the rAF interval gives indirect support. Tile half: `heatmap_overhead.json` gates.cmu1 idle 11.98 vs traffic 196.78 ms, ratio 16.43 > 1.10; dense ratio 1.63 > 1.10; comparability holds. Recorded as NOT MET by the user. Suspected cause confirmed in code: `_thumbnail` and `patch_image` hold `entry.lock` shared with tiles |
| 3  | SC3: Screening tab shows "model-predicted subtype", class list, scope statement, "model confidence (not severity)" calibrated or not, model card, non-diagnostic banner; every state-matrix row passes in vitest and Playwright | VERIFIED | UAT 01 and 21 show all elements (EN and VI). `screeningState.ts` implements every D-36 row with first-match precedence; `ready` requires texts, slide, status, ready extraction, model, no active job, result, no error and `screening.inference_id === result.inference_id`. I ran vitest: 20 files, 328 passed. Playwright `screening.spec.ts` (17 tests, incl. stale/no-inference/card missing/invalid/heatmap-unavailable rows and page.route rows for loading, load_error, no_model, inference_running, screening_error, texts_unavailable) plus `screening-clean.spec.ts`. The suite was measured by the orchestrator at 20 passed (not re-run by me). Honesty caveat for the transition between rows: see truth 8 |
| 4  | SC4: EN to VI changes the UI chrome and `<html lang>`; safety texts come from the backend; VI strings carry UNVERIFIED markers until reviewed | VERIFIED | `I18nProvider.tsx:69` sets `document.documentElement.lang`; `GET /api/assistant/safety-texts` serves `generation/texts/safety_texts.v0.yaml` via `safety_texts.py`; `review.ts` hard-codes `status: "UNVERIFIED"`; EN/VI catalogues 261 keys each (review script); UAT 21-26 show UNVERIFIED markers and diacritics; Playwright "EN<->VI changes chrome, html lang and persists" |
| 5  | XAI-01/XAI-02: torch-free `wsi_ai.visualization.heatmap`; `attention/summary`, `heatmap.png`, `attention/cells`, `overview.jpg` with ETags and 409 `stale_inference`; manifest-backed patch thumbnail that survives restart | VERIFIED | Torch/scipy/torchvision absent after importing `wsi_ai.visualization.heatmap` and `wsi_ai.evaluation.attention_checks` (run with `-I`: `[]`); all routes present in `routes/explainability.py` and `routes/screening.py`; `require_fresh_inference` is first in each route (review BE traced it); `patch_image` reads from the persisted manifest, not the in-memory preview. Heatmap unit tests passed (run). Warnings WR-BE-01/02 (summary 304 without revalidation; `sc1-` ETag omits the heatmap block and card reason) weaken ETag precision but not the 409 stale ordering |
| 6  | XAI-06 implemented: model randomisation (Spearman), deletion test vs random removal (cluster bootstrap), fold stability; library split-agnostic, `--split test` exits 4, no grant path | VERIFIED | `wsi_ai.evaluation.attention_checks` and `inference.attention_probes` exist (tests pass: 46 passed incl. split-agnostic import guard); CLI tests with refuse/split/never selectors: 4 passed; `experiments/attention_checks.py` has no unlock option and no grant machinery (docstring line 20). Review WR-AI-01/02 (no minimum-cluster guard on the CI; the `classifier` cascade stage is a guaranteed rho = 1) are quality warnings |
| 7  | XAI-06 / 10-11 prohibition: the CLI can never read or count a held-out slide | FAILED | CR-AI-01 (see gaps): guard bypass with synthetic main model + trained fold checkpoint + no `--label-csv` |
| 8  | XAI-04 / T-10-18-01: output is never shown for a stale selection (slide switch) | FAILED | CR-FE-01 (see gaps): slide A's prediction, confidence and heatmap can render for slide B for >= 1 committed render; untested |
| 9  | SC1 / 10-16: outline rank chips mark only real top-k patch positions | FAILED | CR-FE-02 (see gaps): ghost chips visible in `uat/07_z3_toggle_on.jpg` and `uat/12_z2_toggle_on.jpg` |

**Score:** 5/9 truths verified (0 present, behavior-unverified; no overrides). Truths 1, 3, 4, 5 and 6 are verified; truths 2, 7, 8 and 9 failed.

### Deferred Items

None. Step 9b checked Phases 11-18: none addresses the heatmap tile-lock contention, the CLI guard, the slide-switch race or the label clipping (Phase 17-04's "tile p95 during LLM" is a different measurement and was not accepted as a match). The Phase 16 held-out evaluation consumes the attention library, which makes CR-AI-01 worth closing first.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/ai/wsi_ai/visualization/{heatmap,colormaps}.py` | torch-free heatmap core | VERIFIED | Substantive, imported by the backend service, heatmap tests pass, torch-free import confirmed |
| `src/ai/wsi_ai/generation/texts/safety_texts.v0.yaml` + `safety_texts.py` | versioned safety texts and loader | VERIFIED | Served by `/assistant/safety-texts`; consumed by `useSafetyTexts` |
| `src/ai/wsi_ai/evaluation/attention_checks.py`, `inference/attention_probes.py` | attention-check library | VERIFIED | 46 tests pass; torch/scipy-free import confirmed |
| `experiments/attention_checks.py` | dev-only CLI | PARTIAL | Exists and wired; guard bypass CR-AI-01 |
| `src/backend/app/api/routes/{explainability,screening}.py`, services | routes and services | VERIFIED (with warnings) | All D-11 routes present; see WR-BE-01/02/04 |
| `src/backend/scripts/seed_e2e_fixture.py` | single E2E seeder | VERIFIED (with warning) | Works; unguarded destructive writes (WR-BE-03) |
| `src/frontend/src/features/screening/*` (ScreeningTab, ScreeningOutput, screeningState, hooks, ModelCard, AboutData, HeatmapControls, TopPatchGallery, OverviewThumbs) | Screening tab | VERIFIED | All present with tests; composed in `App.tsx` |
| `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` heatmap layer | keyed overlay, culling, DPR, outlines, hover | PARTIAL | Works (UAT); ghost labels CR-FE-02 |
| `src/frontend/src/i18n/*` | typed catalogues, `formatPercent`, provider, toggle, review notice | VERIFIED | Present; parity 261/261 |
| `src/frontend/tests/browser/{screening,screening-clean,heatmap-perf,viewer}.spec.ts` | Playwright | VERIFIED | 17 + 1 + 1 test blocks in the three Phase 10 specs |
| `experiments/benchmarks/heatmap_frame_time.json`, `heatmap_overhead.json` | committed SC2 evidence | VERIFIED as evidence | Evidence shows tile gate NOT MET |
| `.planning/phases/10-.../uat/` | 25 JPEG screenshots + README | VERIFIED | Present; user approved; shows ghost labels |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `App.tsx` | `ScreeningTab` / `WSIViewer` | `useScreeningTabData`, `heatmap`/`highlights`/`focusRegion`/`heatmapTooltip` props | WIRED | Viewer heatmap gated on ready + shown + non-empty caption |
| `App.tsx` | `AnalysisPanel` | `onSelectionChange` -> `reportedSelection` | PARTIAL | Wired, but the slide-id guard is bypassable (CR-FE-01) |
| `useScreeningTabData` | backend routes | `useScreening`, `useAttentionSummary`, `useModelCard`, `useHeatmap`, `useSafetyTexts` | WIRED | Keyed resources; late responses dropped; no polling loop duplicated |
| `explainability_service` | OpenSlide handle | `manager.lease` + `entry.lock` | WIRED but harmful | Same lock as tile serving: cause of the D-54 gate (a) failure |
| `experiments/attention_checks.py` | `wsi_ai.evaluation.attention_checks` / `attention_probes` | library calls | WIRED | No local numerics |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| ScreeningOutput | prediction, confidence | `/api/inference/{id}/screening` from stored `result.json` + card | Yes (UAT 01: 84.3 % / 15.7 %, T = 1.2 from the registered V0) | FLOWING |
| WSIViewer heatmap | image, grid, cells | `heatmap.png`, `attention/summary`, `attention/cells` from `attention.h5` | Yes (19,462 cells on the real slide) | FLOWING |
| TopPatchGallery | patch images | `/patches/{i}/image` from manifest + `read_patch` | Yes (UAT 07: gallery #1 matches rank-1 cell) | FLOWING |
| ModelCard / AboutData | card, acknowledgement | `/models/{id}/card`, `/about/data` | Yes (UAT 19, 20) | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Frontend unit suite | `cd src/frontend && npx vitest run` | 20 files, 328 passed | PASS |
| Heatmap + attention-check library | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_visualization_heatmap.py tests/test_attention_checks.py -q` | all passed | PASS |
| CLI held-out refusal tests | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_attention_checks_cli.py -q -k "refuses or split or never"` | 4 passed, 10 deselected | PASS |
| Torch-free imports | `python -I -c "import wsi_ai.visualization.heatmap, wsi_ai.evaluation.attention_checks; ..."` | no torch/scipy/torchvision in `sys.modules` | PASS |
| CR-AI-01 bypass | read `experiments/attention_checks.py:344-352` | guard checks only `contract.provenance`; not executed | CONFIRMED BY CODE (not run) |
| Full ai / backend / experiments suites, tsc, vite build, Playwright | not re-run (long; orchestrator measured: 1799+1 skipped / 316 / 663 / 328 / clean / ok / 20) | n/a | SKIP |

### Probe Execution

Step 7c: SKIPPED. No PLAN or verification criterion declares a `probe-*.sh`, and no conventional `scripts/*/tests/probe-*.sh` applies to this phase.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| XAI-01 | 10-04, 10-09, 10-14, 10-17, 10-01, 10-26, 10-32, 10-03 (and others) | Torch-free heatmap module; summary/png/cells/overview with ETags and 409 stale | SATISFIED | Truth 5; warnings WR-BE-01/02 |
| XAI-02 | 10-09, 10-20, 10-01, 10-25, 10-26, 10-03 | Manifest-backed patch thumbnail surviving restart | SATISFIED | Truth 5, truth 1 (UAT gallery) |
| XAI-03 | 10-08, 10-13, 10-16, 10-18, 10-02, 10-25, 10-30, 10-31, 10-03 | Viewer heatmap layer, keyed overlays, culling, DPR, 30k frame < 16 ms, tile p95 unchanged | BLOCKED | Truth 2: tile gate NOT MET; REQUIREMENTS.md correctly leaves it Pending; also CR-FE-02 |
| XAI-04 | 10-15, 10-18, 10-22, 10-23, 10-24, 10-25, 10-02, 10-31 (and others) | Screening tab, model card, banner, gallery, honest state matrix | SATISFIED with gap | Truths 3 and 8: matrix verified; stale-selection transition CR-FE-01 should be fixed. REQUIREMENTS.md has it Complete; recommend the gap plan re-confirm it |
| XAI-05 | 10-05, 10-07, 10-10, 10-12, 10-15, 10-19, 10-27, 10-29 (and others) | In-house i18n, `Intl` formatting, language toggle, `<html lang>`, backend safety texts v0 | SATISFIED | Truth 4 |
| XAI-06 | 10-06, 10-11, 10-03 | Randomisation, deletion vs random, fold stability in experiments | SATISFIED with gap | Truth 6 implemented; truth 7: CR-AI-01 guard bypass. REQUIREMENTS.md has it Complete; recommend the gap plan re-confirm it |

All six IDs appear in at least one PLAN `requirements:` frontmatter (counts across the 32 plans: XAI-01 x9, XAI-02 x7, XAI-03 x11, XAI-04 x16, XAI-05 x13, XAI-06 x4). No orphaned requirements: REQUIREMENTS.md maps exactly XAI-01..06 to Phase 10, and each is claimed by a plan.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `experiments/attention_checks.py` | 351 | Guard keyed on the main model only (CR-AI-01) | BLOCKER (for truth 7) | Held-out guard bypass on a misuse path |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx` / `App.tsx` | 172-190 / 59-65 | Stale selection stamped with the new slide id (CR-FE-01) | BLOCKER (for truth 8) | Transient wrong-slide prediction/heatmap |
| `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` | 716-738 | Label clamp without visibility test (CR-FE-02) | BLOCKER (for truth 9) | False rank chips at canvas edges |
| `src/backend/app/services/explainability_service.py` | ~370-410 | Slide reads under the shared tile lock; no cache re-check after lock | BLOCKER (for truth 2) | Tile p95 16x under overview traffic |
| `src/frontend/src/features/screening/OverviewThumbs.tsx` | 87-103 | Heatmap `<img>` rendered when `heatmap_caption` is missing (WR-FS-01) | WARNING | Edge-case breach of the "no heatmap without caption" prohibition (10-02); only if the backend payload lacks the key |
| `src/frontend/src/features/screening/ScreeningOutput.tsx` | 349-379 | "calibrated" tag without qualification when the card is not ok (WR-FS-02) | WARNING | Overstated confidence when the card cannot be checked |
| `src/backend/app/api/routes/explainability.py` / `screening_service.py` | 36-47 / 430 | 304 without revalidation; sc1 ETag omits heatmap block (WR-BE-01/02) | WARNING | Stale 304 for a removed/corrupt `attention.h5` |
| `src/backend/scripts/seed_e2e_fixture.py` | 96-107 | Unguarded `unlink` / `rmtree` (WR-BE-03) | WARNING | Could delete real slides if pointed at `data/` |
| `docs/TODO.md`, `docs/DEV_GUIDE.md` | n/a | Stale counts and open items (WR-BE-05) | WARNING | Docs contradict AGENTS.md |
| other 10-REVIEW items | n/a | 33 warnings / 30 info total; test-adequacy gaps (WR-FS-06/07, WR-AI-09), harness isolation (WR-FE-04/05/06) | WARNING / INFO | See 10-REVIEW.md; worth folding into the gap plan only where cheap |

Debt-marker scan (`TBD|FIXME|XXX`) over the 120 phase files: no hit in code; one hit in `docs/DECISIONS.md:182` ("TBD"), a line from commit e4dc50dd (2026-09-20) that Phase 10 did not add, so it is not a phase blocker. Known cosmetic deferred items (HUD zoom lag, heatmap over the OSD navigator) are logged in `deferred-items.md` and are not counted.

### Human Verification Required

See the `human_verification` frontmatter. In order: (1) native resize grip with a real mouse, still open from the 10-03 review; (2) outline contrast over the dark viridis end (not exercisable here, informational); (3) V4 contribution layer and strip scroll after 09-02/09-03; (4) Vietnamese wording review. Pending user action (not a verification item): add `WSI_EXPLAIN_CACHE_BYTES=67108864` and `WSI_API_PROXY_TARGET=http://localhost:8000` to `.env.example`; I confirmed neither string is in `.env.example` yet.

### Gaps Summary

Run `/gsd-plan-phase 10 --gaps` with four concerns, in this priority:

1. **Tile latency under heatmap traffic (SC2, XAI-03).** The expected root cause is cold overview and patch reads holding `entry.lock`, which tile serving also takes. Fix the lock scope, snap `max_size`, re-check the cache after taking the lock (WR-BE-04), then re-measure with `heatmap_overhead.py` on an idle machine. Do not relax the criterion.
2. **Slide-switch stale selection (CR-FE-01).** Slide-consistent `status` in AnalysisPanel, a payload check in App, and an App-level slide-switch regression test. This protects the phase's central honesty claim.
3. **Ghost rank labels (CR-FE-02).** Add a canvas-intersection test, a unit test, and re-capture the affected UAT images (07, 10-14).
4. **CLI guard bypass (CR-AI-01).** One-line guard fix plus a regression test and the honesty-level correction, ideally before Phase 16 uses the attention library.

Cheap related warnings worth including: WR-FS-01 (caption gate in OverviewThumbs), WR-FS-02 (calibrated tag with an unverified card), WR-BE-01/02 (304 revalidation and ETag coverage), WR-BE-05 (stale docs). After closure, re-verify; XAI-04 and XAI-06 should be re-confirmed, and XAI-03 can then move to Complete.

What I confirmed independently versus took on trust: I re-ran vitest (328), the heatmap and attention-check library tests, four CLI refusal tests and the torch-free import check; I read the three critical code sites and viewed four UAT images. I did not re-run the full ai/backend/experiments suites, tsc, vite build or Playwright, and rely on the orchestrator's recorded counts for those. CR-FE-01 and CR-AI-01 were confirmed by reading code, not by reproducing them.

---

_Verified: 2026-10-20_
_Verifier: Claude (gsd-verifier)_
