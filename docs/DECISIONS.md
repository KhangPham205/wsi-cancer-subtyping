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
`data/processed/{slide_id}/{extraction_id}/`. Since Phase 3 the reader/writer
lives in `wsi_ai/imaging/patch_manifest.py` (shared by backend, worker, and
experiments) and publishes atomically (temp dir + rename).

**Rationale:** HDF5 is efficient for large coordinate arrays and integrates with
downstream ML pipelines. JSON manifest provides human-inspectable metadata
(slide ID, extraction config, counts, file references) without loading HDF5.

**Trade-off:** Two files per extraction instead of one. HDF5 adds a dependency
(`h5py`).

**Revisit if:** a single-format persistence is preferred, or downstream
consumers require a different format (e.g., Parquet, Zarr).

---

## Decisions for Phase 3 (accepted)

## ADR-17: Extend `wsi_ai`; the API process never imports PyTorch

**Decision:** Phase 3 code lives in the existing `wsi_ai` package (`features/`,
`models/`, `tasks/`, `training/`, `evaluation/`, `inference/`, `workers/`).
Modules the FastAPI process needs (`encoder_specs`, `feature_store`,
`checkpoint` contract, `model_registry`, `inference/results`, `job_store`) are
torch-free; PyTorch is an optional extra (`wsi-ai[ml]`) used only by worker
processes and experiments. A backend test asserts `torch` is never imported.

**Rationale:** One implementation shared by training and inference; the tile
server stays small and fast.

**Revisit if:** the API needs GPU work directly (it should not).

## ADR-18: ImageNet ResNet-50 (truncated) as the engineering baseline encoder

**Decision:** The only registered encoder is `resnet50_trunc_imagenet`:
torchvision `IMAGENET1K_V1` ResNet-50, conv1..layer3 + global average pooling
(1024-d), ImageNet normalization, Phase 2 patch size used as is. It is labelled
everywhere as an **ImageNet-pretrained engineering baseline**, not a pathology
foundation model. Weights are installed explicitly
(`python -m wsi_ai.features.weights download ...`, SHA-256 prefix checked);
the loader never downloads.

**Rationale (audit 2026-09-23):** no pathology weights were available locally;
UNI requires gated HF access + CC-BY-NC-ND acceptance; Phikon uses a custom
license; Midnight (MIT) is ViT-g (1.1B params), too large for the 4 GB GPU.
torchvision weights are public, BSD-3, and small.

**Revisit if:** a pathology encoder with compatible license and access is
approved — add an `EncoderSpec`; feature identities keep caches separate.

## ADR-19: Feature cache identity and integrity

**Decision:** `feature_id` hashes slide ID + file version, Phase 2 manifest ID
+ content fingerprint (patch geometry + extraction config), encoder
ID/version, encoder weights SHA-256, preprocessing fingerprint, and feature
algorithm version. Runtime settings (device, batch size, workers,
fp16/fp32 autocast) are recorded but excluded. Embeddings (float32, HDF5,
preallocated and chunked) are written batch by batch into a temp directory
under an exclusive `flock`, verified (all rows written, finite values, row i ==
manifest row i) and published by rename.

**Rationale:** Never reuse embeddings across encoders or patch sets; never
expose partial caches; keep precision a runtime choice (fp16 vs fp32 cosine
similarity > 0.999 measured).

**Revisit if:** precision-sensitive encoders require precision in the identity.

## ADR-20: ABMIL baseline with exact chunked inference

**Decision:** The MIL baseline is gated-attention ABMIL (Ilse et al., 2018) with
a linear multi-class head, one variable-size bag per step. Inference always
uses the full bag; large bags use an exact two-pass chunked softmax pooling
(tested equal to unchunked). Training may subsample at most
`max_instances_train` patches per bag with a seeded generator. Not CLAM.

**Rationale:** Simple, well-understood, deterministic at inference.

**Revisit if:** the baseline is validated on real data and a comparison is
planned (Phase 4+).

## ADR-21: Local worker processes + SQLite job store

**Decision:** Feature extraction and inference run as separate OS processes
(`python -m wsi_ai.workers.analysis_worker`) launched by a dispatcher thread in
the backend; job state lives in SQLite (WAL). Max concurrent workers = 1 by
default. Workers own their OpenSlide handles, model, and CUDA context. On
startup, `running` jobs with dead workers are marked `failed/interrupted`; on
shutdown, running workers are terminated and marked failed. Duplicate
requests return the active job (dedup key = feature_id / inference_id).

**Rationale:** Keeps the event loop and tile serving unaffected (measured:
tile p95 11.4 → 17.6 ms during a real extraction) without Redis/Celery.

**Revisit if:** multi-user or multi-GPU operation is required.

## ADR-22: Trusted checkpoint registry and safe loading

**Decision:** Checkpoints are directories `<models_dir>/<model_id>/` with
`checkpoint.json` (task, label mapping, architecture/config, embedding dim,
encoder identity, patch definition, training provenance, software versions,
weights SHA-256) and `model_weights.pt` (state_dict). Loading validates the
contract, verifies the SHA-256, and uses `torch.load(weights_only=True)`. The
API accepts only a `model_id` (pattern + confinement checks). Checkpoints are
promoted deliberately with `experiments/register_model.py`, which never
overwrites. `provenance: synthetic_test_fixture` checkpoints are hidden and
refused unless `WSI_ALLOW_SYNTHETIC_MODELS` is set (tests only).

**Rationale:** No arbitrary deserialization, no fake predictions.

## ADR-23: Explicit task and label contracts; patient-grouped splits

**Decision:** Every experiment uses a `TaskConfig` (task_id, label_mapping 0..C-1,
prediction unit, grouping, label_source) and a validated CSV (`slide_id`,
`slide_ref`, `patient_id`, `class_label`[, `split`]). Unknown/empty labels are
errors, never inferred. Splits keep all slides of a patient in one partition
(or use a predefined split, still leakage-checked). The validation set selects
checkpoints and early-stops; the test set is evaluated once. Real training
requires a documented `label_source`.

**Rationale:** Prevent leakage, fabricated labels, and optimistic metrics.

## ADR-24: Deterministic inference IDs; honest unavailable states

**Decision:** `inference_id` = hash(feature_id, model_id, model weights SHA-256,
pipeline version); results (`result.json` + `attention.h5`) are stored per
slide and reused. With no trained checkpoint, the API returns
`model_unavailable` ("Model unavailable — training/checkpoint required.") and
the UI shows that state — never an example distribution.

## Decisions for milestone v1.0 (Phase 4)

ADR-25 is reserved for Phase 14; ADR-26 and ADR-27 are implementation decisions
accepted when their plans merge. ADR-28..ADR-31 (the spike go/fallback
decisions) are drafts until the user accepts them at phase verification.

## ADR-26: Repository data boundary and benchmark JSON policy

**Status:** Accepted (04-01; implements R-04)

**Decision:** Everything under `data/` is local-only except `data/raw/README.txt`.
`.gitignore` uses the ordered block `/data/*`, `!/data/raw/`, `/data/raw/*`,
`!/data/raw/README.txt` (git applies the last matching rule, and never descends
into an ignored directory, so the directory re-include comes first). The PyPA
build rules `lib/` and `lib64/` are anchored as `/lib/` and `/lib64/`, so
`src/frontend/src/lib/` and `wsi_ai/lib/` style source directories are not
silently ignored. `src/backend/tests/test_repo_hygiene.py` proves the boundary
with `git check-ignore --no-index` (index mode would report tracked files as
"not ignored") and `git ls-files data/`. Committed JSON under
`experiments/benchmarks/` holds measurements only: no path, TCGA barcode, GDC
UUID, slide file name, URL, host name or user name (D-04). `spikelib.sanitize`
enforces this at write time and `test_benchmark_json_hygiene.py` rescans every
file. R-43 role labels (`cmu1`, `A_j2k`, ...) instead of `slide_`/`ext_`/`feat_`/
`inf_`/`job_` IDs are enforced at write time through
`sanitize(forbid_internal_ids=True)`. The Phase 2 JSON responses
(`POST /patches/extract`, `GET /api/health`) no longer carry filesystem paths.

**Rationale:** The earlier literal `data/raw/` style ignores did not cover the
derived-data directories added by milestone v1.0 (knowledge, indexes,
assistant, audit, staging, reviews, splits, spikes), so patient-derived
artifacts were one `git add` away from history. A deny-by-default block plus a
read-only test makes the boundary checkable.

**Trade-off:** Any new tracked file under `data/` needs an explicit negation
rule and a test update. Anchoring only `/lib/` and `/lib64/` leaves other
unanchored PyPA rules able to hide same-named source directories; the
forward-path test is the guard, anchoring them is backlog.

**Revisit if:** Phase 6 `wsi_ai.privacy` lands (switch `sanitize` and the guard
to `scan_committed_json`), or the forward-path test flags another PyPA
collision.

---

## ADR-27: MPP tolerance and explicit patch-count limits

**Status:** Accepted (04-02; implements DATASET §4.2; amends ADR-15)

**Decision:** `target_mpp` extraction accepts a slide whose MPP is slightly
coarser than the request, controlled by `mpp_tolerance` in [0, 0.10] (default
0.05; validated in `PatchExtractionConfig` and at the API, 422 outside the
range). The tolerance bounds the downsample shortfall `1 - target / slide_mpp`
per axis: a slide is accepted up to `slide_mpp <= target / (1 - tol)` (0.5263
at the default tolerance for a 0.5 target; 0.5264 raises
`MppOutOfToleranceError`, a `ValueError` whose message keeps the word "finer"),
and an in-tolerance axis is clamped to a level-0 read of the output size.
`mpp_tolerance = 0` reproduces the strict check exactly; `native_level` mode and
`allow_upsampling=True` ignore the tolerance. The recorded signed
`relative_mpp_error` can therefore reach `tol / (1 - tol)` (about 0.0526 at the
boundary), not `tol`. The tolerance enters the extraction cache key
(`|mpt=<tol>`) and `extraction_config` (`mpp_tolerance`) only when it changed
the geometry, so every existing extraction ID, manifest fingerprint and feature
ID is byte-identical (pinned by four ID goldens and a real CMU-1 gate on a
temporary `processed_dir`). Manifests gain a top-level `resolution` block
(slide, target and effective MPP, signed relative error, tolerance, applied
flag) that is informational and not part of the fingerprint. Both caps now raise
`PatchCountLimitError` instead of truncating: `max_grid_patches` (candidates)
and `max_patch_count` (accepted patches); exactly the limit is allowed; the API
answers 422 `patch_count_limit_exceeded`. `prepare_manifest` resolves the
footprint before computing the ID, so the batch path and the backend name the
same extraction with and without the tolerance applied.

**Rationale:** 20x TCGA slides report MPP 0.5005-0.5023 and were rejected as
"finer than native" by a hairline, which would have blocked cohort extraction
(HYG-02). A silent `return positions` at the candidate cap produced a partial
grid that looked complete. Conditional serialization keeps the cache-orphaning
blast radius at zero for artifacts that exist today.

**Trade-off:** A tolerance-applied extraction reads pixels at slightly coarser
than the requested MPP (at most about 5%); this is recorded in the manifest, not
corrected by resampling. Callers that relied on truncation now get an error and
must restrict the ROI or raise the limit.

**Revisit if:** a scanner needs a tolerance above 0.10, or Phase 6 QC needs the
two errors mapped to its reasons (`MppOutOfToleranceError` to `X_QC_MPP_RANGE`,
`PatchCountLimitError` to `X_QC_GRID_CAP`).

---

## ADR-28: Ollama as an external, digest-pinned runtime

**Status:** Proposed (draft) — evidence: experiments/benchmarks/llm_runtime.json#/results/preflight

**Decision:** The local LLM and the query embedder run in Ollama, an external
system service outside the FastAPI and worker process trees. The model store
stays at Ollama's default location, outside `data/`, and `OLLAMA_MODELS` is
left untouched. Neither the app nor any spike ever calls `/api/pull`: the user
pulls models. The spike client (`experiments/spikes/ollamalib.py`) enforces
this with a path allowlist (version, tags, ps, show, chat, generate, embed),
has no pull method, and a test (`test_ollamalib_never_calls_pull`) pins both
facts. Runtime pins are the tag plus the full sha256 digest, kept in code; the
tested server version is 0.32.4 and the SPK-01/SPK-02 spikes are re-run when
the server is upgraded. A model that is missing or whose digest differs from
the pin is reported as BLOCKED, never measured silently.

**Rationale:** The 7B model needs a runtime that manages quantized weights and
GPU offload, and Ollama is already installed and shared with the user's own
models. Keeping it out of the API process preserves the rule that the FastAPI
process never imports heavy AI libraries, and a user-only pull path keeps
multi-gigabyte downloads and licence acceptance an explicit user decision.

**Trade-off:** The app depends on a service it does not control: a server
upgrade can change speed, placement or request behaviour without any code
change, and a tag can be re-published under the same name (hence the digest
pin). The `/api/tags` digest and the registry manifest digest are not proven
identical (UNVERIFIED); both are recorded where available.

**Revisit if:** the Ollama server version changes, a pinned digest changes, or
a later phase needs a runtime that the app starts and owns itself.

---

## ADR-29: LLM runtime go/fallback (SPK-01)

**Status:** Proposed (draft) — evidence: experiments/benchmarks/llm_runtime.json#/decision

**Decision (proposed):** SPK-01 measured `qwen2.5:7b-instruct-q4_K_M` (digest
`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`, equal to
the pin; Ollama server 0.32.4) on the RTX 3050 4 GB laptop, and the R-15 rule
returned **verdict `fallback`**. The only reason is
`swap_out_pages_above_limit`; the decode criterion passed. The proposed
fallback tag is `qwen2.5:7b-instruct-q4_K_S`. That tag is an **unmeasured
proposal**: no fallback model was pulled and no fallback run exists (the user
chose "continue" at Task 6 of plan 04-03, with no fallback pull and no
`OLLAMA_KV_CACHE_TYPE` change). If the user keeps the measured model, the
runtime settings recorded by the spike are `num_ctx` 8192, `num_thread` 12
(the sweep winner, see below), KV cache type `default` and `keep_alive` 10m
after a job.

A FALLBACK verdict changes locked decision D2 and takes effect only after the user accepts this ADR at phase verification; Phase 13 LLMSpec pins follow the accepted ADR.

**Measured facts** (all copied from the JSON; synthetic EN fixture of about
1840 prompt tokens, `num_predict` 450, seed 42, temperature 0; runtime
measurements only, not product or evaluation claims):

- R-15 inputs: warm `num_ctx` 8192 decode median 10.515 tok/s against
  `DECODE_MIN_TOK_S` 2.0 (passed with a wide margin); swap-out delta over the
  ctx 8192 stage 513995 pages against `SWAP_MAX_PAGES` 2560 (failed). Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/memory/by_stage/ctx8192`.
- `num_ctx` 8192, warm (median of 3 runs): decode 10.515 tok/s, prefill
  691.087 tok/s, TTFT 2.865 s. Cold (first load): load 24.303 s, TTFT
  41.559 s, prefill 107.365 tok/s, decode 8.110 tok/s. Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/runs/ctx8192/summary`.
- `num_ctx` 4096, warm (median of 2 runs): decode 10.758 tok/s, prefill
  705.321 tok/s, TTFT 2.807 s. Cold: load 4.458 s, TTFT 7.200 s, prefill
  678.186 tok/s, decode 10.735 tok/s. Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/runs/ctx4096/summary`.
- Placement at `num_ctx` 8192: `size` 5378513303 bytes, `size_vram` 2242012773
  bytes, gpu_fraction 0.41685, 11 of 29 layers offloaded (at 4096: `size_vram`
  2142534368, gpu_fraction 0.41815, 11 of 29). Peak GPU use in the ctx 8192
  stage 2759 MiB. Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/placement/ctx8192`.
- `num_thread` sweep (warm decode median, `num_ctx` 8192): auto 10.596, 4
  10.707, 8 12.284, 12 12.962 tok/s; prefill is about 705-710 tok/s in every
  setting. The sweep recommends 12 (it beats auto by more than the 5 % rule).
- Structured output with `format` and streaming: `json_valid_rate` 1.0 and
  `enum_valid_rate` 1.0 over cite-enum runs for k = 3, 5 and 8 (3 runs each),
  streaming with `format` works, so `structured_output_ok` is true.
- Unload: `/api/ps` empty 0.177 s after `keep_alive` 0, VRAM recovered after
  0.195 s.
- CPU-only run (`num_gpu` 0, `size_vram` 0, `num_ctx` 8192): prefill 24.302
  tok/s, decode 7.114 tok/s, TTFT 79.470 s, load 3.923 s (one run).
- Derived (formulas in the JSON, `derived: true`): report 46.557 s warm and
  70.860 s including a cold load; follow-up 31.424 s.
- Vietnamese fixture (2 warm runs, about 2012 prompt tokens): decode 10.455
  tok/s, prefill 729.367 tok/s.

**Swap caveat.** The swap-out counter is the system-wide kernel `pswpout`
counter; it cannot be attributed to Ollama alone. In the ctx 8192 stage
`mem_available_min_bytes` was 8905289728 (above the preflight refuse threshold
3758096384 and the warn threshold 4831838208), and the preflight baseline
before the run was MemAvailable 9213415424 bytes, swap used 2235707392 bytes,
GPU 516 MiB (`experiments/benchmarks/llm_runtime.json#/results/preflight/baseline`).
Over the whole run the delta was 630389 pages. UNVERIFIED interpretation: the
kernel may have swapped out idle processes' cold pages while the model loaded;
nothing in the spike separates that from swapping caused by the model itself.
So the verdict rests on a criterion that this single measurement cannot
attribute.

**Data caveat.** In `llm_runtime.json` the `conditions.*_before` fields hold
post-run values (written by code fixed afterwards in commit 6120104); the
user chose to annotate and keep the JSON. The real pre-run window values are in
`experiments/benchmarks/llm_runtime.json#/results/preflight/baseline`; do not
read the `conditions.*_before` fields as window conditions.

**Findings handed to Phase 13** (facts, not decisions):

- Overflow: with an estimated 9556 input tokens at `num_ctx` 8192 the server
  returned no error and reported `prompt_eval_count` 4098
  (`truncation_behaviour` `truncated_silently`). The client must count and trim
  tokens itself; it cannot rely on an error. Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/optional/overflow`.
- Determinism: at seed 42 and temperature 0 the three identical runs gave
  `eval_count` 112, 100 and 100, and run 1 differed from runs 2 and 3
  (`deterministic` false). Do not rely on byte-identical outputs. Evidence:
  `experiments/benchmarks/llm_runtime.json#/results/determinism`.
- Structured output held on all runs measured here; a repair loop remains a
  Phase 13 design choice, not a measured need.

**Rationale:** R-15 makes decode speed and swap pressure the two feasibility
criteria for the locked 7B model on this machine. Decode is far above the
threshold; the swap criterion is the only failure, and the candidate list for
a swap or RAM failure is `q4_K_S` (never Qwen2.5-3B, which is under the
Qwen Research licence). The fallback is recorded as a proposal because the
user did not authorise a pull.

**Trade-off:** Accepting the fallback changes D2 for an unmeasured quantisation.
Keeping the measured `q4_K_M` ignores the swap criterion on the strength of a
counter that is system-wide. Either choice rests on one 2026-10-11 window
with one set of background processes on a laptop with 16365973504 bytes of
RAM.

**Revisit if** (options for the user, none of them decided here):

- SPK-01 is re-measured in a window with fewer background processes;
- the swap criterion is reviewed (for example a per-process measure instead of
  the system-wide counter);
- the user pulls `qwen2.5:7b-instruct-q4_K_S` and the spike is re-run for it
  (`--fallback-for`), or `OLLAMA_KV_CACHE_TYPE` is changed and the primary is
  re-run;
- the Ollama server version, the tag or the digest changes.

---

## ADR-30: Retrieval runtime (SPK-02)

**Status:** Proposed (draft) — evidence: experiments/benchmarks/embedder_runtime.json#/decision and experiments/benchmarks/qdrant_memory.json#/decision

**Decision (proposed):** Both SPK-02 measurements returned verdict `go`.
Phase 12 uses `bge-m3:567m` through Ollama `/api/embed` with `truncate: false`,
`options.num_gpu` 0 and `keep_alive` 5m, pinned by the full digest
`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` (the
`/api/tags` digest; it matches the expected prefix 790764642607), and
`qdrant-client` 1.19.1 in `:memory:` mode with cosine distance and
`upload_points` batches of 256. Like ADR-29 this takes effect only after the
user accepts it at phase verification.

**Embedder facts** (synthetic fixture, Ollama 0.32.4; runtime measurements
only):

- `num_gpu: 0` was honoured: bge-m3 showed `size_vram` 0 in `/api/ps`
  (`num_gpu0_honoured` true).
- Co-residency with the warm LLM: Qwen was **not** evicted
  (`qwen_evicted` false; `size_vram` 2242012773 before and after); MemAvailable
  minimum 9097125888 bytes; system-wide swap-out delta 52229 pages (same
  attribution limit as in ADR-29). Evidence:
  `experiments/benchmarks/embedder_runtime.json#/results/co_residency`.
- `truncate: false` with an over-length input (44704 characters): HTTP 400,
  `{"error":"the input length exceeds the context length"}`, no embeddings
  returned (outcome `error`, not silent truncation). Evidence:
  `experiments/benchmarks/embedder_runtime.json#/results/overflow`.
- CPU latency: cold (unload, then one embed; 3 runs) median 1783.904 ms, of
  which model load is about 1671-1697 ms; warm single query (n 20) p50
  205.649 ms, p95 221.855 ms (linear-interpolation percentiles). Evidence:
  `experiments/benchmarks/embedder_runtime.json#/results/warm_cpu`.
- CPU batch of 16 passages of about 320 tokens: `batch_ms` 14782.528 (3 runs:
  14772.932, 14782.528, 14828.744), `per_item_ms` 923.908. This is the input
  for Phase 12 indexing time; no total is computed here because the chunk
  count is not known. Evidence:
  `experiments/benchmarks/embedder_runtime.json#/results/batch`.
- Output: dim 1024; L2 norm min 0.99999935, max 1.00000027.
- Cosine over 16 texts (float64, row-wise): batched vs single min
  0.9999999999999989 (meets the inclusive 0.999 target); CPU vs default
  placement min 0.9999874, mean 0.9999946, p01 0.9999880 (meets the target).
  The default-placement batch took 15497.187 ms (`size_vram` 664000265 while
  it ran), i.e. no faster than the CPU batch in this measurement; the spike did
  not investigate why. Evidence:
  `experiments/benchmarks/embedder_runtime.json#/results/cosine`.

**Qdrant facts** (`qdrant-client` 1.19.1, `:memory:`, 1024-dimensional random
unit vectors, so timings say nothing about retrieval quality; 200 queries per
series, limit 20, payload returned; CPU only):

| Points | hydrate total (s) | of which upload_points (s) | unfiltered p50 / p95 (ms) | MatchAny-filtered p50 / p95 (ms) | RSS delta (MB) | exact top-1 agreement |
|--------|-------------------|----------------------------|----------------------------|-----------------------------------|----------------|------------------------|
| 2000   | 0.2636            | 0.1967                     | 4.905 / 7.553              | 26.751-27.148 / 27.221-27.729     | 126.45         | 1.0                    |
| 5000   | 0.5904            | 0.3913                     | 14.827 / 15.072            | 70.979-73.220 / 71.383-73.958     | 295.64         | 1.0                    |

- The filtered ranges span three filters (source_id, applicable_labels,
  topic); per-filter values are in
  `experiments/benchmarks/qdrant_memory.json#/results/filtered` (2000 points)
  and `experiments/benchmarks/qdrant_memory.json#/results/extra/filtered`
  (5000 points). Filtered queries were slower than unfiltered ones in this
  measurement; the spike did not investigate why.
- Hydration parts at 2000 points: load 0.00495 s, client 0.00276 s,
  `create_collection` 0.0000395 s, PointStruct construction 0.0591 s,
  `upload_points` 0.1967 s. Importing `qdrant_client` took 0.432 s;
  `torch_in_sys_modules_after_import` is false. Evidence:
  `experiments/benchmarks/qdrant_memory.json#/results/hydrate_from_files_s`.

**Rationale:** Phase 12 needs a query embedder that does not compete for the
4 GB GPU with the generator and an in-process vector store that does not pull
torch into the API process. Both were measured on this machine and met their
criteria: the CPU embedder coexists with the loaded LLM, and `:memory:` search
agrees exactly with a numpy brute-force top-1.

**Trade-off:** CPU embedding is slow for bulk work (about 0.92 s per
320-token passage in the batch run), so indexing is an offline step, not a
request-time one. Local `:memory:` queries grow with the number of points (4.9
to 14.8 ms unfiltered, 27 to 73 ms filtered between 2000 and 5000 points) and
the corpus size of Phase 12 is not yet known. `truncate: false` turns an
over-length input into an HTTP 400 that the caller must handle.

**Revisit if:** the Phase 12 corpus is far larger than 5000 points, the Ollama
server version or the bge-m3 digest changes, the co-residency eviction fact
changes (a server upgrade, a different LLM tag), or the user's decision on
ADR-29 changes which LLM is resident.

---

## Not yet decided

- Pathology foundation-model encoder (license/access) — after Phase 3 review.
- Evaluation protocol and ground truth annotation — Phase 4 prerequisite.
- Deployment target (container, bare metal, cloud) — Phase 5.
