---
phase: 10-explainability-screening-output-ui
plan: 03
subsystem: testing
tags: [phase-closure, uat, real-verified, exit-checklist, main-checkout, screenshots, f7]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "the whole 10-03 family: 10-06, 10-11, 10-26, 10-27, 10-28, 10-29, 10-30, 10-31, 10-32 (plus 10-01, 10-02)"
provides:
  - "uat/: 25 user-approved, identifier-free JPEG screenshots plus README.md mapping each to its D-55 step"
  - "Measured exit-check counts recorded in AGENTS.md"
  - "A synthetic attention-check run directory (SYNTHETIC-TESTED) under experiments/runs/ (git-ignored)"
  - "Honest R-level statements for the phase (F7, criterion 2, V4 addendum, XR-11/17/18)"
affects: [10-verification, gap-closure-planning, XAI-03, phase-13, phase-15, phase-16, phase-17]

actuals:
  tokens: 9000
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Real-slide UAT on copies: raw slide read-only, processed/models/jobs/encoders in a scratch root, AI worker off, Ollama host closed, git status of data/ empty afterwards"
    - "Pre-capture DOM text scan of the clipped regions refuses any barcode, GDC UUID, file name, internal id or path"

key-files:
  created:
    - .planning/phases/10-explainability-screening-output-ui/uat/README.md
    - ".planning/phases/10-explainability-screening-output-ui/uat/ (25 JPEG screenshots, 01-05 and 07-26)"
  modified:
    - AGENTS.md
    - .planning/phases/10-explainability-screening-output-ui/deferred-items.md

key-decisions:
  - "UAT approved by the user (verbatim: 'Approved'); screenshots are aligned and identifier-free"
  - "Screenshots stored as JPEG quality 90, 4:4:4, optimised (about 12 MB, 25 files) instead of PNG (about 40 MB, 26 files); step 6 capture dropped because it was byte-identical to step 7"
  - "Model card images 19 and 25 are kept (verbatim: 'Keep them'); they show two public GDC cohort names, no slide or patient identifier"
  - "XAI-03 is NOT marked complete: its text requires tile p95 unchanged against the Phase 3 baseline, which 10-30 measured as NOT MET (gap plan pending)"

patterns-established:
  - "Evidence-first close-out: a measured NOT MET gate stays recorded as NOT MET and routes to a gap plan; the requirement is not ticked"

requirements-completed: []  # declared by the plan: XAI-01..XAI-06; completion is decided from requirements.ready-ids, see Requirements below

coverage:
  - id: D1
    description: "Real-slide UAT screenshots on the registered V0 development-slide inference: toggle, fade and threshold at three zooms, hover tooltip on the rank-1 cell, top-1 outline, tissue overlay with heatmap and HUD caption, gallery 'Show in viewer', EN and VI"
    requirement: "XAI-01"
    verification:
      - kind: manual_procedural
        ref: "uat/README.md (25 JPEGs); user review 'Approved'"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_phase10_real_heatmap.py (real, not skipped; numeric alignment: top-8 cells equal the manifest, top-1 pixel equals the top viridis colour, patch image equals read_patch)"
        status: pass
    human_judgment: true
    rationale: "Visual alignment and identifier-freeness of screenshots is a human judgment; the user reviewed and approved"
  - id: D2
    description: "Exit invariants and suites: one INFERENCE_PIPELINE_VERSION, no production clearOverlays, Intl percent style only in i18n/format.ts, no confidence-fixture copy under src/frontend, no About-data copy in production sources, XR-15 grep 0; ai, backend, experiments, vitest, tsc, vite build and both Playwright projects green"
    requirement: "XAI-06"
    verification:
      - kind: unit
        ref: "src/ai pytest 1799 passed + 1 skipped; src/backend pytest 316 passed; experiments pytest 663 passed; vitest 328 passed (20 files)"
        status: pass
      - kind: e2e
        ref: "npx playwright test: 20 passed (2 clean + 18 seeded)"
        status: pass
      - kind: other
        ref: "tsc --noEmit clean; vite build ok; six exit greps (re-run at close-out: 1 / 0 / 1 / 0 / 0 / 0)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Synthetic attention-check run directory with honesty_level SYNTHETIC-TESTED under experiments/runs/ (exit evidence for XAI-06)"
    requirement: "XAI-06"
    verification:
      - kind: other
        ref: "experiments/runs/20261019-1653_attention_checks_e9477534/attention_checks.json (honesty_level SYNTHETIC-TESTED; directory is git-ignored)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Success criterion 2 (frame half MET, tile half NOT MET) recorded exactly as decided in 10-30"
    requirement: "XAI-03"
    verification:
      - kind: integration
        ref: "experiments/benchmarks/heatmap_overhead.json gates.cmu1.ratio_met == false, gates.dense.ratio_met == false"
        status: fail
    human_judgment: true
    rationale: "Tile gate (a) NOT MET; routed to /gsd-plan-phase 10 --gaps by user decision; a verifier must re-measure after the backend fix"

duration: ~50min
completed: 2026-10-20
status: complete
---

# Phase 10 Plan 03: Real-slide UAT and phase exit checklist Summary

**25 user-approved, identifier-free JPEG screenshots of the registered V0 heatmap on its in-sample development slide (alignment and plumbing evidence only, not model performance), every exit check green with measured counts in AGENTS.md, and success criterion 2 recorded as it stands: frame half MET, tile half NOT MET, fix via a gap plan.**

## Performance

- **Duration:** about 50 min active (capture, exit suites, user review wait excluded)
- **Started:** 2026-10-19T16:55Z (approx., after 10-30 closed)
- **Completed:** 2026-10-19T17:40Z (approx.; commit timestamps 2026-10-20 00:06 to 00:3x +0700)
- **Tasks:** 3 (1 tracer, 1 auto, 1 human-verify checkpoint)
- **Files modified:** 28 (26 under `uat/`, `AGENTS.md`, `deferred-items.md`), plus this SUMMARY

## Accomplishments

- Real-slide UAT captured against the registered V0 (`TRAINED-ON-REAL`) on a development slide, with the raw slide read-only and every other directory a scratch copy; `git status --porcelain -- data/` is empty and no file under `data/` is newer than the pre-run marker.
- Heatmap toggle, fade and threshold at three zooms (whole slide, mid, close), hover tooltip on rank 1, the top-1 outline on the brightest cell, tissue overlay with heatmap and HUD caption, gallery "Show in viewer", model card, About data, EN and VI.
- Every phase exit check passed; the measured counts are recorded in AGENTS.md (no number copied from CONTEXT or research).
- A synthetic attention-check run (`SYNTHETIC-TESTED`) exists for XAI-06.

## User approval (Task 3, human-verify)

The user reviewed the screenshots and replied, verbatim:

1. UAT review: "Approved" (screenshots aligned: heatmap on tissue with no offset, top-1 outline on the brightest cell, HUD "association, not localisation"; identifier-free; the VI shots show UNVERIFIED markers and the review notice). The user did not report on the optional native resize grip (step 4): recorded as **not reported, still open**.
2. Images 19 and 25 (model card EN/VI, containing the public GDC cohort names): "Keep them". The `uat/README.md` records that these two were captured with a relaxed check allowing exactly those two public project names (barcodes, UUIDs, file names and paths still rejected) and that the user approved keeping them.
3. Size: "JPEG q90 (~12 MB)". Every screenshot was re-encoded as JPEG quality 90, 4:4:4 chroma, optimised (Pillow, `src/backend/.venv/bin/python -I`); each JPEG was verified to open with the same dimensions as its PNG; the PNG originals were deleted; `06_gallery_show_in_viewer_rank1` was dropped (byte-identical to `07_z3_toggle_on`, md5 b9229b3b0b692f8be43672c38a10a7c0) and the README points step 6 to 07. Result: 25 files, 12 MB.

Privacy re-check on the final `uat/` contents: `grep -c -E 'TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}'` on README.md prints 0; the README holds no slide, inference, job or external ids, no slide file names and no filesystem paths (the only hit for `slide_`/`inf_`/`ext_`/`job_` is the prose naming the refused prefixes).

## Screenshots (25 JPEGs in `uat/`)

Zoom is labelled by the measured size of one 507 px level-0 patch cell on screen (about 5, 55 and 207 px), not by the HUD readout, which lags one step.

| Files | What they cover |
|-------|-----------------|
| 01, 02 | EN Screening tab with the heatmap off: output card, TRAINED-ON-REAL badge, held-out wording, scope, confidence; heatmap controls (off) |
| 03, 04, 05 | Whole slide: toggle on (50 %, top-8 outlines, HUD caption), fade to 20 %, threshold top 10 % |
| 07 | View after gallery "Show in viewer" on rank 1 (gallery tile #1 marked current); close zoom with the top-1 outline on the brightest cell |
| 08, 09, 10, 11 | Close zoom: fade 20 %, threshold top 10 %, opacity 100 % (outline contrast over the bright end), hover tooltip "Rank 1 of N, attention value" |
| 12, 13, 14 | Mid zoom: toggle on (rank-1 and rank-7 outlines, tooltip), fade, threshold |
| 15, 16, 17 | Tissue overlay with heatmap and HUD caption at whole slide and mid-low zoom; the tissue overlay alone with the heatmap off |
| 18, 19, 20 | EN gallery (ranks 1-8), model card open, About data open |
| 21, 22, 23, 24, 25, 26 | VI: output card with UNVERIFIED markers and diacritics, header strip and review notice, heatmap controls and caption, gallery, model card, About data |

## Deferred human-judgment coverage

| Item | Status |
|------|--------|
| Heatmap alignment on tissue at 3 zooms | Covered (03, 07, 12, 15-16; numeric alignment also asserted by the real backend test) |
| Top-1 outline on the brightest cell | Covered (07, 11) |
| Outline contrast over the bright end of the colour scale | Covered (10, 12, 13) |
| 380 px right column fit, EN and VI | Covered (every image; three-tab bar unclipped) |
| VI diacritics and layout, UNVERIFIED markers, review notice | Covered (21-26) |
| ModelCard and AboutData layout | Covered (19, 20, 25, 26) |
| Outline contrast over the dark end of viridis | NOT covered: outlines only mark the top-8 patches, so the case cannot occur; a "Show in viewer" on a least-attended patch draws no outline |
| Compact contribution-strip scroll (10-19) | NOT covered: V0 has no contribution layer and fewer than three classes; belongs to the V4 addendum |
| Native resize grip of the right column (10-31) | NOT covered: needs a real mouse (a headless drag does not move it); the user did not report; still open |

## Exit checks (Task 2, measured)

| Check | Result |
|-------|--------|
| `src/ai` pytest | 1799 passed, 1 skipped (test_filelock.py:133, Linux reads /proc) |
| `src/backend` pytest | 316 passed, 0 skipped |
| `experiments` pytest | 663 passed (about 13 min) |
| vitest | 328 passed (20 files) |
| `tsc --noEmit` | clean |
| `vite build` | ok |
| Playwright | 20 passed (2 clean + 18 seeded, incl. heatmap-perf.spec.ts) |
| One `INFERENCE_PIPELINE_VERSION = ` hit in `src/ai/wsi_ai` | 1 |
| Production `clearOverlays` | 0 |
| `style: "percent"` only in i18n/format.ts | 1 file |
| Confidence-fixture copy under `src/frontend` | 0 |
| About-data copy (`cancer.gov/tcga`, `NEJMp1607591`) in production sources | 0 |
| XR-15 grep over the three attention files | 0 |

The suites were run by the Task 2 executor (commit `b5742ba`, which updates the AGENTS.md counts); the six greps were re-run at close-out and gave the values above. They were not re-run per the resume instructions for the suites.

## Success criterion 2 (recorded exactly as decided in 10-30)

- **Frame half (D-53): MET** at DPR 1 and DPR 2 (`frame_main_ms` p95 0.4 ms and 0.5 ms with the heatmap on, on a 31k-cell overlay).
- **Tile half (D-54 gate (a)): NOT MET.** Tile p95 under heatmap traffic versus idle: cmu1 ratio 16.43 (11.98 ms idle, 196.78 ms under traffic), dense ratio 1.63, limit 1.10. Comparability (b) holds (`baseline_comparable` true), so the "not comparable" wording does not apply.
- **User decision (10-30, verbatim): "Record; fix via gap plan".** Verification reports criterion 2 NOT MET and routes to `/gsd-plan-phase 10 --gaps` (a backend fix, render the overview outside the tile lock, then a re-measure). The criterion text and ROADMAP are not amended.

## Honest R-level statements

- **F7 (research):** REAL-VERIFIED here means alignment and plumbing verified on an in-sample development slide (the registered V0 was fitted on it), not model performance. The prediction and attention on this slide say nothing about how V0 generalises; the held-out test is not yet evaluated and is pending Phase 16. No screenshot is evidence of accuracy, explanation quality or localisation; every attention view is association, not localisation.
- **XR-17:** plan 07-03 was complete (real gate, `f8b9a93`) before the UAT and the real heatmap test ran; the 10-26 real test passed (not skipped) before Task 1.
- **XR-18:** the 10-03 family created neither the i18n core nor the safety-texts backend; its only i18n change was the D-42 string migration (plus one additive `format.ts` option, 10-27) and two data entries appended to the existing safety-texts YAML (10-29).
- **XR-11:** `src/ai/tests/fixtures/confidence_format_cases.json` (schema `confidence-format-cases/1.0`, 07-03) is the confidence-format contract for Phases 13, 15 and 17 (C5), as stated in docs/DEV_GUIDE.md by 10-32; Phase 10 delivers only the pinned frontend twin (10-07).
- **V4 addendum:** the re-verification of the `contribution:*` layer (V4) is pending 09-02/09-03 and will be recorded as a D-55 addendum.
- **10-03 family:** Phases 15/16 that cite 10-03 (string migration, harness, attention-check library) get 10-06, 10-11, 10-26, 10-27, 10-28, 10-29, 10-30, 10-31, 10-32 and this plan. This plan's `depends_on` were 10-30, 10-31, 10-32, 10-26, 10-11, 10-06, 10-29, 10-28, 10-27, 10-02, 10-01.

## Requirements

Declared by this plan: XAI-01..XAI-06. XAI-03 is deliberately **left open** (not marked complete) even if the shared-ID gate reports it ready: its text requires "tile p95 is unchanged against the Phase 3 baseline", which 10-30 measured as NOT MET; it stays open until the gap plan lands and is re-measured. The remaining IDs are marked only if `requirements.ready-ids` reports them ready (see STATE.md and REQUIREMENTS.md for the final state).

## Task Commits

1. **Task 1 (tracer): real-slide UAT screenshots** - `a11106e` (test: 25 JPEGs + README, user-approved; capture itself used an uncommitted scratch script)
2. **Task 2: exit checklist, measured counts** - `b5742ba` (docs: AGENTS.md counts)
   - Supporting: `2a3e7a8` (docs: two cosmetic viewer observations logged in deferred-items.md)
3. **Task 3 (checkpoint:human-verify): user review** - approved, no commit of its own

**Plan metadata:** the `docs(10-03)` commit that carries this SUMMARY and the STATE, ROADMAP and REQUIREMENTS updates.

## Files Created/Modified

- `.planning/phases/10-explainability-screening-output-ui/uat/README.md` - maps each screenshot to its step, zoom and language; in-sample caveat; privacy handling; not-covered list
- `.planning/phases/10-explainability-screening-output-ui/uat/*.jpg` - 25 screenshots (01-05, 07-26)
- `AGENTS.md` - measured counts (ai 1799 + 1 skip, backend 316, experiments 663, vitest 328, Playwright 20) and the Phase 10 status line
- `.planning/phases/10-explainability-screening-output-ui/deferred-items.md` - two cosmetic observations from the UAT

## Decisions Made

- UAT approved by the user; the optional native resize grip check was not reported (still open).
- JPEG q90 4:4:4 optimised for the committed evidence (12 MB instead of 40 MB); the duplicate step-6 capture is dropped and the README points to 07.
- Images 19 and 25 are kept with a documented, relaxed public-cohort-name check.
- XAI-03 stays open because the tile-latency half of criterion 2 is NOT MET.

## Deviations from Plan

### Auto-fixed Issues

None - plan executed as written, with the user's post-capture storage decisions (JPEG q90, drop the duplicate step 6, keep 19 and 25), which are user decisions, not deviations.

**Total deviations:** 0 auto-fixed.
**Impact on plan:** None.

## Issues Encountered

- A real slide name appears in the Processing tab; the pre-capture check refused it, so no Processing-tab image exists (images 15-17 were taken after switching back to the Screening tab).
- A headless drag cannot exercise the native resize grip; left for a real-mouse check (open).

## Observations (cosmetic, not fixed here)

Logged in `deferred-items.md`:

- HUD zoom readout lags one step after wheel, "Go home" and "Show in viewer" changes (`WSIViewer.tsx`, a Phase 1 behaviour; a fix would also listen to `animation-finish`).
- The heatmap canvas paints over the OpenSeadragon navigator mini-map at mid zoom (images 12-14 and 16).

Seen during review, not yet logged in `deferred-items.md`:

- The model card shows the "ImageNet-pretrained, not a pathology foundation model" note twice (once in the card, once in the safety text).
- The sticky safety banner overlaps scrolled panel text.

## User Setup Required

Pending user actions (agents are denied edits to `.env.example`):

- Add `WSI_EXPLAIN_CACHE_BYTES=67108864` and `WSI_API_PROXY_TARGET=http://localhost:8000` to `.env.example`.
- The synthetic attention-check run directory `experiments/runs/20261019-1653_attention_checks_e9477534/` is git-ignored (keep or delete locally as wished).

## Known Stubs

None. No stub patterns in the files created or modified by this plan.

## Threat Flags

None. The plan introduced no new endpoint, auth path or schema; the committed screenshots passed the T-10-03-01 mitigation (crop, DOM-text check, human review).

## Next Phase Readiness

- Phase 10 plans are all executed; the orchestrator runs verification next.
- Blocker for a full pass: success criterion 2 tile half (XAI-03) NOT MET; run `/gsd-plan-phase 10 --gaps`, fix the backend overview render lock, re-measure with `heatmap_overhead.py`.
- Open: native resize grip real-mouse check; V4 contribution-layer re-verification (D-55 addendum, after 09-02/09-03).

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-20*

## Self-Check: PASSED
