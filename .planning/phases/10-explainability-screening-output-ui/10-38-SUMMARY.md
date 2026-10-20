---
phase: 10-explainability-screening-output-ui
plan: 38
subsystem: testing
tags: [gap-closure, uat, real-verified, screenshots, cr-fe-02, f7, xai-03]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-35 viewer fix for CR-FE-02 (rank chips only on visible outlines), 10-03 UAT capture setup and approved images, 10-37 re-measurement (no timing run alive)"
provides:
  - "Six re-captured UAT JPEGs (07, 10, 11, 12, 13, 14) on the V0 development slide with no ghost rank chip, each checked on the overlay canvas before capture"
  - "uat/README.md re-capture record: reason CR-FE-02, per-image label counts, 19 images unchanged from a11106e, user approval"
affects: [10-39, 10-VERIFICATION gap 4, XAI-03]

actuals:
  tokens: 900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Refuse a screenshot unless the drawn overlay canvas frame has every rank label on a visible outline (canvas call recording, not pixel inspection)"
    - "Scratch Playwright script plus scratch data root; real data/ read-only and verified untouched"

key-files:
  created: []
  modified:
    - .planning/phases/10-explainability-screening-output-ui/uat/07_z3_toggle_on.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/10_z3_outline_contrast_opacity_100.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/11_z3_hover_rank1_tooltip.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/12_z2_toggle_on.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/13_z2_fade_opacity_20.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/14_z2_threshold_top_10pct.jpg
    - .planning/phases/10-explainability-screening-output-ui/uat/README.md

key-decisions:
  - "XAI-03 is listed in requirements-completed (copied from the plan) but is NOT marked complete in REQUIREMENTS.md: the 10-37 tile-latency half of success criterion 2 is NOT MET and the user chose 'investigate'; requirements.ready-ids reports XAI-03 blocked. Sibling 10-39 sets statuses from evidence."

patterns-established:
  - "Canvas-call recording as a capture gate: every label pill must intersect a stroked outline box that intersects the canvas"

requirements-completed: [XAI-03]

coverage:
  - id: D1
    description: "Overlay canvas check on each of the six captures: every rank-label pill intersects a stroked outline box that intersects the canvas, no box outside the canvas, labels do not outnumber visible boxes (zero ghost pills)"
    requirement: "XAI-03"
    verification:
      - kind: automated_ui
        ref: "scratch Playwright capture script (uncommitted) overlay-canvas check; results per image in uat/README.md"
        status: pass
    human_judgment: false
  - id: D2
    description: "Privacy scan of text, title, aria-label and alt in the clipped regions before each capture (no TCGA barcode, GDC UUID, .svs/.tif name, slide_/inf_/ext_/job_ id, path or API display name); README barcode grep; data/ untouched"
    verification:
      - kind: automated_ui
        ref: "scratch capture script DOM scan; git status --porcelain -- data/ empty; find data -newer marker = 0; grep TCGA barcode in uat/README.md empty"
        status: pass
    human_judgment: false
  - id: D3
    description: "The re-captured close and mid zoom images show dual-ring outlines legible over viridis and tissue, rank chips only on visible outlines, rank-1 tooltip reading 'Rank 1 of N', HUD 'association, not localisation'"
    requirement: "XAI-03"
    verification: []
    human_judgment: true
    rationale: "Legibility of outlines over the bright end of viridis and over tissue, and the absence of identifiers in the rendered pixels, are visual judgments; the automated checks cover canvas calls and DOM text, not the look of the image. The user reviewed the six images at Task 2 and replied 'Approved' (2026-10-20)."

duration: "continuation about 5min (capture session by the previous executor was not timed)"
completed: 2026-10-20
status: complete
---

# Phase 10 Plan 38: UAT Re-capture After CR-FE-02 Summary

**Six UAT images (07, 10-14) re-captured on the V0 development slide with an overlay-canvas ghost-label gate: 2 outline boxes and 2 rank labels in every image, no off-screen chip, user approved.**

## Performance

- **Duration:** continuation about 5 min (capture session not timed)
- **Completed:** 2026-10-20
- **Tasks:** 2 (Task 1 tracer, Task 2 human-verify checkpoint)
- **Files modified:** 7 (six JPEGs, uat/README.md)

## Accomplishments

- Re-captured the six images affected by CR-FE-02 on the registered V0's development slide after the 10-35 fix, same file names, views and encoding as 10-03 (JPEG quality 90, 4:4:4, optimised). The approved 10-03 versions of 07 and 12 showed chips of off-screen outlines pinned to canvas edges (8, 4, 2 in 07; 3, 6, 8, 4, 2 in 12); these are gone.
- Added a capture gate that records the overlay canvas calls (clearRect, strokeRect, fillRect, fillText, drawImage) of the last drawn frame and refuses a capture unless every rank-label pill intersects a stroked outline box that intersects the canvas, no box lies outside the canvas, and labels do not outnumber visible boxes. All six captures passed.
- Updated `uat/README.md` with the re-capture record and per-image label counts; the F7 caveat and privacy section are untouched.
- The user reviewed the six images and approved.

## Canvas-check result per image

| Image | Outline boxes on screen | Rank labels drawn | Cell size on screen |
|-------|-------------------------|-------------------|---------------------|
| 07_z3_toggle_on | 2 | 2 | 207 px |
| 10_z3_outline_contrast_opacity_100 | 2 | 2 | 207 px |
| 11_z3_hover_rank1_tooltip | 2 | 2 | 207 px |
| 12_z2_toggle_on | 2 | 2 | 57.8 px |
| 13_z2_fade_opacity_20 | 2 | 2 | 57.8 px |
| 14_z2_threshold_top_10pct | 2 | 2 | 57.8 px |

The two boxes are rank 1 and rank 7. Zero ghost pills in all six.

## Setup and privacy checks

- Preconditions: `test_phase10_real_heatmap.py` passed with no skip; no benchmark or Playwright process alive; ports 8000 and 4173 free.
- The V0 development slide was chosen via `_pick_dev_inference` and never named in any output. Its manifest, inference directories and the V0 model directory were copied into a scratch root that also held every other `WSI_*` directory. Backend on 8000 with the real raw directory read-only, `WSI_AI_WORKER_ENABLED=0`, Ollama pointed at port 9. Fresh `npx vite build` served with `vite preview` on 4173. A scratch Playwright script (not committed) drove Chromium at 1600x900, DPR 1, EN. Both servers were stopped afterwards; nothing listens on 8000 or 4173.
- Before each capture the script scanned text, title, aria-label and alt in the clipped regions and refused on a TCGA barcode, GDC UUID, .svs/.tif name, slide_/inf_/ext_/job_ id, path, or any slide display name from the API; all six passed. Each clip is the viewer plus the right column, 1336x828.
- `git status --porcelain -- data/` printed nothing; `find data -newer <marker> -type f` printed 0. The README has no TCGA barcode and names CR-FE-02.
- Encoding: each JPEG opens at its PNG's dimensions; PNGs deleted; `uat/` holds 25 JPEGs and 0 PNGs; the other 19 images are byte-identical to `a11106e`. `git diff --name-only a11106e -- uat/` lists only the six JPEGs and README.md. Task 1 verify re-run after the commit printed VERIFY_OK.

## Task Commits

1. **Task 1 (tracer): Re-capture 07 and 10-14 with the ghost-label canvas check** - `2ec5c74` (test)
2. **Task 2 (checkpoint:human-verify): user review** - `b724035` (docs; README review note records the approval)

**Plan metadata:** recorded in the following docs commit (state and roadmap update).

## User reply at Task 2 (verbatim)

`Approved`

## Files Created/Modified

- `uat/07_z3_toggle_on.jpg`, `uat/10_z3_outline_contrast_opacity_100.jpg`, `uat/11_z3_hover_rank1_tooltip.jpg`, `uat/12_z2_toggle_on.jpg`, `uat/13_z2_fade_opacity_20.jpg`, `uat/14_z2_threshold_top_10pct.jpg` - re-captured views (close zoom 07, 10, 11; mid zoom 12, 13, 14)
- `uat/README.md` - re-capture paragraph, reviewer note with per-image counts, approval note

## Decisions Made

XAI-03 stays Pending in REQUIREMENTS.md. This plan closes the screenshot-evidence part of success criterion 1 only; the 10-37 tile-latency half of criterion 2 is NOT MET and the user chose "investigate" (see 10-37-SUMMARY.md). `requirements.ready-ids` reports XAI-03 blocked. `requirements.mark-complete` was not run.

## Deviations from Plan

None of Rule 4. Four deviations from the literal plan text, none changing the verification:

1. **Right-column scroll alignment:** the column is scrolled so it shows the heatmap controls and gallery tile 1 as in 10-03. The overview thumbnails now sit above the controls and a caption "Attention map — association, not localisation." shows under the warning banner at the top right, so the column looks slightly different from 10-03.
2. **Stale HUD zoom after "Show in viewer":** the HUD showed "zoom 1.02x" (the logged Phase 1 lag). The script refuses a capture if the HUD zoom disagrees with the measured cell size by more than 3 percent and applies a one-notch zoom in and out; the HUD now reads 51.23x (07-11) and 14.30x (12-14). Zoom is labelled by measured cell size, as the plan says.
3. **Mid zoom is 57.8 px per cell** versus the plan's "about 55 px" (7 wheel notches out from the close view).
4. **Images 07 and 11** show the same close view (default opacity, hover on rank 1), as in 10-03, differing by a few pixels in the tooltip.

## Issues Encountered

None beyond the deviations above.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or schema change.

## F7 caveat

These images are alignment and plumbing evidence on an in-sample development slide. They are not evidence of model performance, explanation quality or localisation.

## Next Phase Readiness

10-39 can use the re-captured UAT evidence for success criterion 1. XAI-03 completion depends on the tile-latency investigation recorded in 10-37, not on this plan.

## Self-Check: PASSED

Verified: the six JPEGs and `uat/README.md` exist and differ from `a11106e` as expected; commits `2ec5c74` and `b724035` exist; `.planning/milestone.lock` was never staged; Task 1 verify printed VERIFY_OK.
