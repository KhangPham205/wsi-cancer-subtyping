---
phase: 10-explainability-screening-output-ui
verified: 2026-10-20T00:00:00Z
status: passed
verifier_status: gaps_found
override: "status set to passed by user decision 2026-10-20 to close Phase 10; the verifier's verdict was gaps_found (SC2 tile half / XAI-03 not met, XAI-03 Deferred). See 'Override' under Gaps Summary."
score: 8/9 must-haves verified
behavior_unverified: 0
overrides_applied: 1
re_verification:
  previous_status: gaps_found
  previous_score: 5/9
  gaps_closed:
    - "XAI-06 / 10-11: attention-check CLI can never touch held-out data (CR-AI-01, closed by 10-36)"
    - "XAI-04 / T-10-18-01: no output for a stale selection on slide switch (CR-FE-01, closed by 10-34)"
    - "SC1 / 10-16: rank chips mark only real top-k patch positions (CR-FE-02, closed by 10-35, UAT re-captured and user-approved in 10-38)"
  gaps_remaining:
    - "SC2 / XAI-03 tile half: tile p95 under heatmap traffic unchanged against the Phase 3 baseline (NOT MET after 10-33; ratio 1.216 on cmu1, 1.497 on dense, limit 1.10)"
  regressions: []
gaps:
  - truth: "Success criterion 2 (XAI-03): with a 30k-patch synthetic heatmap, pan/zoom p95 frame time < 16 ms AND tile p95 is unchanged against the Phase 3 baseline (11.4 ms idle)"
    status: failed
    reason: "Frame half MET at DPR 1 and DPR 2 (heatmap_frame_time.json, frame_half_status 'MET at DPR 1 and DPR 2'). Tile half NOT MET after the 10-33 fix, measured by 10-37 with the unchanged instrument: experiments/benchmarks/heatmap_overhead.json gates.cmu1 ratio 1.2162645218945487 (idle p95 11.19 ms, traffic p95 13.61 ms, ratio_met false, comparable true) and gates.dense ratio 1.496774193548387 (idle 3.1 ms, traffic 4.64 ms, ratio_met false), limit 1.10. The 10-33 reader-handle fix removed the dominant effect (cmu1 ratio 16.43 -> 1.216) but not the residual tail; the traffic p95 of 13.61 ms is also 19 % above the 11.4 ms Phase 3 baseline itself. The criterion text and the gate were not edited and no override exists. User decision, verbatim: 'Select: investigate' (a /gsd-debug session on the residual tile-latency tail comes before another fix). Measurement caveat (10-REVIEW WR-01, confirmed here): after the max_size bucket snap, the benchmark's 30 overview sizes (OVERVIEW_SIZES = range(2048, 255, -64), heatmap_overhead.py:94-95) hit only four buckets, so the traffic worker's two overview.jpg calls per cycle are served from the render cache after about four cycles and only the 12 uncached patch reads per cycle still reach the slide. The 10-37 'under traffic' overview load is therefore lighter than the 10-30 load, so the committed numbers understate the real residual overhead, and the instrument can no longer be taken as proof of a MET result without a fix (cold overview each cycle)."
    artifacts:
      - path: "experiments/benchmarks/heatmap_overhead.json"
        issue: "gates.cmu1.ratio_met false (1.2163 vs 1.10); gates.dense.ratio_met false (1.4968 vs 1.10)"
      - path: "experiments/benchmarks/heatmap_overhead.py"
        issue: "traffic generator no longer produces cold overview reads after the 10-33 bucket snap (WR-01); comment and TrafficWorker docstring say it does"
      - path: "src/backend/app/services/explainability_service.py"
        issue: "residual tile-latency tail under heatmap traffic not yet explained (GIL contention vs remaining lock or cache effect); lock isolation itself is verified (see truth 2 evidence)"
    missing:
      - "Run the user-chosen /gsd-debug session on the residual tile-latency tail (separate GIL contention, reader/tile lock and cache effects) before planning another fix"
      - "Make the traffic worker's overview reads cold again (purge caches per cycle or vary the key) so a re-measurement is not optimistic, correct the OVERVIEW_SIZES comment and the TrafficWorker docstring"
      - "Re-measure on an idle machine: gate (a) ratio <= 1.10 on cmu1 and dense with comparability (b) holding; re-commit heatmap_overhead.json; then set XAI-03 to Complete in REQUIREMENTS.md"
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
  - test: "Documentation honesty read of the ADR-43 amendment and the XAI rows (10-39 D6)"
    expected: "In-sample results are never described as model performance; criterion 2 and XAI-03 wording matches the committed measurements"
    why_human: "Tone and framing are a judgment call; identifier greps and tests do not cover them"
---

# Phase 10: Explainability & screening output UI Verification Report

**Phase Goal:** The user sees what the paper's Fig. 8 shows, adapted honestly to WSI: a model-predicted subtype with a fixed class list and scope statement; model confidence explicitly labelled "not severity"; a model card; an attention heatmap overlay with a legend and concentration statistic; a top-k patch gallery. Every unavailable state is honest. i18n scaffolding is in place for EN/VI.
**Verified:** 2026-10-20
**Status:** gaps_found
**Re-verification:** Yes, after gap closure (plans 10-33..10-39)

## Summary

Three of the four previous gaps are closed and I confirmed each in the code, in the tests (including one mutation check of my own) and, for the ghost labels, in the re-captured UAT images. The fourth, the tile half of success criterion 2, is not closed: the 10-33 reader-handle fix cut the cmu1 ratio from 16.43 to 1.216, but the D-54 gate (limit 1.10) still fails on both cmu1 and dense. The user chose `Select: investigate`, so the right outcome is an honest `gaps_found` with XAI-03 left Pending, which is what REQUIREMENTS.md says. Nothing was weakened to get there: the criterion text, the gate and the instrument logic are unchanged (the only change to `heatmap_overhead.py` since the 10-30 instrument is docstrings, 10 lines).

One thing weakens even the failing number: after the `max_size` bucket snap the benchmark's overview traffic is no longer cold after about four cycles (WR-01, confirmed by reading `OVERVIEW_SIZES` and the route snap). The tile half is therefore not merely unmet, it is measured under a lighter load than intended, so a later MET from this script alone would not be trustworthy until the traffic worker is fixed. This is recorded in the gap.

New warnings from the delta review (WR-02 one-render stale `loadError` on slide switch; WR-03 CLI guard ordering and test precision) are real but do not violate a must-have as worded; see the truths below.

## Previous gaps, re-checked

| # | Previous gap | Status now | Evidence |
|---|--------------|------------|----------|
| 1 | SC2 tile half NOT MET (overview/patch reads held the tile lock) | NOT CLOSED (reduced, still failing) | Code fix present and effective (below); gate still fails: cmu1 1.2163, dense 1.4968, limit 1.10 |
| 2 | CR-AI-01 attention-check CLI guard bypass | CLOSED | `experiments/attention_checks.py:349-358` |
| 3 | CR-FE-01 slide-switch stale selection | CLOSED (one residual, WR-02) | `AnalysisPanel.tsx:82-83, 176-194`, `App.tsx:59-65`, `App.slideSwitch.test.tsx` |
| 4 | CR-FE-02 ghost rank labels | CLOSED | `WSIViewer.tsx:696-699`, WSIViewer tests, UAT images 07 and 12 viewed |

## Goal Achievement

### Observable Truths

| #  | Truth | Status | Evidence |
|----|-------|--------|----------|
| 1  | SC1: On a real TCGA prediction the heatmap aligns with level-0 patch coordinates; toggle, fade, threshold; hover shows rank and attention; gallery tile pans; tissue overlay and heatmap coexist | VERIFIED | No regression. `test_phase10_real_heatmap.py` ran unskipped in 10-39 (backend 336 passed, 0 skipped); I re-ran the three backend explainability test files (80 passed). Re-captured `uat/07_z3_toggle_on.jpg` and `uat/12_z2_toggle_on.jpg` (viewed): cells on tissue, hover tooltip "Rank 1 of 19,462 - attention 0.00775", rank-1 cell equals gallery tile #1 (57,291 / 6,084), legend and concentration statistic ("top 10% of patches hold 32.5% of attention") in the panel. In-sample development slide, plumbing not performance, stated in the UAT README |
| 2  | SC2: 30k-patch synthetic heatmap pan/zoom p95 < 16 ms AND tile p95 unchanged against the Phase 3 baseline (11.4 ms) | FAILED | Frame half MET: `heatmap_frame_time.json` `frame_half_status` "MET at DPR 1 and DPR 2" (heatmap-on p95 0.4 / 0.5 ms, off 0.9 / 1.3 ms, gate 16 ms; rAF-interval and `frame_main_ms` caveat WR-AI-05 unchanged; the run's `competing_load.before` shows GPU util 38 %, load1 0.42, which does not affect a main-thread metric). Tile half NOT MET: `heatmap_overhead.json` cmu1 ratio 1.2162645218945487 (11.19 -> 13.61 ms), dense 1.496774193548387 (3.1 -> 4.64 ms), both `ratio_met` false, limit 1.10, comparability true on cmu1. Committed JSON read directly. The fix itself is real: `SlideManager.lease_reader` (own `_reader_lock`, `shared_cache=False`, retire-on-version-change) and `_thumbnail` / `patch_image` re-check the cache under `reader.lock` and never take `entry.lock`; `test_explainability_tile_isolation.py` plus slide-manager and API tests pass (80 passed). Residual cause unproven; user chose `investigate` |
| 3  | SC3: Screening tab shows "model-predicted subtype", class list, scope statement, "model confidence (not severity)", model card, non-diagnostic banner; every state-matrix row passes in vitest and Playwright | VERIFIED | No regression. I re-ran vitest: 21 files, 342 passed (was 328/20 at the first verification; +14 from 10-34/10-35). `tsc --noEmit` clean. Playwright 20 passed per 10-39 (not re-run by me). UAT 01 and 21 unchanged (19 images untouched since a11106e per the README). `OverviewThumbs` now also refuses a heatmap image without `heatmap_caption` (WR-FS-01 closed, 10-34) |
| 4  | SC4: EN to VI changes the UI chrome and `<html lang>`; safety texts come from the backend; VI strings carry UNVERIFIED markers until reviewed | VERIFIED | No regression. i18n tests in the 342 vitest pass (`i18n.test.tsx`, `chrome.test.tsx`); `test_safety_texts_api.py` is inside the backend 336; UAT 21-26 unchanged |
| 5  | XAI-01/XAI-02: torch-free heatmap module; routes with ETags and 409 `stale_inference`; manifest-backed patch thumbnail | VERIFIED | Routes and tests pass (80 passed in the three backend files I ran; full backend 336 passed, 0 skipped per 10-39). Improvement: summary route validates attention before the 304 (WR-BE-01); `max_size` snaps to buckets (256, 512, 1024, 2048) with post-snap ETag params and route range 256..2048 unchanged. Caveat IN-01: validation is cached per process (the files are immutable per inference) |
| 6  | XAI-06 implemented: randomisation (Spearman), deletion vs random removal, fold stability; library split-agnostic; `--split test` exits 4; no grant path | VERIFIED | No regression: `experiments/tests/test_attention_checks_cli.py` 18 passed (was 14; I ran it); experiments 667 passed per 10-39. No unlock or grant machinery in `attention_checks.py` |
| 7  | XAI-06 / 10-11 prohibition: the CLI can never read or count a held-out slide | VERIFIED | `attention_checks.py:349-358`: a mixed-provenance run (synthetic main + trained fold) now exits 2 (`EXIT_CONFIG`) before any inference, label, feature or run directory is touched; every trained run needs `--label-csv` (exit 2) and passes `_require_dev_slides` (split / patient level, exit 4); honesty is derived from the single shared provenance (`(provenance,) = provenances`). The CR-AI-01 attack path (synthetic main, trained folds, no `--label-csv`) is refused. Regression tests exist and pass (`test_cli_refuses_trained_fold_with_synthetic_main_without_labels`, `..._mixed_provenance_even_with_labels`, `..._patient_with_a_test_slide`). Warning WR-03: the mixed guard runs after the fold-mismatch check, so a mixed run whose folds also differ in encoders or label mapping exits 4 rather than 2 (still refused before any data is read), and the main regression test pins the mixed guard, not the rewritten label rule (which is now equivalent to the old one). Neither weakens the "never" |
| 8  | XAI-04 / T-10-18-01: output is never shown for a stale selection (slide switch) | VERIFIED (residual WR-02) | `AnalysisPanel.tsx:82-83` derives `statusForSlide` (null unless `status.slide_id === slideId`) and uses it for every derived value, render branch, polling flag and the lifted report (`:181`); `App.tsx:59-65` additionally requires `status === null \|\| status.slide_id === selectedId`. Behavioral evidence: `App.slideSwitch.test.tsx` (real AnalysisPanel, MutationObserver over `screening-output` / `screening-headline` plus every viewer props object after the switch) passes. Mutation check I ran: replacing `statusForSlide` with `status` and neutralising the App check made the slide-switch test fail (1 failed, 1 passed); files restored (`git status` shows only the pre-existing `milestone.lock`). Residual (WR-02, confirmed in `AnalysisPanel.tsx:73, 86-93, 106-108, 182`): `loadError` is not slide-tagged, so for one commit after a switch the report can carry slide A's load error with `status: null`, giving a one-render spurious `load_error` row for slide B. It never shows a prediction, confidence or heatmap and self-heals on the next render, so the must-have as worded holds; flagged as a warning |
| 9  | SC1 / 10-16: outline rank chips mark only real top-k patch positions | VERIFIED | `WSIViewer.tsx:696-699` pushes a box only if `x + w > 0 && y + h > 0 && x < cssW && y < cssH` on the snapped box, and the one list feeds underlay, ring and label passes. Tests for off-screen, edge-touching, 1 px overlap, DPR 2 and a pill-intersection property pass in the 342. Re-captured `07_z3_toggle_on.jpg` and `12_z2_toggle_on.jpg` viewed: only ranks 7 and 1 on their outlines, no chip at any canvas edge (the previous ghost chips 8, 4, 2 and 8, 3, 6, 4, 2 are gone). README records 2 boxes / 2 labels for each of 07, 10-14 and the user's `Approved` |

**Score:** 8/9 truths verified (0 present, behavior-unverified; no overrides). Truth 2 failed.

### Deferred Items

None. Re-checked against Phases 11-18: none schedules the residual heatmap tile-latency tail (Phase 17-04's "tile p95 during LLM" is a different measurement). The `/gsd-debug` session the user selected is outside the phase plan list and is not a deferral.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/backend/app/services/slide_manager.py` (`lease_reader`, `_acquire_reader`, `_release_reader`, `_evict_readers`) | Dedicated explainability handles, own lock, bounded, retire-on-change, closed in `close_all` | VERIFIED | Present and wired into `explainability_service`; no use of `entry.lock`; tests pass |
| `src/backend/app/services/explainability_service.py` (`snap_overview_size`, `_thumbnail`, `patch_image`) | Reads off the tile lock, single cold read per key, bucket snap | VERIFIED | Cache re-check under `reader.lock`, fill before release; buckets (256, 512, 1024, 2048) |
| `src/backend/tests/test_explainability_tile_isolation.py` | Tile does not block behind a cold read | VERIFIED | Passes (inside the 80) |
| `experiments/attention_checks.py` | Dev-only CLI with the all-model guard | VERIFIED | See truth 7 |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx`, `src/frontend/src/App.tsx`, `src/frontend/src/App.slideSwitch.test.tsx` | Slide-consistent selection and regression test | VERIFIED | See truth 8 |
| `src/frontend/src/features/wsi-viewer/WSIViewer.tsx` heatmap and outline layer | Keyed overlay, culling, DPR, outlines, on-canvas rank labels | VERIFIED | See truth 9 |
| `src/frontend/src/features/screening/OverviewThumbs.tsx` | No heatmap image without caption | VERIFIED | Tests pass |
| `experiments/benchmarks/heatmap_frame_time.json` | SC2 frame evidence | VERIFIED as evidence | MET at DPR 1 and 2 |
| `experiments/benchmarks/heatmap_overhead.json` | SC2 tile evidence | VERIFIED as evidence | Evidence shows the tile gate NOT MET |
| `experiments/benchmarks/heatmap_overhead.py` | Instrument | PARTIAL | Code unchanged since the 10-30 instrument (docstring-only diff, 10 lines); traffic no longer cold for overview reads after the bucket snap (WR-01) |
| `.planning/phases/10-.../uat/` | 25 JPEGs and README | VERIFIED | Six images re-captured in 10-38 and user-approved; 19 unchanged |
| `.planning/REQUIREMENTS.md` | Evidence-conditional XAI statuses | VERIFIED | See requirements table |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `explainability_service` | OpenSlide | `manager.lease_reader` + `reader.lock` | WIRED | No longer shares `entry.lock` with tiles |
| `AnalysisPanel` | `App` | `onSelectionChange` -> `reportedSelection` -> `selection` memo | WIRED | Producer derives per slide, consumer re-checks the payload slide id |
| `App` | `ScreeningTab` / `WSIViewer` | `useScreeningTabData`, heatmap / highlights / focusRegion props | WIRED | Gated on ready + shown + caption + non-empty summary |
| `WSIViewer.draw` | outline boxes | `boxes` filter -> underlay, ring, label passes | WIRED | One filter feeds all three passes |
| `attention_checks.py` | `wsi_ai.evaluation.attention_checks` / `attention_probes` | library calls | WIRED | No local numerics |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| ScreeningOutput | prediction, confidence | `/api/inference/{id}/screening` | Yes (UAT 01) | FLOWING |
| WSIViewer heatmap | image, grid, cells | `heatmap.png`, `attention/summary`, `attention/cells` | Yes (19,462 cells, UAT 07/12) | FLOWING |
| TopPatchGallery | patch images | `/patches/{i}/image` via the reader handle | Yes (UAT 07: gallery #1 equals rank-1 cell) | FLOWING |
| OverviewThumbs | overview image | `/overview.jpg` via the reader handle | Yes; no heatmap pixels without the caption | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Frontend unit suite | `cd src/frontend && npx vitest run` | 21 files, 342 passed | PASS |
| Type check | `cd src/frontend && npx tsc --noEmit` | exit 0, no output | PASS |
| Attention CLI guards | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_attention_checks_cli.py -q` | 18 passed | PASS |
| Tile isolation, reader pool, explainability API | `cd src/backend && .venv/bin/python -m pytest tests/test_explainability_tile_isolation.py tests/test_slide_manager.py tests/test_explainability_api.py` | 80 passed | PASS |
| Slide-switch test discriminates (mutation) | revert `statusForSlide` and the App payload check, run `App.slideSwitch.test.tsx` | 1 failed, 1 passed; files restored | PASS (test is a real guard) |
| Tile gate | read `heatmap_overhead.json` gates | cmu1 1.2163, dense 1.4968, both `ratio_met` false | FAIL (gap) |
| Frame gate | read `heatmap_frame_time.json` | MET at DPR 1 and DPR 2 | PASS |
| Full ai / backend / experiments suites, vite build, Playwright | not re-run by me (10-39 measured: 1799+1 skipped / 336, 0 skipped / 667 / built / 20 passed) | n/a | SKIP |

### Probe Execution

Step 7c: SKIPPED. No PLAN or verification criterion declares a `probe-*.sh`, and no conventional `scripts/*/tests/probe-*.sh` applies.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| XAI-01 | 10-01, 10-04, 10-09, 10-14, 10-17, 10-26, 10-32, 10-33, 10-39 (and others) | Torch-free heatmap; summary / png / cells / overview with ETags and 409 stale; 304 only after validation | SATISFIED | Truth 5; REQUIREMENTS.md Complete (consistent) |
| XAI-02 | 10-09, 10-20, 10-25, 10-26, 10-33, 10-39 (and others) | Manifest-backed patch thumbnail surviving restart | SATISFIED | Truth 5, truth 1; REQUIREMENTS.md Complete (consistent) |
| XAI-03 | 10-08, 10-13, 10-16, 10-18, 10-25, 10-30, 10-31, 10-33, 10-35, 10-37, 10-38, 10-39 (and others) | Viewer heatmap layer, keyed overlays, outlines and labels, 30k frame < 16 ms, tile p95 unchanged | BLOCKED | Truth 2: tile half NOT MET. REQUIREMENTS.md correctly leaves the checkbox unticked and the traceability row Pending with the 10-37 numbers; the ghost-label part (truth 9) is now satisfied |
| XAI-04 | 10-15, 10-18, 10-22, 10-23, 10-24, 10-25, 10-31, 10-34, 10-39 (and others) | Screening tab, model card, banner, gallery, honest state matrix | SATISFIED | Truths 3 and 8; re-confirmed after the slide-switch fix (WR-02 residual noted); REQUIREMENTS.md Complete (consistent) |
| XAI-05 | 10-05, 10-07, 10-10, 10-12, 10-15, 10-19, 10-27, 10-29, 10-39 (and others) | In-house i18n, `Intl`, language toggle, `<html lang>`, backend safety texts v0 | SATISFIED | Truth 4; REQUIREMENTS.md Complete (consistent) |
| XAI-06 | 10-06, 10-11, 10-36, 10-39 | Randomisation, deletion vs random, fold stability; never held-out | SATISFIED | Truths 6 and 7; re-confirmed after the guard fix; REQUIREMENTS.md Complete (consistent) |

All six IDs appear in at least one PLAN `requirements:` frontmatter and in `.planning/REQUIREMENTS.md` (lines 245-271 checkboxes, 587-592 traceability, one row each). No orphaned requirements: the file maps exactly XAI-01..06 to Phase 10. REQUIREMENTS.md statuses match this verification: five Complete, XAI-03 Pending. The Complete rows keep the in-sample wording (alignment and plumbing, not model performance; held-out test pending Phase 16).

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `experiments/benchmarks/heatmap_overhead.json` | gates | Tile gate false on cmu1 and dense | BLOCKER (truth 2) | Success criterion 2 not met |
| `experiments/benchmarks/heatmap_overhead.py` | 94-95, 445-451 | Traffic overview reads cold only about four times after the bucket snap; comment and docstring claim otherwise (WR-01) | WARNING (weakens the SC2 instrument) | Re-measurements are optimistic; fix before the next measurement |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx` | 73, 106-108, 182 | `loadError` not slide-tagged; one-render stale `load_error` on slide switch (WR-02) | WARNING | Spurious error row for one commit; no prediction, confidence or heatmap |
| `experiments/attention_checks.py` | 349-358 | Mixed-provenance guard after fold-mismatch check; label rule equivalent to the old one; main test pins the mixed guard (WR-03) | WARNING | Exit code 4 instead of 2 for some refused mixed runs; test docstring imprecise |
| `.env.example` | n/a | `WSI_EXPLAIN_CACHE_BYTES` and `WSI_API_PROXY_TARGET` not present (grep, 0 hits) | INFO | Pending user action, not a verification item |
| other | n/a | 10-REVIEW IN-01..IN-06 (cached summary validation, sliver strokes, whitespace caption, unreachable branch) | INFO | See 10-REVIEW.md |

Debt-marker scan (`TBD|FIXME|XXX`) over the main source files changed by the gap closure (attention_checks, slide_manager, explainability_service, AnalysisPanel, App, WSIViewer, OverviewThumbs): no hit. The pre-existing `docs/DECISIONS.md` "TBD" line from before Phase 10 is not a phase blocker. Known cosmetic items (HUD zoom lag, heatmap over the OSD navigator, visible in the re-captured UAT images) are in `deferred-items.md` and are not counted.

### Human Verification Required

See the `human_verification` frontmatter. In order: (1) native resize grip with a real mouse; (2) outline contrast over the dark viridis end (not exercisable, informational); (3) V4 contribution layer and strip scroll after 09-02/09-03; (4) Vietnamese wording review; (5) a human read of the ADR-43 amendment and the XAI rows for honest wording. These are tracked but do not change the status, which is already `gaps_found` from truth 2.

### Gaps Summary

One gap remains, and it is the one the user already routed to investigation:

1. **Tile latency under heatmap traffic (SC2 tile half, XAI-03).** Reads are now off the tile lock and the effect fell from 16.4x to 1.22x on cmu1 (1.50x on dense, a 3.1 ms idle p95 that leaves 0.3 ms of headroom), but the 1.10 gate is not met on either role and the cmu1 traffic p95 is 19 % above the 11.4 ms baseline. The stability repeats in 10-37 (cmu1 1.17..1.22, dense 1.50..1.63) show the failure is stable. Next step as chosen by the user: a `/gsd-debug` session separating GIL contention from remaining lock or cache effects. Before any re-measurement, fix WR-01 so the overview traffic is cold again, otherwise a MET could be an artifact. Do not relax the criterion; if the debug session shows the 1.10 gate is unreachable for a single in-process TestClient benchmark, that is a user decision about the criterion (override or reworded gate), not something the verifier can grant.

Recommended cheap follow-ups, not blocking: WR-02 (slide-tagged `loadError` plus an A to B test), WR-03 (move the mixed-provenance check ahead of the fold-mismatch loop plus a test with differing encoders), WR-01 (above). Phase 11 is not blocked by the three closed items; the phase as a whole stays at `gaps_found` until XAI-03 is resolved or the user accepts an override.

### Override: phase closed with XAI-03 deferred (user decision, 2026-10-20)

After this report, the user chose to close Phase 10 with the one remaining gap deferred, not fixed. Their answer was "Đóng, hoãn XAI-03" (close, defer XAI-03).

- **What changes:** only the phase's completion status.
  - gsd-tools completes a phase only when this report reads `status: passed`, and it has no override flag.
  - The user therefore chose to set `status: passed` as the override. The verifier's own verdict is kept as `verifier_status: gaps_found`. `overrides_applied: 1` and the `override:` field record it.
  - Read `status: passed` as "closed by override". It does not mean every criterion is met.
- **What does not change:**
  - The gate is not met, and the verifier's gaps_found verdict and the measured numbers stand.
  - Success criterion 2 is not relaxed or reworded.
  - XAI-03 is not ticked. Its traceability status is `Deferred`, not `Complete`.
- **What the deferral carries forward:**
  - The `/gsd-debug` session on the residual tile-latency tail.
  - The WR-01 fix, which makes the overview traffic cold again before any re-measurement.
  - A re-measure with `heatmap_overhead.py`. XAI-03 becomes Complete only if that re-measure meets gate (a) on cmu1 and dense with comparability (b) on cmu1.
- **What it replaces:** the 10-30/10-37 rule "no override". It reversed for phase closure only, and only by this explicit user decision.

What I confirmed independently versus took on trust: I read the code at every gap site, the committed benchmark JSON, REQUIREMENTS.md and the summaries; I re-ran vitest (342), `tsc --noEmit`, the attention CLI tests (18), the three backend explainability test files (80), ran a mutation check on the slide-switch guard, and viewed two re-captured UAT images. I did not re-run the full ai / backend / experiments suites, vite build or Playwright, and rely on the 10-39 measured counts for those.

---

_Verified: 2026-10-20_
_Verifier: Claude (gsd-verifier)_
