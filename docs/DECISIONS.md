# Architectural Decisions

> Concise record of decisions, rationale, trade-offs, and revisit conditions.

## ADR-1: Opaque slide_id (no filesystem path in API)

**Decision:** `slide_id = "slide_" + sha256(relative_path)[:16]`. API accepts
only `slide_id`, never a path.

**Rationale:** Path traversal is impossible at the API boundary. IDs are stable
across restarts for unchanged file locations.

**Trade-off:** IDs are not human-readable; the `display_name` field compensates.

**Revisit if:** slides need user-chosen custom IDs, or the hash truncation (16
hex chars) proves insufficient for collision resistance at scale.

## ADR-2: Bounded LRU with per-slide locks

**Decision:** `OrderedDict` LRU (max 4 handles). Each slide has its own
`threading.Lock`; a manager-level lock guards only the cache dict.

**Rationale:** OpenSlide is not thread-safe, but different slides can be served
in parallel. Eviction skips busy handles (temporary over-capacity allowed).

**Trade-off:** Under pathological all-busy conditions, the pool grows beyond
capacity temporarily.

**Revisit if:** profiling shows lock contention, or a thread-safe OpenSlide
alternative is used.

## ADR-3: tile_size=254, overlap=1

**Decision:** DeepZoomGenerator with `tile_size=254, overlap=1` (→ 256px
effective), JPEG quality 85.

**Rationale:** OpenSeadragon convention. 256px tiles balance decode cost and
request count. Overlap=1 avoids visible seams.

**Revisit if:** bandwidth profiling favors larger tiles, or seam artifacts
appear at high zoom.

## ADR-4: limit_bounds=False

**Decision:** Preserve full level-0 coordinate system (no cropped bounds).

**Rationale:** Future patch/ROI overlays align with native WSI pixels without
offset correction.

**Trade-off:** DZI levels may include a small amount of padding beyond the image.

**Revisit if:** padding causes measurable waste or visual artifacts.

## ADR-5: Sync endpoints (FastAPI threadpool)

**Decision:** Tile/metadata endpoints are sync `def`, not `async def`.

**Rationale:** OpenSlide calls are blocking native I/O. Sync endpoints run in
FastAPI's threadpool automatically, avoiding explicit `run_in_executor`.

**Revisit if:** threadpool saturation under high concurrency (mitigate by
increasing `--limit-concurrency` or switching to async + executor).

## ADR-6: Synthetic pyramidal TIFF for testing

**Decision:** Tests use `tifffile.TiffWriter` with `subfiletype=1` to generate
synthetic pyramidal TIFFs. Real .svs tests are skipped without a real file.

**Rationale:** Exercises the full OpenSlide → DeepZoom → JPEG pipeline without
requiring proprietary sample data in the repo.

**Trade-off:** Does not validate format-specific metadata (MPP, objective power)
from real scanner tags.

**Revisit if:** metadata extraction bugs surface on real .svs files.

## ADR-7: OpenSeadragon canvas drawer (not img)

**Decision:** Use OSD 4.1 default canvas-based rendering. Browser test asserts
on tile network requests + canvas presence, not `<img>` elements.

**Rationale:** OSD 4.x draws tiles to `<canvas>` by default; `<img>` drawer is
legacy.

**Revisit if:** a specific use case requires `<img>` elements (e.g., per-tile
event listeners).

## ADR-8: Flexbox layout (not CSS grid)

**Decision:** App layout uses flexbox (`display: flex`). OSD container sized
with `width/height: 100%`, not `position: absolute; inset: 0`.

**Rationale:** OpenSeadragon sets `position: relative` on its element, which
breaks `inset: 0` sizing — the container collapses to 0 height.

**Revisit if:** layout requirements favor CSS grid (would need explicit row
sizing to avoid the same collapse).

## ADR-9: Vendored OSD nav images (no CDN)

**Decision:** OpenSeadragon navigation images copied to `public/osd-images/`
via `scripts/copy-osd-images.js` (postinstall).

**Rationale:** No external CDN dependency; works offline and in air-gapped
environments.

**Revisit if:** OSD is upgraded and image filenames change.

---

## Decisions for Phase 2+ (accepted)

## ADR-10: Shared Python AI package in `src/ai/`

**Decision:** Reusable image-processing and AI algorithms live in `src/ai/`,
imported by both `src/backend/` (API integration) and `experiments/` (training).

**Rationale:** Single source of truth for algorithms; no duplication between
serving and training code.

**Trade-off:** `src/ai/` must be importable from multiple contexts (backend
venv, experiment environments).

**Revisit if:** algorithm dependencies conflict between serving and training
(e.g., different torch versions).

## ADR-11: Separate experiment code in `experiments/`

**Decision:** Training and evaluation scripts live in root-level `experiments/`,
importing `src/ai/` as a package. No model or preprocessing code duplicated.

**Rationale:** Clean separation between production software (`src/`) and
research experiments. Experiments can vary freely without polluting the app.

**Revisit if:** an experiment's code stabilizes enough to belong in `src/ai/`.

## ADR-12: On-demand SVS reading (never full-res in memory)

**Decision:** All WSI access reads tiles/regions on demand via OpenSlide.
No component loads the full-resolution image into memory.

**Rationale:** WSI files can exceed 10 GB; in-memory loading is infeasible.
OpenSlide's pyramidal access enables efficient region reads at any level.

**Trade-off:** Slightly higher per-tile overhead vs. pre-loaded arrays.

**Revisit if:** a use case requires bulk processing where a different strategy
(e.g., memory-mapped) would be faster — but still bounded.

## ADR-13: AI worker manages own OpenSlide resources

**Decision:** If an AI worker runs in a separate process, it opens its own
OpenSlide handles. It does not share the FastAPI process's `SlideManager`.

**Rationale:** OpenSlide handles are not safely shareable across processes.
The FastAPI handle pool is tuned for low-latency tile serving, not batch
processing.

**Trade-off:** Duplicate file opens in worker vs. API. Acceptable since they
serve different workloads.

**Revisit if:** a shared-memory OpenSlide strategy becomes available and
measurably beneficial.

## ADR-14: HSV + Otsu tissue detection on thumbnails

**Decision:** Tissue/background segmentation uses HSV color-space filtering with
Otsu thresholding on saturation, morphological opening, and connected-component
cleanup. Operates on a bounded-resolution thumbnail (default max 1024px), never
the full-resolution slide. Algorithm ID: `hsv_otsu_v1`.

**Rationale:** Classical, deterministic, no training data required. HSV separates
tissue (colored, non-white) from background (white/near-white). Otsu adapts the
threshold per slide. Thumbnail resolution is sufficient for patch-level filtering.

**Trade-off:** Thumbnail-resolution mask is coarse — no pixel-level segmentation
at full resolution. Tissue fraction is a descriptive statistic, not an accuracy
metric. Assumes brightfield H&E staining.

**Revisit if:** slides with non-standard staining (dark-field, fluorescent)
require different color-space logic, or an ML-based segmenter is needed for
accuracy (requires annotated ground truth — TBD).

## ADR-15: Resolution-aware patch extraction (target_mpp / native_level)

**Decision:** Patch extraction supports two explicit modes:
- `target_mpp` — extract at a requested physical resolution (microns/pixel).
  Level-0 footprint = `output_size * target_mpp / slide_mpp`. Requires valid MPP
  metadata.
- `native_level` — extract at a selected native pyramid level using its actual
  downsample factor.

The finest native level that is at least as coarse as the target is selected;
the patch is read at that level and resized to output dimensions. Upsampling is
rejected by default (`allow_upsampling=False`).

**Rationale:** Never assumes 40× or equates pyramid level with magnification.
MPP is read from slide metadata, not assumed. Each patch record preserves both
its level-0 footprint and output dimensions for unambiguous reconstruction.

**Trade-off:** If the target resolution falls between native levels, the patch
is read at the finer level and downsampled — slightly more I/O than reading at
the exact coarser level.

**Revisit if:** anisotropic MPP handling needs refinement, or a use case
requires sub-native-level extraction (upsampling).

## ADR-16: HDF5 + JSON persistence for patch coordinates

**Decision:** Persistent patch extraction writes patch coordinates to HDF5
(`patches.h5`) and a human-readable JSON manifest (`patch_manifest.json`) under
`data/processed/{slide_id}/patches/{extraction_id}/`.

**Rationale:** HDF5 is efficient for large coordinate arrays and integrates with
downstream ML pipelines. JSON manifest provides human-inspectable metadata
(slide ID, extraction config, counts, file references) without loading HDF5.

**Trade-off:** Two files per extraction instead of one. HDF5 adds a dependency
(`h5py`).

**Revisit if:** a single-format persistence is preferred, or downstream
consumers require a different format (e.g., Parquet, Zarr).

---

## Not yet decided

- MIL model architecture and feature encoder — Phase 3 design.
- Evaluation protocol and ground truth annotation — Phase 4 prerequisite.
- Deployment target (container, bare metal, cloud) — Phase 5.
