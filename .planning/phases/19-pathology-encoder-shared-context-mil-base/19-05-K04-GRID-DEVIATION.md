# 19-05 / K-04 — recorded grid deviation: one borderline patch on one slide

**Status:** accepted 2026-11-20 by HungPham-VNU ("Accept it with a ±1-patch tolerance as a recorded deviation").
Not yet seen by TV2 (owner of the pinned Phase 7 grids) or TV3. To be cited by ADR-76 (Kaggle, encoder, privacy; 19-06)
and wherever a Phikon-v2 result is quoted.

## What differs

K-04 re-extracts each dev slide on Kaggle and must reproduce TV2's pinned Phase 7 patch grid (R1: every geometry and
count field equal, same file size). The survey run (`wsi-k04-extract-s2` v4, 2026-11-19, bundle `ceb07bc`) checked all
120 dev slides:

| | Slides | Difference |
|---|---|---|
| Grid equal to the pin | 119 | none |
| `slide_e85cdfdb20aa1bf1` (#110) | 1 | `patch_count` / `accepted_count` 2555 → 2554, `rejected_count` 10074 → 10075 |

For slide 110, every geometry field is equal (footprint, stride, resolution, ROI, dimensions, algorithm), and so are the
candidate count (12,629) and the file size. One candidate patch that TV2's host accepted is rejected on Kaggle.

## Why (most likely cause)

The tissue filter compares each patch's tissue fraction with `>= 0.1`. On this slide 8 accepted patches sit exactly at
0.1, and 62 of 110 surveyed slides have accepted patches within 0.001 of it. The tissue mask comes from a thumbnail
rendered by OpenSlide/Pillow/OpenCV, whose versions differ between TV2's host and the Kaggle image (OpenSlide 4.0.1 via
`openslide-bin`), so a single mask pixel can move one boundary patch across the threshold. This could not be confirmed
patch by patch, because the handoff carries manifests only (no `patches.h5`).

## Decision and scope

Accept the recomputed grid for this slide only:

- the record is `experiments/datasets/tcga_nsclc/k04_grid_deviations_v1.json` (exact pinned and recomputed counts);
- `dev_subset.accepted_grid_deviation` passes a slide only if it is listed, only the three count fields differ, the counts
  are exactly the recorded ones, and each differs by at most `max_abs_count_delta` = 1. Any other mismatch still fails R1;
- K-04 cell 7 and `derive_dev_pins.py map-extractions --grid-deviations` apply the same rule; the re-hosted registry row
  of slide 110 carries the recomputed `patch_count` 2554; the extraction map lists the deviation and the record's sha256.

**Effect on results:** the slide's bag has 2,554 instead of 2,555 patch features (0.04 %). Its label, fold membership
and every other slide are unchanged. One boundary patch out of a 2,555-patch bag cannot plausibly change a CV
estimate; it is recorded so that the cache is not described as an exact reproduction of TV2's grid for this slide.

## Evidence

- Survey log and `k04/grid_mismatch.json`: `~/Documents/SE374/kaggle-runs/k04-s2-v4b/` (local copy of the Kaggle output).
- Local rehearsal on the real survey output (2026-11-20): `map-extractions` without the record fails R1 on slide 110
  only; with it, 120/120 map (`complete: true`) and the re-hosted row of slide 110 has 2554.
- Tests: `src/ai/tests/test_dev_subset.py` (accepted only for the recorded slide and counts; refused without the
  record, for another slide, other counts, a geometry change, or |Δ| = 2; malformed record refused).
