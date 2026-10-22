# Phase 10 real-slide UAT screenshots (plan 10-03, D-55)

Status: captured 2026-10-20 (UTC); **reviewed and approved by the user** in plan 10-03 Task 3 (screenshots aligned and
identifier-free). Committed as the Task 1 evidence of plan 10-03.

Re-capture (plan 10-38, 2026-10-20 UTC; **reviewed and approved by the user** at plan 10-38 Task 2, 2026-10-20, reply: `Approved`): six images, `07`, `10`, `11`, `12`, `13`
and `14`, were captured again on the same V0 development slide after the CR-FE-02 fix (plan 10-35), with the same file names
and views and the same encoding. The reason is CR-FE-02: the approved 10-03 versions of `07` and `12` showed rank chips of
outlines that lie off screen, pinned to the edges and corners of the canvas (visible as chips `8`, `4` and `2` in `07` and as
`3`, `4`, `6`, `8` and `2` in `12`). The other 19 images are unchanged from the approved 10-03 capture (byte-identical to
commit `a11106e`).

Format: 25 JPEG files (quality 90, 4:4:4 chroma, optimised), about 12 MB in total. They were re-encoded from the original
PNG captures after approval to keep the repository small; the PNG originals were deleted. The capture of step 6
(gallery "Show in viewer" on rank 1) was byte-identical to the capture of `07_z3_toggle_on.jpg` and was dropped, so the
file numbering skips 06; `07` is that view.

## What these images are, and what they are not

- The slide is the **V0 development slide** (a development-split slide, patient split `train` or `val`; the registered V0
  was fitted on it). The model is the registered V0 (`TRAINED-ON-REAL`).
- This is **alignment and plumbing verification on an in-sample development slide, not model performance** (research F7).
  The prediction and the attention on this slide say nothing about how V0 generalises; the held-out test is not yet
  evaluated and is pending Phase 16. No image here is evidence of accuracy, of explanation quality or of localisation.
- Every attention view is **association, not localisation** (the HUD caption and the gallery note say so in each image).
- The V4 (`contribution:*` layer) re-verification is **pending 09-02/09-03** and is recorded as an addendum later (D-55).

## How they were captured (no real data was written)

- Chromium (headless, 1600x900, device pixel ratio 1) driven by a scratch script that is not committed, against a backend
  and a `vite preview` of the production build running on ports 8000 and 4173 (stopped afterwards).
- The real raw slide directory was used read-only. Copies of the development slide's patch manifest, its inference result
  and the V0 model directory were placed in a scratch root outside the repository; every other `WSI_*` directory (jobs,
  encoders, eval locks, splits, experiment runs) was in the same scratch root. The AI worker was disabled
  (`WSI_AI_WORKER_ENABLED=0`) and the Ollama host pointed at a closed port.
- After the run: zero files under `data/` are newer than the pre-run marker and `git status --porcelain -- data/` is empty.
- The tissue detection used for images 15-17 ran against the scratch processed copy.

## Privacy handling

- Every image is a clip of the **viewer and the right column only** (slide list, header and status bar are outside the
  clip). The one exception is image 22, a full-width strip of the page header and the Vietnamese review notice; it has no
  slide content.
- Before each capture the scratch script read the text, `title`, `aria-label` and `alt` attributes inside the clipped regions
  and refused the capture on any barcode pattern, GDC UUID, `.svs`/`.tif` file name, `slide_`/`inf_`/`ext_`/`job_`
  identifier, filesystem path, or any slide display name taken from the API. A real slide name does appear in the
  Processing tab (the check refused to capture it), so no Processing-tab image exists; images 15-17 were taken after
  switching back to the Screening tab.
- Images 19 and 25 (model card) show the card's provenance line, which names the two **public** GDC project names for the
  LUAD and LUSC cohorts and the label-set name. These are cohort names, not slide or patient identifiers, so for these two
  images the check allowed those two project names (and nothing else). All other images pass the strict rule with no such
  string. **The user reviewed this and decided to keep 19 and 25.** They were captured with a relaxed check that allowed
  exactly those two public project names (barcodes, UUIDs, file names and paths are still rejected).
- No image carries a slide barcode, GDC UUID, file name or path; each was inspected by eye (see the checkpoint report).

## Screenshots

Zoom levels are described by the measured size of one 507 px level-0 patch cell on screen (about 5 px, 55 px and 207 px,
i.e. roughly 1 : 12 : 44 of the whole-slide view); the HUD zoom readout lags one step behind wheel and "Show in viewer"
changes (a Phase 1 behaviour, logged in `deferred-items.md`), so it is not used as the label.

| File | Step | Zoom | Lang |
|------|------|------|------|
| `01_en_screening_output_heatmap_off_zoom1.jpg` | Screening tab, heatmap off: output card, TRAINED-ON-REAL badge, held-out wording, scope, confidence | whole slide | EN |
| `02_en_heatmap_controls_off_zoom1.jpg` | Heatmap controls with the toggle off | whole slide | EN |
| `03_z1_toggle_on.jpg` | Toggle on: heatmap at 50 %, top-8 outlines, HUD caption | whole slide (zoom 1) | EN |
| `04_z1_fade_opacity_20.jpg` | Fade: opacity 20 % | whole slide | EN |
| `05_z1_threshold_top_10pct.jpg` | Threshold: top 10 % of cells only | whole slide | EN |
| `07_z3_toggle_on.jpg` | View after gallery "Show in viewer" on rank 1 (gallery tile #1 marked current, viewer on that patch); toggle on at the close zoom, top-1 outline on the brightest cell (zoom 3). Replaces the dropped step-6 capture, which was identical | close (about 207 px per cell) | EN |
| `08_z3_fade_opacity_20.jpg` | Fade at the close zoom | close | EN |
| `09_z3_threshold_top_10pct.jpg` | Threshold at the close zoom | close | EN |
| `10_z3_outline_contrast_opacity_100.jpg` | Opacity 100 %: pure viridis cells, outline contrast over the bright end | close | EN |
| `11_z3_hover_rank1_tooltip.jpg` | Hover on the rank-1 cell: tooltip "Rank 1 of N, attention value" | close | EN |
| `12_z2_toggle_on.jpg` | Toggle on at the mid zoom (zoom 2); rank-1 and rank-7 outlines, tooltip under the pointer | mid (about 55 px per cell) | EN |
| `13_z2_fade_opacity_20.jpg` | Fade at the mid zoom | mid | EN |
| `14_z2_threshold_top_10pct.jpg` | Threshold at the mid zoom | mid | EN |
| `15_tissue_overlay_and_heatmap_hud_caption_zoom1.jpg` | Tissue-mask overlay (red tint on tissue) and heatmap together, HUD caption | whole slide | EN |
| `16_tissue_overlay_and_heatmap_hud_caption_zoom2.jpg` | Same, at a mid zoom | mid-low | EN |
| `17_tissue_overlay_only_heatmap_off_zoom2.jpg` | Same view with the heatmap off: the tissue overlay by itself | mid-low | EN |
| `18_en_gallery_top8.jpg` | Top-patch gallery (ranks 1-8, note, "Show in viewer" buttons) | n/a | EN |
| `19_en_model_card_open.jpg` | Model card expanded (honesty badge, held-out text, CV estimate with CI, calibration note) | n/a | EN |
| `20_en_about_data_open.jpg` | About data expanded (acknowledgement and citation) | n/a | EN |
| `21_vi_screening_output_top.jpg` | Vietnamese: output card with UNVERIFIED markers and diacritics, heatmap on | mid-low | VI |
| `22_vi_header_and_review_notice.jpg` | Vietnamese: header strip (title, EN/VI toggle) and the review notice | n/a | VI |
| `23_vi_heatmap_controls_and_caption.jpg` | Vietnamese: heatmap controls, HUD caption, UNVERIFIED markers | mid-low | VI |
| `24_vi_gallery.jpg` | Vietnamese: top-patch gallery | n/a | VI |
| `25_vi_model_card_open.jpg` | Vietnamese: model card expanded | n/a | VI |
| `26_vi_about_data_open.jpg` | Vietnamese: About data expanded | n/a | VI |

The `*_z1_*`, `*_z2_*` and `*_z3_*` file names are the plan's three zoom levels in order whole slide, mid, close.

## Notes for the reviewer

- **Re-captured images (10-38):** before each of the six captures the scratch script read the calls of the last drawn frame of
  the overlay canvas (`fillRect`, `fillText`, `strokeRect`, `drawImage` since the last `clearRect`) and refused the capture
  unless every rank-label pill intersected a stroked outline box that itself intersects the canvas, no outline box lay
  outside the canvas, and the labels did not outnumber those boxes. Result (outline boxes drawn on screen / rank labels
  drawn): `07` 2 / 2, `10` 2 / 2, `11` 2 / 2, `12` 2 / 2, `13` 2 / 2, `14` 2 / 2; no ghost label in any of them (rank 1 and
  rank 7 only). The chips of the off-screen outlines that appeared in the 10-03 `07` and `12` are gone. The measured cell
  size on screen was 207 px (close, `07`, `10`, `11`) and 57.8 px (mid, `12`, `13`, `14`); the HUD zoom readout agreed with the
  cell size within 3 % in each image (a one-notch zoom in and out of the close view refreshed the readout that lags after
  "Show in viewer", the logged Phase 1 behaviour). In these six images the right column is scrolled so that the heatmap
  controls and the first gallery tile are in view, and the overview thumbnails sit above the controls, so it looks slightly
  different from the 10-03 versions. `07` and `11` show the same close view (default opacity, hover on the rank-1 cell),
  as in 10-03.
- **Alignment:** the heatmap cells sit only on tissue patches (none over empty background), follow the tissue edge around
  lumina and tears, and the rank-1 cell in `07`/`11` shows the same tissue as gallery thumbnail #1. The numeric alignment
  (top-8 cells equal the manifest, top-1 pixel equals the top viridis colour, patch image equals `read_patch`) is asserted
  by the real backend test `test_phase10_real_heatmap.py`, which passed (not skipped) before this capture.
- **Top-1 outline:** outlines mark the eight most-attended patches only, so they always sit on the bright end of the colour
  scale; an outline over the dark end cannot occur in this product (a "Show in viewer" on a least-attended patch draws no
  outline). The outline strokes crossing darker neighbouring cells are visible in `10`, `12` and `13`.
- **Render order (known, user-approved in 10-02):** the Screening tab renders the non-diagnostic scope banner, then the
  synthetic banner (absent here: this is a real result), then the output card.
- **Right column width:** 380 px in every image; the three-tab bar fits in EN and in VI without clipping.
- **Vietnamese content:** safety texts and class names carry UNVERIFIED markers (D-44). The model card's own free text
  (held-out wording, calibration note) and the About-data acknowledgement and citation stay English by design (`lang="en"`,
  shown verbatim).
- **Minor observation:** at the mid zoom the heatmap canvas is drawn over the navigator mini-map (cells appear inside the
  mini-map in `12`-`14`, `16`). Logged in `deferred-items.md`.

## Not covered by this capture

- **Compact contribution strip scroll (10-19):** it exists only for a result with a contribution layer and more than two
  classes; V0 has neither. It belongs to the V4 addendum.
- **Native resize grip of the right column (10-31):** a headless synthetic drag does not move it; this needs a real mouse
  (optional step 4 of the checkpoint). The grip itself is drawn at the bottom-right corner of the right column. The user
  did not report on it at review: still open.
- **Outline contrast over the dark end of viridis:** not exercisable (see above).
- **V4 contribution layer:** pending 09-02/09-03.
