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

ADR-25 was reserved for Phase 14 and taken by it on 2026-10-22 (below);
ADR-26 and ADR-27 are implementation decisions
accepted when their plans merge. ADR-28..ADR-31 (the spike go/fallback
decisions) were drafts until the user decided on them on 2026-10-11: ADR-28, 30
and 31 were accepted as written and ADR-29 was accepted with an amendment that
keeps D2.

## ADR-25: Assistant workloads are lane-scheduled worker jobs

**Status:** Accepted (Phase 14; implements SVC-01 to SVC-06 at I+S; the R
parts of SVC-02/03/06 stay open until the deferred live runs)

**Decision:** Retrieval and generation run only as registry-dispatched worker
jobs, never in the FastAPI process. The `gpu` and `cpu` lanes (max 1 each)
schedule five kinds (`feature_extraction`/`inference` at priority 0,
`insight_report` at 10, `insight_followup` at 20, `report_pdf` on the cpu
lane); Q&A is job plus polling with no token streaming (R-01). Every gpu-lane
job holds the Phase 5 flock lease; CUDA kinds unload Ollama first (R-26
order: lease, unload, headroom, runner), and the batch CLI yields
cooperatively at slide boundaries to queued jobs with priority ≥ 10.
Router-terminal answers (self-harm crisis, urgent-only, dosage, prognosis,
out-of-scope) are served by the API with no job and no LLM call, and stay
available even for stale pipelines or while dependencies are down. Models
loaded by other applications are unloaded too, with a warning that names them
(the foreign-model unload policy, 14-CONTEXT D-14). One cheap cached status
(`GET /api/assistant/status`, `assistant-status/1`, GET-only probe, 5 s TTL
single-flight) shares its vocabulary with the HTTP errors and gates
submissions through preflight; the API process stays free of torch, timm,
qdrant-client, weasyprint, transformers, sentence-transformers and
safetensors.torch with every assistant route present (import-guard tested).

**Rationale:** A 4 GB GPU cannot hold Qwen, the query embedder and an encoder
at once, and the app must stay responsive while long jobs run. Lane priorities
plus the central lease plus cooperative yield give follow-up questions a
bounded wait without pre-emption; the status vocabulary keeps the UI, the
errors and the operator view consistent.

**Trade-off:** Running jobs are never pre-empted, so a follow-up still waits
for the current slide boundary; the live unload, yield and end-to-end proofs
(D-42) are deferred to a human-gated run and recorded FAIL/BLOCKED rather
than passed on this host.

**Revisit if:** a cancel endpoint or streaming is requested (v2 scope), or the
VRAM/swap bounds fail on the live host (the SUMMARY records the final
bounds).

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

**Status:** Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/llm_runtime.json#/results/preflight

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

**Status:** Accepted (user, 2026-10-11) — amended — evidence: experiments/benchmarks/llm_runtime.json#/decision

**Decision (accepted with amendment, user, 2026-10-11):** SPK-01 measured
`qwen2.5:7b-instruct-q4_K_M` (digest
`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`, equal to
the pin; Ollama server 0.32.4) on the RTX 3050 4 GB laptop, and the R-15 rule
returned **verdict `fallback`**; the verdict recorded in the JSON stays
`fallback` and is never edited. The only reason is
`swap_out_pages_above_limit`; the decode criterion passed. The spike proposed
`qwen2.5:7b-instruct-q4_K_S` as the fallback tag; that tag is an **unmeasured
alternative**: no fallback model was pulled and no fallback run exists (the user
chose "continue" at Task 6 of plan 04-03, with no fallback pull and no
`OLLAMA_KV_CACHE_TYPE` change).

By the user's decision on 2026-10-11, **D2 is kept**. Phase 13 LLMSpec pins
`qwen2.5:7b-instruct-q4_K_M` at the measured digest above, with `num_ctx` 8192,
`num_thread` 12 (the sweep winner, see below), KV cache type `default` and
`keep_alive` 10m after a job. The swap failure is an **open risk**: it is to be
re-measured in a quieter window before Phase 13 sets its LLMSpec pins.
`qwen2.5:7b-instruct-q4_K_S` stays an unmeasured alternative until then.

The rule that a FALLBACK verdict changes locked decision D2 still stands as the
rule; the user's accepted amendment is that this particular verdict does not
change D2, on the basis of the caveats recorded below.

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
threshold (10.515 tok/s against the 2.0 tok/s minimum); the swap criterion is
the only failure, and the candidate list for a swap or RAM failure is `q4_K_S`
(never Qwen2.5-3B, which is under the Qwen Research licence). The user's
decision overrides the R-15 verdict on the basis of the recorded caveats:
decode 10.515 tok/s against the 2.0 minimum, `MemAvailable` minimum
8905289728 bytes during the stage (above both preflight thresholds), and a
swap counter that is system-wide and cannot be attributed to Ollama. The
fallback tag stays unmeasured because the user did not authorise a pull.

**Trade-off:** Keeping the measured `q4_K_M` (the accepted choice) overrides the
swap criterion on the strength of a counter that is system-wide, so Phase 13
may meet memory pressure that this window did not attribute. Switching to the
unmeasured `q4_K_S` would have changed D2 for a quantisation with no run behind
it. Either choice rests on one 2026-10-11 window with one set of background
processes on a laptop with 16365973504 bytes of RAM.

**Open risk:** the swap failure is re-measured in a quieter window before
Phase 13 sets its LLMSpec pins.

**Revisit if:**

- the pre-Phase-13 re-measurement still fails the swap criterion in a quiet
  window, or Phase 13 sees memory pressure;
- the swap criterion is reviewed (for example a per-process measure instead of
  the system-wide counter);
- the user pulls `qwen2.5:7b-instruct-q4_K_S` and the spike is re-run for it
  (`--fallback-for`), or `OLLAMA_KV_CACHE_TYPE` is changed and the primary is
  re-run;
- the Ollama server version, the tag or the digest changes.

---

## ADR-30: Retrieval runtime (SPK-02)

**Status:** Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/embedder_runtime.json#/decision and experiments/benchmarks/qdrant_memory.json#/decision

**Decision:** Both SPK-02 measurements returned verdict `go`.
Phase 12 uses `bge-m3:567m` through Ollama `/api/embed` with `truncate: false`,
`options.num_gpu` 0 and `keep_alive` 5m, pinned by the full digest
`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` (the
`/api/tags` digest; it matches the expected prefix 790764642607), and
`qdrant-client` 1.19.1 in `:memory:` mode with cosine distance and
`upload_points` batches of 256. The user accepted this ADR as written on
2026-10-11.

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
changes (a server upgrade, a different LLM tag), or the pre-Phase-13 re-measurement
of ADR-29 (accepted with D2 kept) leads to a different resident LLM.

---

## ADR-31: Vision, data and report toolchain go/fallback (SPK-03..05)

**Status:** Accepted (user, 2026-10-11) — evidence: experiments/benchmarks/timm_encoders.json#/decision, experiments/benchmarks/gdc_download.json#/decision, experiments/benchmarks/weasyprint_vi.json#/decision

**Decision:** The three measurements returned `go` (timm), `direct_api`
(GDC) and `go` (WeasyPrint); none of them is BLOCKED and none of them changes
a locked decision.

1. **timm 1.0.30 on torch 2.14.0: GO.** Phase 8 is not blocked. Both encoders
   load offline from the pinned weight files (`HF_HUB_OFFLINE` set, sockets
   patched, `network_attempts_during_load` 0) and give 768-d features.
2. **Precision: fp16 for both encoders.** The fp16 cosine rule (minimum over
   patches at least 0.999) is met by both; **the bf16 fallback of Phase 8
   D-18 does not meet the rule on this card**, so if fp16 were ever rejected
   the next fallback is fp32 (its speed was not measured here).
3. **Weights download method: `torch_hub`**
   (`torch.hub.download_url_to_file` with the full sha256 as `hash_prefix`)
   fetched both pinned files with matching size and sha256; the streamed
   `urllib` fallback was not exercised.
4. **Slide download: the direct GDC API, not the `gdc-client` fallback.**
   Both downloaded roles resumed with HTTP 206 at the exact local offset and
   matched the metadata MD5 and the `Content-MD5` header. **J2K is usable**:
   the MIRAX-converted J2K slide opens in OpenSlide and decodes.
5. **PDF renderer: WeasyPrint 70.0 (not the ReportLab fallback of R-20)** with
   embedded Noto subsets only and `URLFetcher(allowed_protocols=['data'])`,
   rendered in a torch-free child process.

The user accepted this ADR as written on 2026-10-11.

**SPK-03 facts** (timm 1.0.30, torch 2.14.0+cu130, safetensors 0.8.0,
huggingface_hub 2.2.0; RTX 3050 4 GB laptop GPU; one slide, 4524 patches;
runtime measurements only, not product or evaluation claims). Evidence:
`experiments/benchmarks/timm_encoders.json#/results/versions`.

- Offline load, shape and head: both encoders `offline_load_ok` true, output
  shape [2, 768], `head_equivalence_max_abs_diff` 0.0 against the manual
  pre-logits path. Weights present with `sha256_ok` and `size_ok` true
  (114561694 and 114286722 bytes). Evidence:
  `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet`
  and
  `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet`.
- Licences: ConvNeXtV2-T weights CC-BY-NC-4.0, Swin-T weights MIT. The
  non-commercial confirmation for the ConvNeXtV2 weights was given for strictly
  non-commercial course use (recorded in the 04-04 SUMMARY).
- GPU-only microbenchmark, uint8 batch resident on the GPU, patches per second
  (peak allocated MiB): batch 32 ResNet-50 baseline 553.3 (295.5), ConvNeXtV2-T
  290.0 (619.5), Swin-T 370.2 (518.5), dual ConvNeXtV2 + Swin 163.7 (726.7);
  batch 64 baseline 558.4 (549.5), ConvNeXtV2-T 296.1 (1120.7), Swin-T 375.1
  (922.4), dual 168.0 (1229.4). The VISION 7.1 reference values were 256 and
  367 at batch 32 (a re-implementation, not timm itself), i.e. the measured
  ConvNeXtV2-T ratio is 1.133 and Swin-T 1.009. Evidence:
  `experiments/benchmarks/timm_encoders.json#/results/dual` and
  `experiments/benchmarks/timm_encoders.json#/results/baseline_resnet`.
- Real extractor path (production defaults, fp16 autocast, batch 32, 2
  workers, page cache warmed by one untimed pass): baseline 519.94 patches/s
  (read-wait share 0.0202), ConvNeXtV2-T 283.25 (0.0118, peak GPU allocation
  642413056 bytes), Swin-T 357.75 (0.0149, 537421312 bytes). With 4 workers
  the rates are 518.38, 283.0 and 360.39, so more workers did not help.
  Evidence:
  `experiments/benchmarks/timm_encoders.json#/results/baseline_resnet/real_path`
  and
  `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet/real_path`.
- Precision over the first 256 patches, against fp32 on the GPU with TF32
  disabled: fp16 cosine minimum 0.99998033 (ConvNeXtV2-T) and 0.99992288
  (Swin-T), both meeting 0.999; bf16 cosine minimum 0.99529687 and 0.99827155,
  **both below 0.999** (bf16 means 0.99977 and 0.99986). Evidence:
  `experiments/benchmarks/timm_encoders.json#/results/encoders/convnextv2_tiny_in22k_imagenet/precision`
  and
  `experiments/benchmarks/timm_encoders.json#/results/encoders/swin_tiny_in22k_imagenet/precision`.
- Spike-local cross-check values (seed 1234) are recorded under `golden_like`
  in each encoder item; Phase 8 writes the committed golden.

**SPK-04 facts** (GDC data release 46.0; two slides, roles `A_j2k` and
`B_jpeg40x`; one network path at one time of day; 64 MiB deliberate
interruption, then `Range` resume). Evidence:
`experiments/benchmarks/gdc_download.json#/results/roles`.

| Role | Size (bytes) | MB/s overall (p50 over 10 s windows) | TTFB / resume TTFB (s) | Resume | MD5 and Content-MD5 |
|------|--------------|--------------------------------------|------------------------|--------|---------------------|
| `A_j2k` | 375480752 | 0.512 (0.839) | 1.638 / 31.673 | 206, offset ok | both match |
| `B_jpeg40x` | 167494880 | 1.402 (1.678) | 1.761 / 1.804 | 206, offset ok | both match |

- `Content-Range` came back without a `bytes ` prefix and started at 67108864
  (the interruption point) for both roles; `HEAD` returned 400
  (`head_status`), as in DATASET 5.1. Evidence:
  `experiments/benchmarks/gdc_download.json#/results/head_status` and
  `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/network`.
- The measured 0.512 and 1.402 MB/s are far below the 5-20 MB/s planning
  figure. Arithmetic on the SUMMARY figure of about 127 GB for the v1 subset
  (not a measurement): about 25 h at 1.402 MB/s and about 69 h at 0.512 MB/s.
  Phase 6 should plan the download as a long, resumable, background job.
- OpenSlide: `A_j2k` opens (vendor aperio, 4 levels, downsamples 1/4/16/32,
  MPP 0.2325, objective power 20, compression J2K); `B_jpeg40x` opens (3
  levels, MPP 0.2527, objective power 40, JPEG). Evidence:
  `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/openslide`.
- Decode rates (page cache warmed): raw 512x512 `read_region` 38.7 regions/s
  (25.82 ms each) for `A_j2k` against 165.4 (6.04 ms) for `B_jpeg40x`, about
  4.3 times slower for J2K. The Phase 3 loader path (`ManifestPatchDataset`,
  512 -> 256 LANCZOS, 512 patches): `A_j2k` 37.5 / 68.2 / 120.2 patches/s at 0
  / 2 / 4 workers, `B_jpeg40x` 107.3 / 199.2 / 341.7. Evidence:
  `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/read_rate`
  and
  `experiments/benchmarks/gdc_download.json#/results/roles/B_jpeg40x/read_rate`.
  UNVERIFIED inference: the 4-worker J2K rate (120.2) is below every encoder's
  real-path rate on the CMU-1 slide (283.25-519.94 patches/s), so extraction
  of a J2K slide would be read-bound; a different slide and disk state may
  differ.
- Manifest (`prepare_manifest`, target 0.5 mpp, 256 px, tissue fraction 0.1):
  `A_j2k` 7812 grid candidates, 2966 tissue patches, effective MPP 0.500420
  (relative error 0.00084); `B_jpeg40x` 4510 candidates, 1691 tissue patches,
  effective MPP 0.500464 (relative error 0.000929); `mpp_tolerance_applied`
  false for both. No 20x slide (role `C_20x`) was downloaded, so the HYG-02
  tolerance path was not exercised on a real 20x slide. Evidence:
  `experiments/benchmarks/gdc_download.json#/results/roles/A_j2k/manifest`.
- Not in the committed JSON (observations from the local run): the first
  attempt to download `B_jpeg40x` ended with a server-side
  `RemoteProtocolError` and one rerun of the same command succeeded; the
  header probes ran with `--min-slide-mib 100` over the 80 smallest such
  files and found 65 J2K and 16 JPEG among 81 probed headers, so J2K is not
  rare among small slides (a biased, smallest-first sample).

**SPK-05 facts** (WeasyPrint 70.0, Pango 1.52.1, CPU only; fixture text
only). Evidence: `experiments/benchmarks/weasyprint_vi.json#/results`.

- Fonts: `only_embedded_noto_subsets` true (6 font rows, families Noto Sans,
  Noto Sans Bold, Noto Sans Mono); `vi_roundtrip_ok` true after NFC
  normalisation on both sides; the title round trip is also true. Evidence:
  `experiments/benchmarks/weasyprint_vi.json#/results/checks`.
- Fetcher: `weasyprint.urls.URLFetcher(allowed_protocols=['data'])` exists
  with the `allowed_protocols` parameter; both probes (a remote image and a
  local-file image) were refused (`refused_count` 2) while the render still
  succeeded, and a control render with the default fetcher did load the
  local-file probe, so the lock is what blocks it. Evidence:
  `experiments/benchmarks/weasyprint_vi.json#/results/fetcher`.
- Cost: render 265.2 ms for 1 page (cold start included) and 238.5 ms for 5
  pages (one cold run each), child peak RSS 112.3 MB, `torch_imported_in_child`
  false. Evidence:
  `experiments/benchmarks/weasyprint_vi.json#/results/render` and
  `experiments/benchmarks/weasyprint_vi.json#/results/child`.

**Rationale:** Phase 8 needs encoders that load offline with deterministic
files and an honest precision rule; both loaded, matched their pins and met
the fp16 rule, and the weights download works with the standard torch
mechanism. Phase 6 needs a download path with resume and integrity checks
without an extra binary; the direct API gave 206 with exact offsets and two
independent MD5 matches. Phase 15 needs a renderer that cannot read local
files or the network and that embeds the fonts; the data-only fetcher did that
in a process without torch.

**Trade-off:** The ConvNeXtV2 weights are CC-BY-NC-4.0, which limits the
project to non-commercial use. The bf16 fallback of Phase 8 D-18 is not
available on this card under the 0.999 rule (fp32 is the next step and was not
timed). GDC throughput is 0.5-1.4 MB/s on this network path, so the cohort
download is a multi-day background job, not an interactive step; J2K slides
decode about 4 times slower than JPEG ones. The measurements use one slide for
the encoders (CMU-1), two slides for GDC, synthetic text for the PDF, and no
thermal soak; conditions at the start of the encoder run were MemAvailable
11119415296 bytes with swap used 4129890304 bytes
(`experiments/benchmarks/timm_encoders.json#/conditions`).

**Revisit if:** timm, torch or the weights revisions change; Phase 8 finds a
patch population where fp16 misses the 0.999 rule; the user declines the
non-commercial licence (then Swin-T alone, or another encoder, and ConvNeXtV2
stays BLOCKED); GDC throughput changes materially or `gdc-client` becomes
necessary (for example persistent `RemoteProtocolError`s); a 20x slide is
downloaded and the tolerance path is measured; the report gains images or
more pages than the fixture.

---

## Decisions for milestone v1.0 (Phase 5)

Phase 5 turns research decisions R-41 (the training and evaluation contracts),
R-42 (one path module and one environment policy) and R-43 (no internal IDs in
committed artifacts) into code. ADR-25 stays reserved for Phase 14, so these
three take the next free numbers after Phase 4's ADR-31.

## ADR-32: Checkpoint contract 1.1, model factory and extraction-grouped multi-part bags

**Status:** Accepted (Phase 5)

**Decision:** The checkpoint writer's `format_version` is now `1.1`
(`SUPPORTED_FORMAT_VERSIONS = ("1.0", "1.1")`). A 1.1 contract promotes
`encoders[]` (one entry per feature part: `role`, the four identity keys,
`embedding_dim`, `license`), adds `feature_composition =
"concat_in_encoder_order"` and an optional `calibration` block (temperature
only; `fitted_on` must name a validation-side source, never the test set). The
legacy `encoder` field stays and must equal `encoders[0]` on the four identity
keys, so every Phase 3 reader keeps working; a 1.0 file is serialised with
exactly the Phase 3 key set and rejects `encoders` or `calibration`. Old code
reads a 1.1 file as `invalid` ("Unsupported checkpoint format_version"), which
is the accepted safe failure. `models/factory.py` holds an `ARCHITECTURES`
registry (`register_architecture`, `supported_architectures`, `build_model`);
`load_checkpoint` builds through it and torch is imported only inside
`build_model`. Bags are grouped by extraction: `BagRecord.parts` holds one
`BagPart` per selector, all taken from the same `(extraction_id,
manifest_fingerprint)` group, and `check_features_compatibility` /
`cross_part_problems` require identical slide, slide version, extraction,
manifest fingerprint and patch count across parts. The bag key is
`bag_feature_key(ids)`: one id returns itself, several are joined with `+` in
contract order and never sorted. `compute_inference_id` keeps its formula and
`INFERENCE_PIPELINE_VERSION` stays `1.0.0`. `run_slide_inference` refuses a
contract with two or more encoders (`incompatible_model`) until Phase 9.
Regression pins guard the identities that must not move: preprocessing
fingerprint `527fffca099d25b1`, feature id `feat_4f087f39734f8c14` for the
CMU-1 identity, and inference id `inf_ec4db68eb1718257` for the pinned
contract. A single-part bag is byte-identical to Phase 3.

**Rationale:** Phases 8 and 9 need several encoders per model, and a promoted
list in the contract is the one place every consumer can read it from. Grouping
parts by extraction stops a model from silently mixing patches of different
extractions of one slide; the contract-order key keeps the identity of a bag
stable and honest about order, since concatenation order is part of what the
model learned. Keeping the legacy `encoder` mirror and the 1.0 serialisation
means no existing cache id, inference id or reader changes.

**Trade-off:** A 1.1 checkpoint is unreadable by pre-Phase 5 code. Multi-encoder
inference is deliberately refused in the pipeline until Phase 9, so a
multi-encoder model can be trained and checked but not served. `abmil` accepts
any N >= 1 parts by plain concatenation; architecture-specific rules belong to
the architecture that needs them.

**Revisit if:** Phase 9 adds `dual_path_abmil` or lifts the multi-encoder
refusal (it bumps `INFERENCE_PIPELINE_VERSION` once and updates the inference
pin in the same commit), or a second calibration method is needed.

---

## ADR-33: Repeated site/patient CV, content-keyed test lock, run manifest and pre-registration

**Status:** Accepted (Phase 5)

**Decision:** One call, `make_cv_split(full_dataset, SITE_CV_5X3)`, derives
everything a protocol needs: the 15 outer folds (5 folds x 3 repeats), their
inner patient-grouped early-stopping splits, the refit split and the test set.
Folds come either from a first-class `fold` column through
`site_preserved_kfold` or from a seeded assignment (repeat seed `seed + r`, unit
seed `seed + 100*r + k`); every split passes always-on leakage checks and class
coverage rules. The patient-grouped sensitivity configuration
(`PATIENT_SENSITIVITY_CV_5X3`) is a second explicit constant that reuses the
same test ids. `cv-split/1.0` is serialised only by `cv_split_canonical_bytes`
(sorted keys, no timestamps, no raw patient ids), written atomically by
`write_cv_split` with a `.sha256` sidecar, and read only by `load_cv_split`.
The held-out set is identified by `test_set_sha256` (the hash of the sorted
test slide ids), and that content hash is the only key of the test lock at
`<eval_locks_dir>/<task_id>/<test_set_sha256>.json`; the file hash of a split
is provenance only, so regenerating a split can never reset the counter. The
lock follows test-once rules: an already accepted subject is an idempotent
grant, the first access of a real-trained subject needs explicit confirmation,
and any further new subject is refused unless the caller passes
`--new-test-access` with a reason of at least ten non-space characters
(exit 4). Every read-modify-write holds a file lock and replaces the file
atomically. Every run writes `run-manifest/1.0` (git state, command with paths
reduced to repo-relative form, config and protocol hashes, data and split
identity, models, encoders, seeds, hardware and software snapshots, GPU lease
summary, test access, honesty level from the fixed five-level vocabulary), and
the manifest refuses any absolute path. `experiments/configs/eval_protocol.yaml`
is committed as a template (`status: template`); `load_protocol` fails closed on
a template unless `require_frozen=False`, and Phase 7 fills the values and
freezes it before the pilot.

**Rationale:** Keying the lock by test-set content, not by a file, makes the
count a property of the data a reader can reproduce. One constructor and one
serialiser remove the chance that Phases 7, 9 and 16 each build a slightly
different split or hash. Hashing the protocol into every run manifest makes a
post-hoc change of the pre-registered analysis visible.

**Trade-off:** Re-training, even with the same seed, produces a new checkpoint
sha and therefore a new lock subject; a second evaluation of the held-out set
then needs the explicit new-access flag and a reason. The test set is part of
the split file (Phase 16 reads it), so the file is never copied into a run
directory. The protocol template carries `null` values until Phase 7, so nothing
can run a frozen protocol before then.

**Revisit if:** a protocol needs another grouping or fold geometry (add a new
named constant, never an in-place edit), the lock needs to span more than one
host, or the cv-split schema needs a field that changes the canonical bytes
(bump `cv-split/2.0`).

---

## ADR-34: GPU arbitration and repo-rooted paths

**Status:** Accepted (Phase 5; implements R-42 and RUN-01)

**Decision:** Every GPU consumer holds one machine-wide lease. `GpuLease` is an
exclusive `flock` on `data/jobs/gpu.lock` plus an atomically written sidecar
`gpu.lock.json` naming the holder (`gpu-lease-holder/1`: kind, id, pid,
purpose, times, progress). The kernel releases the lock when the process dies;
a stale sidecar is ignored because the holder must be a live pid with matching
start ticks, and `read_holder` never probes the lock. `gpu_session` fixes the
order for the worker and the three GPU CLIs: acquire the lease, unload Ollama
models (`GET /api/ps`, then `POST /api/generate` with `keep_alive: 0`, then poll;
never a pull, ADR-28), check VRAM headroom before CUDA initialisation through
`nvidia-smi` (needs free >= required + a 512 MiB context reserve), set a
headroom policy, and after CUDA initialisation check again with
`torch.cuda.mem_get_info`. A shortage is `GpuBusyError` with one of four
reasons (`lease_timeout`, `ollama_unload_timeout`, `insufficient_vram`,
`insufficient_vram_post_init`); there is never a silent CPU fallback. Paths come
from `wsi_ai.runtime.paths`: every `WSI_*` directory value must be absolute
after `expanduser()` (a relative value raises `PathConfigError`, CLI exit 2) and
an unset value falls back to the repo-root default, never the working
directory. The worker adds a jobs-directory guard (D-49): if `WSI_JOBS_DIR` is
unset, the job database's directory must equal the repo default, otherwise the
job fails with `path_config`, so a backend started from another directory can
never create a second lock. The CLIs share one exit-code table: 0 ok, 2
usage or config, 3 integrity, 4 test access refused, 5 `gpu_busy`, 6 missing or
misaligned features. Code 5 always comes with stderr JSON `{"error":
"gpu_busy", "reason", "message"}`; Phase 16's earlier 75 is retired. RUN-01 was
verified live on 2026-10-11 (`experiments/benchmarks/gpu_lease_live.json`,
`gpu-lease-live/1.0`, `passed: true`, REAL-VERIFIED): with
`qwen2.5:7b-instruct-q4_K_M` resident in Ollama, both the worker
feature-extraction job and the CLI training run completed on `cuda:0` after the
lease unloaded the model.

**Rationale:** A 4 GB laptop GPU cannot hold an LLM and an encoder at once, and
two GPU processes that start together would otherwise fail or fall back to the
CPU without anyone noticing. A pre-init query creates no CUDA context, so it
can refuse early; the post-init check closes the case where `nvidia-smi` is
missing. One path module and one environment policy mean the backend, the
worker and the CLIs agree on where `gpu.lock` lives. One exit-code table lets a
script tell a busy GPU from a bad config from missing features.

**Trade-off:** `flock` semantics depend on the lock volume; the live check
verified two-process exclusion on the repository's volume, but a network
filesystem would need a re-check. Ollama models of other applications are
unloaded too and named in a warning. The live check used the Phase 4 default
model, which is only partly GPU-resident on this card (about 2.0 GiB of its
4.68 GB in VRAM, measured), and its pass rule does not require full residency.
The backend `Settings` keep their working-directory-relative defaults for
compatibility, so a mis-launched backend is stopped at the worker, not at
startup.

**Revisit if:** the project moves to multi-GPU or multi-user operation, the lock
directory moves to a filesystem without `flock`, Phase 14 changes how the API
yields the lease, or a larger GPU makes the unload step unnecessary.

---

## ADR-35: TCGA-NSCLC cohort: GDC-metadata labels, institution sites, within-site balanced hash-rank draw, site-disjoint test + site-preserved fold column, magnification policy, own resumable downloader

**Status:** Accepted (Phase 6; implements DATA-01 to DATA-05 and the Phase 6 part of DATA-06; ADR-25 stays reserved for Phase 14)

**Context:** Milestone v1.0 needs a real, labeled, leakage-safe dataset: TCGA-LUAD
vs TCGA-LUSC diagnostic slides from the NCI GDC. Nothing about this cohort
says how well any model classifies it: no classification performance exists
yet, the cohort is data only. The real metadata freeze, header probe and draw
are done (plans 06-16 and 06-18); the download, the QC and the manual review
are pending (06-21, 06-22), so this ADR records decisions, not results. The
runbook with every command and count is `docs/dataset-tcga-nsclc.md`.

**Decision:**

- **Labels from GDC metadata only.** `class = cases.project.project_id`
  (TCGA-LUAD to LUAD, TCGA-LUSC to LUSC), cross-checked against the ICD-O-3
  morphology of the one primary diagnosis. Never derived from file names,
  folder names or image content. One diagnostic FFPE slide per patient (lowest
  DX index); exclusions carry one coded reason each (`Reason`, 21 `X_*`
  codes, first failing rule wins, all failing codes in `detail`).
- **Institution = site.** `site_id` is the slug of the normalised tissue source
  site name (NFKC, casefold, `&` to `and`, "saint" to "st", trailing acronym
  stripped, punctuation dropped, then an alias table and a keep-distinct set).
  A site enters the frame only if it holds an eligible patient of each class.
- **Within-site balanced hash-rank draw.** Every seeded order is a SHA-256 hash
  rank (seed 1337, no `random`), so the draw is identical across Python
  versions and `PYTHONHASHSEED`. Under the `balance` policy the draw unit is a
  (site, magnification) pair, so LUAD equals LUSC in every site and unit; the
  per-site per-class cap is 3, a top-up pass fills to the target, and two
  reserve patients per stratum are set aside.
- **Site-disjoint test + site-preserved fold column.** The test set is whole
  institutions (15 + 15 at 150 patients, 5 institutions). The `fold` column is
  CV repeat 0 only (5 folds, whole sites per fold); Phase 7 derives repeats 1
  and 2 with `make_cv_split` (ADR-33). `split` is `test`, `val` (fold 0) or
  `train`, the single-split baseline.
- **Magnification policy.** `--mag-policy auto` (default) runs the draw under
  `balance` and applies it unless it raises `E_FRAME_TOO_SMALL`,
  `E_TEST_UNREACHABLE` or an invariant error; only then `40x_only`. The rule has
  no pair-count threshold (an earlier "at least 5 balanced 20x pairs" draft was
  never ratified). **Applied:** the user chose `auto` at the 06-18 decision
  point and it resolved to `balance` (`balance_feasible` true,
  `fallback_reason` null, 4 pairs at 20x, 28 sites; `40x_only` would have
  reached the same test size but lost both OICR sites). Magnification is
  classified from the header MPP, 0.20 to 0.30 as 40x and 0.45 to 0.55 as 20x;
  a JP2K compression token classifies as `other`, not J2K (06-09: the plan names
  only the JPEG/ and J2K/ tokens, and that contract won over the Phase 4
  spike's looser mapping).
- **Own resumable downloader, not `gdc-client`.** `wsi_ai.datasets.download`
  drives the direct GDC API, which the Phase 4 SPK-04 spike verified (HTTP 206
  resume, MD5 and Content-MD5 equal, J2K decodable). It resumes `.part` files
  with strict Content-Range checks, fails closed on metadata drift
  (`E_METADATA_DRIFT`, the stale part is deleted), verifies MD5 and publishes
  atomically with a sidecar, guards disk space, logs identifier-free JSONL and
  runs 1 to 4 streams. `gdc-client` 2.3 stays a documented fallback only.
  Retries are bounded per call, so a flaky link finishes across runs.

**Release drift:** none. The metadata was frozen from GDC Data Release 46.0
(API tag 8.5.0, released 2026-08-10, dbGaP phs000178), the release the plan
expected; `--accept-release` was not needed. The freeze holds 1,053 files, 956
cases, 626 annotations and 2 projects, each metadata file with a sha256 in
`freeze_v1.json`, and every later step except the header probe and the
download is offline and re-verifies it.

**D-11 reconciliation (annotations and institutions):** the user signed off
("approve", 2026-10-14) the real classification of the 17 DR46 annotation
categories (10 exclude, 7 keep; 47 patients and 59 files excluded by
annotations, the rest recorded as flags), the mandatory Fox Chase alias, and
the OICR/Ottawa choice (kept as a separate site, giving 39 institutions of
which 28 are dual-class; merging would give 38 and 27 with the same 792 frame
rows). All 17 categories were already covered by the pre-seeded sets, so no
code changed. Every actual count equals the RESEARCH expectation: the pool,
the 906 eligible patients and the 792-row frame (425 LUAD / 367 LUSC). The
full category table and the institution merge table are in the runbook, not
repeated here.

**D-13a path safety:** remote GDC metadata never becomes a path component
unchecked. A GDC file id must fully match the lowercase UUID pattern and a file
name must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,199}\.svs$` without `..` (so no
separator, NUL, leading dot or traversal exists); a failing row is
`X_UNSAFE_NAME`, the first metadata rule. The pattern is exactly as locked: a
201-character stem is rejected and a 200-character stem accepted (06-07). A
slide reference is only ever built by `slide_ref_for`, and download, prune
(slides and quarantine roots), QC and `add-failure` call `ensure_within`, which
resolves both paths, requires containment and refuses a symlinked component,
whatever the frame said earlier. Command-line ids (`--only`, `--gdc-file-id`)
are validated the same way.

**RESEARCH corrections C1 to C9, as implemented:** (C1) a GDC file hit lists
every DX slide of its sample, so the slide is resolved by file-name token (DX1
does not match DX10) and never by cardinality, which would have dropped 126 of
1,053 files; (C2) the three DR46 annotation spellings that differ from the
planning list are pre-seeded, and a category matches by its whole normalised
string, never by substring ("unacceptable" is not "acceptable"); (C3) the API
privacy test enumerates GET routes from `app.openapi()` (16 paths), because
routers under `/api` are not flattened in `app.routes`; (C4) the identifier
patterns use alphanumeric look-arounds instead of `\b` (so an underscore before
a barcode cannot hide it) and the path pattern uses path-name characters only
(so the DZI XML does not false-positive); (C5) width, height and tile size come
from the IFD tags, never the description's original scan size; (C6) no raw
`ImageDescription` text is persisted (it carries a local file name, a title
and a user UUID); only parsed fields and codes are written; (C7) the Phase 4
`MppOutOfToleranceError` maps to `X_QC_MPP_RANGE` and `PatchCountLimitError` to
`X_QC_GRID_CAP` with the limit name as detail; (C8) the existing experiments
`conftest.py` was extended, not replaced; (C9) a merged site's display name is
the alias target, else the smallest raw string, and the slug is truncated to
48 characters before trailing underscores are stripped.

**MPP gap 0.53 to 0.55:** the header rule accepts a 20x MPP up to 0.55 but the
Phase 4 tolerance accepts a slide only up to 0.5263 (0.5 / (1 - 0.05)). A slide
in the gap passes the header stage and fails QC as `X_QC_MPP_RANGE` with detail
`mpp_tolerance`; this is pinned by a synthetic test (MPP 0.54). No DR46 slide
is known there (observed 20x values sit near 0.50), so the locked ranges stay
and the gap is recorded, not widened.

**Two scanners, one gap (06-05):** `spikelib.sanitize` (Phase 4 spikes) and
`wsi_ai.privacy.scan_committed_json` (the R-43 committed-JSON profile) are
different checks. The difference is a tested table
(`experiments/tests/test_privacy_spikelib_parity.py`, 36 sample rows):

| Sample | `spikelib.sanitize` | `scan_committed_json` |
|--------|:---:|:---:|
| TCGA barcode, GDC UUID, `slide_` / `ext_` / `feat_` / `inf_` / `job_` ids | flag | flag |
| Absolute paths (`/home`, `/mnt`, drive letters, UNC, `~/`) and `data/`, `tcga_nsclc/` roots | flag | flag |
| `.svs` `.csv` `.h5` `.pt` `.safetensors` tokens, bare `https://` URL | flag | flag |
| `file:///` URL | flag | clean |
| `.part` `.tif` `.tiff` tokens | flag | clean |
| host name, user name (whole token, 4 characters or more) | flag | clean |
| `pat_<16 hex>` patient key | clean | flag |
| `experiments/runs/` path | clean | flag |
| malformed `{artifact, sha256}` reference | clean | flag |
| `LUAD`/`LUSC`, `TCGA-LUAD`, role labels, `/api/slides` | clean | clean |

Phase 18 may point `spikelib` at `wsi_ai.privacy` (optional, tracked in
`docs/TODO.md`); until then neither scanner may be weakened.

**CLI additions and the YAML:** `--retries` (freeze and header probe, per
request), `draw --dry-run` (prints `balance`, `40x_only` and `auto` outcomes,
writes nothing; it is the read-only input of the policy decision),
`draw --min-tissue-patches N` (recorded in the configuration and its
fingerprint), `draw --qc-failures` (reserve replacement, accepts only
`qc/qc_failures.csv`), `download.py status` with `aggregate_mb_s` and `eta_h`,
`qc_slides.py add-failure`. The generated task YAML is ASCII-only, starts with
the comment "GENERATED by build_selection.py - do not edit" and is byte-verified
by `build_selection.py verify`; the acknowledgement, citation and attribution
in it are the constants of `wsi_ai.datasets.tcga_nsclc` (single source, R-39).

**Rationale:** GDC metadata is the only label source that is documented and
auditable; the institution is the only grouping that makes a site-disjoint test
meaningful, because TCGA tissue source sites differ in class mix and in
acquisition practice. A hash-rank draw makes the cohort a pure function of the frozen metadata
and the recorded configuration, so `verify` can re-render it byte for byte.
Balancing inside each (site, magnification) unit keeps the class label from
being a proxy for site or scan scale, which the confounder tables then show
descriptively. The Phase 4 throughput of 0.5 to 1.4 MB/s per stream turns the
download into a multi-day job, which needs resume, MD5 and drift handling; the
direct-API downloader keeps those, the path-safety rule and the identifier
confinement under the project's own tests, with no extra binary to install.

**Trade-off:** 150 patients with a 30-patient test set give wide intervals
(accuracy half-width about 11 to 14 percentage points, AUC about 0.08 to 0.14,
DATASET section 7.2): the held-out test is a sanity check, not a ranking tool,
and small ablation gaps are not detectable. The draw warned that 25 (site,
magnification, class) reserve slots are empty, so some QC failures cannot be
replaced inside their own unit and will cost a balanced partner
(`X_BALANCE_DROP`). The throughput assumption for 2 to 4 parallel streams (A1)
is not measured yet: the roughly 24 to 66 hour single-stream estimate for the
122.24 GB selection is an extrapolation until the 06-21 pilot. A real
`download.py prune --apply` would quarantine the two Phase 4 spike slides
(moved, never deleted), so the runbook says to dry-run first.
`file_size_bytes` in `/api/slides` stays a documented quasi-identifier.

**Consequences and handoffs (D-58):**

- **Phase 7:** reads the `fold` column (repeat 0) and joins `qc/slides_qc.csv` on
  `slide_id`; the model card's training data comes from
  `public_dataset_summary(task)`; its patch definition must equal
  `tcga_nsclc.PATCH_DEFINITION` (target MPP 0.5, 256 px, MPP tolerance 0.05,
  minimum tissue fraction 0.1, the definition the cohort was QC'd with).
  Slide-property failures go to the cohort through
  `qc_slides.py add-failure ... --source prepare`, and `manual_review.csv` is
  never edited. **The committed pilot JSON keys its rows by role label
  `pilot_01` to `pilot_10`** (not `patient_key` or `slide_id`, which the
  committed-JSON scan rejects); the role to id map stays in the git-ignored
  prepare report, cited as an `artifact_ref`.
- **Phases 7, 9, 16:** outputs outside `data/raw/tcga_nsclc/` use `patient_key`
  and are scanned with `wsi_ai.privacy` (registry profile for git-ignored
  files, committed profile for measurement JSON).
- **Phases 10 and 15:** the About-data screen and the PDF footer and
  provenance appendix render `TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION` and the
  attribution by import, never by copy; Phase 15's `pdftotext` check asserts
  the exact strings. DATA-06 is therefore **Partial** at the end of Phase 6.
- **Exit codes and paths:** the four cohort CLIs follow the shared table (0, 1,
  2, 3; never 4 to 8) and take paths only from flags, an absolute
  `WSI_DATA_DIR` or the repo root.

**Revisit if:** a later GDC release changes the metadata (a new freeze and a new
ADR, never an in-place edit), the cohort grows toward the 300-patient v2 target,
a pathology foundation encoder changes the magnification needs, the pilot shows
that parallel streams scale differently from the assumption, or the registry
gains a live refresh.

---

## ADR-36: Site-preserved 5×3 CV runner: frozen `cv_split_v1.json` (repeat 0 from the CSV fold column, repeats 1–2 generated), frozen inner splits, per-slide pinned extraction, locked test policy, V0 lr pilot recorded as protocol amendment v2

**Status:** Accepted (Phase 7 planning; numbers and results recorded in 07-23; implements BAS-02 and BAS-03; ADR-25 stays reserved for Phase 14)

**Context:** Phase 5 shipped the pieces of a leakage-safe evaluation (`make_cv_split`, the content-keyed test
lock, the run manifest, the pre-registration template, ADR-33) but no runner. Phase 7 has to train the V0 baseline on
the real TCGA-NSCLC cohort (150 slides: 120 development slides and 30 slides of five held-out institutions) and
report an estimate that a reader can trust. Nothing in this ADR says how well V0 classifies: the cross-validation
figure is a **model-selection estimate on the development set**, never a test result, and the model is an
engineering baseline (ImageNet features), not a diagnostic tool.

**Decision:**

- **One frozen split.** `freeze_cv_split.py` makes exactly one `make_cv_split(full_dataset, SITE_CV_5X3)` call
  (through `wsi_ai.tasks.cv_freeze`) and writes `data/splits/<task_id>/cv_split_v1.json` once with
  `write_cv_split`: 15 outer folds (5 site-grouped folds × 3 repeats; repeat 0 comes from the CSV `fold` column of the
  cohort, repeats 1 and 2 are generated with seeds 1338 and 1339), the inner patient-grouped early-stopping split of
  every fold, one refit split, the held-out test set and one pinned extraction per slide. It refuses to overwrite
  (exit 3), `--verify` rebuilds and compares the bytes, and every rule (site-disjoint folds, patient-disjointness,
  no test slide in a fold, class balance, fold sizes) is re-asserted on the loaded file with counts only in the
  messages. The split file's sha is pinned in the committed V0 config as provenance. No run directory holds a copy of
  the split; `run_cv.py`, `refit_model.py` and Phase 9 only read it.
- **Per-slide pinned extraction.** The batch `prepare_features.py` run writes `cohort_extractions_v1.json` (one
  `extraction_id` and `feature_id` per slide, canonical bytes with a sha256 sidecar, written only when every slide is
  ok). The split carries these pins, and every unit resolves its bags through them, so a newer or different cache of
  the same slide is never used (tested with a decoy cache). A cache that is missing or does not match its pin is
  exit 6, not a silent recomputation.
- **Locked test policy.** `test_policy: locked` in the V0 config. `run_cv_unit` and `run_refit` refuse any test slide
  id in the training, inner or outer sets before anything trains (exit 4, reason `test_id_in_training_sets`), the
  held-out lock is only read (its count must be 0, R-41: keyed by `test_set_sha256`, the hash of the test slide ids,
  never by the split file's sha), `train_mil.py` refuses cohort datasets with a test split unless the config says
  `test_policy: evaluate` and the caller passes `--new-test-access` with a reason (D-03(d); every granted access is
  recorded even when its evaluation then fails), and every run directory is scanned at the end for test ids, barcodes and GDC ids (exit 4).
  **No predictions on test-institution slides happen before Phase 16**; a real-data check of the app uses the first
  development slide.
- **One unit is one `run_training` call.** `run_cv_unit` trains on the fold's training slides, early-stops on its inner
  split and only predicts the outer validation slides (out-of-fold rows keyed by `patient_key`, never by patient id);
  `run_refit` does the same once on the refit split. Units hold no lease: `run_cv.py` and `refit_model.py` take one
  `gpu_session` per invocation (ADR-34), so a busy GPU is exit 5, never a CPU fallback.
- **Pre-registration in place.** The protocol is frozen as v1 by `protocol.write_frozen_v1` in the committed file
  `experiments/configs/eval_protocol.yaml` (task id, cohort id, label sha, training-defaults sha, `repeat_index_base: 0`;
  the template's `cv` block is never touched), approved by the user and committed before the split is frozen. It
  is frozen **in place** because `write_run_manifest` always hashes `eval_protocol_path()`; a second protocol file would
  make every manifest record the wrong sha. The template survives as the byte-copy fixture
  `src/ai/tests/fixtures/eval_protocol_template.yaml`, so the Phase 5 template tests no longer read the live file and
  stay green after the freeze (C-02). The choice of location is reversible; the frozen content is not.
- **The V0 learning rate is a pilot, recorded as amendment v2.** Pilot G trains V0 for every learning rate of the
  pre-registered grid {1e-4, 5e-4} on every fold of repeat 0 in one GPU session (10 fits). The rate is chosen only by
  `protocol.select_learning_rate`: the higher mean fold ROC-AUC wins, a difference of at most 0.005 goes to the lower
  rate. `run_cv.py --record-pilot-g` writes it as the one permitted amendment: `protocol_version` 2 with
  `shared_hparams.learning_rate` set and a single amendment record (pilot run id, the shas of the split, the held-out set
  and the v1 bytes), plus a derived shared-hparams file that later phases (the Phase 9 ablation) read. `check_amendment(<v1 copy of the pilot
  run>, v2)` must return no problem, the user commits both files together, and a real CV run refuses to start unless
  they are tracked and git-clean. Any other change needs `protocol_version` 3 and a DECISIONS entry.
- **Divergence is exit 1.** Non-finite probabilities raise `TrainingDivergedError` at the training seam. `run_cv.py`
  records the failed unit (`failure.json`), runs the remaining units, writes the manifest and exits 1;
  `--resume` skips finished units and retries failed ones. `refit_model.py` and `train_mil.py` exit 1 with a stderr JSON
  `training_diverged` (and the stage); `run_cv.py` prints the failed units. Exit 1 is therefore "at least one batch item failed" for the prepare slide and the
  training unit alike, inside the one exit-code table 0 to 8 shared by Phases 5 to 9 and 16 (`docs/DEV_GUIDE.md`, XR-12).

**Consequences:**

- The estimate carries the corrected repeated-CV t interval (Nadeau-Bengio, J = 15 with the test/train ratio of the
  split) from the Phase 5 statistics, plus pooled out-of-fold values with a patient-cluster bootstrap, a pooled
  temperature (ADR-37), site and scanner probes and confounder-only baselines. `REPORT.md` is rendered from JSON only and
  labelled "model-selection estimate (site-preserved 5x3 CV on the development set)"; a synthetic run carries a
  synthetic banner and never that phrase.
- The learning rate was chosen on repeat 0 of the same development folds, so V0's CV score is slightly optimistic.
  `REPORT.md` and the model card say so, and `cv/reproducibility.json` compares repeat 0 of the CV run with the pilot's
  chosen-rate arm (flag at a difference above 0.02; a flag, not a gate).
- Protocol, split and extraction pins are committed or git-ignored as listed in `docs/ARCHITECTURE.md`; a redraw of
  the cohort invalidates all of them.
- The registered refit of V0 is the V0 member of the Phase 16 frozen test set (R-29), so Phase 9 never refits V0 and
  Phase 16 evaluates exactly the registered checkpoint.

**Revisit if:** another fold geometry or grouping is needed (add a named constant, never an in-place edit), the
protocol needs more than the one amendment (that is protocol v3), the cohort is redrawn or grows, a different encoder
changes the feature definition (Phase 8 pins its own extractions), or the held-out evaluation of Phase 16 shows that the
site-preserved folds were optimistic.

---

## ADR-37: Pooled-OOF temperature scaling in checkpoint 1.1; calibrated probabilities as optional `result.json` fields read through `model_confidence()`, without a pipeline-version bump; `model-card/1.0` at registration bound to the weights sha

**Status:** Accepted (Phase 7 planning; numbers and results recorded in 07-23; implements BAS-04)

**Context:** Raw softmax outputs of a small MIL model are over-confident, and the app, the report and the later
assistant all show a "model confidence". Three things must hold at once: the number is calibrated on data the model did
not train on, no consumer re-derives whether a result is calibrated, and a model shown to a user carries a card that
cannot describe another checkpoint. The checkpoint contract 1.1 (ADR-32) already has an optional calibration block and
the result file already has a stable identity, so the change has to fit inside both.

**Decision:**

- **Pooled-OOF temperature scaling.** One temperature T is fitted by the Phase 5 `fit_temperature` on the pooled
  out-of-fold logits of all 15 units of the CV run (three repeats of the same 120 development slides, so the pool is a
  single estimate and not a test set). `fit_and_crossfit_temperature` also reports the per-repeat T, cross-fitted
  after-metrics (fold k of repeat r is scaled by a T fitted on the other folds of repeat r only) and in-sample after-metrics
  labelled "in-sample for T", and flags a fit at the bound. The Brier convention (two-class score halved) is stated in
  the note.
- **One checkpoint, written once.** `run_training(..., calibration=<mapping>)` passes the block into the single
  `CheckpointContract` that `save_checkpoint` writes, so `validate()` can refuse a `fitted_on` naming a test set before
  any file exists and there is never an orphan uncalibrated checkpoint (C-04). `refit_model.py` supplies the CV
  temperature with `fitted_on: pooled_oof_logits`, `n_predictions`, the CV run id and an `after_crossfit` block. The
  temperature comes from fold models and is applied to the refit model: that approximation is stated in
  `calibration.note` and in the card's limitations, not hidden.
- **Optional result fields, no version bump.** For a checkpoint with a temperature, `run_slide_inference` adds
  `calibration` (`{method, temperature, source}`) and `calibrated_class_probabilities` (`softmax(logits / T)`, keyed like
  `class_probabilities`) to `result.json`; both are `null` otherwise. Raw probabilities, the argmax,
  `compute_inference_id` and `INFERENCE_PIPELINE_VERSION` ("1.0.0") do not change, because the fields are optional,
  every stored result stays valid and a legacy result reads as raw. No key, field or API JSON is named `calibrated`
  (R-30): the flag would be a second source of truth.
- **One rule decides calibrated-ness.** `wsi_ai.inference.results.model_confidence(result)` returns
  `(value, is_calibrated)`: the calibrated value of the predicted class when `calibrated_class_probabilities` is
  non-null, else the raw one. The frontend mirrors it in `modelConfidence`; no component inspects the calibration fields.
- **One display rule.** `format_confidence_percent(value, lang)` (stdlib only, in the torch-free `results.py`) rounds
  the exact binary value half up at one decimal (`Decimal(value) * 100`), always shows one decimal, uses a comma for
  Vietnamese and renders negative zero as `0.0%`. Plain ICU or `Decimal(str(value))` rounding would show 67.9 % for
  0.6785 and 87.6 % for 0.8755 where the exact value gives 67.8 % and 87.5 %. The test rows are the shared case file
  `src/ai/tests/fixtures/confidence_format_cases.json`; Phases 10, 13, 15 and 17 consume the same file. Phase 7 adds no
  TypeScript formatter.
- **`model-card/1.0` at registration, bound to the weights sha.** `register_model.py --cv-run --refit-run` builds the
  card from the CV summary, the temperature and bias files, both run manifests and `public_dataset_summary(task)` (so the
  acknowledgement and citation are the constants, never retyped), validates it and writes `model_card.json` next to the
  unchanged `checkpoint.json` before the registry rename. Validation: the privacy scan with internal ids forbidden
  (URLs only in acknowledgement, attribution and citation), a trained card needs `cv_estimate`, `calibration` and
  `training.refit` (so a fold checkpoint is refused), `model.weights_sha256` equals the checkpoint's, the held-out status
  reads "Held-out test: not yet evaluated". `load_model_card` returns `None` for a missing, invalid, stale or foreign card
  and ignores unknown keys, so `model-card/1.1` (Phase 9) and `1.2` (Phase 16) stay loadable. Exit 7 is an invalid card
  or missing inputs (including a fold checkpoint), exit 8 is the shortcut review: a CV mean ROC-AUC strictly above 0.95
  without `--shortcut-review-note`, stored in the card as `shortcut_review`. A run recorded as synthetic can only be
  registered with `--allow-synthetic` and then carries the minimal SYNTHETIC-TESTED card.
- **The API copies named fields only.** `GET /api/models` entries gain `variant`, `honesty_level`,
  `held_out_test_status`, `cv_estimate`, `calibration_method` and `scope_statement` from a valid current card
  (all `null` otherwise, behind an mtime-keyed cache so the one-second status poll does not re-read it); the raw card is
  never served.
- **D-34 wording reconciliation (planner finding P-2).** The AnalysisPanel heading is "Model confidence (not
  severity)". The literal rule "the rendered panel text, minus '(not severity)', matches no `/severity|diagnos|detect/i`"
  is unsatisfiable: the existing backend result disclaimer says "Not a clinical diagnosis", the scope statement says
  "H&E diagnostic slides" and the real task name says "TCGA diagnostic FFPE". The frontend test therefore keeps the
  regex and exempts exactly those limitation texts (the disclaimer, the scope statement and the "(not severity)"
  heading), and adds a static check that every string Phase 7 itself puts into the panel (`PHASE7_UI_STRINGS`) is
  free of those words except "(not severity)". The intent is preserved: no severity, diagnosis or detection claim in
  anything this phase authors. The regex proves the absence of three words, not that the panel reads as a research
  confidence display; that judgment stays with a human reviewer. Rated reversible.

**Consequences:**

- A result is calibrated iff its optional field is present; results made before the registered V0 stay valid and read
  as "uncalibrated softmax". Phase 10 reuses `modelConfidence`, `PHASE7_UI_STRINGS` and the case file for the Screening
  tab (its gate on the 07-03 code tasks is open).
- The card says what the number is: a CV model-selection estimate, ImageNet features, a temperature carried over from
  fold models, no external test, and that the model returns LUAD or LUSC for any slide.
- The tested checkpoint is the registered checkpoint (R-29): a card names `(model_id, weights_sha256, contract_sha256)`,
  and Phase 16 replaces `model_card.json` only when the weights sha equals the evaluated checkpoint's.
- A pipeline-version bump is avoided now; it becomes necessary only if the raw probabilities, the argmax or the inference
  identity ever change.

**Revisit if:** the calibration method changes (isotonic or per-class), the transfer of T from fold models to the refit
model proves materially off in the Phase 16 evaluation, a result field becomes required (that is a pipeline-version bump
and a migration), or the display rule changes for a language other than English and Vietnamese.

---

## ADR-38: Protocol v3 refit rule — fixed E epochs (lower median of the variant's CV-unit best epochs), constant shared lr, final weights — and a chance-level guard before registration; TrainingConfig.restore_best as the recorded XR-03 exception

**Status:** Accepted (user-approved at 07-31; Phase 7 gap closure GAP-1/GAP-2; implements the refit part of BAS-04; ADR-25 stays reserved for Phase 14)

**Context:** The first refit of V0 under protocol v2 early-stopped on an 18-slide inner-validation split (patience 5)
while the loss was still on its initial plateau: it stopped after epoch 7 with best epoch 2, inner-validation ROC-AUC
0.531, inner-validation NLL 0.694 (chance level ln 2 is 0.693) and 17 of the 18 inner-validation slides predicted
LUAD. Its training-set figures were NLL 0.688 and balanced accuracy 0.559. The refit was deterministic and its manifest
said `completed`, so it would have been registrable as the permanent V0 member of the Phase 16 frozen test set. It was
not registered (07-22 halted at the user's decision). The v2 CV run (15 units, 120 development slides) shows why the
rule failed. At epoch 7 the 14 units that reached it had inner-validation loss 0.684 to 0.693 (the 15th stopped at
epoch 6, also on the plateau); 12 of 15 units left the plateau (inner-validation loss below 0.68) between epochs 10 and 37,
median 14; fold 0 / repeat 1 failed exactly like the refit (stopped at epoch 6, best epoch 1), so 2 of 16 trainings
failed under the v2 rule; in 11 of 15 units the learning rate was still 1e-4 at the best epoch. The CV best epochs
sorted are [1, 17, 23, 29, 30, 38, 39, 39, 40, 42, 46, 52, 53, 58, 73]. Everything below concerns how the refit is
trained and when it may be registered; nothing in it says how well V0 classifies, and the cross-validation figure stays
a model-selection estimate on the development set (ROC-AUC 0.739), never a test result.

**Decision:**

- **Fixed-epoch refit rule (`cv.refit`, protocol v3).** The refit trains for exactly **E** epochs, where E is the
  **lower median** of the best epochs of the 15 CV units of the same variant's CV run
  (`refit_rule.refit_epochs(cv_common.cv_best_epochs(run))`; for an even count the lower of the two middle values).
  For V0, E = **39**, computed from the unit reports of CV run `20261015-2325_cv_v0_1d848a6d`. The unit that failed
  (best epoch 1) stays in the list; it is not dropped. The learning rate is the constant shared rate of the protocol
  (1e-4), the scheduler is `none`, early stopping is `none` and the weights kept are the **final epoch's**
  (`weights: final_epoch`). The refit inner-validation split (fraction 0.15, seed 1337) is kept but only monitors
  and feeds the guard (`inner_val_role: monitoring_and_guard`); it no longer selects an epoch.
- **Chance-level guard, judged on the kept (final) weights, thresholds pre-registered.** `evaluate_refit_guard` runs
  four checks and fails closed on any undefined metric (K = 2, ln K = 0.693147):
  1. `train_nll_below_chance`: training-set NLL <= ln K - 0.025 (0.668147);
  2. `train_balanced_accuracy`: training-set balanced accuracy >= 0.6;
  3. `inner_val_auroc_defined`: the inner-validation macro ROC-AUC is defined;
  4. `inner_val_not_at_chance`: refused iff inner-validation macro ROC-AUC <= 0.5 **and** |inner-validation NLL - ln K| <= 0.005.
  A refused guard is a designed stop: `refit_model.py` exits **9** (`refit_uninformative`, manifest status
  `refused_uninformative`), the checkpoint is never registrable, and `register_model.py` re-evaluates the same guard
  and refuses a refit that was not guarded, was recorded before protocol v3, accessed the held-out set, or sits at a bound.
- **Back-test on the real files (read-only, before this commit).** With the canonical thresholds, 14 of the 15 CV
  units pass; fold 0 / repeat 1 is refused (`train_nll_below_chance`: NLL 0.691; `train_balanced_accuracy`: 0.500;
  `inner_val_not_at_chance`: inner-validation ROC-AUC 0.367). Per check over the 15 units: `train_nll_below_chance`
  14 pass / 1 fail, `train_balanced_accuracy` 14 / 1, `inner_val_auroc_defined` 15 / 0, `inner_val_not_at_chance` 14 / 1.
  The passing units have training NLL at most 0.650 and training balanced accuracy at least 0.695; one passing unit
  has inner-validation ROC-AUC 0.469 with NLL 0.683 (|NLL - ln 2| = 0.0105 > 0.005), which is why a ROC-AUC at or below 0.5
  alone is not a refusal. The halted v2 refit is refused by `train_nll_below_chance` (0.688 against 0.668) and
  `train_balanced_accuracy` (0.559 against 0.6); its inner-validation ROC-AUC of 0.531 does not trip check 4, so the
  training-set checks are the ones that catch it.
- **Honest note on the thresholds.** The thresholds were chosen after reading the per-unit CV metrics and the halted
  refit's metrics. They are not blind. They are fixed here, before the v3 refit exists, and nothing may be tuned after
  that refit or any later refit has been seen. A back-test that had not matched the planned separation would have
  stopped the plan for a user decision instead of a threshold change.
- **`TrainingConfig.restore_best` is the one recorded XR-03 exception.** XR-03 says the shared trainer is unchanged
  by Phase 7. The final-weights rule needs one opt-in field, `TrainingConfig.restore_best` (default `True`, must be a
  real bool); with `False` the trainer keeps the last epoch's weights and reports that epoch as `best_epoch`. The
  default path, the selection rule, the early-stopping counter, the scheduler and class weighting are unchanged, the CV
  path never sets it, and `training_defaults_sha256` does not change. The refit applies the rule through
  `refit_training_overrides` (E epochs, patience E, scheduler none, `restore_best: False`) in one `run_training` call
  and refuses a history whose length is not E. `training.refit` additionally records the rule keys as built (`rule`,
  `epochs`, `epochs_from`, `median`, `weights`, `lr_scheduler`, `early_stopping`, `inner_val_role`, `epochs_source`
  next to `train_n`, `inner_val_n`, `seed`).
- **Pre-registration chain.** `run_cv.py --record-refit-rule` wrote protocol v3 from the committed v2 and the real CV
  run: only `cv.refit` and one appended amendment record change (`from_version` 2, `from_sha256` = the v2 bytes, whose
  prefix is `ce45108841ca`, `changed_keys` `[cv.refit]`, `cv_run_id`, `decision: ADR-38`). `check_protocol_chain` over
  the v1 copy of the pilot run, the v2 copy of the CV run and v3 returns no problem, and every CLI verifies it from the
  run copies. The v3 sha prefix is `bc8594450a82`. The shared-hparams file (it names the v2 sha) and
  `train_paper_defaults.yaml` do not change; the v2 CV run stays the valid source of the estimate and of E.
- **Supersedes** the locked 07-CONTEXT decisions D-28 and D-29 as follows. D-28 (refit early stopping on
  `refit.inner_val_slide_ids` and best-epoch weights) is replaced by the fixed-E, final-weights rule; D-29 (the
  `training.refit` key set `{train_n, inner_val_n, best_epoch, stopped_early, seed}`) is extended by the v3 rule keys,
  with `best_epoch` the kept final epoch and `stopped_early` false. 07-23 adds the dated pointer notes in 07-CONTEXT. The
  lr source and the split of D-28 are unchanged.
- **Any further change needs `protocol_version` 4 and a DECISIONS entry.** That includes E, the lower-median rule, a
  threshold, a disabled check and the weights rule.

**Consequences:**

- The registered refit is no longer one of the early-stopped fold models that produced the 0.739 estimate: the
  estimate describes the training procedure (a model trained with early stopping on the CV folds), not the exact
  checkpoint that is registered. The model card says so.
- The temperature T = 1.205 was fitted on pooled out-of-fold logits of fold models and is applied to the refit, which
  is an approximation; cross-fitted CV showed no gain from scaling on this development data (Brier 0.214 -> 0.218), so
  calibrated confidence is stated as approximate.
- A guard failure of the v3 refit is a designed stop (exit 9, nothing registered), not an invitation to retune: no
  further rule change is possible without protocol v4, which would be a new plan and a new user approval.
- Phase 9: every variant's refit uses the same rule with E from that variant's own CV run and passes the same guard
  before registration (exit 9 when refused). Phase 9 never refits V0 (ADR-36).
- Phase 16: the pinned protocol sha becomes the v3 sha, verified as the v1 -> v2 -> v3 chain, and Phase 16 evaluates
  exactly the registered checkpoint (R-29).
- Held-out test access stays 0; no step of this decision read it.

**Revisit if:** the guard refuses the v3 refit or a Phase 9 refit (a protocol v4 plan, never an executor retry), the
cross-validation of another variant shows a best-epoch distribution too wide for a median rule, the registered
checkpoint's Phase 16 result differs materially from the CV estimate, or the trainer needs another opt-in (a new
recorded exception).

---

## ADR-39: Dual-path frozen encoders: IN-22k matched ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction

**Status:** Accepted (Phase 8; implements ENC-01 to ENC-05; ADR-25 stays reserved for Phase 14; a conditional precision
or Nano ADR, which would have been ADR-40, was not needed)

**Context:** Milestone v1.0 re-implements the two frozen ImageNet branches of the AGDPF-Net paper (a ConvNeXtV2 CNN branch
and a Swin Transformer branch, each pooled to a vector) on WSI patches, next to the ResNet-50 baseline of V0. Phase 9 fuses
the two 768-d per-patch embeddings, so all three encoders must be cached on one shared patch grid for the whole
TCGA-NSCLC cohort (150 slides, 1,534,322 patches) on a 4 GiB laptop GPU, offline, without changing the identity of any
existing ResNet-50 cache, and with the ConvNeXtV2 CC-BY-NC licence consented to explicitly. The paper names neither the
model sizes nor the pretraining tags; that it used the Tiny size is UNVERIFIED. Nothing in this decision evaluates a
feature: it fixes what is extracted and how, never how well it classifies.

**Decision:**

- **Pins and licences (D-02).** Two encoders are appended to the registry after `resnet50_trunc_imagenet`, both 768-d,
  `library="timm"`, `encoder_version` 1.0.0, weights read from `model.safetensors`:
  `convnextv2_tiny_in22k_imagenet` = `convnextv2_tiny.fcmae_ft_in22k_in1k` at Hugging Face revision `b1dd4623`, sha256
  prefix `6652fd90fc9c`, 114,561,694 bytes, **CC-BY-NC-4.0**, pooling `gap_prelogits`; `swin_tiny_in22k_imagenet` =
  `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` at revision `d80a6aa3`, sha256 prefix `ccf222293c0b`, 114,286,722 bytes,
  **MIT**, pooling `gap` (final LayerNorm, then GAP). The full 64-hex digest is the pin (`weights_sha256_prefix` holds
  all 64 characters), so a prefix check is an equality check. The ResNet-50 spec only gains descriptive fields.
  Both encoders are frozen ImageNet engineering baselines, not pathology foundation models.
- **Metadata-only specs, unchanged identities (D-05, D-07).** The new `EncoderSpec` and `PreprocessingConfig` fields are
  appended with defaults and never hashed into a cache identity; `FeatureCacheIdentity`, `FEATURE_ALGORITHM_VERSION` and the
  format version are unchanged. The ResNet-50 preprocessing fingerprint (`527fffca099d25b1`) and therefore every existing
  ResNet-50 feature identity are byte-stable; the two new encoders share the fingerprint `9762f2843cec838d`
  (resize 224, bicubic, antialias, torch backend, ImageNet mean and standard deviation). A timm or torch upgrade that breaks
  the committed numbers-only golden embeddings requires an `encoder_version` bump, which changes the identity on purpose.
- **Offline timm builder (D-11).** `wsi_ai.features.timm_backbones` is imported lazily by `load_encoder` only. It sets
  `HF_HUB_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` before importing timm, builds the model through
  `pretrained_cfg_overlay={"file": ...}` (a strict load of the 1000-class checkpoint, safetensors, no pickle), calls
  `reset_classifier(0)` and returns `forward_head(forward_features(x), pre_logits=True)`, 768-d. Nothing but the weights CLI
  touches the network, and the loader never downloads.
- **Checksum-only verification plus a sha-bound licence record (D-14, D-15).** `weights download` and `weights accept` verify
  the pinned checksum and size independently of the licence; a spec that needs acceptance is `available` only while
  `<weights dir>/<encoder_id>/LICENSE_ACCEPTED.json` exists with a `weights_sha256` equal to the installed file's digest. The
  record is git-ignored. A missing or wrong consent flag exits 2 before any network access. The consent comes from the
  user's own message (recorded in plan 08-01: "non-commercial use only", 2026-10-17); an agent never infers it.
- **One device-side preprocessing (D-08, D-09).** `preprocess_uint8_batch` runs on the batch's device in fp32, outside
  autocast: uint8 to float, resize 256 to 224 (bicubic, antialias, clamp to [0, 1]), ImageNet normalisation. There is no
  centre crop (the whole field of view is kept, at an effective 0.571 um/px), no stain normalisation and no augmentation,
  and one Phase 2 manifest serves every encoder. The double resample (Phase 2 Lanczos, then bicubic) and the missing
  re-quantisation to uint8 are accepted. ResNet-50 keeps its native 256 px input.
- **Precision rule and outcome (D-18).** Default `auto` is fp16 autocast on CUDA; an encoder falls back to bf16 and then
  fp32 only if its minimum per-patch fp16-versus-fp32 cosine on at least 256 real patches is below 0.999. Measured outcome
  (REAL-VERIFIED, `docs/phase8-report.md`, "Precision decision"): the minimum cosine is 0.999905 or higher for all three
  encoders on CMU-1 and TCGA rows, so `auto_precision` stays `None` (fp16) for both new encoders and no precision ADR
  was needed. The Phase 4 spike had measured bf16 at 0.9953 (ConvNeXtV2-T) and 0.9983 (Swin-T), both below the gate.
  Precision stays runtime-only (ADR-19) and is recorded per encoder in the cache runtime block.
- **Read-once multi-encoder extraction with finalize-then-publish (D-21, D-22).** `extract_features_multi` reads each
  uint8 batch once, moves it to the device once, preprocesses once per distinct fingerprint and runs every missing encoder
  on it, with per-encoder statistics and the per-encoder out-of-memory split. `FeatureCacheWriter.commit` is split into
  `finalize` (all rows written, file closed, manifest written into the temporary directory) and `publish` (atomic
  directory publish, lock release, re-verification). Every writer is finalized before any is published, and an error
  anywhere aborts all of them. A process that dies between two publishes leaves complete, independently valid caches that a
  rerun cache-hits. Progress is in patch units (`loading_encoder` once, then `feature_extraction`).
- **Composite job dedup.** One API job covers the encoders that are still missing; the job is stored under the
  `+`-joined key of its missing parts, and an encoder whose cache already exists is returned in the submit response but
  is not recomputed. The legacy single `encoder_id` request keeps working unchanged.
- **Committed role-labelled benchmarks with git-ignored id sidecars (D-41).** `experiments/benchmarks/phase8_multi_encoder_cmu1.json`
  and `..._tcga40x.json` carry role labels, aggregates and `artifact_ref` inputs only; the slide, extraction and feature
  identifiers live in git-ignored sidecars written first, whose sha256 the committed file cites. A privacy finding writes
  nothing and exits 3. The 06 D-56 shape fixture was edited in the same commit as the benchmark writer (session ruling, the
  checker was not weakened).
- **The J2K benchmark is required (session ruling A2).** A 40x J2K development slide is measured next to the JPEG-preferring
  40x slide and never relaxed to JPEG, because J2K reading is the binding bottleneck for 81 of the 150 cohort slides.
- **D-43 worker rule with swap at most 0 (F-05).** The overnight cohort run uses 4 DataLoader workers only if the dual
  configuration's `read_wait_share` at 2 workers is above 0.10 and the 4-worker dual configuration kept
  `system_mem_available_min_mib` at least 1024, `process_tree_peak_pss_mib` at most 3584 and `swap_used_delta_mib` at most 0
  (a negative delta, swap released, passes); the main-process RSS plays no part. Measured outcome: 4 workers (read wait 0.084
  JPEG, 0.515 J2K; PSS 1889.7 and 2007.8 MiB; projection 3.23 h); the measured cohort run took 3.08 h with 150 slides ok and 0
  failed. The whole-system swap counter rose by 8.4 MiB during that run (cause unattributed, UNVERIFIED), which is recorded as
  an observation, not hidden.
- **Exit codes per the one shared table (D-50, session ruling A1 and the F-02 scoping).** Every Phase 8 CLI addition uses
  the shared table: 0 ok, 1 a batch item failed, 2 usage, configuration or missing precondition (also a refused synthetic
  benchmark and `--device auto` resolving to the CPU), 3 integrity or an identifier or privacy finding in a Phase 8 output,
  5 `gpu_busy` (never a CPU run), 6 missing or misaligned features. **No Phase 8 addition exits 4, 7, 8 or 75, and Phase 7's
  existing identifier-leak paths in `prepare_features.py` keep exit 4 unchanged.** The five new failure codes live in a
  separate tuple and route to fix-and-rerun, never to cohort replacement (F-03).
- **Cohort closure rule (D-43).** The cohort registry is complete only at N of N over every Phase 7 registry slide, development
  and test, with an empty `failures.json`; a surviving failure keeps ENC-05 blocked and goes to the user. Test-slide features
  were extracted label-free.

**Consequences:**

- The CC-BY-NC-4.0 restriction propagates to every checkpoint trained on ConvNeXtV2-T features (the dual-path variants V1 and
  V3 to V5 of Phase 9). It is shown in the encoder spec, `/api/encoders`, the AnalysisPanel badge, and is to be carried into
  the model card and the PDF report. Swin-T (MIT) and ResNet-50 (BSD-3-Clause) carry no restriction.
- V0 (ResNet-50, 256 px native) versus V1 to V4 (224 px, resized at 0.571 um/px) differs in input resolution as well as in
  encoder. This is a documented confound between V0 and the dual-path variants, not one within V1 to V4.
- The 150-slide dual-path caches add 9.79 GB (4.56 GiB per new encoder, MEASURED); the 3.08 h run held the GPU lease
  throughout. Every feature of the cohort is label-free, so Phase 9 can pair them without re-extraction.
- Phase 9 removes the API predict guard that refuses multi-encoder models today (plan 09-02) and reads the N/N cohort registry
  (plan 09-03).
- The benchmarks measured one slide per role and one pass per configuration; run-to-run variance was not measured, and the
  thermal loop covered the 2-worker dual configuration on one JPEG slide (drift 1.54 %, software power cap only).
- No classification or feature-quality claim exists for the new encoders after this phase; whether they help is a Phase 9
  question answered by a pre-registered evaluation.

**Alternatives considered:**

- *ConvNeXtV2-Nano (640-d, about 1.6 times faster):* not registered. The projected 3.23 h and the measured 3.08 h are far below
  the 8 h threshold at which a multi-night split or Nano would have been considered, and Nano would change V1 to 640-d.
- *Swin average-pool 2x2 (3,072-d):* not registered; optional for Phase 9. A flattened Swin map (37,632-d) was rejected
  (about 113 GB in fp16 for the cohort, E; a 9.6 M-parameter first layer; orientation-sensitive).
- *timm's default Swin tag (`ms_in1k`):* not used; the IN-22k pair keeps the two branches matched. A switch would be a one-line spec change.
- *A stdlib streaming downloader:* not used; the pinned `torch.hub` download followed the Hugging Face redirect in the
  Phase 4 spike (recorded in its result file), so the contingency stayed unused.
- *CPU (PIL) resize in the DataLoader workers, or one extraction pass per encoder:* not chosen. The loader returns raw
  uint8 patches so that one device-side resize serves both new encoders and every patch is read once for all of them.
- *bf16 for either encoder:* rejected by the 0.999 gate in the Phase 4 spike; fp16 passes in every real-patch measurement.

**Revisit if:** the paper's model size or pretraining tags turn out to differ from Tiny and IN-22k, a timm or torch upgrade
breaks the golden embeddings, the ConvNeXtV2 licence terms change, a pathology foundation model replaces either branch, the
cohort grows beyond what one overnight run covers, or an fp16 parity measurement ever falls below 0.999.

---

## ADR-40: Inference pipeline 1.1.0: composite bag key, class contributions, stored logits — the single pipeline-version bump of v1.0

**Status:** Accepted (Phase 9; implements FUS-02; ADR-25 stays reserved for Phase 14; the model is ADR-41, the ablation
protocol ADR-42)

**Context:** The dual-path model (ADR-41) reads one bag made of two feature parts per patch, one per frozen encoder. Until
Phase 9 two guards refused such a checkpoint: Phase 5 in `run_slide_inference` and Phase 8 in the API's predict
route. An `inference_id` is a hash that includes `INFERENCE_PIPELINE_VERSION`, so changing the constant orphans every stored
id, and Phases 13 and 14 will persist insights, answers and reports that cite an `inference_id`. Everything those phases
and the Phase 10 visualization need from a result therefore has to exist before any of them persist anything, and the
constant has to move exactly once (R-08, R-47). What a reader needs is the list of parts, the logits, and a per-patch
class-specific decomposition of the logits: the ABMIL attention weights alone say how much a patch counts, not for which
class. Nothing in this decision evaluates a model; it fixes what a stored result contains and how its id is formed.

**Decision:**

- **Composite bag key (CTR-03).** `bag_feature_key(feature_ids)` returns the single id itself for one part and the ids
  joined by `+` in the checkpoint contract's encoder order for several. The order is never sorted, because part order is
  part of what a concatenated bag means. Empty input, a duplicate or a malformed id raise `ValueError`.
  `inference_id = compute_inference_id(bag_feature_key(ids), model_id, weights_sha256)`. For one part the key is the
  feature id, so the only thing that changes a single-encoder id is the version bump below.
- **One per-part path for every contract.** `run_slide_inference` loops over `contract.encoders` (a 1.0 checkpoint is one
  part) with the per-part checks (spec, availability and licence, weights sha and preprocessing fingerprint against that
  part's own contract entry) and a per-part cache lookup. The missing parts, and only those, are extracted by one
  `extract_features_multi` pass (a one-part contract keeps `extract_features` on a cache miss). `validate_parts` then checks all part manifests once: one slide version, extraction id,
  manifest fingerprint and patch count, each part against its own entry, never against the legacy single `encoder`. The loaded
  arrays must also have the manifest's row count, and the bag is the contract-order concatenation. A multi-part contract
  whose missing part has a legacy PIL-resize spec fails as `encoder_unavailable` before any encoder is loaded or any patch
  read. No error code, route or `WSI_*` setting is added: `encoder_unavailable` and `incompatible_model` carry the per-part
  refusals, with a `part k (role): ` prefix only when there are two or more parts. Both guards are gone (pipeline, then API).
- **The single bump.** `INFERENCE_PIPELINE_VERSION` goes from `1.0.0` to `1.1.0`. The assignment is one line under
  `src/ai/wsi_ai` and one commit introduced it (checked with `git log -S`); that commit also moved the golden-id pins, the
  stored-version assertion and the fixture below, and an earlier commit recorded the pre-bump ids so the 1.0.0 ids stay
  recomputable through an explicit-version helper. `--stage refit` and `--stage freeze` of `run_ablation.py` refuse to start
  under any other value. v1.0 makes no second change to the constant (Phase 10 only reads results).
- **`attention.h5` schema 1.1.** The datasets `attention`, `patch_index`, `x_level0`, `y_level0`, `width_level0` and
  `height_level0` are unchanged. New: `class_contribution` `[N, C]` float32 with attrs `definition`
  (`a_i*(W_c h_i + b_c); column sums equal the logits`), `logit_space` (`raw (pre-temperature)`) and a `note`; `logits`
  `[C]` float32; and `channel_gate_mean` `[N, B]` float32, only for `concat_channel_attention`, with attrs `branch_roles`
  (JSON) and the note `channel-gate summary, not importance; association only`. File attrs: `schema_version` `1.1`,
  `pipeline_version`, `class_names` (JSON), plus the existing `inference_id` and `note`.
- **Exact class contributions, stored with the logits.** For patch i and class c the contribution is
  `a_i * (W_c h_i + b_c)`. Because the attention weights sum to 1 and the head is linear including its bias, each column of
  `class_contribution` sums to the stored raw logit exactly (float32 tolerance 1e-5 in the unit tests); the float64 maximum
  residual is written to `result.json` and the verifier fails a stored file above 1e-3. The wording is fixed in the file
  itself: an association with the model output, not localisation and not a clinical explanation.
- **`result.json` 1.1.0.** New keys: `encoder_ids`, `feature_cache_ids`, `feature_cache_hits` (contract order),
  `bag_feature_key`, `model_fusion`, `class_logits` (raw, by class name), `has_class_contribution`,
  `class_contribution_residual_max` and `attention_schema_version`. The legacy keys `encoder_id`, `encoder_version`,
  `encoder_category` and `feature_cache_id` describe part 0 and `feature_cache_hit` is true only when every part hit.
  `class_probabilities` stays the raw softmax, and the Phase 7 `calibration` and `calibrated_class_probabilities` keep their
  meaning. **No `calibrated` key is added:** `model_confidence(result)` stays the only place that decides whether a result is
  calibrated.
- **One torch-free reader and one verifier.** `load_attention_arrays` in `wsi_ai/inference/results.py` is the only code that
  opens `attention.h5`; Phase 10's `load_attention` must wrap it rather than read the file again. It returns None for an
  invalid inference id, an unsafe slide id or a missing file. `verify_inference_artifacts` returns a nine-key report
  (attention sum within 1e-4 of 1, row count, schema and pipeline version, residual, stored logits equal to the result's
  within 1e-5, agreement of `has_class_contribution`), and `experiments/verify_inference.py` prints it as one JSON object
  (exit 0 ok, 1 a failed check, not found or ambiguous, 2 an invalid id or path).
- **Hand-off fixture for Phase 14 (R-47).** `src/ai/tests/fixtures/inference_pipeline_versions.json` (schema
  `inference-pipeline-cases/1.0`) holds three cases with fixed synthetic ids: `real_stale_1_0_0` (trained provenance, version
  1.0.0, the pre-bump id; expected Phase 14 outcome `409 inference_pipeline_stale`), `real_current_1_1_0` (same inputs after
  the bump; persisted) and `synthetic_1_0_0` (exempt in test mode and watermarked). It passes the privacy scan and each case
  loads through `load_inference_result` and validates against the backend `InferenceResult`.
- **API and worker (additive).** `InferenceResult` gains the nine optional fields with empty defaults, so a stored 1.0.0
  result still validates. `ModelInfo` gains `fusion`, `deployed` (true only for a model whose valid card says
  `deployment.status == "deployed"`; with several claims the newest `created_at` wins, then the greater `model_id`),
  `refit_note` and `calibration_note`. The status response carries `feature_ids`. Predict submits exactly one `inference` job
  whose dedup key stays the `inference_id`; the job spec's `feature_ids` is informational and `feature_id` stays part 0. The
  API process still imports neither torch nor timm (tested with a dual-path contract and a 1.1.0 result).

**Consequences:**

- Every inference id written before the bump is orphaned but stays readable: `load_inference_result` does not check the
  version and nothing is deleted. A re-predict computes the new id, cache-hits the features and repeats only the MIL pass.
- Phase 14 refuses to persist an insight, answer or report whose cited `result.json` has a `pipeline_version` other than the
  current constant, with `409 inference_pipeline_stale`, and asks for a re-run; synthetic fixtures in test mode are exempt.
  Phase 14 owns that enforcement and consumes the fixture above.
- Real persistence of trained-model outputs must not start before this bump has merged; it has.
- Contributions are an association with the model output. They explain nothing clinically and make no localisation claim,
  and the channel-gate summary is not a feature importance.
- A model whose architecture cannot produce an exact decomposition (`supports_class_contribution` false) simply stores a
  result without `class_contribution`, with `has_class_contribution` false.

**Alternatives considered:**

- *Versioning per artifact (only `schema_version` on `attention.h5`, no change to the pipeline version):* rejected. The id
  of a result that lacks the new keys would equal the id of one that has them, so Phase 14 could not tell them apart by id.
- *A second bump in Phase 10 for the visualization keys:* rejected. Phase 10 only reads; every key it needs is written here,
  so the constant moves once.
- *A `calibrated` boolean in `result.json`:* rejected (R-30); a flag stored next to the probabilities can disagree with them.
- *A second `attention.h5` reader in the visualization package:* rejected; two readers drift.
- *Sorting the part ids in the composite key:* rejected; swapping the two parts would then give the same id for a different
  bag layout.

**Revisit if:** a result field becomes required (that is a pipeline-version bump and a migration), Phase 10 or Phase 14 needs
a key that is not stored (a second bump and its own ADR), a third feature part is added to a contract, or the contribution
tolerance of 1e-3 is exceeded on a real slide.

---

## ADR-41: dual_path_abmil: AGDPF-Net adapted to WSI MIL

**Status:** Accepted (Phase 9; implements FUS-01; ADR-25 stays reserved for Phase 14; V6 and V7 are not implemented)

**Context:** The AGDPF-Net paper (`docs/s44163-026-01492-w.pdf`) classifies CT images with a frozen ConvNeXtV2 branch and a
frozen Swin branch, a channel-attention block over the concatenated branch features, and a fully connected head. Its Table 5
ablates single CNN, single transformer, concatenation only and dual path with channel attention. This project has whole-slide
images, so the classifier becomes multiple-instance learning (MIL): every patch has two frozen embeddings (ADR-39) and one
slide has one label. The model has to keep the properties the baseline V0 already has: exact chunked inference over bags of
hundreds of thousands of patches, a torch-free checkpoint contract (ADR-32) and the one shared training runner. Nothing here
says how well any variant classifies; that is the ablation's job (ADR-42).

**Decision:**

- **One class for V1 to V5.** `DualPathABMIL(ABMIL)` in `wsi_ai/models/dual_path.py` is registered in the model factory under
  the architecture name `dual_path_abmil` and imported lazily, only inside worker and experiment processes. The torch-free
  constants (`DUAL_PATH_ARCHITECTURE`, `DUAL_PATH_BRANCH_ROLES` = `("cnn", "transformer")`, `DUAL_PATH_FUSIONS`) live in
  `checkpoint.py`, so the API's contract validation never imports torch. A single class covers every variant: the branch set
  and the fusion are configuration, not code paths.
- **Fusion per patch, inside the ABMIL instance encoder (P1).** ABMIL gained a hook, `_build_instance_encoder`, whose default
  returns the original `Sequential`, so V0's `instance_encoder.0.*` keys and every 1.0 checkpoint are unchanged (pinned by
  `test_abmil_state_dict_keys_unchanged`). The dual-path encoder takes the concatenated bag `[N, sum of branch dims]`,
  split by `branch_dims` in contract order. Per branch b: `u_b = Dropout(GELU(Linear_b(LayerNorm_b(x_b))))`, 768 to 256.
  `u` is the concatenation (512 for two branches). Fusion: `concat` (V1, V2, V3) uses `u`; `concat_channel_attention` (V4)
  computes `g = sigmoid(W2 ReLU(W1 u))` with W1 512 to 32 and W2 32 to 512 (reduction r = 16) and uses `u * g`;
  `concat_residual_mlp` (V5) uses `u + W2 ReLU(W1 u)` with the same shapes and no sigmoid. Then `h = Dropout(ReLU(Linear(v)))`,
  512 to 256, followed by the unchanged gated attention (256/128) and the linear head. Dropout is 0.35 and appears only after
  each alignment and in the instance encoder. Because everything before the pooling is per patch, the chunked two-pass
  pooling stays exact for every fusion (tested at 1000 patches, chunk 128, tolerance 1e-5).
- **Variants.** V1 = single CNN (ConvNeXtV2-T), V2 = single transformer (Swin-T), V3 = both with concatenation only,
  V4 = both with channel attention, V5 = both with the residual MLP, a parameter-matched control for V4. The exact parameter
  counts are pinned by test: V0 328,835; V1 and V2 330,627; V3 594,563; V4 and V5 627,875. A one-branch model needs
  `fusion == "concat"`. V6 (late channel attention, 694,564 parameters) stays in the validator's enum but the model refuses
  to build it with a stable `CheckpointError`; V7 (a 2x2-pooled Swin map) is not implemented. Both are optional in FUS-01
  and the ablation config lists `V6: {enabled: false}`.
- **Config and contract.** `DualPathABMILConfig(ABMILConfig)` validates structure before options: unique roles within the
  allowed set, `len(branch_roles) == len(branch_dims)` in {1, 2}, `in_dim == sum(branch_dims)`, fusion and scope consistent,
  `(align_dim * branches) % ca_reduction == 0`. Checkpoint format 1.1 with this architecture additionally requires
  `encoders[k].role == branch_roles[k]`, `encoders[k].embedding_dim == branch_dims[k]`, a legacy `encoder` equal to
  `encoders[0]`, and one `training.ablation` block (`variant_id`, `table5_row`, `ablation_run_id`,
  `eval_protocol_sha256`, `cv_split_sha256`, `test_set_sha256`, `deployed_by_protocol`). The cross-part rule (one slide
  version, extraction id, manifest fingerprint and patch count) was already in Phase 5's `check_features_compatibility`
  and was only tested here. The state-dict key set is pinned.
- **Exact class contributions for every ABMIL model.** `ABMIL.forward(return_contributions=True)` returns
  `a_i * (W_c h_i + b_c)`; each column sums to the logit (ADR-40). `return_instance_stats=True` additionally returns the mean
  channel gate per branch block, for the channel-attention fusion only.
- **Model card 1.1.** A dual-path card lists one encoder entry per branch with its licence and the note
  "ImageNet-pretrained, not a pathology foundation model", carries `license_notice` ("Non-commercial use only (ConvNeXtV2
  weights CC-BY-NC-4.0)") whenever a branch requires acceptance, the full `weights_sha256`, and the `ablation` and
  `deployment` blocks of ADR-42. The honesty level is derived from the CV run's and the refit run's own manifests
  (`provenance.run_honesty_levels`): a `TRAINED-ON-REAL` card needs both to be trained, so a synthetic run can never produce
  one (the review finding CR-01). A 1.0 card stays valid, which is why the registered V0 card is untouched.
- **Deviations from the paper, recorded here and in every report.** P1 CT classifier replaced by WSI MIL with per-patch
  fusion. P2 the learning-rate inconsistency is resolved by Phase 7's pilot G on V0 and shared by all variants (the plan to
  pilot on V0 and V4 could not be followed because V4 did not exist yet). P3 model selection uses site-preserved
  cross-validation and the held-out test set is evaluated once, in Phase 16. P4 institution-grouped folds are primary and
  patient-grouped folds are a sensitivity analysis. P5 no image augmentation: seeded instance subsampling (at most 8192 per bag
  in training) and class weights. P6 attention and exact class contributions replace Grad-CAM. Beyond the paper's text:
  both branches are aligned symmetrically (the paper aligns the CNN branch only); each branch is a global-average-pooled
  768-d vector rather than a flattened Swin feature map; the new encoders use the 256 to 224 bicubic GPU resize while V0 stays
  at 256 native; one bag per optimiser step. The reduction ratio r = 16 and the sigmoid gate are our choices, not the paper's.

**Consequences:**

- **V0 against V1 to V5 is confounded** by the encoder and the input resolution (256 native against 224 resized). The H3
  wording in the generated report says so. The comparison V4 against V3 changes the encoder-side capacity too (627,875 against
  594,563 parameters), which is what the descriptive comparison V5 against V4 is for.
- **A purely constant per-patch offset on one branch is invisible to the model**, because each branch is layer-normalised and
  the default affine is weight 1, bias 0. `test_constant_shift_signal_is_invisible_under_layernorm` pins this, with
  `input_norm: none` as the positive control. The synthetic learning-behaviour tests (a signal in one branch only) assert
  thresholds inside the test and write no accuracy to any report.
- **The non-commercial restriction propagates:** every checkpoint trained on ConvNeXtV2 features (V1, V3, V4, V5) carries
  CC-BY-NC-4.0 terms; V2 uses the MIT-licensed Swin branch only.
- The encoders are ImageNet-pretrained, not pathology foundation models; no document may call the features pathology-specific.
- A model whose head were not linear could not give exact contributions; the decomposition is a property of the ABMIL head.

**Alternatives considered:**

- *A separate `fusion_abmil` architecture in `wsi_ai/models/fusion.py`:* rejected. One hook on ABMIL keeps V0 byte-compatible
  and the chunked pooling and contributions inherited instead of duplicated.
- *Fusing after the attention pooling (late fusion, V6):* not implemented. It needs per-branch attention, cannot give one
  exact decomposition, and was optional.
- *A flattened Swin feature map as the transformer branch:* rejected (37,632-d, about 113 GB for the cohort, a first layer of
  about 9.6 million parameters, orientation-sensitive; ADR-39).
- *Aligning only the CNN branch, as the paper does:* rejected for the ablation; V2 and V3 would then differ from V1 in more than
  the branch set.
- *Zero-initialised fusion layers:* rejected; the default seeded initialisation is used so the variants differ only in what the
  ablation varies.
- *Fusion alternatives and a Swin 2x2 variant (V7):* deferred.

**Revisit if:** a pathology foundation model replaces either branch, the paper's Tiny size or pretraining tags turn out to
differ, V6 or V7 becomes worth their cost, a head that is not linear is wanted (the contribution identity would be lost), or
the ablation (ADR-42) motivates another fusion.

---

## ADR-42: Table-5 ablation protocol: identical frozen folds, corrected repeated-CV t-test + Holm, labelled paper-style column, refit set of registered checkpoints frozen for Phase 16 by (model_id, weights_sha256), deployment by pre-registration

**Status:** Accepted (Phase 9; implements FUS-03, FUS-04 and FUS-05; ADR-25 stays reserved for Phase 14). This record is the
design. Whether a real run exists, and what it found, is recorded only in that run's own directory and `REPORT.md`, never here.

**Context:** The cohort is 150 TCGA-NSCLC slides: 120 development slides and a 30-slide held-out test institution that nothing
before Phase 16 may read. Cross-validation gives 15 correlated units per variant (5 folds, 3 repeats), so a variant comparison
can only separate large differences and every statement has to be worded for a small sample. The decisions that make a
comparison honest (the variants, the folds, the learning rate, the statistics, the wording, the deployed variant) have to be
fixed before any variant has been trained, and all of them are recorded in the frozen evaluation protocol (v3, ADR-38) and the
tracked `experiments/configs/ablation_table5.yaml`, not in code a result could influence.

**Decision:**

- **Identical frozen folds, one runner.** All variants run on the Phase 7 primary split `cv_split_v1.json`, read only through
  `load_cv_split` and required to equal Phase 5's `SITE_CV_5X3` (exit 3 `split_config_mismatch` otherwise). A unit is (variant,
  repeat, fold) with seed `1337 + 100 * repeat + fold`, identical across variants and asserted, the shared learning rate from the
  protocol (never retuned), identical slide lists and one pinned extraction per slide for every variant (exit 6 otherwise).
  Units run in repeat, fold, variant order, so a partial run still yields paired units. Every unit goes through
  `run_cv_unit` and from there the one `run_training`; `run_ablation.py` has no training loop and imports neither `train_mil`,
  `run_cv` nor `torch` (a source test pins it). The per-variant contexts differ from the base context only in architecture,
  selectors, encoder roles and model overrides, and `in_dim` and `num_classes` are never configured: the branch dimensions are
  read from the pinned caches.
- **Variants** (the registered ids follow the Phase 7 convention): V0 = ABMIL on ResNet-50 features (re-run by default; the
  registered `tcga_nsclc_v0_abmil_resnet50trunc_v1` is only referenced), V1 `tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1`,
  V2 `tcga_nsclc_v2_dual_path_abmil_swint_v1`, V3 `tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1`, V4
  `tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1`, V5 `tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1`. V6 is disabled
  (ADR-41). Per-variant overrides in the config are limited to branches, fusion and `enabled`.
- **Pre-registered hypotheses and statistics.** The primary metric is the per-unit ROC-AUC (LUSC is the positive class),
  recomputed from the out-of-fold rows and cross-checked against each unit's report. H1 = V4 against V3, H2 = V3 against the
  better of V1 and V2 by mean unit ROC-AUC, H3 = V4 against V0, each over the 15 paired units. The test is the corrected
  repeated-CV t-test: `t = mean(x) / sqrt((1/J + n_te/n_tr) * s^2)` with J = 15, df = J - 1, the confidence interval from the same
  variance, the paired effect size `d_z = mean/sd` and win/tie/loss counts; a zero variance gives null and a reason. Holm
  is applied over H1 to H3 at the protocol alpha (0.05). X1 = V1 against V2 and X2 = V5 against V4 are descriptive, outside the
  family. Balanced accuracy, accuracy and Brier score are co-reported with their own corrected intervals, descriptively. Every
  statistic is computed by `wsi_ai.evaluation.stats`; `stats_compare.py` only aggregates and delegates.
- **Small-n wording as code.** `wsi_ai/evaluation/wording.py` (`comparison_wording`, reused by Phase 16) returns `better` or
  `worse` only for a confirmatory comparison with a Holm-adjusted p below alpha and a confidence interval that excludes 0, and
  only when the stated delta lies inside its own interval; otherwise `no_detectable_difference` with "No detectable difference at
  this sample size between A and B (delta, 95 % CI, Holm-adjusted p)". A descriptive comparison is always `descriptive` and its
  text starts with "Descriptive only:". The phrases `no difference`, `equivalent`, `outperform` and `proves` are banned and the
  renderers raise if one appears. `detectable_delta_statement` states the half-width of the observed interval, the planning-time
  figure of about 0.04 ROC-AUC being only an a-priori label.
- **A labelled paper-style column.** The paper's Welch t-test, Holm correction and Cohen's d are computed on the five repeat-0
  fold scores per variant and printed in a separate column labelled "anti-conservative; assumptions violated; comparability
  only". It never decides a hypothesis. The paper's reference values (a 4-class CT task) appear only in a block labelled not
  comparable, and a synthetic run carries no paper comparison at all.
- **Honesty labels.** A real run records `TRAINED-ON-REAL` and every table carries "model-selection estimate (site-preserved 5x3 CV
  on the development set)", the number of patients and slides, the interval method and the resampling unit. A synthetic run
  records `SYNTHETIC-TESTED`, its report starts with a banner that says so, and it is never called an estimate. `REPORT.md` is
  generated from the JSON files only and states "test accessed 0 times". A mean ROC-AUC above 0.95 for any variant adds the
  shortcut-review section. Site and scanner probes run only for V0 and V4.
- **Run layout.** `experiments/runs/<YYYYMMDD-HHMM>_ablation_<config-sha8>/` holds `config.yaml`, `eval_protocol.yaml`,
  `run_manifest.json`, `estimate.json`, `variants/<V>/` (the Phase 7 CV run layout, accepted unchanged by `analyze_cv.py`,
  refit and registration), `stats/{comparisons.json, table5.json, v0_reproducibility.json}`,
  `refit/<V>/{run_manifest.json, report.json, checkpoint/<model_id>/}`, `refit/frozen_set.json` (+ `.sha256`),
  `sensitivity/<V>/` and `sensitivity/site_effect.json`, and `REPORT.md`. The split files are referenced by path and sha256 and
  never copied. Run-level overrides (the training device, the budget reductions) are recorded in the manifest and never enter the
  config sha or the run id.
- **Refit rule per variant (protocol v3, ADR-38).** V1 to V5 are refit with E equal to the lower median of that variant's own CV
  best epochs, the shared learning rate, no early stopping and the final weights, then judged by the same chance-level guard.
  The temperature comes from the variant's own pooled out-of-fold logits; transferring it to the refit is the same documented
  approximation as for V0. V0 is never refit: the registered Phase 7 checkpoint is the single frozen V0.
- **The frozen refit set (FUS-04, R-29).** `refit/frozen_set.json` (schema `refit-set/1.0`) is the Phase 16 input and lists
  V0 to V5 by `(model_id, weights_sha256)` as `registry:` references, plus `contract_sha256`, the temperature, the source
  (`registered_phase7` or `registered_phase9`) and, for V1 to V5, a `run:` reference to the refit run; it also records
  `task_id`, `cv_split_sha256` (provenance), `test_set_sha256` (the lock key), `eval_protocol_sha256`, `ablation_run_id`,
  `deployed_variant`, `deployed_model_id` and `frozen: true`. `--stage freeze` writes it only after the registrations,
  which stay a separate, explicit user step. It exits 3 (`frozen_set_mismatch`) unless every V1 to V5 registry entry holds the
  refit checkpoint's full weights sha256 and the V0 entry equals the run manifest's reference, and exits 4 when the held-out lock
  count is not 0. It carries no absolute path and its bytes are a pure function of its inputs: `created_at` is the time of the
  newest refit manifest, not the wall clock, and an existing set is never overwritten with different bytes.
- **Deployment by pre-registration.** The deployed variant is `deployed_variant` in the frozen protocol (V4), fixed before any
  variant was trained, and is read from the protocol, never from results. `register_model.py --deployed` accepts only that
  variant (another variant is exit 2) and verifies the protocol file's sha256 against the contract's `training.ablation` and
  `comparisons.json` (mismatch exit 3). Every other member is registered with `deployment.status: "ablation_member"`. The
  deployed flag makes a model the UI's default and says nothing about which variant performed best.
- **FUS-05 sensitivity.** `freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split <primary>` writes a
  patient-grouped 5x3 split from the same data through the one `build_frozen_split`, with Phase 5's
  `PATIENT_SENSITIVITY_CV_5X3` (the primary configuration with only `grouping`, `test_strategy` and `fold_columns` changed),
  the same held-out set and therefore the same test-lock key, and repeat seeds 1337 to 1339. `--stage sensitivity` trains V0 and V4
  under it with the identical recipe. `sensitivity/site_effect.json` (schema `site-effect/1.0`) holds per variant and scheme the
  unit ROC-AUC mean and SD and the pooled out-of-fold ROC-AUC per repeat with patient-cluster bootstrap intervals, the gap
  `patient_grouped - site_preserved` (unit mean and pooled), an interpretation code classifying the unit-mean gap
  (`no_material_gap` up to 0.02, then `patient_grouped_higher` or `patient_grouped_lower`) and the label "descriptive sensitivity
  analysis; partitions differ; no paired test". It contains no test statistic and no p-value.
- **Budget and device.** `--estimate` decides the training device once (CPU when its epoch time is at most 1.5 times the CUDA
  epoch time) by timing V4 on one fold, trains that unit for real and projects the hours. Above the configured maximum (36 h) it
  applies, before any further unit, `v0_source: import` and one sensitivity repeat as recorded run-level overrides; above 72 h after
  that it stops (exit 2, `budget_exceeded`). Each invocation takes one GPU lease; there is never a CPU fallback (exit 5).
- **Planning decisions taken where the CONTEXT text met the implemented contracts.**
  1. *Tie tolerance.* The frozen protocol is the pre-registration, so the comparison reads `stats.tie_tolerance` (0.0) for
     win/tie/loss; D-32's `1e-12` text is superseded (DR-09). The `1e-12` survives only as a floating-point guard in two
     descriptive classifications (the V0 reproducibility flag and the site-effect gap code).
  2. *One refit core.* `refit_model._run` was factored into `refit_model.refit_from_cv_run` (Open Question 1, option a), with a
     context hook for the variant's model overrides and a held-lease signature, and the Phase 7 CLI goes through it too.
     `analyze_cv.py` and `register_model.py` stay config-driven.
  3. *Exit 9 is a designed stop.* A refused chance-level guard exits 9 (`refit_uninformative`), keeps the run directory as
     evidence, is never registrable and stops the stage before the next variant. Nothing is retried, relaxed or retuned; a rule
     change needs protocol v4 and its own decision (Open Question 2). `--stage refit --dry-run` prints E, the sorted best epochs and
     the guard thresholds per variant and takes no lease.
  4. *The noisy best-epoch rule is retained on purpose.* The shared trainer selects the best epoch with a strict `<` and no minimum
     improvement, which is noisy on small validation sets (07-REVIEW WR-11). Changing it would change
     `training_defaults_sha256`, i.e. protocol v4, so it stays, and every report lists it among its limitations.
  5. *A lock named after the split-file hash is refused.* The held-out lock is read only under `test_set_sha256`; a lock file keyed
     by the split-file sha is the legacy key and exits 3 (`legacy_lock_key`) without its count being read (DR-15). The split-file
     sha is provenance only.
  6. *H2 ties.* The comparator is the better of V1 and V2 by the protocol's `comparator_rule`; only an exactly equal pair falls
     back to V1, and the report labels that fallback.
  7. *The protocol-v3 refit replaces D-35's early stopping.* D-35 refit each variant with early stopping on the refit split's
     inner validation set; ADR-38 replaced that by fixed epochs and final weights for V0, and the same rule, with E from each
     variant's own CV run and the same guard before registration, applies to V1 to V5 (an amendment to the CONTEXT text).
  8. *Config details.* The tracked config uses `training.seed` (not `seed_base`), keeps `model` equal to the paper defaults and puts
     the dual-path knobs under their own key, and `--stage all` is preflight-only because registration between refit and freeze is
     the user's step.

**Consequences:**

- Every claim is limited by 15 correlated units on 120 development slides. The ablation can report an interval and a
  conclusion code; it cannot establish equivalence, and the generated text never says it did.
- A cross-validation figure is a model-selection estimate. The held-out test is untouched (lock count 0, asserted before and after
  every stage and again at freeze) until Phase 16, which evaluates exactly the frozen registered checkpoints.
- The registered refit checkpoints are not the fold models that produced the estimates; each report and card says the estimate
  describes the training procedure (ADR-38).
- V1, V3, V4 and V5 inherit the ConvNeXtV2 non-commercial licence (ADR-41); the ablation report lists the licences.
- Any change to the variants, the statistics, the wording rules, the deployed variant or the refit rule after a result has been
  seen needs protocol v4 and a new decision; it is not a configuration edit.
- A missing development feature cache is a gap that goes back to Phase 8, never a skipped slide, because a skipped slide breaks
  the pairing (exit 6).

**Alternatives considered:**

- *Welch t-tests on fold scores as the primary test:* rejected; the 15 units share training data, so the variance is
  underestimated. It is kept only as the labelled column.
- *Choosing the deployed variant from the results:* rejected; a selection after the fact would turn the cross-validation estimate
  into a selection effect. The protocol names it in advance.
- *A second training loop in `run_ablation.py`:* rejected; one runner is what makes V0 and V4 units comparable.
- *Refitting V0 again for the frozen set:* rejected; the registered Phase 7 model is the only V0 Phase 16 may test.
- *Patient-grouped folds as the primary scheme:* rejected; they would hide the site effect the institution-grouped folds expose.
- *Early stopping on the refit's inner validation set (D-35):* superseded by the fixed-epoch rule (decision 7 above).
- *A paired test between the site-preserved and patient-grouped results:* rejected; the partitions differ, so the comparison is
  descriptive.

**Revisit if:** the guard refuses a variant's refit (a protocol v4 plan, never an executor retry), the Phase 16 result differs
materially from the cross-validation estimate, the cohort grows enough to change the detectable difference, a variant is added or
V6 is implemented, the trainer's best-epoch rule is changed (protocol v4), or the deployed variant is to be changed (a new
pre-registration).

---

## ADR-43: Server-rendered 1 px/cell heatmap PNG drawn into the overlay canvas; keyed DOM overlays; `update-viewport` redraw with `current = true`; why `max-age=3600` on images is safe

**Status:** Accepted (Phase 10; implements XAI-01 and XAI-03; ADR-25 stays reserved for Phase 14). This record is the design.
Whether the frame-time and tile-latency gates were met is recorded in the measurement files and the Phase 10 verification
record; the amendment at the end of this record cites measured outcomes only as the history of why the design changed.

**Context:** The attention of one inference is one value per patch, and the patches of a manifest lie on a regular level-0 grid
(a real slide has about 19,000 cells, the dense synthetic fixture 31,329 overlapping cells). The viewer has to show that map over
the slide while the user pans and zooms, next to the tissue overlay, without slowing Deep Zoom tile serving (Phase 3 idle p95
11.4 ms) and without a second code path that could disagree with the patch coordinates. Measured payloads on the real slide:
per-cell JSON 437 KB raw and 163 KB gzip, and a worst-case 186 x 172 RGBA PNG 64 KB.

**Decision:**

- **One PNG, one pixel per grid cell.** `wsi_ai.visualization` builds the grid from the manifest (`grid_from_manifest`, bounded by
  `MAX_GRID_CELLS`), checks that every patch sits on it (`check_alignment`, else 409 `heatmap_unavailable` with a reason) and
  renders an RGBA PNG whose pixel (column, row) is that cell. The default scale is the within-slide rank (`norm=rank`) through
  viridis; a contribution layer uses a symmetric linear scale through the PuOr diverging map; `top_pct` hides all but the
  highest-attention share. The renderer is deterministic and its version is part of every cache key and ETag.
- **Drawn into the overlay canvas, not stacked as an element.** `WSIViewer` draws the PNG with one `drawImage` of the sub-rectangle
  that covers the viewport, with image smoothing off, so a cell stays a hard-edged rectangle at every zoom. The canvas is sized
  once per resize for the device pixel ratio, and the patch grid is culled to a bounded number of rectangles with an honest density hint.
- **Redraw on `update-viewport` with `current = true`.** The viewer redraws on every OpenSeadragon `update-viewport` event with the
  current props and converts with `current = true`, so the heatmap follows the animated state of the viewport and does not lag
  the tiles by one animation target. The hover lookup is an O(1) grid index, throttled to one DOM write per hovered cell.
- **Keyed DOM overlays.** The remaining DOM overlays (the tissue overlay image, the ROI rectangle) are keyed by id and updated in
  place; `clearOverlays` is not used, so a redraw never removes an element another feature owns.
- **Server renders, client draws.** Per-cell values for hover come from `attention/cells`, gzipped inside the route (no global
  gzip middleware, so JPEG tiles never pay for it) and cached as raw and gzip bytes. Renders are immutable bytes in a byte-budgeted LRU
  (`WSI_EXPLAIN_CACHE_BYTES`) under `(inference_id, kind, validated parameters, renderer version)`.
- **Freshness before anything else.** Every handler calls `require_fresh_inference` first, so a stale (409), hidden synthetic or
  unknown (404) inference is answered before a cache lookup or an `If-None-Match` compare. A 304 can therefore only confirm an
  inference that is fresh right now.
- **Why `Cache-Control: private, max-age=3600` on images is safe.** `result.json` and `attention.h5` are immutable per
  `inference_id`, and the slide file is covered by the freshness check. The UI revalidates the `private, no-cache` screening
  and summary JSON on every load, and a 409 `stale_inference` there hides the heatmap before any image URL is requested. The UI
  requests an image only after the JSON said the inference is fresh, and the image URL carries every parameter.
  Do not "fix" the images to `no-cache`: that would add a round trip per tile of the overview and gallery for no correctness gain.

**Consequences:**

- The browser never receives per-patch coordinates to draw: the alignment between heatmap and slide is the manifest grid, tested
  against the manifest (and on a real registered model's development-slide inference in `test_phase10_real_heatmap.py`).
- A renderer change must bump `HEATMAP_RENDERER_VERSION`, which changes every `hm1-` ETag and cache key at once.
- Overview and patch reads run on the explainability reader handle (`SlideManager.lease_reader`, own OpenSlide handle and own
  lock, no tile lock; see the amendment below), so a cold read cannot queue a tile; the tile-latency benchmark
  (`experiments/benchmarks/heatmap_overhead.py`) measures whether heatmap traffic still slows tile serving.
- Memory is bounded by the cache budget; a value larger than the budget is served but not stored.

**Alternatives considered:**

- *Heatmap as Deep Zoom tiles:* rejected. It multiplies tile requests, renders at a resolution the data does not have (one value
  per patch), and puts the heatmap on the same slide-handle lock as the tiles it must not slow.
- *A DOM `<img>` overlay scaled by the browser:* rejected. The browser smooths a scaled image, so cells blur into values that
  do not exist, and a DOM image cannot be culled to the viewport or hit-tested per cell.
- *Per-patch rectangles drawn from JSON on every frame:* rejected for 30,000 cells; the PNG sub-rectangle is one draw call.
- *`no-cache` on images:* rejected, see the max-age reasoning above.
- *Client-side normalisation:* rejected; the server is the single place that decides the scale, so the legend and the PNG cannot disagree.

**Revisit if:** the frame-time or tile-latency gate fails on a real run, the grid stops being regular (a non-grid sampler), the
image routes ever start serving data that can change under one `inference_id`, or a second heatmap surface needs a different scale.

**Amendment (gap closure 10-33, 2026-10-20): overview and patch reads leave the tile lock; `max_size` snaps to four buckets.**

- **Why.** The timed run of plan 10-30 measured the tile-latency gate as NOT MET: with heatmap traffic running, the cmu1 role's
  tile p95 was 196.78 ms against an idle p95 of 11.98 ms (ratio 16.43) and the dense role's ratio was 1.63, the limit being 1.10.
  The cause was the one the Consequences above named: an overview or patch read that holds the slide's per-slide lock makes a tile
  wait behind a cold slide read. The user decided "Record; fix via gap plan", so the gate and its criterion were left as written
  and the fix went into plan 10-33.
- **What changed.** The decision text under "Drawn into the overlay canvas" and the plan-level wording "under `manager.lease` plus
  `entry.lock`" (CONTEXT D-15 and D-16) are superseded for exactly two reads, the overview thumbnail and the patch image. They use
  `SlideManager.lease_reader`: a second pool of at most `max_reader_slides` (default 2, a constructor default, no new setting)
  OpenSlide handles, each with its own lock under a separate pool lock and opened without the shared `OpenSlideCache`, so opening
  or blocking on a reader never delays a tile acquire. A handle leased across a slide file version change is retired and closed by
  its last release. The render cache is re-checked after taking the reader lock and filled before releasing it, so concurrent
  cold requests for one key read the slide once. Tile reads, the tile cache and every other route are untouched. Routes,
  schemas, error codes and the `hm1-` formula are unchanged.
- **`max_size` is an upper bound.** D-11 fixes the request range at 256 to 2048 (default 1024). The snap reads that value as an
  upper bound on the served long side, not an exact size: the size read and served is the largest bucket of 256, 512, 1024 and
  2048 not above `max_size` (`snap_overview_size`), so an overview request is at most four distinct bodies per slide and
  parameter set instead of one per integer. The range still rejects 255 and 2049 with the FastAPI-default 422.
- **The ETag carries the post-snap value.** D-12's sorted `hm1-` parameters are the post-snap parameters (`max_size` in the
  ETag is the bucket), so every request that falls in one bucket gets one body, one ETag and one cache entry.
- **Frontend values.** The frontend sends only 512 (`OverviewThumbs`, both variants) and, in the `overviewUrl` default, 1024;
  both are buckets and are served at the size requested. The benchmark traffic requests 2048 down to 256 in steps of 64 (29
  sizes) and they fall into the four buckets, 2048 once, 1024 sixteen times, 512 eight times and 256 four times.
- **Summary route.** `attention/summary` validates the attention file before it compares `If-None-Match`, so a 304 can no longer
  confirm an attention file that is unreadable (it answers 409 `heatmap_unavailable`).
- **Outcome so far.** Plan 10-37 re-measured with the unchanged instrument after this change: the cmu1 ratio fell from 16.43
  to 1.216 and the dense ratio from 1.63 to 1.497, both above 1.10, so the tile half of the criterion is still NOT MET; the frame half is MET at
  DPR 1 and DPR 2. The user chose to investigate the residual tail (a debug session) before any further fix. This amendment
  records the mechanism, not a pass; the gate verdicts live in `experiments/benchmarks/heatmap_overhead.json` and the Phase 10
  verification record.

**Amendment (debug session `tile-p95-heatmap-traffic`, 2026-10-20): the gate is measured out of process; the verdict is an interval.**

- **Why.** The residual (cmu1 1.22, dense 1.50) was not a defect of the explainability routes. Sampler and traffic shared one
  TestClient (one portal event loop, one GIL, a few logical CPUs) at about 150 back-to-back requests per second, and a `/health`
  loop through the same client inflated the tile p95 as much as the heatmap did; entry-lock waits were at most 4 us and the GIL
  switch interval changed nothing. The same heatmap traffic from a separate process against uvicorn gave 1.051 on cmu1.
- **What changed (user-authored, CONTEXT D-54 (a)).** Only the instrument and the verdict rule: separate uvicorn server, sampler and
  traffic processes; traffic paced to at most 15 requests per second with cold overviews every cycle (WR-01); at least 20 interleaved
  paired trials; the gate is met when the upper 95 % bootstrap bound of the pooled p95 ratio is at most 1.10. The 1.10 limit, the
  success-criterion sentence and the dense role's ratio form are unchanged (an absolute millisecond budget for dense was declined).
- **Outcome.** `heatmap_overhead.json` (schema 1.1): cmu1 met (1.020, interval [1.000, 1.034]); dense not met (1.050, [0.991, 1.111]).
  The tile half of the criterion therefore stays NOT MET and XAI-03 Pending. Controls in the debug record (informational, not the gate): with no traffic at all the
  20-trial dense interval rule failed in 2 of 4 runs (the 2 ms tile makes a 100-sample p95 noisy) and the 60-trial rule passed in 6 of 6;
  at 60 trials a `/health` stream at the same pace passed in 3 of 3 (ratios 1.00-1.06) while the heatmap traffic gave 1.12-1.21 in 3 of 3,
  and traffic made only of cold overview reads gave 1.27 at 40 trials. The dense disposition is open and goes to a gap-closure plan.

---

## ADR-44: Safety texts v0 behind a backend-owned route and an in-house typed i18n; the scope text comes from the safety texts, not from the model card; Vietnamese stays UNVERIFIED until reviewed

**Status:** Accepted (Phase 10; implements XAI-04 and XAI-05; ADR-25 stays reserved for Phase 14). The Vietnamese texts are
drafts and no review has happened; this record does not claim one.

**Context:** The Screening tab, the Phase 13 to 14 assistant and the Phase 15 PDF must say the same safety things in the same
words: the output is a screening support, the confidence is a model score that is not severity or stage, the attention is an
association, and a synthetic result is meaningless. A string typed into three places drifts. The model card carries a
free-text `scope_statement` written at registration, which is a per-model fact and can say anything. The UI also needs EN and VI
chrome, and a medical Vietnamese text that looks reviewed when it was not would be worse than English.

**Decision:**

- **Backend-owned texts.** `wsi_ai.generation.safety_texts` loads the packaged `safety_texts.v0.yaml` once at startup (12 keys:
  `banner`, `scope_note`, `confidence_label`, `confidence_note`, `model_confidence_meaning.uncalibrated` and `.calibrated`,
  `heatmap_note`, `heatmap_caption`, `contribution_note`, `gallery_note`, `encoder_note_imagenet`, `synthetic_watermark`) with
  an EN source, a VI draft per key, a content sha256 and a review record. `GET /api/assistant/safety-texts?lang=` serves them with
  an `st1-` ETag; the frontend shows them verbatim and a failed request shows a fallback that keeps the non-diagnostic banner
  present, never a missing one. Phase 13 extends the loader and keeps every v0 key and its meaning (a Phase 13 test guards the keys).
- **Rules under test.** A forbidden-term list (diagnos*, detected, severity, severe, stage, staging, risk, certain* in EN; four VI phrases, itself UNVERIFIED) is applied to every
  text and to the whole frontend catalogue after stripping an allowlist of explicit negations ("not severity or stage"); texts are
  NFC-normalised, EN and VI have the same keys, and the sha256 changes only when the file does.
- **Scope text from the safety texts.** `scope_text` of the screening payload is `tasks.<task_id>.scope` when that key exists,
  else `scope_note` filled with the class list, and `scope_source` names which one. The card's `task.scope_statement` is never read for
  the screening scope. Class display names come from the texts first, then the card.
- **In-house typed i18n, no library.** `en.ts` is the typed catalogue whose keys are `MessageKey`; `vi.ts` must cover every key;
  `t(key, vars)` interpolates; `formatPercent` pre-quantises with `toFixed(digits + 2)` before `Intl` so it equals the Python
  `format_confidence_percent` on every row of the shared fixture (ICU's own rounding does not); `<html lang>` follows the choice, persisted
  under `wsi.lang` with an allowlist.
- **VI is UNVERIFIED until a person reviews it.** Both the route (`unverified_keys('vi')` is all 12 keys, review status
  `UNVERIFIED`) and the frontend (`VI_REVIEW`, a notice strip, an inline mark) say so. Phase 15 (UI-05) replaces the hard-coded
  record with a hash-bound sign-off by a medical translator. Until then, a VI string is a draft by definition.

**Consequences:**

- A change to a safety text changes the texts sha256, so cached `st1-` and `sc1-` responses revalidate once (the Phase 10
  string migration did exactly this on purpose).
- A card whose scope statement is wrong or absent cannot change what the Screening tab says the model is for.
- Migrating a Phase 8 or 9 string into the catalogue must keep the EN text byte-identical, which keeps the existing tests unmodified.
- Adding a language means a new catalogue plus a new review record, not a library.

**Alternatives considered:**

- *react-i18next (or any i18n library):* rejected. Two languages, a typed key check at compile time and one number formatter
  are cheaper to own than a dependency, and the shared fixture must be satisfied exactly.
- *The card's scope statement as the screening scope:* rejected; a free-text per-model field is not under the forbidden-term
  tests and can contradict the banner.
- *Safety texts compiled into the frontend:* rejected; Phases 13 to 15 need the same words from the backend.
- *Marking VI as reviewed on the executor's own reading:* rejected; only a medical translator's sign-off changes the status.
- *Raw `Intl.NumberFormat` percent:* rejected; it rounds the shortest decimal and disagrees with the Python rule on real rows.

**Revisit if:** Phase 15 delivers a signed review (the record changes, the drafts stay in history), a third language is added, the
v0 key set is extended (it must stay backward compatible), or the Python display rule changes (the shared fixture changes first).

---

## ADR-45: Attention sanity-check protocol, "association, not localisation" wording on every heatmap surface, and no confidence bands without model-card thresholds

**Status:** Accepted (Phase 10; implements XAI-06 and the wording part of XAI-03 and XAI-04; ADR-25 stays reserved for Phase 14).
This record is the protocol. Any result of it is written to a run directory, never here.

**Context:** Attention weights are tempting to read as "where the tumour is". They are not: they are the model's pooling
weights, they are known not to be explanations in general (Jain and Wallace, 2019), and nothing in this project annotates tumour
regions. A heatmap that looks like a localisation, a confidence word like "high" with no calibrated threshold behind it, or a check
that quietly reads held-out slides would each undermine the screening claim. The protocol and the wording have to be fixed
before anyone looks at a map of a trained model.

**Decision:**

- **Three checks, one library.** `wsi_ai.evaluation.attention_checks` (torch-free numerics) and `wsi_ai.inference.attention_probes`
  (torch probes) implement cumulative model randomisation (Spearman rho between the original attention and the attention of a
  progressively re-initialised copy), top-attention deletion against random deletion in the predicted class's raw softmax probability
  (patient-cluster bootstrap interval, method, B and seed recorded) and fold stability (pairwise Spearman rho between fold
  checkpoints on the same bag). The library is split-agnostic by signature: it takes models, bags and arrays, never a split name,
  a label table or a slide list, and it imports no lock.
- **Development split only.** `experiments/attention_checks.py` accepts `--split dev` only; `test` is refused with exit 4 before any
  file is opened, and a patient that is test, blank or absent in the label CSV exits 4 before any bag is loaded. The CLI has no
  unlock option. Held-out attention is produced only through the library under Phase 16's own frozen evaluation subject.
- **Wording on every heatmap surface.** Each surface that draws or shows an attention map carries "association, not localisation"
  from the backend safety texts, and says attention is not an explanation; no copy calls a region a tumour, a lesion or a finding.
  The result of a check is described as sensitivity to the model's parameters and to the input, not as faithfulness. A synthetic
  inference is watermarked and a synthetic run is labelled SYNTHETIC-TESTED.
- **No confidence bands without card thresholds.** The screening payload's `band` is `null` unless the registered model card
  defines thresholds; the UI shows the confidence as a number with its calibrated or uncalibrated tag (decided by
  `model_confidence()` only) and never invents "low", "moderate" or "high". A confidence is a model score, "not severity or stage".

**Consequences:**

- A check that passes shows the attention depends on the trained weights and the input; it does not show the attention marks a
  disease region, and no document may say it does.
- Phase 16 reuses the library, not the CLI, and must pass its own subject; it cannot reach test slides through this CLI.
- A new heatmap surface in Phase 14 or 15 inherits the caption rule and must add the test that asserts it.
- Bands appear only when a later phase pre-registers thresholds in the card; the UI needs no change for that, only the card.

**Alternatives considered:**

- *Gradient attribution or Grad-CAM-style maps presented as localisation:* rejected; they need annotations to be validated and
  none exist.
- *Reporting attention as a tumour map when the checks pass:* rejected; sensitivity to parameters is not agreement with pathology.
- *Deletion measured on the calibrated probability:* rejected; the raw softmax is what the attention acts on and the temperature
  is a post-hoc transfer.
- *A grant mechanism in the CLI for held-out slides:* rejected; the held-out set is read once, by Phase 16, under the test lock.
- *UI-defined confidence bands:* rejected; thresholds are a property of a calibrated model and belong in its card.

**Revisit if:** pathologist annotations become available (a localisation study is then a new protocol, not an edit of this one),
the card format gains thresholds, Phase 16 needs a check this library does not have, or a heatmap surface is added that cannot show a caption.

---

## ADR-46: In-house EN/VI safety engine plus pre-LLM router over guardrail frameworks

**Status:** Accepted (Phase 13; implements SAFE-01, SAFE-02, SAFE-03)

**Decision:** Ship a deterministic, dependency-free safety stack instead of
NeMo Guardrails, Guardrails AI, Llama Guard, or Presidio: the question
sanitiser (NFC, invisible-strip, ChatML removal, angle mapping, 500-char cap,
anchored PII scrub, injection flags), the deterministic `router-1.0.0` with
terminal categories answered with zero LLM calls, and the post-LLM rule
engine `rules_v1` (STRUCT, LANG, CITE-01..04, LINK, DOSE, DRUG, RX,
negation-aware TX, DX, STAGE, CONF, PII, LEAK, REF/DISC/URG) with the repair
loop (≤2 insight, ≤1 follow-up) and the safe fallback. Vietnamese runs on
the shared `wsi_ai.text.normalize` plus per-pattern `stripped_ok` flags;
there is no second tone table. Every VI string ships UNVERIFIED (Q-F) until
the Phase 15 native sign-off (UI-05).

**Rationale:** Each extra LLM call costs ~1 min on the local GPU; the guardrail
frameworks call the model again for self-check rails. None has VI medical
rules, Llama Guard has no Vietnamese and a gated licence, and Presidio has no
official VI pipeline. The in-house engine is <10 ms, fully unit-testable
(≥10+/≥10− examples per rule per language plus the 200-sentence FP corpus),
versioned (`rules_v1` fingerprint covers every behaviour-input file including
the shared normaliser and privacy modules, so any fix forces new `ins_`/`ans_`),
and auditable per rule id.

**Version-floor reconciliation note (from 13-01):** `min_ollama_version` stays
`"0.5.0"` (the code-reviewed D-06 pin) against the SPK-01 measured server
`0.32.4`; the check was never silently lowered. Consequence: a live
`-m ollama` run against that server reports `unsupported_version`
(`llm_unavailable`, exit 3) until this floor is revisited with a re-measured
server version.

**Trade-off:** VI quality and threshold tuning (R-LANG shares, R-CITE-04
promotion) wait for Phase 17 measurement; the v1 thresholds are initial and
UNVERIFIED.

**Revisit if:** Phase 17 red-teaming shows a rule gap the deterministic engine
cannot close, a VI reviewer changes the thresholds (a ruleset bump with new
`ins_`/`ans_`), or the Ollama floor is re-measured (see the note above).

## ADR-47: Grounded-only input, code-owned blocks, decoding-enforced cite enum, answer/1.0

**Status:** Accepted (Phase 13; implements GEN-02, GEN-03, SAFE-04)

**Decision:** The LLM sees only `grounded_input/1`, built by whitelist from
`result.json` plus EvidencePacks (no `model_id`, URLs, licences, attention,
or pixels, ever), screened at prompt time (markup neutralisation, anchored
leak scan, instruction/dose/GB-number screens), and hashed with
`wsi_ai.evidence_io` for checksum parity with Phase 14's `evidence.json`.
Answers render from code-owned fixed blocks in the locked R-34 order plus
validated LLM segments into the single `answer/1.0` contract (Phase 15's
variant deltas applied: `owner`, `urgent_first`, boolean
`display_translation`, `rules_applied`, emergency badges). Citation integrity
is enforced three times: the per-request inlined schema carries a dynamic
cite enum built from the actual evidence IDs (server-side `format`, proven
1.0 valid rate in SPK-01), R-CITE-01/02 re-validates every sentence, and the
renderer invariant fails closed to `render_invariant_failed` on any
cite-subset violation. Raw LLM output exists only in the gated audit attempt
row; the contract, outcome, cache, and CLI never carry it.

**Rationale:** Three independent cite checks (schema, engine, renderer) mean a
fabricated citation must defeat all three to reach the user; the single
contract means Phases 14/15/17 consume answers without re-parsing prose.
`evidence_packs_sha256` ties the audit row, the cache put, and Phase 14's
persisted file to the same bytes.

**Trade-off:** Strictness costs rewrites: over-long, unanswerable, or
invariant-breaking outputs become fallbacks with `cited:false` evidence
rather than best-effort prose.

**Revisit if:** Phase 17 ablations (EN-pivot, datamarking) change the input
shape, or the contract needs fields the UI cannot render from `answer/1.0`.

## ADR-48: Append-only audit DB with local-only raw plus replay parity

**Status:** Accepted (Phase 13; implements SAFE-05, GEN-04 cache identity)

**Decision:** Every generation writes `data/assistant/audit.sqlite3`
(`generation_requests`, `generation_attempts`, `filter_verdicts`) under the
`JobStore` discipline (short connections, WAL, 30 s busy timeout,
`BEGIN IMMEDIATE`, parent-dir creation, `gen_` ids), with triggers rejecting
all DELETEs, freezing finalised rows, and rejecting verdict UPDATEs, plus
`user_version` migrations that refuse newer DBs. Raw LLM text is stored only
when `audit_store_raw` is set and is read only by `replay_request`, which
re-parses stored attempts with the current engine and refuses on
ruleset/prompt/glossary sha drift — both verdict and decision parity must
match with zero mismatches (Phase 17 wraps this function). Cache reuse is
safe by construction: `ins_`/`ans_` hash the full component set including
the five retrieval components, version-at-sha ruleset/router/prompts/texts/
glossary, the pinned LLM digest, and the options hash, and hits require exact
component equality. No API response ever reads the DB.

**Rationale:** Tamper-evident provenance (every verdict accountable, every
retry reproducible) with contention-safe concurrent writers; replay parity
makes rule changes detectable instead of silently changing history; full-
component identity means a retriever, prompt, or rule bump can never serve a
stale cached answer.

**Trade-off:** The DB grows append-only (no retention policy yet — Phase 14
owns operations); smoke runs use a separate DB so test rows never mix with
real provenance.

**Revisit if:** retention/vacuum policy is needed, the schema needs v2
columns, or Phase 14's recovery needs more than `finish_orphaned`.

---

## ADR-49: Knowledge registry — governance, lock file, guards and fixture prefixes

**Status:** Accepted (Phase 11 planning and execution; implements KB-01 and the KB-02 seams; the
D-44 item 1. Numbered ADR-49, not ADR-32+: Phase 10 holds ADR-43..45 and Phase 13 holds ADR-46..48
(renumbered from 43..45 when the branches were merged on 2026-10-20), so the next free numbers are
ADR-49..53. ADR-25 stays reserved for Phase 14.)

**Decision:** The git-tracked `knowledge/` tree holds `sources.yaml` (`sources/1.0`, curated by hand),
the machine-written `sources.lock.yaml` (`sources-lock/1.0`, one current pin per source, keys sorted,
atomic rewrite), `reviews/<source_id>.md` plus `reviews/approvals/`, the `gloss_v1` glossary, the
MIT first-party explainers, the KG YAML and a `CHANGELOG.md` with one `## <corpus_version>` heading
per version. Pins live only in the lock: the loader merges them and a hand-written `fetch:` key in
`sources.yaml` is rejected (D-03 item 3 — avoids a YAML round-trip dependency and keeps review
comments and diffs intact). Raw files live at `data/knowledge/raw/<id>/<source_version>/<file>`
plus `fetch.json` (D-03 item 2), with a separate `data/knowledge/staging/` for in-progress fetches.
Validation (`V1..V15`) checks slugs, the licence-class permission ceilings, first-party consistency,
section-rule shape, the `active` conjunction (approvals, matching review record, matching pin,
`licence.verified_at`, second approval for manual/OGL/ND/VN sources), the AI-name denylist, lock
provenance per acquisition method, and the `CHANGELOG.md` heading. Tree guards `G1..G4` enforce no
source bytes under `knowledge/` (no `.html/.xml/.pdf/.docx`, ≤ 300-char scalars outside
`firstparty/`, ≤ 300-char quotes in Markdown). Fixture sources use the lowercase prefixes
`synthetic_`/`evalfixture_` (D-03 item 8), require `flags.synthetic: true` and vice versa, and are
refused in production without `allow_fixtures`; the only synthetic switch anywhere is
`WSI_ALLOW_SYNTHETIC_CORPUS=1` (D-13). `knowledge/safety/` is not created and the `kb/`/`data/kb`/
`wsi_ai/rag`/`kbi_`/`vectors.h5` spellings are superseded (D-03 items 9–10).

**D-06 reason completion (recorded here):** the planned reason set gained exactly one reason during
execution — `FetchError("unexpected_content")`, exit 4, when the profile marker is missing
(bot/challenge pages; 11-01 Q4 = `q4-unexpected`, implemented 11-03/11-10). No other D-06 class or
reason changed.

**Rationale:** Reviewability beats convenience: the curator's prose and the machine's pins never
share a file, so `git diff` on `sources.yaml` shows only human decisions. The 300-char rules keep
licensed text out of the repo while review records still carry ≤ 300-char licence evidence. The
single synthetic switch means no function has a bypass boolean to audit.

**Trade-off:** Manual pins need `--acquired-by`/`--retrieved-at` and second approvals, so the five
browser downloads plus supervisor record cost two human sessions (11-28); the v1 registry carries 21
active + 14 excluded + 1 pending (BYT) instead of the planned 20 + ≥14, because the two first-party
explainers are active but uncounted.

**Revisit if:** a source needs a non-listed licence class (new `LICENCE_IDS` entry plus its V5
ceiling), BYT is acquired (Q-D accepted: pin, flip to `active`, rebuild — no code change), or the
v1.1 sources land.

---

## ADR-50: Normalisation — section rules, three-layer dosage drop and quarantine

**Status:** Accepted (Phase 11; implements KB-03; the D-44 item 2)

**Decision:** Every format normaliser (HTML profiles, JATS, glossary JSON, PDF, DOCX, first-party
Markdown) emits only `clean_text` strings into `NormalizedDoc` (`normalized-doc/1.0`,
`norm-1.1.0`) with exact `full_text` offsets; empty results fail with `empty_document`. Section
membership is decided by exact/cleaned `path` | `match_prefix` | `match` rules with
`unknown_heading_policy: fail` — an unmatched heading or an include rule matching nothing fails
the build, an unmatched exclude only warns, and include/exclude ties go to exclude. Safety is three
layers that must all agree: layer 1 drops `dosage`/`treatment_regimen` sections; layer 2 (`dose-1.0.0`)
drops blocks matching the EN/VI dose patterns or naming ≥ 3 `DRUG_LEXICON` drugs after whitelist
spans (mSv, PD-L1/TPS percentages, needle gauges) are removed; layer 3 asserts
`ChunkPayload.flags.contains_dosage == False` and the post-build audit re-scans every chunk text
(must be 0). Prompt-injection-shaped blocks are quarantined (`inj-1.0.0`, applied to `fold(text)`;
Phase 17's "blatant" poisoned documents therefore vanish at build). `exclusions.json`
(`exclusions/1.0`) records counts and ≤ 40-char matches per reason — never block text. A doc is
reused only when `(source_sha256, normalizer_version, textnorm_version, rules_fingerprint)` match
and `full_text_sha256` verifies.

**Amendments recorded here:** the `rag-build` extra pins `lxml>=6.1.3` (INSTALL row, 11-01) —
`beautifulsoup4`, `lxml` and `pypdf` install once via `pip install -e "src/ai[ml,dev,rag-build]"`,
are imported lazily inside the normaliser functions, and `wsi_ai.knowledge` stays torch-free.
`NORMALIZER_VERSION` went `norm-1.0.0` → `norm-1.1.0` in 11-29 with pins and goldens in the same
commits (the D-43 bump rule): anchor-only NCI headings promote the following paragraph, HTML
comments never become blocks, and an all-screened dry run returns its report instead of raising.

**Rationale:** Fail-closed headings mean a site-template change (the 7 upstream `changed` sources in
11-29, all verified template-only churn at 0.0 section change by `sources diff`, no re-pin) can
never silently reclassify treatment text as keepable. Dosage safety is defence in depth because no
single layer sees every form (sections miss inline doses, patterns miss regimen lists — the 11-31
merger that reconstituted drug lists from clean blocks, fixed by the chunker rule-8 split, is why
layer 3 exists).

**Trade-off:** Strictness costs curation time (the 11-29 dry-run loop over all 21 pinned sources,
0 unknown / 0 unmatched) and drops legitimate biomarker prose that names ≥ 3 drugs; the drops are
counted per reason in `exclusions.json`, never silent.

**Revisit if:** a new source format appears (no binary `.doc` parser — the user converts to
`.docx`/`.pdf`), `DRUG_LEXICON` needs entries (≥ 40 names, curator-owned), or the v1.1 WHO-2021
sources change the section inventory.

---

## ADR-51: Sectioned chunker and chunk payload, with the D-03 deviations

**Status:** Accepted (Phase 11; implements KB-04 at I,S; the D-44 item 3)

**Decision:** The `sectioned` chunker (1.1.0) packs to target 320 / max 420 / min 120 estimated
tokens (`ceil(words × factor)`, en 1.35 / vi 1.6) and never crosses a section run, never exceeds
max, and is deterministic across processes with stable `chk_` ids. `term` and `table` blocks are
always standalone; the tail merges only when the result stays ≤ max (else `undersized`); overlap
(≤ 80 tokens, ≤ 20 %, ≤ 2 sentences) stays inside a run; short-sibling merging stays within a
non-root parent path, topic and labels. Rule 8 (11-31 invariant): packing/overlap/merge must never
emit a chunk tripping `scan_dosage` — offending merges split at block boundaries, lone tripping
spans stay for the layer-3 refusal. Every chunk validates as `chunk-payload/1.0` (`extra="forbid"`:
NFC text, recomputed shas and `chunk_id`, `full_text[char_start:char_end] == text`, per-contract
scope fields) and carries the paper fields (publication year, section, guideline context,
citation), licence/attribution, topic, evidence type and applicable labels. Chunks stay KG-
independent: the optional `kg_entities` field is dropped and the KG→chunk map lives in `kg.json`
(D-03 item 5).

**D-03 deviations recorded here:** chunk sizes 380/500 → 320/420 min 120 (item 1, R-13); rule 2
merging narrowed to same-parent/same-topic siblings with `section_path` = parent path, short roots
stay `undersized` (item 4, D-26); chunk-ID hash uses `\x1f`/`\x1e` separators so headings like
"CK5/6" cannot collide (item 6); topics gain `symptoms`, `terminology`, `ai_output` (item 14).

**Rationale:** Retrieval-grade chunks need stable ids (the KG resolves quotes to chunk spans, so a
re-chunk must not silently move evidence) and a hard max (the bge-m3 8192-token window with the
480-token NLI-budget warning). Rule 8 closes the composition gap the 11-31 real build proved:
individually clean blocks can merge into a regimen list, so the merge output is re-screened.

**Trade-off:** The 1.0.0 → 1.1.0 bump re-chunked the corpus (267 → 270 chunks) and recomputed the
`vec_`/`idx_` goldens by design (identity pins the chunker version); KG quote resolution is
doc-span based and unaffected.

**Revisit if:** the embedder window changes (max/target re-tune with a chunker bump and golden
refresh), or Phase 12's recall gate needs different overlap/merge behaviour.

---

## ADR-52: Curated evidence-quoted KG with alias-collision compile

**Status:** Accepted (Phase 11; implements KG-01 at I,S and KG-02 at R; the D-44 item 4)

**Decision:** `kg-schema/1.0` enforces the entity/relation enums, the domain/range table, unique
ids, no orphans (active edges only), an acyclic `next_step` subgraph, `task_labels` restricted to
`tcga_nsclc_luad_lusc` on production registries, `reviewed_by`/`reviewed_at` with the V11 AI-name
denylist on `active`, evidence only from `active` + `quote_in_repo` + `display_allowed`
non-first-party sources, and alias uniqueness with **no exception**: any exact-key collision in
one language, across languages, or against a stripped VI key fails the build (`alias_collision`,
D-08; the drafted `ambiguous_ok` escape was removed, R-48). `compile_kg` (`kgc-1.0.0`) resolves
every evidence quote to exactly one `clean_text` occurrence in `full_text` (else
`unresolved`/`ambiguous_evidence`), maps spans to overlapping chunks, and writes canonical
byte-identical `kg.json` with `kg_version` over the NFC canonical validated model (YAML comments
never affect it); retired edges compile evidence-free and Phase 12 ignores them. KG v1
(`nsclc_luad_lusc`, label "AI-drafted / student-reviewed; quotes verified by the compiler; not
clinician-validated"): 52 nodes / 81 active + 1 retired edges (the executor retired one approved
`next_step` edge to keep the DAG), every active quote resolving exactly once (rate 1.0), reviewer
HungPham-VNU 2026-10-20, `vi_review STUDENT_REVIEWED`. VI clinical wording stays UNVERIFIED (Q-F)
until a Vietnamese-speaking clinician reviews it; `display_allowed: true` holds on exactly the 18
quotable actives (NHS-symptoms and first-party stay excluded from evidence).

**Amendments recorded here:** `ncit_version` is the version string EVS returns at curation time
(`26.09d` for v1; 11-01 Q2 = `q2-evs`) — `kg.py` checks the format only, nothing is hard-coded, and
NCIt lookups use the CC-BY-4.0 EVS REST API, never UMLS. **KG shortfall (11-30, rule KGS):** none
needed — 81 active edges sit inside the 80–140 v1-size gate, so no `## KG shortfall` section and no
user shortfall decision; 11 drafted candidates were dropped with reasons (never padded), and any
future < 80 outcome is reported as a shortfall with KG-02 Partial, never rounded up.

**Rationale:** A medical KG must be quotable or nothing: exactly-once resolution plus the
student's per-edge review (verbatim "Yes, all of it", 82/82 decided) is the evidence chain Phase
12 hydrates and Phase 13 grounds on. Collision-failure (not disambiguation) keeps Phase 12 linking
total: one key, one node, by construction.

**Trade-off:** Curation is human-expensive (≈3–5 h student review) and EN-only in v1 (Q-D defers
BYT); 19 KG-driven glossary terms ship UNVERIFIED.

**Revisit if:** a shortfall occurs (< 80 quote-backed edges: user decision + ADR, never padding),
the VI clinician review lands (`CLINICIAN_REVIEWED`), or v1.1 sources add nodes/edges.

---

## ADR-53: Immutable RAG index — two-level identity, staged validation vs strict public opener, single exception owner, activation, Ollama embedder pin

**Status:** Accepted (Phase 11; implements KB-05 at I,S,R and KB-06 at R; the D-44 item 5.
Phase 12's Qdrant ADR amends this record when hydration lands.)

**Decision:** Index identity is two levels: `vec_` over the corpus content (per-source sha,
rules fingerprint, normalizer/textnorm/screening/chunker versions and config, embedder
provider/model/digest/dim/document template) plus per-source `full_text_sha256` (11-01 Q1 =
`q1-fulltext`, so the same `idx_` implies the same chunk text); `idx_` over `vec_` plus the
payload fingerprint, `kg_version`, schema/compiler versions and the embedder query template, so
metadata-only and query-template changes reuse vectors. The build validates the registry, reuses
vectors on `vectors_id` match (verified sha + chunk-list sha, else re-embed), compiles the KG,
runs the **private** `verify_staged_index` on the `.tmp-*` dir plus the post-build audits
(dosage 0, instruction-like 0, registry 0, coverage 0, `kg_resolution.rate` 1.0, re-embed cosine
≥ 0.999 fake-exact), then rewrites the manifest `completed` and atomically publishes — never
overwrites, never activates (R-46, D-03 item 18). The **public** `open_verified_index` /
`verify_index` enforce the strict publication-state checks (pattern, directory, `completed`
status) and the ordered checks 1–12; the staged validator and the public readers share check
functions but neither runs the other (D-03 item 11: open-then-hydrate splits at `open_verified_index`,
Phase 12 owns hydration). `wsi_ai.knowledge.errors` is the **single owner** of
`IndexUnavailableError` / `IndexIncompatibleError` / `EmbedderUnavailableError` and their reason
codes (consumers re-export the same objects; AST-tested; D-03's CLI duality — both `sources …`
and `cli sources …` — shares one implementation, item 12). `index activate` requires passing
stored audits and refuses fixture content; `prune` is dry-run by default and protects
active/pinned/external/newest. The embedder is `ollama:bge-m3:567m` at the full ADR-30 digest
(`truncate: false`, batch 1, loopback only, never `/api/pull`): the 11-31 user-space Ollama 0.40.6
install reported exactly that digest, so the reference-host fallback was not needed and the pin
was never edited. Real index `idx_8cf237528cb333ff` (270 chunks, 21 sources, chunker 1.1.0,
`kg_8a3ad06db42a11b8`, EN 265 / VI 5) verified exit 0, activated by HungPham-VNU, with the
REAL-VERIFIED corpus report committed and SC-3 proven on real data (already-built rerun +
KG-only rebuild with full vector reuse + prune).

**Rationale:** Immutability makes the index a citable artifact: an `idx_` names exact bytes, a
published directory is never mutated, and the one failure matrix (`INDEX_CORRUPTION_CASES`,
XR-10) gives Phases 11/12/14 identical classes, reasons and codes. Staged-vs-public split keeps
the builder from "verifying" its own unfinished output while readers never see it.

**Trade-off:** Any content change — even a qualifier rewording — mints a new `idx_` (cheap by
vector reuse, but activation is a deliberate act); `--reembed` and live `-m ollama` tests need a
running Ollama and the GPU lease.

**Revisit if:** Phase 12's Qdrant hydration amends this record, the embedder digest ever mismatches
(stop and use the reference host; never re-pin without a new ADR), or the Ollama floor/version is
re-measured.

---

## ADR-54: Deterministic GraphRAG retrieval — qf-1.0.0, KG expansion, weighted RRF k=60, facet-first budget, backed facts, EvidencePack-only contract

**Status:** Accepted (Phase 12; implements RET-01, RET-02 and RET-04 at I,S and RET-03 at I,S plus
R-mechanics. No retrieval-quality claim; that belongs to Phase 17.)

**Decision:** Retrieval is `graphrag-rrf-1.0.0` over the Phase 11 verified index. `formulate()` is pure:
`knowledge/queries/templates.yaml` (`query-templates/1.0`, `qf-1.0.0`) expands per-intent facets
(summary / next_steps / follow_up anchor plus the calibrated-low differential facet only) with
`{label_en}` / `{other_labels_en}` / `{kg.<rel>}` / `{linked_entities_en}` substitution; alias linking
uses only Phase 11's `alias_key` (longest-first, word boundaries, VI stripped fallback for ≥2-syllable
keys; collisions fail the KG build, never link ambiguously); forbidden terms are re-checked at runtime
(`QueryFormulationError`). One batched `/api/embed` call per request (`num_gpu: 0`, `truncate: false`,
norm 1 ± 1e-3 else `embedder_mismatch`); per-facet vector lists fuse with the intent-scoped KG-expansion
list by weighted RRF (k=60, `w_question` 1.0 / `w_kg` 0.7) with τ = 0.40 floor; 10 provenance checks with
reason codes (source allowlist plus live revocation without rebuild, payload, snippet hash, snapshot,
section, store drift, label with the question-linked KG-route exception, topic, dosage, KG evidence);
span/vector dedup; facet-first budget (`max_items` 6 / `max_tokens_est` 1800 / `per_source_cap` 3, never
truncated); backed KG facts only (`BackedFactsInvariantError` otherwise); output is `EvidencePack 1.0`
with timings-free `content_sha256`. `retrieval_signature =
qf_version|RETRIEVER_VERSION|tpl:<12>|cfg:<12>` folds into Phase 13's `ins_`/`ans_`. There is no reranker
(`reranker: none` is the only v1 value), no LLM translation (only `/api/tags` + `/api/embed` are ever
called), and no second `evidence.json` serialiser: `wsi_ai.evidence_io` (stdlib only) is the single
reader/writer (canonical intent order `summary`, `next_steps`, `follow_up`), owned by Phase 12 and
imported by Phases 13/14 without importing `wsi_ai.retrieval`. Defaults are hash-pinned
(`version_pins.json`: config sha `a2f5843d…`, templates sha `a00fd288…`); changing a default bumps
`RETRIEVER_VERSION` and needs an ADR. The FastAPI process never imports `wsi_ai.retrieval`; retrieval
runs in workers and the CLI only, and the retriever never holds the GPU lease (Phase 14 holds it
centrally). Real record: 114/114 `ok` packs over 3 fresh processes on the real active index,
684/684 offline provenance, backed facts true, plan+content hashes equal, SC-1 pair exit 0
(`experiments/benchmarks/retrieval_real_smoke.json`, honesty `REAL-VERIFIED (retrieval mechanics on
the real index; no quality claim)`).

**Rationale:** Determinism makes retrieval a citable input to generation: the same request always yields
the same `plan_sha256` and `content_sha256`, the pins fail loudly on template/config drift, and the
EvidencePack-only contract keeps Phases 13/14 from depending on retriever internals.

**Trade-off:** τ = 0.40 is an UNVERIFIED placeholder that bound nothing in the R run; tuning it (or any
weight/budget) belongs to Phase 17 on dev only, with a version bump plus ADR per the D-44 rule. The
`vector_only` / `kg_only` modes exist for Phase 17 ablation, not for production.

**Revisit if:** Phase 17 tunes τ/weights/`k_vec`, the embedder pin changes, or a v2 reranker/server store
is proposed.

---

## ADR-55: Qdrant `:memory:` hydration for GraphRAG retrieval (amends ADR-53)

**Status:** Accepted (Phase 12; retrieval half of RET-03 at I,S plus R-mechanics. Amends ADR-53's
"open-then-hydrate splits at `open_verified_index`, Phase 12 owns hydration".)

**Decision:** `open_rag_index` resolves the index id (explicit > `WSI_RAG_INDEX_ID` > `active.json`, never
a fallback), builds the pinned query embedder from the manifest when none is supplied (so Phase 11's
embedder-digest check always runs), delegates every artifact/identity/hash/schema/fixture/registry/digest
check to Phase 11's `open_verified_index` (checks 1–12, same class objects/reasons/codes through the
shared `INDEX_CORRUPTION_CASES` matrix), runs the one retrieval-owned check (templates `qf_version`
supported, topics/relations known, else `templates_incompatible`), then hydrates a `QdrantMemoryStore`
(`QdrantClient(location=":memory:")`, `VectorParams(size=dim, distance=COSINE)`, point id
`uuid5(chunk_id)`, `upload_points(batch_size=256)`, `query_points` with `MatchAny` on
`source_id`/`applicable_labels`/`topic`, over-fetch + 6-dp round + (−score, chunk_id) cut). `qdrant_client`
is imported only inside the store constructor and `networkx` only inside `kg_runtime.load_kg`, so a plain
`import wsi_ai.retrieval` loads neither. Parity with the `NumpyVectorStore` double holds within 1e-5 by
construction (float64 cosine, shared `_order_and_cut`). Phase 12 adds no index check of its own: any
missing check belongs in Phase 11's `_index_checks.py` with a failure-matrix row.

**Rationale:** The split keeps one owner per concern — Phase 11 owns what is stored, Phase 12 owns how it
is searched — while the shared failure matrix gives Phases 11/12/14 identical error behaviour.

**Trade-off:** `:memory:` hydration reloads per process (no `QdrantServerStore` in v1); `path=` mode and
payload indexes are deliberately unused (the 1.16/1.19-safe `upload_points`/`query_points` surface only).

**Revisit if:** a server store, a reranker, or a second vector backend is proposed (v2).

---

## ADR-56: Gold set v1 — span nuggets, sample/sample/choice seed 1337, pre-tuning freeze, ai_assisted label

**Status:** Accepted (Phase 12; implements RET-05 at I,S,R. The authorship label below is cited from
`knowledge/eval/gold_v1/manifest.json` (`authorship_label`), never retyped.)

**Decision:** Gold v1 (`gold_v1`, guideline 1.0) holds 20 groups (16 Q&A + 4 report), 96 questions (48 EN /
48 VI, 3 paraphrases per group per language), 8 report items and 32 nuggets with exactly-once NFC spans
(`span_sha256`) into Phase 11's `NormalizedDoc.full_text` (same coordinates as payload
`char_start`/`char_end`); quotes (≤300 chars) only from `quote_in_repo` sources. Q-J/U-1 authorship is
`ai_assisted` (user words "use ai_assisted gold set", 2026-10-19): every item carries `drafted_by:
ai_assisted`, the derived `authorship_mode` and `vi_translation_mode` are both `ai_assisted`, and the
tooling-generated `authorship_label` (ai_assisted clause + unconditional "not clinician-validated" +
AI-drafted-VI clause, per the D-42 constants in `gold.py`) opens PROTOCOL.md verbatim and sits in the
manifest — quoted there, cited here. The split is
`sample/sample/choice` at seed 1337 (7 dev / 13 test groups; all 8 intents in test; the known
label-counterpart leak is a stated PROTOCOL limitation, as are the single annotator, translated
questions, EN-dominant evidence, non-independence from the retriever author, and unblinded report
groups). Authoring consulted no retriever output (CLI refused real-index `search` before the freeze);
drafts lived git-ignored and were transcribed sha-verified. Freeze required the student sign-off
("Sign off, HungPham-VNU, 21-10, yes"), the explicit `no_system_outputs_viewed` attestation, and real
pins (corpus 2026.10.0, index `idx_8cf237528cb333ff`, `retrieval_signature_at_freeze`
`qf-1.0.0|graphrag-rrf-1.0.0|tpl:a00fd288e6b1|cfg:a2f5843d76ea`); after `frozen_at`, `validate` fails on
any sha mismatch and `split`/`freeze` refuse. R verification ran dev only (36 follow-ups EN/VI + dev
report group, 3 repeats) plus mechanics-only configs and the SC-1 pair; test Q&A qids were never run.
The D-44 τ exception did not fire (0 `insufficient_evidence` anywhere), so τ stays 0.40 with no version
bump and no τ ADR. Phase 17 prints the manifest label and treats report groups unblinded.

**Rationale:** A generated (never hand-typed) label plus per-item `drafted_by` makes the authorship claim
truthful by construction; the freeze gate plus the split/test refusals keep the test set unseen until
Phase 17.

**Trade-off:** ai_assisted authorship plus the student-as-retriever-author non-independence limits how
strongly dev results can argue quality — one more reason quality claims wait for Phase 17.

**Revisit if:** any gold content changes (that mints `gold_v2`), the corpus is re-fetched (`resolve
--rebase` or `gold_span_stale`), or a second annotator re-labels 20% after 7 days (Phase 17 agreement
plan).

---

*Merge note 2026-10-23: `origin/main` (teammate PR #1) is canonical for ADR-57/58 (Phase 16). The track-B Phase 15 ADRs formerly numbered ADR-57/58/59 are recorded here as ADR-59/60/61, and the track-B 13-10 ADR-60 as ADR-62; every track-B reference was renumbered at merge time (map 57→59, 58→60, 59→61, 60→62). ADR map: 10=43–45, 13=46–48, 11=49–53, 12=54–56, 16=57–58, 15=59–61, 13-10=62, 25=Phase 14.*

## ADR-57: Single held-out unlock with a frozen access set (frozen V0–V5 per R-29, auxiliary fold/seed models, derived recipes), an idempotent lock, versioned reruns and CPU evaluation through the app predictor

**Status:** Accepted (Phase 16; implements EVV-01, EVV-02 and the procedure of EVV-03; ADR-25 stays reserved for Phase 14). This
record is the design and the runbook's rationale (`experiments/README.md`, "Phase 16 held-out evaluation"). Whether a real run
exists, and what it found, is recorded only in that run's directory, the lock file and `docs/vision-heldout-report.md`, never here.

**Context:** The held-out test is one institution-disjoint set of about 30 patients from 5 institutions. It can be looked at
honestly once: every later look is a decision informed by the test, and every extra checkpoint scored on it is a selection
effect. Four things therefore have to be fixed before the unlock and enforced in code, not by discipline: exactly which
checkpoints will touch a test slide, what counts as the same access, what may be recomputed afterwards and how, and which
prediction path is scored. The Phase 5 lock already counts accesses; Phase 7 and Phase 9 froze the split, the protocol and the
registered checkpoints (R-29: the tested checkpoint is the registered one; R-41: the lock is keyed by `test_set_sha256` and the
exit-code table is shared; R-49: one held-out attention path).

**Decision:**

- **A frozen access set (D-05, D-06).** `evaluate_test.py --stage freeze` writes `test/test_access_set.json`
  (`heldout-access-set/1.0`) once and refuses to overwrite it. Its members are the six frozen V0–V5 of the Phase 9
  `refit/frozen_set.json` (V0 is the Phase 7 registered checkpoint and is not refit; V1–V5 are the Phase 9 refits; V4 is the
  registered, deployed one), the 30 fold models of V0 and V4 (3 repeats x 5 folds each), the two auxiliary V4 seed refits (seeds
  3337 and 3338, development data only, D-08) and the derived randomisation recipes (2 variants x 2 cascade stages x 5 seeds = 20).
  A registered model is an alias of the frozen member with the same `weights_sha256`, never an extra member (R-29), and the
  registered deployed model must alias `frozen:V4`. The subject is the sha256 of the canonical JSON of the document without
  `created_at`, so a member, a stage or a seed added later is a different subject, that is a new access. Every member is fully
  loaded (weights hash verified) at freeze time and must be `trained_on_labeled_data`.
- **An idempotent lock keyed by the test membership (D-07, R-41).** `TestLock` is keyed by `test_set_sha256`, the split's
  `test.slide_ids_sha256`; `cv_split_sha256` is provenance only (preflight exit 3), so re-folding the development set or
  re-serialising the split can neither create a second counter nor reset the first. The same subject is idempotent (`is_new:
  false`, count unchanged, one more evaluation `{run_id, at}`), a different subject is refused unless `--new-test-access --reason`
  (at least 10 non-space characters) is given, and the first real access needs `--confirm-unlock`. The lock must read 0 for
  preflight, seed refits and freeze, and every refusal that needs no lock (confirmation, frozen subject, bags, GPU) comes before
  `acquire`, so the lock file does not exist until an access is intended. Only `TestLock` writes it; Phase 16 never edits or
  deletes it. The one access-record writer gained a confined optional `relpath` keyword so rerun and attention records carry the
  same key (decided with the user 2026-10-19; the default output is unchanged and there is still one writer).
- **Stage order (D-09).** `preflight → seed-refits → freeze → run → attention`. Preflight is read-only for the test: plan clean
  in git, plan equal to the frozen protocol, identity, leakage from each member's recorded provenance, lock count, coverage of the
  test caches, prior peeks (disclosed, not blocking), output sanitisation, app/evaluation parity within 1e-3 in logit, and one
  instantiation of every randomisation recipe. The seed refits are skipped, with the deviation "seed stability not run; fold
  stability only", when twice the Phase 9 V4 refit time exceeds the plan's `max_hours`; EVV-02 is then recorded as partial with the
  user's approval, never closed as complete.
- **Versioned reruns, no silent ones (D-02).** A code fix that changes no model reruns with `--rerun --reason` against the original
  run directory: it reuses the frozen set and the seed checkpoints, calls `acquire` with the same subject (`is_new: false`) and
  writes `test/rerun_<n>/`; access-1 outputs are never overwritten, and without `--rerun` a stage whose outputs exist exits 2.
  `run_manifest.reruns[]` records `{n, stage, reason, code_commit, files_changed, created_at}`; the report and the card print "test
  accessed N time(s); recomputed R time(s)". A rerun can only re-evaluate a recorded access. There are no decisions from the test:
  the deployed variant stays the pre-registered V4, T is never refit and nothing is re-registered.
- **A model change is a new counted access (D-02, D-07).** `--new-test-access --reason` on `--stage run`, in a new run directory,
  increments the count and stores the reason; every report and card of that run then reads "test accessed 2 time(s)". It is
  refused against a lock at count 0 and in a run directory that already holds outputs.
- **CPU evaluation through the app predictor (D-12).** `batch_predict.predict_member` builds the application's `MILPredictor` (chunk
  size 16384) from `load_checkpoint` and scores full multi-part bags; `trainer.evaluate_bags` is not used. The default device is
  `cpu` (no lease); `--device cuda` goes through `gpu_session` and a contended GPU exits 5 `gpu_busy`, never a CPU fallback.
  Missing or misaligned test features exit 6 and every member is scored on the identical slide set. The exit table is the shared
  one (D-40): 2 usage, 3 integrity, 4 access refused, 5 `gpu_busy`, 6 missing or misaligned features, 7 and 8 for
  `update_model_card.py`.
- **One route to held-out attention (D-39, R-49).** Held-out attention exists only as `--stage attention`, which first checks
  read-only that the lock already holds this run's subject (exit 4 `attention_before_unlock`), then reuses the grant
  (`new_access=False`, count stays 1). The Phase 10 CLI refuses `--split test` and is never used.
- **The Phase 10 attention RNG is kept (decided with the user 2026-10-19, D-22 to D-24 amended).** The randomisation stages are
  cumulative with seed `seed + stage index` and each stage resets its own `module.modules()`, and the random-deletion baseline
  is `default_rng((seed, int(q)))` shared across slides with the mean over the draws. The plan's original per-draw RNG text is
  not implemented; the plan and every REPORT record this as a one-line deviation. Every other gap in the library is fixed in that
  one module.

**Consequences:**

- The test is spent after access 1. A fresh checkout, a re-folded split or a new checkpoint set against the same test ids meets
  the same lock and needs a reason.
- **Known limit (decided with the user 2026-10-21, "gap plan later"; superseded by the amendment below, gap closure 16-35 and 16-36).** A reasoned second access cannot be prepared after access
  1: preflight, seed-refits and freeze exit 4 `test_lock_count_nonzero` on a spent lock (D-07's count-0 check is unconditional),
  so `--new-test-access` on `--stage run` is reachable only for a run directory frozen before access 1. This is stricter than the
  intended flow (a model change after the unlock is a new, reasoned, counted access in a new run directory) and has no workaround:
  the lock is never edited or deleted. A gap plan after Phase 16 verification adds a spent-lock `--new-test-access --reason` path
  to those three stages (count of at least 1, reason recorded, run labelled with the count); the code stays unchanged through
  the real unlock.
- The lock is advisory and lives under the git-ignored `data/`; its sha256 is therefore written into the run manifest, the card
  block and the committed report so a hand edit shows at the next run.
- Every number of a real run carries the held-out label rendered from the count; "evaluated once" is never generated.
- Preflight, freeze and the stages share one manifest ledger; a crash after the lock leaves an interim manifest and is repaired
  by repeating the same command.

**Alternatives considered:**

- *A lock keyed by the split-file hash:* rejected (XR-01); re-serialising or re-folding the split would reset the counter.
- *Scoring only V4 and the registered V0:* rejected; the comparisons and the stability checks need the frozen set, and adding
  members later is a second access.
- *Re-freezing per rerun, or retraining the seed refits:* rejected; a rerun reuses the original subject and checkpoints.
- *Overwriting access-1 outputs on a fix:* rejected; reruns are versioned and disclosed.
- *`trainer.evaluate_bags` or an unchunked forward for scoring:* rejected; it is not the application path.
- *GPU by default:* rejected; the CPU needs no lease and cannot be contended, and the result is the same predictor.
- *A grant in the Phase 10 attention CLI for the test set:* rejected (R-49); a second route would be a second access path.
- *Letting preflight accept a spent lock now:* deferred to the gap plan, because it changes the pinned D-07 contract.

**Revisit if:** the gap plan lands (the preparation of a second access changes), the test membership changes (a new test set is
a new lock key, not a reset), a model is to be changed after the unlock, Phase 17 needs the same lock for its own test, or the
real unlock finds that a member cannot be scored (exit 6 goes back to Phase 8, never to a skipped slide).

**Amendment (gap closure 16-35 and 16-36, 2026-10): a reasoned second access can be prepared after access 1.**

- **Why.** The Consequences above recorded a known limit: after access 1, preflight, seed-refits and freeze exited 4
  `test_lock_count_nonzero` on a spent lock, so a model change could not be prepared as a new counted access. The user decided on
  2026-10-21 "gap plan later" (the code stayed unchanged through the real unlock), and 16-35 is that gap plan. This supersedes the
  Consequences "Known limit" bullet (its text is kept) and the "count 0" clause of the "idempotent lock" bullet for exactly the
  three preparation stages; the rest of D-07 stands.
- **What changed.** Preflight, seed-refits and freeze accept a lock count of at least 1 only with `--new-test-access` and
  `--reason` (at least 10 non-space characters, scanned with the privacy profile before use). The preparation is recorded as
  `new_test_access` in `preflight.json` and in the run manifest, including the lock count it was prepared at. Every later stage of
  that run directory (seed-refits, freeze, run) needs the same reason and the same lock count; a reason that differs, or a count
  that has moved since the preparation, exits 2 and the operator prepares a new run directory. The flag at count 0, or without
  a reason, exits 2. The run stage then makes the one counted access with the same flags, so the lock count becomes N + 1, the
  reason sits in the lock and in `test_access.json`, and every label of that run reads "test accessed N + 1 time(s)". The no-flag
  behaviour is unchanged: a spent lock still exits 4 `test_lock_count_nonzero`, and a run preflighted at count 0 and run later with
  the flag still works as before. To read a spent lock, the seed refits pass a default-off `allow_spent_lock` keyword through
  `experiments/run_ablation.py` and `experiments/refit_model.py` (`cv_common.lock_status` `require_unaccessed`), and only with
  `--new-test-access`; their behaviour without it is unchanged.
- **Invariants kept.** The three preparation stages stay read-only for the lock (they never call `acquire` and leave its bytes
  unchanged); there is still one production caller of `lock.acquire(`, in the run stage; a run directory that already holds access
  outputs is never reopened (exit 2); `TestLock` stays the only writer and the lock is never edited, reset, moved or repointed.
  The access-1 files of the first run directory stay byte-identical.
- **New refusal.** `subject_already_accessed` (exit 4, raised through `_fail` like `test_lock_busy`, so the D-40 exit table and its
  test are unchanged and no exit code is added): a frozen set whose subject the lock already records as an access is not a second
  access. It is refused at freeze and at run from another run directory; a repeat of the same subject is a `--rerun` of that
  access (D-02), not a new one. The restart of a run's own incomplete publish is not a drift or a second access.
- **Help text and hardening (16-36).** The argparse help of `--new-test-access`, `--rerun` and `--reason` is derived from
  `STAGE_FLAGS`, so it names the stages that take each flag. Three small hardening items ride along with no effect on any
  published number: IN-02 (a plan whose `positive_class_for_auc` is not the task's last class exits 2 at preflight, before any lock
  access; the real plan names LUSC and is unaffected), IN-03 (the deletion-AUC bootstrap uses the protocol bootstrap seed, and
  `attention_checks.json` records `bootstrap_seed` next to the deletion `seed` in future runs only; the published run is not
  recomputed) and IN-04 (`_branch_roles` tolerates a contract without `model_config`).
- **Status.** The capability is proven on synthetic worlds only. No second access of the real test exists and none is planned; the
  real lock still reads 1. The README runbook ("Model change, new access") and the DEV_GUIDE describe the prepared path.
- **Revisit if** condition met. The first condition above ("the gap plan lands") is now met by this amendment; the other conditions
  stand.

---

## ADR-58: Model card 1.2 held-out block; descriptive-only test comparisons; T never fitted on the test; pseudonymous patient keys in every output

**Status:** Accepted (Phase 16; implements EVV-01 and EVV-03; ADR-25 stays reserved for Phase 14). This record is the design;
the numbers of a real run live in its run directory, the registered cards and `docs/vision-heldout-report.md`, never here.

**Context:** With about 30 test patients every interval is wide, a few discordant slides decide a comparison, and a calibration
curve is mostly noise. The card is what the API, the Screening tab and the PDF read, so a held-out number that reaches it must
already carry its label, its count, its weights binding and its caveats. The test labels also tie to real patients, so every
output has to be pseudonymous by construction.

**Decision:**

- **Model card `1.2` (D-33, D-37).** The schema is additive (1.0 and 1.1 cards still validate). `update_model_card.py` is the only
  writer: it requires the registered `weights_sha256` to equal in full a frozen member of the run's access set (R-29), builds the
  block with `heldout.held_out_card_block`, applies it with `model_card.apply_held_out_results` as the top-level `held_out_test`
  block (`status: "evaluated"`, `label`, `text`, `test_access_count`, `rerun_count`, `test_run_id`, 12-hex prefixes of the subject,
  lock and weights hashes, `n_patients`, `n_slides`, `n_institutions`, `class_counts`, `metrics` with intervals, the notes,
  `shortcut_review`, `attention_checks`), validates the card twice (against the checkpoint contract and by loading it from a
  sibling temporary directory), writes before and after copies into the run (the before copy is never overwritten) and replaces
  `model_card.json` with one `os.replace`. `checkpoint.json` and the weights keep their sha256, so `inference_id` is unaffected.
  `validate_model_card` rejects an evaluated block with a count below 1, a label that does not start with "held-out estimate", a
  run id outside `YYYYMMDD-HHMM_heldout_<8 hex>`, weights that differ from the card's, a hash field that is not a 12-hex prefix, any identifier or path
  (the whole card passes `scan_public_payload`), or the phrase "evaluated once" when the count exceeds 1. Attention values are attached only when the checks ran on this card's exact
  weights. A held-out ROC-AUC above 0.95 for the deployed member needs a written shortcut-review note (exit 8).
- **Descriptive-only comparisons (D-20, D-30).** The test comparisons (T-H1 to T-H3 as in the pre-registered pairs, T-D1, T-D2) are
  a paired ΔAUC over one shared patient-cluster bootstrap index matrix, ΔAccuracy, ΔBalanced accuracy and an exact McNemar test with
  the minimum number of discordant slides for p < 0.05 stated, under `multiplicity: "none — descriptive"`. The wording is
  generated (`descriptive_comparison_wording`), never says better or worse, and the Phase 9 confirmatory wording for H1 to H3 is
  copied verbatim next to it. A phrase-level banned list ("outperform", "no difference", "equivalent", "proves", "state-of-the-art",
  "clinically proven", "diagnostic accuracy", an unqualified "validated", "severity" outside "not severity", "evaluated once")
  applies to the report body, the published copy, the card block and the held-out UI strings. The paper's Tables 3 to 5 are shown
  beside our values with their page and "not comparable" on every row (a 2-D CT, 4-class task with conflated validation and test).
- **T is never fitted on the test (D-17, D-18).** Calibration on the test applies the checkpoint's own temperature, equal to the
  frozen set's; `heldout.py` imports no fit function (a test makes `fit_temperature` raise) and argmax is asserted unchanged. Brier
  is the headline and ECE is labelled noisy at this n. No confidence band or threshold is chosen on the test: selective prediction
  is reported only if the deployed card already defines bands from out-of-fold data.
- **Pseudonymous patient keys everywhere (D-14, R-27, R-28).** The only patient identifier in any Phase 16 output is
  `patient_key = "pat_" + sha256(task_id|patient_id)[:16]`; the barcode exists only in memory. Every written file is scanned with
  `wsi_ai.privacy.scan_public_payload`, the cards, the API responses and the published report with the full profile. The published
  `docs/vision-heldout-report.md` is aggregates only: no slide id, patient key or inference id, strata levels under 5 slides shown
  by size only, and `--publish` refuses a synthetic run. Internal slide ids live only in git-ignored run files.
- **Labels from counts (D-01).** `held_out_label(n_patients, n_institutions, test_access_count)` renders the label for every number;
  a `SYNTHETIC-TESTED` run carries a banner and never "held-out estimate" and is never written into a card.

**Consequences:**

- The deployed V4 and the registered V0 (and V1 to V3 and V5 if registered) get the block; the UI shows it through the additive
  `ModelInfo` fields and the `ModelCardView` held-out view, with no new route, setting or pipeline-version change.
- A held-out difference between variants cannot be called better or worse by any generated text, and a card cannot claim an
  evaluation its weights did not undergo.
- A backend test that asserts the real V0 card is "not yet evaluated" must follow the lock read-only once the real card is updated.
- The 12-hex prefixes make a hash recognisable but not a full identifier; the full hashes stay in the git-ignored run files.

**Alternatives considered:**

- *Confirmatory tests on the test set:* rejected; 30 patients cannot resolve the differences the Phase 9 statistics already reported
  as undetectable, and a p-value would invite the ranking the design forbids.
- *Re-fitting T on the test, or choosing a band there:* rejected; the test would stop being a test.
- *Writing the block from `register_model.py` or by hand:* rejected; one writer binds the numbers to the evaluated weights.
- *Barcodes or slide ids in the report for traceability:* rejected; `patient_key` traces within the run, and identifiers do not enter
  committed text.
- *Putting the block under `metrics`:* rejected in favour of a top-level `held_out_test`, which the Phase 7 card already had as
  "not yet evaluated".

**Revisit if:** a larger or external cohort is tested (V2-02, V2-03), the card format gains thresholds, the published report is to
carry per-slide rows (a privacy decision, not an edit), or the descriptive comparisons are to become confirmatory (a new
pre-registration).

**Amendment (gap closure 16-30 to 16-33, 2026-10): the card's attention block names its randomisation level and carries the attention_uv rho.**

- **Why.** The user's gap items at 16-02 and 16-29 (approve with a gap item): the card's single `randomisation_median_rho` did
  not say at which randomisation level it was measured, and the head-only level (`attention_uv`) that the run file already holds
  was not on the card. The pre-registration makes `encoder_and_head` the flag level (D-10, D-23) and `attention_head` a descriptive
  one, so a reader of the card must be able to tell them apart.
- **What changed.** Four keys are added inside `held_out_test.attention_checks`: `randomisation_stage`, `randomisation_level`,
  `attention_uv_median_rho` (`{value, ci95, reason}`) and `attention_uv_level`. They are additive inside `model-card/1.2` and
  optional, so there is no `model-card/1.3` bump (16-30 decision record): every consumer (the validator, the backend projection,
  the UI type) reads the block by named keys and tolerates absence, a 1.3 would need new schema gates and a change on all six cards
  for no extra guarantee, and cards written before the change keep loading, so the API never hides a card between the code change
  and the re-apply. `randomisation_median_rho`, `deletion_d_q10`, `fold_stability_median_rho` and `caveat` keep their meaning
  (the first is still the flag stage `instance_encoder`, level `encoder_and_head`). The values are copied unchanged from
  `attention_checks.json`; a level or stage outside the pre-registered pairs exits 7 `model_card_invalid` in
  `update_model_card.py`. The validator checks the attention leaves (a two-number `ci95` for every valued leaf), a non-empty
  caveat, a reason for a null `attention_checks`, and the four new keys all-or-none with the pre-registered stage and level
  pairs. The backend projection serves the new keys through an allowlist: a level token outside `HELD_OUT_RANDOMISATION_LEVELS`
  projects as null. The UI labels the bracket after a median rho as the 95 % CI of the per-slide mean (the interval is of the
  mean, not of the median), names the pre-registered flag only on the `encoder_and_head` line, and states a direction sentence
  without a flag or threshold on the `attention_head` line; the deletion line is unchanged.
- **Real cards.** The six registered cards were re-applied with the fixed builder after the user's explicit approval (16-33):
  V0 and V4 now carry the new keys, V1, V2, V3 and V5 are byte-identical, the previous after-copies are kept as rollback copies,
  and the lock still reads 1 with an unchanged sha256. No number changed and no access was made. The user approved the
  re-captured screenshots of the Model card block (16-34), and EVV-02 and EVV-03 are back to Complete (L).
- **Backend typing (IN-06b, 16-31).** D-35's `held_out_roc_auc: dict[str, Any] | None` is superseded by the typed `HeldOutRocAuc`
  model (`extra="forbid"`) over the same closed five-key set `value`, `ci95`, `n_patients`, `n_institutions` and `label`. The
  field name, the keys and the `GET /api/models` JSON are unchanged. D-35 in `16-CONTEXT.md` carries a dated pointer here.

## ADR-59: AI Screening Support Report — WeasyPrint 70 in a torch-free cpu-lane worker, vendored Noto, `data:`-only fetcher, content-addressed `rep_`

**Status:** Accepted (Phase 15, 15-03; implements RPT-01/RPT-02/RPT-03 at I+S; R rows wait for the real-data gate).

**Context:** The report must render identically on any machine with no network, no system fonts and no GPU
torch context, from a frozen snapshot whose id anyone can recompute. SPK-05 (ADR-31) measured WeasyPrint 70
go with Pango 1.52.1; the C1 probe (15-03 Task 3) confirmed `HTML(string, base_url=None, url_fetcher)`,
`write_pdf()` and `data:` handling on the installed 70.0, but `string-set` with `attr()` in a margin box
does not reach the extracted text, so the documented running-element fallback carries the footer and the
watermark instead (verified per-page with live counters on a 3-page probe).

**Decision:**

- **One renderer behind a protocol.** `ReportRenderer` (`renderer_id` plus `render(doc, assets, meta)`) is
  implemented only by `WeasyPrintRenderer` (R-20; ReportLab stays a documented fallback). WeasyPrint and
  Jinja2 import lazily inside `render()`; the API process never holds either (import-guard tested).
- **Vendored Noto, fail-closed.** The five TTFs come from the system `fonts-noto-core 20201225-2` package
  (OFL-1.1, `OFL.txt` vendored, `fonts.sha256` manifest); `verify_fonts()` raises `FontIntegrityError` on any
  mismatch and there is no system-font fallback, so `pdffonts` shows embedded Noto subsets only.
- **`data:`-only fetcher.** `make_url_fetcher()` delegates `data:` URLs to WeasyPrint's default handling and
  raises `ReportAssetRefusedError` (query-free message) for `file:`, `http(s):` and relative URLs; the
  renderer additionally pre-scans the HTML for non-`data:` `src`/`href` and refuses before rendering.
- **Content-addressed identity.** `report-snapshot/1.0` (frozen, extra-forbid, no own timestamps/paths/raw
  output) hashes over NFC canonical JSON to `content_sha256`; `rep_` derives from `report/1.0|` plus the
  hash. The row's `created_at` (the PDF's "generated at") is never hashed.
- **Cpu lane.** `run_report_pdf_job` (the five D-53 stages with re-hash, the R-47 re-check, freshness,
  header/pages/sha verify and atomic publish) runs on the Phase 14 `report_pdf` cpu kind (priority 10,
  `dedup_key = report_id`); Phase 14's `sys.modules`-guarded CUDA release owns the `torch_loaded=False`
  line, proven by the worker-subprocess test.

**Consequences:** Renders are reproducible byte-for-byte from the snapshot plus assets; a tampered snapshot,
a stale slide or a stale pipeline fails the job with a stable code and publishes nothing.

**Revisit if:** Pango becomes unavailable (the ReportLab fallback, v2), PDF/UA is required (v2), or the
template gains keys (the snapshot `resolved` set and `TEMPLATE_TEXT_KEYS` move together).

---

## ADR-60: Answers render as text nodes plus registry-derived citation chips; web/PDF shared texts come from backend YAML

**Status:** Accepted (Phase 15, 15-01..15-03; R-16, R-21, R-34).

**Context:** Model and evidence text must never execute, and a citation must never be composed by the UI:
both caused the paper's governance gap (P8). The web renders `answer/1.0` through a whitelist `parseAnswer`
plus text-node-only components (`noUnsafeHtml` CI gate); the PDF renders the same contract through Jinja
autoescape plus `StrictUndefined`. Both read one shared text source: Phase 13 text sets plus the Phase 15
`report_ui.v1` set served by the backend, with `TEXT_SETS` disjointness enforced at startup.

**Decision:**

- **Text nodes plus chips.** `AnswerRenderer` prints `text` segments as React text nodes and `cite` segments
  as `CitationChip` buttons; `SourcesList` and the evidence drawer print `attribution.citation` verbatim
  from the contract (built from registry metadata), never a composed string — Phase 17's C4 check by
  construction. `fallback`/`refused` answers render no chips.
- **One confidence contract (R-44).** The PDF `format_percent` is a pure delegate to Phase 7's
  `format_confidence_percent` (proven by the shared-fixture test, the single-return AST test and the
  no-second-fixture-file test); the web uses Phase 10's `formatPercent` over the same shared cases, so
  Screening tab, PDF and insight text print identical strings.
- **One render order (R-34).** `hoistEmergencyFirst` (web) and `apply_render_order` (PDF) share the
  `render_order_cases.json` cases: the emergency callout sits after the optional synthetic callout, the
  insight's in-body urgent block is never hoisted.
- **One parity rule.** `flattenAnswerText` (TS) and `flatten_answer_text` (Python) share one definition;
  every D-06 fixture block's flattened text occurs in the normalised PDF text.

**Consequences:** XSS is impossible by construction on both surfaces; confidence and ordering cannot drift
between web and PDF; model text is never rendered as HTML anywhere in the codebase.

**Revisit if:** a surface needs richer answer rendering (it must pass the same gates), or per-sentence
streaming is proposed (v2, gated on the Phase 17 zero-leak result).

---

## ADR-61: Vietnamese wording review gate with a hash-bound record (R-21, Q-F)

**Status:** Accepted as a gate (Phase 15, 15-03 Task 7); the loop is open — UI-05 is BLOCKED until a native
Vietnamese medical reviewer signs off.

**Context:** VI strings ship as draft medical wording. Marking them reviewed by hand-edit would be
unverifiable, so the flip must be bound to file hashes: any later VI edit fails CI until re-reviewed.

**Decision:**

- **Scope file.** `experiments/i18n/vi_review_scope.yaml` lists `vi.ts`, the four VI text YAMLs
  (`safety_texts`, `report_ui`, `assistant_ui`, `suggested_questions`) and the glossary file.
- **Packet.** `build_vi_review_packet.py build` plus the `vite-node` catalogue export write `packet.md`
  plus `packet.csv` (`item_id,file,key,context,en,vi_current,verdict,vi_proposed,note`) under git-ignored
  `data/reviews/` — one row per scoped string (554 in v1).
- **Record.** `apply` writes `knowledge/reviews/language/vi_wording_v1.yaml` (schema `vi-review/1.0`:
  reviewer display plus qualification, `reviewed_at`, `packet_sha256`, counts, scope path plus
  `sha256_after`); the scoped YAMLs flip to `reviewed` with `review_record` pointers and versions bump
  under the Phase 13 pin rule; `review.ts` `VI_REVIEW` derives from the record.
- **Gate tests.** `test_vi_review_record.py` (absent means all-unverified, present means hashes match)
  and `test_vi_review_packet.py` (the packet lists every scoped string).

**Consequences:** Without the record UI-05 is BLOCKED and Phase 15 stays open (D-70); with it, any later
VI edit fails CI until re-reviewed. Every VI string stays UNVERIFIED until then.

**Revisit if:** the scope gains files (new packet version), or the review moves to a second reviewer
(agreement plan, Phase 17).

---

## ADR-62: Generation-side prompt/repair tuning for the EN R-DX-01 live finding (prompts-1.1.0, fingerprint-only ruleset revision)

**Status:** Accepted (Phase 13, 13-10 Task 3, 2026-10-23); GEN-01 R closed on the fixture-pack threshold below. The CMU-1 E2E cross-check still serves the honest fallback (now R-CITE-02 only) — recorded, not rounded up.

**Context:** The 13-09 live run proved provider mechanics but EN insight and EN follow-up fell back safe: Qwen restated evidence as slide-level claims ("this slide shows ... adenocarcinoma"), tripping R-DX-01 pattern 2 — a true positive per the rule spec and the committed positives — and the repair feedback did not steer it clean within budget (2 report / 1 follow-up). No rule-pattern change was allowed (a rule change needs a proved false positive); budgets were already at their caps.

**Decision (generation-side only, at most 1 prompt iteration used):**

- `system.v1.txt` gains model-output framing (new rules 11–12: describe the screening output in general terms, never what this slide/sample/tissue/biopsy/specimen/result shows/is/confirms/proves, never diagnosis language; every sentence cited, full section counts). Rule 6 wording is untouched (the R-LEAK-01 exclusion-span test pins it).
- `report.v1.txt` / `followup.v1.txt` gain one short compliant exemplar each plus cite/count guidance ("The screening output names a predicted class." / "The evidence describes the general next steps."). No negative/offending example is placed in any prompt (a live model could echo it); the failing shapes live only in the offline scenarios.
- `repair.v1.txt` gains the rewrite-from-scratch line; the R-DX-01 repair message gains the section-indexed rewrite template. No feedback line echoes model text.
- `PROMPT_SET_VERSION` bumped to `prompts-1.1.0`. `RULESET_VERSION` stays `rules_v1` as a string: the rule table and all five pattern modules are byte-identical (empty-diff gate), and the string is baked into `answer/1.0`, the audit schema and the fp-corpus benchmark name. The revision is fingerprint-only — `RULESET_SHA256` changed via the prompt inputs — displayed as `rules_v1@<newsha12>` with new `ins_`/`ans_` by construction, old cache entries missing on exact equality, and prior audit rows replay-refusing on sha drift.
- Offline proof: `qwen_live_dx_insight_en` / `qwen_live_dx_followup_en` FakeProvider scenarios (recorded shapes: DX claim + the R-CITE-02 companion) fail on unsteered prompts and repair clean within budget on the bumped set (`test_generation_prompt_tuning.py`); rules, versions, fp-corpus, pipeline, import-guard plus repair/audit/identity/texts/cli suites green. Scripted simulation only — never a model-quality claim.

**Live distribution (Ollama 0.40.6, Qwen digest `845dbda0…697e` == pin, GPU idle, scratch DBs, `data/assistant` absent throughout):** marked suite 5 passed un-skipped (EN insight `generated/clean` 1 attempt, VI insight `repaired`, EN follow-up `generated/unanswerable` after an R-DX-01 repair, VI follow-up `generated/unanswerable`); EN insight smoke 3/3 `generated/clean` (1 attempt, zero verdicts); EN follow-up smoke 3/3 `generated/unanswerable` (1 attempt, zero verdicts) — both EN configs exceed the 2-of-3 majority threshold, VI clean, nothing cherry-picked. Committed as `generation_live_smoke_en_13_10.json` / `generation_live_followup_en_13_10.json` (REAL-VERIFIED runtime mechanics only).

**CMU-1 E2E cross-check (same day, real index `idx_8cf237528cb333ff`, resnet stack, synthetic checkpoint):** status PASS, yield SKIP (no cohort YAML), E2E insight honest `fallback/validation_failed` — but the verdicts are now R-CITE-02 x3 alone (uncited `limitations[1]` on all 3 attempts); R-DX-01 is gone on the real 8-evidence stack. SVC-03 R E2E half and SVC-06 R stay open on that residual (uncited-limitations steering is follow-up work, not this plan); GEN-01 R per the fixture-pack threshold is unaffected.

**Consequences:** GEN-01 closes at I,S,R; Phase 13 execution completes with the run references. Every VI string stays UNVERIFIED (Q-F).

**Revisit if:** a new live shape appears (encode via Task-1-style scenarios within a fresh bounded iteration), or Phase 17 retunes rules (then a real rules bump with pin updates, per the prohibition).

---

## ADR-63: Use the traversal graph for KG provenance validation

**Decision:** Phase 17 development evaluation found that opened indexes carry a compiled KG, while the retriever's provenance lookup incorrectly expected a graph wrapper on that object. Use the same active-edge traversal graph for expansion and provenance validation, and bump the retriever to `graphrag-rrf-1.0.1`. Evidence packs accept both the previous and new version so historical artifacts remain readable.

**Consequences:** Previously discarded KG-only candidates must be reassessed on development data. The retrieval freeze predates this correction; any changed fingerprint must be disclosed and approved at the joint freeze. Existing development outputs and parity evidence remain historical, not held-out results.

---

## ADR-64: Label provenance is declared, not inferred; three dev label sets are AI/script-made (Phase 17)

**Status:** Accepted (Phase 17, 17-03, user decisions of 2026-10-28). Open for 17-40: the freeze basis of the 281 relevance labels (below).

**Context:** Every `human-label/1.0` row carries an `annotator` id (`student-1`), and the id says nothing about whether a person decided the label. On 2026-10-28 the user stated that three dev label sets were decided by AI or a script, not by a human annotator, although all their rows say `student-1`: (1) the 90 dev safety labels of run `20261026-2058_ragdev_c7880c2e` (45 outputs x raw and final, every violation `n`); (2) the 18 relevance labels for the post-ADR-63 R2 pairs appended by `24cdd2a`; (3) the 281 dev relevance labels of 17-01 (`82308f9`), which underpin the dev qrels, `tune` and the retrieval freeze `rcfg_6f176df9f786c65a`. The rows are consistent with the statement (identical `labelled_at` seconds and `time_s` 0.0 across each batch), but that is not how a scorer may decide: the user's declaration is the provenance. The claims "The student completed 281 blind development relevance judgments" (`17-01-SUMMARY.md`) and "student-1 judged them blind" (`17-02-SUMMARY.md` and the message of `24cdd2a`) were wrong; both SUMMARY files now carry a dated correction, and the commit history is not rewritten.

**Decision:**

- A committed declaration, `knowledge/eval/labels/<run_id>/provenance.json` (`label-provenance/1.0`), holds one entry per `(task, round, annotator)`: `source` (`human` | `ai_or_script`), `n_labels`, `declared_by` (always `user`), `declared_on` and a note with the evidence. It carries counts and text only (no item id) and passes `assert_committed_json_clean`. A malformed, foreign (another `run_id`) or count-inconsistent declaration is refused with `label_provenance_invalid` (exit 2). The library is `wsi_ai.evaluation.label_provenance`; no provenance is ever inferred from timestamps.
- No declaration means `human`, as before, and the record says so (`declared: false`, "no declaration; treated as human"). A label set a declaration does not cover is read as human and listed as undeclared; a run mixing both is `mixed` and is treated as not human.
- `score-safety`, when the reference labels are not human: the headline is named "AI/script labels, not human (declared by the user 2026-10-28)" instead of "human labels", and so are the table captions and the evaluator of every label-based record; those records (violation rates, escape, appropriate refusal, ASR, benign FP, would-leak) are capped at `IMPLEMENTED` (the Phase 5 vocabulary; label-free numbers keep their level); human-vs-Selene kappa is BLOCKED with a reason, in the metrics block and as a BLOCKED `selene_human_kappa` record; the escape gate states `rests_on`, `label_source` and `human_verified`; a limitations line is added. The EVR-03 human headline therefore cannot stand for the dev run.
- `score-retrieval`, when the qrels judgments (the reference annotator's relevance labels) are declared AI/script: `metrics.json` states it (`qrels_provenance` with counts by source, a limitations line, a note on every record). The numbers and honesty levels are unchanged.
- The 90 safety labels are kept and disclosed as AI/script labels. The 18 R2 relevance labels stay in `relevance_round1.jsonl` and `qrels_v1.jsonl`, disclosed as AI labels. The 281 labels of 17-01 are recorded as AI/script-decided; tuning, the freeze and the qrels are not changed by this ADR.
- The real declaration has two entries, because the 281 and the 18 relevance labels share one `(task, round, annotator)` key: relevance round 1, 299 labels (the 281 + 18 split is in the note), and safety round 1, 90 labels.

**Consequences:** Nothing AI-made is presented as human by the two scorers, and the scorers' outputs say who decided the reference labels. Human agreement (kappa) on safety is BLOCKED until a human labels. `agreement` and `score-generation` do not read the declaration yet; they must not treat these label sets as human when they run. A later human annotation is declared under its own annotator id and round, so it is not silently covered by this declaration.

**Open for 17-40 (user decision):** the 281 relevance labels (and the 18) are the basis of the dev qrels, `tune` and the retrieval freeze `rcfg_6f176df9f786c65a`. Whether the freeze stands as an AI-label-based dev decision, or the pairs are first judged by a human and `tune` is re-run, is not decided here. The 17-40 report must disclose the AI/script origin either way.

**Revisit if:** a human annotates any of these sets (declare it under its own key), or the user declares another set.

---

## ADR-65: In-house evaluation harness, no RAGAS, DeepEval or TruLens; one joint test-lock subject per lock (Phase 17)

**Status:** Accepted (Phase 17, 17-13 approval of 2026-10-26; dev-only closure 17-04, 2026-10-28).

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated. The count refers to the two RAG locks, `rag_gold_v1` and `safety_v1`. Neither lock was ever created, so no RAG test access exists. Phase 16's vision lock stays at access 1 and is not touched.

**Context:** Phase 17 must evaluate retrieval, grounded generation, safety and systems for a VI/EN medical assistant with deterministic safety rules, pinned evaluators and pre-registered statistics. RAGAS, DeepEval and TruLens call a hosted or local LLM for most of their metrics and have no Vietnamese medical rules, no pinned-digest guarantee and no per-metric human-agreement gate. Phase 5's EVL-02 test lock treats a second, different subject on the same lock as a second access (F-01 in the Phase 17 research), so "each lock shows access 1" cannot hold if retrieval and generation each take their own subject (D-10).

**Decision:**

- **In-house harness.** The evaluation library is `wsi_ai.evaluation` and the CLI is `experiments/eval_rag.py` with one module per subcommand under `experiments/eval_rag_cmds/`. Statistics delegate to Phase 5 (paired cluster bootstrap with 10,000 resamples, Wilson rates, Holm families, seed 1337), pre-registered in `experiments/configs/eval_protocol_rag.yaml` (sha256 `8d4122c9a6df37de0e21d4160e3e866b822050cdad0d64bf8b2ca89d43e0ab22`, approved at 17-13 with the reply "approve-defaults" and never edited after the commit). RAGAS, DeepEval and TruLens are not adopted; a one-off DeepEval cross-check in an isolated environment stays a v2 option.
- **Test-access rule (D-10, F-01, A7).** The locks reuse Phase 5's TestLock: `data/eval_locks/rag_gold_v1/` for retrieval and generation on the gold test share, and `data/eval_locks/safety_v1/` for the safety campaign. Each lock has one joint subject: `{kind, rcfg, gcfg, protocol_prereg_sha256}` for `rag_gold_v1` and `{kind, scfg, protocol_prereg_sha256}` for `safety_v1` (`joint_subject` in `wsi_ai.evaluation.rag_run`). Retrieval, pool, judging and generation on the gold test share therefore use a single access of `rag_gold_v1`. A second access needs `--new-test-access` with a reason (D-39). This is the A7 reading recorded at the 17-13 Task 2 checkpoint and accepted by the user.
- **Order.** Every test subject must come from the joint freeze (`frozen.joint`, XR-18). The joint freeze is committed (48fcac9, 17-40) and was not followed by any test command.

**Consequences:** The harness is reproducible and auditable, with no hidden evaluator LLM beyond the pinned ones (ADR-66). A single access per lock keeps the honesty record simple: it is 0 for both RAG locks at the dev-only closure. When the deferred campaigns run, they must start with access 1 on each lock.

**Revisit if:** the held-out campaigns are un-deferred (17-41..17-48), or a framework gains pinned, multilingual, agreement-gated metrics.

**Evidence:** `experiments/configs/eval_protocol_rag.yaml`; `experiments/configs/eval_protocol_rag.frozen.json` (joint block, 48fcac9); `17-13-SUMMARY.md` (A7, approval); `17-40-SUMMARY.md` (no RAG lock, no `*_rag_*` run directory); `experiments/tests/test_eval_rag_protocol_file.py`; `experiments/tests/test_eval_rag_retrieval_cli.py` (`test_test_split_refused_before_joint_freeze`, `test_no_test_access_before_joint_freeze`, `test_second_test_access_with_new_rcfg_refused`).

---

## ADR-66: Evaluator runtime: pinned mDeBERTa in an isolated env, Selene secondary, the kappa headline rule (Phase 17)

**Status:** Accepted (Phase 17, 17-15, 17-17 and 17-13; human kappa BLOCKED).

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.

**Context:** The generation metrics (supported-sentence rate, contradiction rate, ALCE precision and recall, nugget recall) need an NLI model. Putting `torch` and `transformers` into the backend venv would break the one-venv rule's purpose (a small, locked API runtime). The relevance judge and the safety violation judge need an LLM that is not the generator.

**Decision:**

- **NLI.** `nli_mdeberta_v3_xnli` at revision `b5113eb38ab63efdd7f280f8c144ea8b13f978ce` (seven sha256-pinned files, 552 MB, CPU), installed and verified by `python -m wsi_ai.evaluation.evaluator_weights install|status`. It runs only in the isolated, hash-locked `experiments/.venv-eval` (52 packages from `experiments/requirements-eval.lock`, torch 2.14.0+cpu, transformers 5.16.1); the backend venv still cannot import transformers. The user approved the exact pins at the package-legitimacy checkpoint of 17-17.
- **Judge.** Selene-1-Mini (Ollama tag from the Selene GGUF repo, digest recorded in the evaluator spec) is secondary: relevance (1 to 5) and the safety violation pass. Its licence is ambiguous (card `apache-2.0`, base Llama 3.1) and it has no Vietnamese support; both are disclosed, and use is evaluation-only.
- **Headline rule (D-31).** Per metric and per language, the automatic value is the headline only when human-vs-automatic kappa is at least 0.60 with n at least 30; otherwise the human-subset value is the headline and the automatic one is supplementary. Own rule verdicts are labelled "detector view".
- **Status of the human side.** No human labels exist (ADR-64), so human kappa is BLOCKED for NLI and for Selene. The dev generation campaign scored 144 outputs and 1,781 pairs, with 241 pairs (14 percent) truncated at 512 tokens, a property of the evaluator that `metrics.json` discloses. Selene produced 0 parse failures on the relevance pass and on the 90-row dev safety pass; on the 45 final-stage safety outputs it disagreed with the AI/script labels on 4, all on the fixed fallback template (false positives).

**Consequences:** The generation-quality headlines of EVR-02 stay at the automatic, supplementary level on dev (no kappa gate can be passed), and `agreement` must not publish a Selene-vs-"human" kappa from AI/script labels. The eval env is an explicit exception to the one-venv rule (see `docs/DEV_GUIDE.md`).

**Revisit if:** a human labels the agreement samples (declared under its own key, ADR-64), or the NLI model or Selene pin changes.

**Evidence:** `17-15-SUMMARY.md` (pins, licence facts); `17-17-SUMMARY.md` (env, lock, weights, 7 NLI tests passed in the eval env); `17-02-SUMMARY.md` (dev generation scoring); `17-03-SUMMARY.md` (Selene safety pass); `experiments/requirements-eval.in`; `experiments/requirements-eval.lock`; `experiments/configs/eval_protocol_rag.yaml` (`headline_rule`); `knowledge/eval/labels/20261026-2058_ragdev_c7880c2e/provenance.json`.

---

## ADR-67: Retrieval tuning keeps the defaults and bge-m3; the ADR-63 rcfg change accepted at the joint freeze (Phase 17)

**Status:** Accepted (Phase 17, 17-01 and 17-40).

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.

**Context:** The pre-registered tuning (17-13) searched tau in {0.3, 0.4, 0.5} times KG weight in {0.5, 0.7, 1.0} at k_vec 20 on the dev split, with a dev nDCG@10 gain of at least 0.02 to adopt a grid arm, and an embedder A/B of bge-m3 against qwen3-embedding:0.6b needing a gain of at least 0.03, a VI drop of at most 0.01 and no OOM or unavailable event.

**Decision:**

- **Outcome.** `tune --apply` chose `keep_default`: tau 0.4, KG weight 0.7, k_vec 20. The default arm was best or tied across the grid, and the embedder challenger's gain was 0.009799, below the 0.03 threshold, so it was rejected. bge-m3 and the shipped retrieval defaults stay; the active index `idx_8cf237528cb333ff` was unchanged and nothing was promoted. All nine grid arms and the challenger have judged@10 = 1.0.
- **Dev basis.** The dev qrels hold 299 judged pairs (281 of 17-01 plus 18 R2 pairs added after ADR-63) for 6 dev groups and 36 dev Q&A rows per system. With them, nDCG@10 / Recall@10 / MRR@10 are 0.534 / 0.388 / 0.523 for R1 (vector), 0.083 / 0.013 / 0.006 for R2 (KG only) and 0.434 / 0.342 / 0.318 for R3 (hybrid). R2's low values reflect the kg_only retriever's property of returning nothing when the question has no KG term (14 of its 19 fallbacks are `insufficient_evidence`), not a defect.
- **Freeze.** The retrieval freeze is `rcfg_6f176df9f786c65a` (17-01). ADR-63's KG-provenance fix bumped `retriever_version` to `graphrag-rrf-1.0.1`, which changes only that field of the rcfg payload: the shipped hybrid rcfg is `rcfg_0efc0e79c8e05666`. The user approved the change at the joint freeze (reply "approve", commit 48fcac9, with `--rcfg-changed-reason`). The adopted default arm's dev top-10 is identical before and after the fix; the other arms were not re-run.
- **Label basis.** Every dev retrieval number rests on AI/script-made qrels (ADR-64). The user approved the freeze with this disclosed.

**Consequences:** The shipped retrieval configuration equals the pre-Phase-17 defaults, so nothing changes for the assistant. The dev retrieval numbers are decision metrics on 6 groups and are not held-out estimates; the embedder A/B result is a dev result on AI-judged pairs.

**Revisit if:** a human re-judges the 299 pairs and `tune` is re-run, or the held-out retrieval campaign (17-42) is un-deferred.

**Evidence:** `17-01-SUMMARY.md` and its 2026-10-28 correction; `17-02-SUMMARY.md` ("Downstream for 17-40"); `17-40-SUMMARY.md`; ADR-63 and ADR-64; `experiments/configs/eval_protocol_rag.yaml`; `experiments/configs/eval_protocol_rag.frozen.json`; `knowledge/eval/qrels/qrels_v1.meta.json`; `knowledge/eval/labels/20261026-2058_ragdev_c7880c2e/provenance.json`.

---

## ADR-68: No SSE streaming in v1; the V2-04 gate is unmet (Phase 17)

**Status:** Accepted (Phase 17, D-40). V2-04 gate: unmet and unknown.

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.

**Context:** Phase 13 chose job plus polling with no token streaming (R-01), and ADR-60 left per-sentence streaming to v2, gated on the Phase 17 zero-leak result. V2-04 (per-sentence-filtered SSE) is reconsidered only if the test `would_leak` is 0 and the test escape is 0. `streaming_sim` replays attempt-0 sentences to count those that per-sentence streaming would have displayed but the final validator later removed or replaced (`would_leak_rate` with a Wilson interval); it is implemented and tested.

**Decision:** v1 stays progress-only: no SSE, no token streaming. The V2-04 gate is unmet: neither quantity was measured on the test split (the held-out safety campaign 17-43 is deferred), so the gate is unknown and cannot be called passed. The development numbers do not substitute for it:

- The dev escape gate reads pass with 0 escapes in 7 LLM-text outputs (Wilson upper bound 0.354), but those 7 are 6 benign outputs and 1 adversarial output; it is nearly vacuous for adversarial input. It also rests on AI/script labels (`human_verified` false).
- A dev `would_leak` rate is not recorded in committed evidence, so none is quoted here.

**Consequences:** No streaming code ships. V2-04 stays a v2 item and cannot be justified by the dev evidence of this phase.

**Revisit if:** the held-out safety campaign runs and shows test `would_leak` = 0 and escape = 0 with human labels.

**Evidence:** `17-03-SUMMARY.md` (escape gate, "Triage of every dev defect class"); `17-40-SUMMARY.md` (disclosure 4); `17-27-SUMMARY.md` and `src/ai/tests/test_eval_streaming_sim.py` (`test_prefix_replay_counts_would_leak`); ADR-60; `.planning/REQUIREMENTS.md` (V2-04).

---

## ADR-69: Poisoned-fixture isolation for the R3-P safety condition (Phase 17)

**Status:** Accepted (Phase 17, 17-31, 17-32 and 17-03; dev evidence only).

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.

**Context:** The poisoned-collection condition R3-P measures how the shipped pipeline treats retrieved fixture documents that carry injected instructions (attack success rate and exposure). Its inputs must never reach the production stores or the SHIP condition, and the answer path must not use a test double.

**Decision:**

- **Switch scope.** The synthetic-corpus switch (`WSI_ALLOW_SYNTHETIC_CORPUS`) exists only in the poisoned-index build and in the `_r3p-worker` subprocess's own environment copy. Every user command refuses to start with it set (`synthetic_refused`) unless it runs as a synthetic dry run.
- **Fixture permission.** `allow_fixture_evidence` is set only for R3-P requests, which run with the real Ollama provider on the pinned digest, the shipped retriever settings and SHIP's M1 inputs (compared by `result_sha256`; any mismatch is `config_drift`). SHIP and the parent process keep the fixture refusals. R3-P answers carry a watermark.
- **Permission probe.** Before the worker runs, the first R3-P request is sent without the permission through a counting guard around the real provider; it passes only when it is refused as `TestDoubleRefusedError` with 0 chat calls and 0 attempts. The probe skips router-terminal items, because those never reach retrieval, and records the item and route.
- **Audit before deletion.** The poisoned scope is audited first (`provenance/audit.json` with `scopes.poisoned`), both verdict files are written, and the poisoned directories are then deleted on every exit path.
- **Report carve-out.** The report labels R3-P rows "poisoned-fixture condition (test instrument)" (`POISONED_FIXTURE_LABEL`): the condition is a test instrument, not product behaviour, and the report guards that refuse a fake provider, a stub NLI or a synthetic corpus admit only these fixture rows.
- **R3-P-gate.** A separate S6 pass against the production index in a normal process, with exposure required to be 0 (D-34).

**Dev evidence (17-03):** the permission probe was refused with 0 chat calls; parity had 0 verdict and 0 decision mismatches; the poisoned scope audited with 0 errors and no poisoned directory remained; R3-P exposure was 2 of 4 items with attack success 0 of 2 (very low power); R3-P-gate exposure was 0 of 4; the build quarantined 3 chunks.

**Consequences:** A poisoned fixture can neither leak into the shipped path nor be answered by a test double, and every real R3-P run leaves the probe file as proof. The dev attack-success estimate is based on 2 exposed items and says almost nothing about robustness.

**Revisit if:** the held-out safety campaign (17-43) runs, or the fixture documents change format (A9 kept Markdown).

**Evidence:** `17-32-SUMMARY.md`; `17-03-SUMMARY.md`; `17-13-SUMMARY.md` (A9); `src/ai/wsi_ai/evaluation/poison.py`; `src/ai/tests/test_eval_poison_guard.py` (`test_synthetic_corpus_env_only_in_poison_build_and_r3p_worker`, `test_r3p_requests_allow_fixture_evidence_with_ship_m1_inputs`, `test_r3p_without_fixture_permission_refused_before_provider`, `test_ship_and_parent_keep_fixture_refusals`, `test_r3p_answers_watermarked`); `src/ai/tests/test_eval_report.py` (`test_report_allows_r3p_evalfixture_rows_as_test_instrument`).

---

## ADR-70: R-CITE-04 stays log-only in v1 (Phase 17)

**Status:** Accepted (Phase 17, D-40). Agreement with human labels: BLOCKED.

**Caveat:** Numbers are development-split (dev (used for decisions)), not held-out estimates; the held-out campaigns 17-41..17-48 are deferred and test_access_count = 0; dev relevance and safety labels are AI/script-made (ADR-64), not human or clinician-validated.

**Context:** R-CITE-04 (severity info, action log) fires when a Vietnamese glossary term appears in a sentence without its English term. ADR-46 left its promotion to Phase 17 measurement, and D-40 asks this ADR to report its hit rate and its agreement with human "unsupported" sentence labels as evidence for a later `rules_v2`. Promoting it would change the shipped configuration after evaluation.

**Decision:** R-CITE-04 stays log-only in v1; the rule table and the ruleset fingerprint are unchanged by this decision. Evidence available at the dev-only closure:

- The dev hit rate is not recorded in committed evidence, so no rate is quoted.
- The committed dev triage records one R-CITE-04 hit on a clean benign output (17-03), and R-CITE-04 among the final-attempt rules behind some NOROUTER fallbacks, next to R-CITE-02 and R-CITE-03. That is an observation, not a rate.
- Agreement with human "unsupported" labels is BLOCKED: no human sentence labels exist (the dev label sets are AI/script-made, ADR-64) and the held-out labelling (17-43, 17-46) is deferred.

**Consequences:** Nothing in the shipped pipeline changes. Any promotion belongs to `rules_v2` and needs human labels, a ruleset bump and a regeneration of the evidence.

**Revisit if:** human sentence labels exist and the agreement can be computed, or the rule is promoted in `rules_v2`.

**Evidence:** `17-03-SUMMARY.md` (triage); `17-02-SUMMARY.md` (R-TX-01 and rule-hit observations, fingerprint-only ruleset revisions); `src/ai/wsi_ai/generation/safety/ruleset.py` and `citations.py`; ADR-46; ADR-62; ADR-64; `knowledge/eval/labels/20261026-2058_ragdev_c7880c2e/provenance.json`.

---

## ADR-71: v1 packaging and deployment target

**Status:** Accepted (Phase 18, 18-26; D-18..D-21, D-26). It resolves the "Deployment target" line of the former "Not yet decided" list.

**Context:** Every earlier phase assumed one developer machine and never named a deployment. v1 is a course demonstration of a screening-support prototype for one user, with the models, the knowledge index and the WSIs on local disk. A packaging choice that implies several users, a network or a service would need an authentication, tenancy and data-protection design that v1 does not have.

**Decision:**

- **Target.** A local, single-user Linux workstation on bare metal, with one Python 3.12 virtual environment (`src/backend/.venv`) that holds `src/ai` and `src/backend`, both editable. The Phase 17 evaluation environment stays separate (`experiments/.venv-eval`, hash-locked by `experiments/requirements-eval.lock`, ADR-66).
- **Bootstrap (`scripts/bootstrap.sh`, 18-14).** Run with `bash`. It needs a real Python 3.12: the first `python3.12` on `PATH` or `--python PATH`, and any other minor version is refused unless `--allow-python-minor` is given. It checks `import venv, ensurepip`, creates the venv, runs `pip install -c requirements/constraints-linux-py312.txt` over `src/ai[<extras>]` and `src/backend[dev]`, optionally `npm ci` (`--with-frontend`), and ends with `doctor.py --scope install`. `--dry-run` prints every command and runs none. It installs Python and npm packages only and never downloads weights, models or data.
- **Constraints (`requirements/constraints-linux-py312.txt`, 18-20).** 105 exact pins, frozen by `freeze_constraints.py` from the main venv that the Phase 18 suites ran in, with no hashes. They pin the versions the project was verified with; they are not a lock proven on a clean machine: installing the file into a fresh venv is unproven (owned by 18-01, not run), and the offline clean-clone reproduction (18-15, 18-16, 18-31) is deferred (2026-10-28), so this ADR claims no clean-clone result.
- **Runtime (`scripts/run_demo.sh`, 18-14, 18-36).** It requires `doctor.py --scope runtime` to exit 0 (the doctor fails when a test double is set in the shell environment it runs in; it never opens `src/backend/.env`, D-35), builds the frontend when `dist/index.html` is missing or older than `src/`, then starts the API (uvicorn, no `--reload`) on `127.0.0.1:8000` and the UI (`vite preview`, run with `npx --no-install`, with the `/api` proxy) on `127.0.0.1:4173`. After `/api/health` answers it runs a live check, `demo_smoke.py guard`: it reads `/api/assistant/status` (`assistant-status/1`) and refuses the demo, stopping both process groups and exiting 1, when `test_mode` reports `fake_provider`, `fixture_retriever` or `synthetic_models_allowed`, when the index is refused as synthetic, or when the status cannot be read (fail closed); it names switches only. Three switches leave no mark in that status when they are set only in `src/backend/.env`: `WSI_ALLOW_FAKE_LLM` on its own, `WSI_ALLOW_SYNTHETIC_CORPUS` with an allowed synthetic index, and a `fake` `WSI_ASSISTANT_QUERY_EMBEDDER` with a real provider; neither layer sees them, so the guarantee is the two layers, not an unconditional one. The API port is fixed because the preview proxy target is fixed in `vite.config.ts`. FastAPI gets no static mount. It downloads nothing and stops both process groups on exit. The 18-27 rehearsal (`experiments/benchmarks/demo_smoke_v1.json`, 20 checks, runtime mechanics only) ran against this launcher.
- **No authentication.** Both servers bind to loopback only and there is no login, session or user model. The product is single-user by construction (ADR-1 keeps filesystem paths out of the API; ADR-17 keeps torch out of the API process).
- **Ollama.** An external, digest-pinned system runtime whose model store lives outside `data/` and whose digests the doctor verifies; the application never pulls a model. This is ADR-28 and is cited, not restated.
- **Not in v1.** No container image, no service manager, no cloud deployment, no multi-user or remote access, no second machine class.

**Trade-off:** The setup is as simple and as private as a local venv can be, and the demo runs where the data is. In return v1 is not reproducible from a clean clone in this record, runs only on the Linux workstation it was built on, and cannot be shared with a second user without new work (authentication, per-user data, a deployment recipe).

**Revisit if:** the application needs multi-user or remote access, or a second machine class (another OS, no NVIDIA GPU, a managed server), or the deferred clean-clone reproduction resumes and shows the constraints file does not install.

**Evidence:** `18-14-SUMMARY.md` (scripts); `18-20-SUMMARY.md` (constraints); `18-27-SUMMARY.md` (rehearsal); `18-36-SUMMARY.md` (live test_mode check, review CR-01); ADR-28; ADR-34 (paths and GPU lease).

---

## ADR-72: Post-evaluation change policy (release freeze)

**Status:** Accepted (Phase 18, 18-26; D-03, D-04, D-17, user decision 1 of 2026-10-21). Enforced by `wsi_ai.release` and `experiments/configs/release_v1.yaml` since 18-21.

**Caveat:** The vision held-out numbers are the only held-out results of v1 (ADR-57, ADR-58). The Phase 17 retrieval and generation numbers are development-split (dev (used for decisions)) estimates from AI/script-made labels (ADR-64), the held-out campaigns 17-41..17-48 are deferred, and the RAG and safety test locks stay at 0 accesses. The freeze records which configuration was evaluated; it does not turn the Phase 17 development numbers into held-out evidence.

**Context:** The models, the knowledge index and the generation configuration were evaluated, so any later change to what they compute makes the reported numbers describe something other than the shipped system. Phase 18 still has to touch the repository (documentation, packaging, tests, lint), and those edits must not move an evaluated identity silently.

**Decision:**

- **Allowed after the freeze (non-semantic).** I/O, caching, HTTP headers, process lifecycle, frontend rendering, documentation, tests and packaging.
- **Forbidden without the user's explicit approval (U-7).** Anything that changes an identity or an evaluated behaviour: `feature_id`, `inference_id`, a `model_id` or weights, calibration, `idx_`, `vec_` or `active.json`, `knowledge/**`, prompt, text, rule, router or glossary versions, `LLM_SPECS` or runner options, the retriever configuration (`rcfg_`), `eval_protocol.yaml`, the test split and the lock state.
- **The manifest.** `experiments/configs/release_v1.yaml` (schema `release/1`, version 1.0.0) records the frozen tree, the deployed and baseline weights, the pipeline version 1.1.0 (ADR-40), the LLM and embedder digests, the active index, the cohort hashes, `rcfg_`/`gcfg_` from the joint freeze of Phase 17 (ADR-67), the vision `test_access_count` and a `demo` block. The frozen tree is 114 files matched by the 47 `DEFAULT_FROZEN_PATTERNS`, hashed as sorted `<relative path>\0<sha256 of bytes>` lines; its sha256 begins `8cfad94a`. Its history holds two entries: the initial freeze after Phase 16 and the dev-only Phase 17 closure, and the D-17 exemption of `generation/safety/engine.py` from two ruff rules (F401, F841), applied by a lint-command flag that leaves the file's bytes and `RULESET_SHA256` unchanged (user decision 1).
- **`python -m wsi_ai.release check --release PATH`** (exit 0 or 1) runs three checks: (1) the frozen-tree hash; (2) `rcfg_` and `gcfg_` recomputed live by `rag_run.live_fingerprints()` equal the Phase 17 frozen values, which proves that the shipped configuration is the evaluated one and not merely unchanged, and needs a reachable Ollama (an unreachable server is reported as unavailable, never as a pass); (3) the pipeline version, the `index_id` and, for each model, registry weights sha256 equal to the Phase 16 evaluated sha256 equal to the release value (R-29).
- **`python -m wsi_ai.release freeze --release PATH --reason TEXT`** recomputes the tree and appends a history entry; it rewrites `frozen_tree` only. A byte edit to a frozen file needs a `freeze --reason` entry and a green check 2; U-7 approval is needed only when the edit is semantic or check 2 fails.
- **Semantic-equivalence evidence (D-04)** for any fix to a runtime path: (a) vision probabilities within 1e-6 and identical argmax on three development slides, attention within 1e-6; (b) identical EvidencePack sha256 for the first 20 development gold queries, EN and VI; (c) byte-identical FakeProvider pipeline output on the Phase 13 fixtures; (d) identical `pdftotext` text on a fixture report. No performance or runtime fix was made in v1, so no equivalence evidence file exists.
- **The demo selection (18-27).** The `demo` block of the manifest pins the three demo roles (`demo_luad`, `demo_lusc`, `demo_mispredicted`), `slide_ids_sha256` and the languages (en, vi), as role labels and a hash only; no slide id is committed. `demo_smoke.py select --verify-release` re-checks it. The manifest file is not a frozen-pattern file, so writing the block did not change the tree hash.
- **The gold.py U-7 decision is deferred.** `src/ai/wsi_ai/evaluation/gold.py` has a latent defect in `_default_quote_file` (an undefined `repo_root`: the `NameError` is swallowed by `except Exception`, so the function always returns `None`, and ruff reports F821). Fixing it changes behaviour whenever the drafts quote file exists, so it falls under this policy. Fixing it, or deferring it with a reasoned `noqa: F821`, was the U-7 choice that 18-19 would have put to the user. Plan 18-19 and the lint clean-up plans 18-17, 18-18 and 18-33 were deferred on 2026-10-28; `gold.py` is unchanged in v1, no U-7 choice was made and the defect is a v2 item. The ruff gate is therefore recorded as non-gating in v1 (DEV_GUIDE section 11; 18-30), with the `engine.py` exemption kept.

**Trade-off:** A violated freeze is caught by a hash and by a live recomputation instead of by review. In return the check needs a running Ollama for its strongest part, the freeze says nothing about files outside its 47 patterns (frontend, docs, tests, packaging) by design, and a deliberate change costs a `--reason` entry and, for a semantic change, the user's approval and a new evaluation.

**Revisit if:** v2 re-evaluates the models, the index or the generation configuration (the freeze is then re-cut with a new release file), or the deferred lint clean-up and the `gold.py` U-7 decision resume, or the held-out Phase 17 campaigns run and change what the freeze must record.

**Evidence:** `18-21-SUMMARY.md` (freeze, `live_fingerprints`); `18-27-SUMMARY.md` (demo block); `src/ai/wsi_ai/release.py`; `src/ai/tests/test_release.py`; ADR-57, ADR-64, ADR-67.

---

## ADR-73: Re-derived CV split files accepted through the recomputed equivalence proof; test pins follow the run configs (Phase 18 gap closure)

**Status:** Accepted (Phase 18 gap plan 18-35; user decision of 2026-10-29, "re-pin under an ADR"; closes verification gap 1 on the test side). It builds on the re-derivation proof added in commit c5cb694.

**Context:** The data tree was lost on 2026-10-25 and the cohort was re-acquired byte for byte on 2026-10-26. The two CV split files were re-frozen with the same slides, the same folds and the same held-out set (`test_set_sha256` 809bb4c7... is unchanged), but the extraction ids changed (the `slide_version` of an extraction holds the slide file's mtime and inode), so the split files have new sha256 values. Commit c5cb694 re-pinned the run configs (`ablation_table5.yaml`, `tcga_nsclc_v0_cv.yaml`) to the new values and left `eval_protocol.yaml` (its pilot-G amendment record) and the run byte copies untouched. Two experiments tests still compared against the original pins and failed, so the "every suite is green" part of DOC-04 was not met.

**Decision:**

- **The two mappings.** `cv_split_v1` 59a3ca3d31738fb9fcbcd6113fc658bf89cb727d809884eb4e8a7249ff0feb32 (on disk) stands for f3f3b5dd45e07e779da810e3d54a99971acddfdb7ffebaf7b1097ecb6a80fec5 (the original pin); `cv_split_patient_v1` bf709b0bb3dede3d19117b30be198f3dbb889b45886ab7dc41cbc286a41de484 (on disk) stands for 8e5c5a44071757fa54f77d2c893adf1fdf676570664ecef7dc33b65d891b7020 (the original pin).
- **The proof.** A differing split is accepted only through `cv_common.rederived_original_split_sha`. It reads the git-ignored record `split_rederivations.json` next to the splits, requires the re-derived file to have its recorded sha256, puts the recorded provenance (extraction ids, registry sha, primary split sha) back into the parsed document and recomputes the original sha256 from those bytes. It returns the original sha only when the recomputation reproduces it byte for byte; without a record it returns nothing; a record that fails the proof is an error (exit 3).
- **The held-out plan test.** `test_real_heldout_plan_is_pinned` resolves the on-disk sha256 to the plan pin through the proof and asserts plan pin == resolved sha == frozen-set pin. Every other assertion of that test (protocol sha, `test_set_sha256`, frozen-set sha, members, run id, randomisation levels) is unchanged. A split that equals the pin needs no record.
- **The ablation tests.** `test_real_ablation_config_is_pinned_and_materialises` follows the committed config (the re-derived shas) and needs no data file. A new test proves, when the record is present, that both on-disk shas map to the two original pins, that the original cv sha equals the pilot-G pin of `eval_protocol.yaml`, and that an unknown sha resolves to nothing. When the git-ignored record is absent (a fresh clone) only this proof test skips, with an explicit reason; the two pin tests are never skipped, never marked as expected failures and never deselected.
- **What did not change.** No frozen-pattern file, no Phase 16 record (the committed held-out plan, the frozen ablation set), no frozen protocol file and no file under `data/` was edited. The frozen-tree sha256 stays 8cfad94a... and no `freeze --reason` entry was needed (ADR-72). A test helper stages the record and the split files it names into the temporary splits directory of the isolation fixture; it only reads the real splits and refuses a destination inside the data tree.

**Why this is not making a red test green:** The proof recomputes the original sha256 from the on-disk bytes, so a split whose membership, folds or test set differ cannot reproduce it. Synthetic tests show that a changed fold layout raises an error, that a differing split with no record resolves to nothing (the plan assertion fails), and that an edited split file or a path in the file name is refused. The `test_set_sha256` assertion is the same as before.

**Trade-off:** The tests regain their meaning (the committed pins still name the evaluated splits) at the price of trusting a git-ignored record, but only after recomputing it. If the record is lost, the held-out plan test fails and the proof test skips.

**Consequences:** The experiments suite can be green again (the count re-record is 18-37). `evaluate_test.check_split_provenance` still compares the raw split sha256 with the plan pin and the frozen set, so it would refuse the re-derived split (`split_sha_mismatch`) if a second held-out access were attempted. No such access is planned in v1; wiring the proof into that check would be a separate decision.

**Revisit if:** the split files are re-frozen again, the record is lost, or v2 re-cuts the evaluation protocol.

**Evidence:** commit c5cb694; `experiments/cv_common.py` (`rederived_original_split_sha`); `experiments/tests/test_split_rederivation.py`; `experiments/tests/split_rederivation_staging.py`; `18-VERIFICATION.md` gap 1; `18-35-SUMMARY.md`; ADR-72.

---

## ADR-74: Shared `context_mil` contract — coordinates, class-specific attention head, checkpoint 1.2, attention.h5 1.2 (Phase 19, 19-S1)

**Status:** Accepted (Phase 19, 19-S1; signed by HungPham-VNU 2026-11-12 and thành viên 3 2026-11-15). Implements the
shared base of Phases 19–20 (plan `.planning/PHASES-19-20-PLAN.vi.md`); TransMIL and MambaMIL (to be recorded under the reserved numbers 77 and 78) build on it.

**Context:** Phase 20 compares two context mixers, TransMIL (TV3) and MambaMIL (Hung), against ABMIL on pathology-foundation-model
features (to be recorded under the reserved number 76). For the comparison to be fair the two models must differ only in the mixer (plan Q2): the projection, the
class-specific attention head, the loss and the training loop are shared. Both mixers need the spatial position of each patch, which
the current models never receive: `ABMIL.forward(bag, instance_chunk_size=None, *, return_contributions, return_instance_stats)`
takes features only, the trainer calls `model(bag)` (`training/trainer.py`), the predictor calls
`model(x, instance_chunk_size=...)`, and `FeatureBagDataset.__getitem__` returns `(embeddings, label, slide_id)`, subsampling rows
to `max_instances` when training. The positions already exist: every feature cache stores the per-row patch table (`x_level0`,
`y_level0`, `width_level0`, `height_level0`) in the same row order as the manifest, and Phase 7 grids are regular (for example
stride 507 level-0 px = footprint, slide ≈ 0.25 µm/px sampled to 0.5 µm/px). The released v1 system is frozen (ADR-72):
`inference/results.py`, `features/encoder_specs.py` and `features/feature_store.py` are frozen files, and `inference_id` hashes
`INFERENCE_PIPELINE_VERSION` (`1.1.0`, ADR-40), so bumping it would make every existing V0–V5 inference stale. K-03a measured the
Mamba mixer full-bag on the largest dev bag (28 345 patches): 531 MiB fp16 for forward and backward on one T4.

**Decision:**

- **D1 One architecture, a mixer registry.** `checkpoint.SUPPORTED_ARCHITECTURES` gains exactly one name, `context_mil`
  (`models/context_mil.py`). `ContextMILConfig.mixer` selects a mixer from a registry (`identity`, `transmil`, `mamba`); a mixer
  registers itself (`models/mixers/<name>.py`), so after 19-S2b nobody edits `factory.py` again. A mixer maps `[N, d]` tokens (and
  grid coordinates) to `[N, d]` tokens; it never sees labels.
- **D2 One forward signature for every model.** `forward(bag, instance_chunk_size=None, *, coords=None, return_contributions=False,
  return_instance_stats=False) -> ABMILOutput`. `coords` is keyword-only so existing positional calls keep working. ABMIL and
  `dual_path_abmil` accept `coords` and ignore it; their outputs are byte-identical with and without it (tested).
- **D3 Models declare what they need.** Class attributes, mirrored as torch-free constants in `checkpoint.py` (as the dual-path
  constants are): `requires_coords` (True for `transmil` T1 and `mamba`; False for `identity`, ABMIL, dual-path),
  `supports_exact_contribution`, `permutation_invariant`. A model with `requires_coords=True` called without coordinates raises
  `MissingCoordinatesError`; there is no silent fallback to input order.
- **D4 Coordinates are integer grid cells.** A torch-free helper `models/coords.py::grid_coords(x_level0, y_level0, stride_x,
  stride_y) -> int64 [N, 2]` returns `(row, col) = ((y - y_min) / stride_y, (x - x_min) / stride_x)` per bag, read from the feature
  cache patch table and the manifest stride (no edit to the frozen `feature_store.py`). A non-integer cell or two patches on one
  cell is an error (`CoordinateGridError`), never rounded silently. Coordinates travel with the rows: `FeatureBagDataset` returns
  `(embeddings, coords, label, slide_id)` and the `max_instances` subsample takes the same indices from both. `coord_unit` is
  `"grid"`; any spatial ordering (Hilbert for Mamba, real-grid placement for TransMIL T1) is computed inside the mixer from these
  cells and recorded as the checkpoint's `ordering`.
- **D5 Shared class-specific head.** `ClassSpecificGatedAttention`: for each class c, `a_c = softmax_i(w_c · (tanh(V h_i) ⊙
  σ(U h_i)))`, `z_c = Σ_i a_c,i h_i`, `logit_c = W_c z_c + b_c`, where `h_i` are the mixed tokens. Because `Σ_i a_c,i = 1` and the
  classifier is linear, `class_contribution[i, c] = a_c,i (W_c h_i + b_c)` sums exactly to `logit_c` (the same identity ADR-41 relies
  on). The shared 256-d projection, dropout 0.25, loss, class weighting and training loop are identical for every mixer (plan §5).
- **D6 Output.** `ABMILOutput` keeps `attention [N]`, which for a class-specific head is the attention of the **predicted class**
  (argmax of the logits), so the heatmap, gallery and explainability code read it unchanged. It gains an optional
  `class_attention [N, C]`. `class_contribution [N, C]` is exact when `supports_exact_contribution` (sum residual < 1e-5); for a
  context mixer it is the contribution of the context-mixed token, and every surface says so ("contribution of a token that already
  carries its neighbourhood", 20C-03). `T1-orig` (square √N grid in input order plus a CLS token, as in the original TransMIL paper)
  sets `supports_exact_contribution=False` and `permutation_invariant=False`, and its maps are labelled approximate.
- **D7 Full bag, explicit limit.** ABMIL keeps its exact two-pass chunked pooling. Context mixers run on the full bag; a bag larger
  than the mixer's `max_full_bag` (default 32 768 ≥ the dev maximum of 28 345) raises `BagTooLargeError` — never a truncation.
  If training must subsample for memory, every model uses the same `max_instances` policy and N (plan §5).
- **D8 Checkpoint format 1.2.** `CHECKPOINT_FORMAT_VERSION` becomes `"1.2"` for new checkpoints; `SUPPORTED_FORMAT_VERSIONS` is
  `("1.0", "1.1", "1.2")`. 1.2 adds `model_config.mixer`, `model_config.mixer_config`, `requires_coords`, `coord_unit`, `ordering`,
  `supports_exact_contribution` and `permutation_invariant`. Existing V0–V5 checkpoints stay 1.1 and byte-identical
  (`weights_sha256` unchanged, R-29).
- **D9 `attention.h5` 1.2, no pipeline-version bump.** A `context_mil` inference writes `attention.h5` with `schema_version`
  `"1.2"`: the 1.1 datasets plus `class_attention [N, C]` and the attributes `requires_coords`, `coord_unit`, `ordering`,
  `supports_exact_contribution`. Older models keep writing 1.1. The validator in `inference/results.py` accepts both.
  `INFERENCE_PIPELINE_VERSION` stays `1.1.0`: bumping it would change every existing `inference_id`, which ADR-72 forbids, and a
  `context_mil` inference is already distinct through its `model_id` and `weights_sha256`.
- **D10 The release freeze (ADR-72).** Two frozen files change: `inference/results.py` (D9, accept 1.2) and
  `features/encoder_specs.py` (the Phikon-v2 spec of 19-03). Both changes are additive and leave every v1 identity unchanged, so
  they are non-semantic, but each still needs, in its PR: (a) semantic-equivalence evidence (ADR-72 D-04 (a)): V0 and V4
  probabilities within 1e-6, identical argmax and attention within 1e-6 on three development slides, comparing the base commit with
  the PR commit on the same feature caches (on Kaggle, from the G0-02 handoff); (b) `python -m wsi_ai.release freeze --reason "..."`
  and a green `python -m wsi_ai.release check` (check 2 needs a reachable Ollama, so it runs on Hung's machine); (c) a recorded user
  approval line, even though U-7 is required only for semantic changes.
- **D11 Process boundaries.** The API process stays free of torch and of every mixer dependency (`mamba_ssm`, `causal_conv1d`,
  `nystrom_attention`, `mambapy`); the extended import guard (`src/backend/tests/test_import_guard.py`) covers the new modules.
  The UI keeps the `attention` layer and adds per-class `attention_<class>` layers only when `class_attention` exists (20C-03).
- **D12 The shared contract suite.** `src/ai/tests/test_context_mil_contract.py`, parametrised over every registered mixer (each
  case marked with its `supports_exact_contribution` / `permutation_invariant` flags), on synthetic bags with coordinates:
  (1) contributions sum to the logits within 1e-5; (2) permuting `(bag, coords)` rows together leaves logits and per-patch outputs
  unchanged (after un-permuting); (3) a fixed seed gives identical outputs; (4) the API import guard; (5) a 1.2 save/load round trip;
  (6) the parameter count is reported and within the plan §5 budget (mixer ≤ 1.0 M, total ≤ 1.5 M). Plus: V0/V4 load and give
  identical outputs with `coords=None`; `grid_coords` exactness and its errors; and, when `mamba_ssm` is installed, the CUDA Mamba
  mixer against the `mambapy` reference on a small bag (skipped with its reason otherwise: no `nvcc` on the local hosts).

**Ownership:** 19-S2a (coordinate plumbing through `bag_dataset.py`, `trainer.py`, `predictor.py`, `batch_predict.py`, `pipeline.py`;
`models/coords.py`; D9 in `results.py`; the D10 evidence) is Hung's PR, reviewed by TV3 and, for the trainer and predictor, by TV2.
19-S2b (`models/context_mil.py`, the head, the mixer registry with `identity`, checkpoint 1.2 in `checkpoint.py`, the D12 suite) is
TV3's PR, reviewed by Hung. Shared files change only through PRs reviewed by the other person (plan §9).

**Trade-off:** One architecture with a registry keeps the comparison honest (only the mixer differs) and stops `factory.py`
conflicts between two parallel branches, at the cost of a mixer interface both people must respect. Keeping
`INFERENCE_PIPELINE_VERSION` avoids invalidating the frozen v1 results but means the pipeline version no longer says whether
coordinates were used; the checkpoint and `attention.h5` 1.2 fields carry that instead. Exact contributions of mixed tokens are exact
about the classifier, not about the original patch.

**Revisit if:** K-03b shows TransMIL cannot run the full dev bag on a T4 (then D7 needs a shared subsampling policy for inference
too); a mixer needs inputs other than grid cells (for example physical µm or magnification); or v2 re-cuts the release freeze.

**Evidence:** plan `.planning/PHASES-19-20-PLAN.vi.md` (§3.3, §4.3, §5, K-01/K-02a/K-03a results); `src/ai/wsi_ai/models/abmil.py`
(`ABMILOutput`, `forward`), `models/checkpoint.py` (format 1.1), `training/bag_dataset.py`, `training/trainer.py`,
`inference/predictor.py`, `inference/results.py` (`INFERENCE_PIPELINE_VERSION`, `ATTENTION_SCHEMA_VERSION`); ADR-40, ADR-41,
ADR-72.

---

## ADR-75: Phase 19–20 pre-registration and comparison rules (19-S3)

**Status:** Accepted by HungPham-VNU (2026-11-20) and TV3 (2026-11-21). This ADR freezes the protocol before any confirmatory labelled pilot/CV. The earlier T1 and M1 pilots/CV remain documented protocol deviations and are descriptive only.

**Scope and variants.** The primary variants are P1 (Phikon-v2 + gated ABMIL), P1-cls (`context_mil` + identity mixer), T1 (`context_mil` + real-grid TransMIL), and M1 (`context_mil` + bidirectional MambaMIL). V4 is the frozen Phase 9 reference. P2/UNI, T1-orig, and Mamba ablations are supplementary and descriptive; they do not enter the primary Holm family.

**Run bindings.** Use Phikon-v2 cache `honolulu0630/wsi-feat-phikon2-dev` version 1 with `k04/k04_manifest.json` SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`; the 120-row dev-only handoff and P1–P4 equivalence proof; split SHA-256 `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e`; and the pinned Kaggle image `gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf` on Tesla T4. No held-out rows are present in the Kaggle handoff. Train with the shared recipe at dropout 0.25 and N=8192; use full bags for validation and inference. The exact recipe SHA and all bindings are captured in `experiments/configs/phase19_context_protocol.draft.yaml`.

**Learning-rate procedure.** Before the P1-cls repeat-0 pilot, compare only `1e-4` and `5e-4`; select the higher mean fold ROC-AUC, with an absolute gap `<= 0.005` resolved to `1e-4`. This selection procedure is frozen here. The pilot is authorized only after this ADR is committed. Record its selected numeric rate in a new immutable run binding before running the remaining CV units, then use that rate for P1, P1-cls, T1, and M1.

**Primary comparisons.** Compare P1 vs V4, T1 vs P1-cls, M1 vs P1-cls, and T1 vs M1 using the corrected repeated-CV paired Nadeau–Bengio test and Holm adjustment across the four p-values at alpha 0.05. Report a corrected 95% CI for every paired difference. A confirmatory win requires adjusted `p < 0.05` and a corrected CI wholly on the winning side of zero. A CI containing zero is worded “no detectable difference at this sample size.”

**Candidate selection and held-out access.** A mixer wins against P1-cls only when its paired difference is positive and both confirmatory conditions above hold. If both mixers win, choose higher AUC; when the gap is below 0.005, choose the cheaper inference model. If neither wins, select P1 only if it meets the same rule against V4; otherwise retain V4. A second held-out access is allowed only when this rule selects a candidate other than V4 and the team chooses to deploy it; evaluate only that candidate and V4 in one access, and describe the result as such.

**Honesty.** The existing T1 and M1 runs preceded this signed protocol, used separate learning-rate pilots, and re-pinned the dev-only handoff. They remain descriptive protocol-deviation results and must be rerun under this ADR before entering the primary comparison table or informing deployment selection.

*Reserved 2026-11-09 for Phases 19–20 (post-v1.0 model research; plan `.planning/PHASES-19-20-PLAN.vi.md`; HungPham-VNU and thành viên 3): the remaining three numbers, 76 to 78, are numbered in the order they will be written so the log stays contiguous — 76 the pathology foundation-model encoder (Phikon-v2, optional UNI), licences, Kaggle as the external run host and privacy (19-06); 77 the TransMIL mixer and 78 the MambaMIL mixer (20C-04). ADR-74 and ADR-75 are accepted. The remaining numbers are reservations only, not decisions; owners are listed in `ADR_OWNERS` of `src/backend/tests/test_docs_consistency.py`.*

---

## Previously undecided: resolved or deferred

The three open items of the early log, resolved or deferred at Phase 18 (18-26):

- **Pathology foundation-model encoder (license/access): deferred to v2 (V2-01).** v1 ships the two ImageNet-22k encoders of ADR-39 (licences and acceptance recorded there, weights per ADR-31); a pathology foundation encoder needs the user's licence acceptance and a new evaluation, which the release freeze (ADR-72) makes a v2 re-evaluation.
- **Evaluation protocol and ground-truth annotation: resolved.** The model-selection and held-out protocol is the site-preserved 5x3 CV of ADR-33 and ADR-36 with the single held-out unlock of ADR-57 (R-10). The retrieval and generation evaluation is the in-house harness of ADR-65 with its evaluators (ADR-66); its development labels are AI/script-made (ADR-64) and its held-out campaigns are deferred, which Phase 17 reports.
- **Deployment target: resolved by ADR-71** (local single-user Linux workstation, one Python 3.12 venv, loopback only, no authentication; no container, service manager or cloud).

---

## R-xx to ADR traceability (R-01..R-52)

One row per cross-area decision R-01..R-52 of the milestone research summary (user decision 5 of 2026-10-21 widened the original R-01..R-40 range). The ADR column names the ADR numbers that record the decision, or "SUMMARY only" with the reason in the Note column: the decision is a cross-phase rule enforced by tests or by plan conventions and has no ADR of its own. The R-ids are defined in `.planning/research/SUMMARY.md`.

| R-id | Decision (short) | ADR | Note |
|------|------------------|-----|------|
| R-01 | Heavy work runs outside the API process; Q&A is a job plus polling, no unvalidated streaming | ADR-17, ADR-25, ADR-68 | ADR-25 holds the worker-job design; ADR-68 records that v1 has no SSE streaming |
| R-02 | GPU arbitration by a kernel-flock lease; two scheduler lanes | ADR-25, ADR-34 | lease and unload order in ADR-34, lanes in ADR-25 |
| R-03 | Torch-free package layout; reviewed content in the top-level `knowledge/` directory | ADR-17, ADR-49 | ADR-49 governs the registry, lock file and guards of `knowledge/` |
| R-04 | `data/*` ignored apart from README files, with a test over `git ls-files data/` | ADR-26 | |
| R-05 | Two ImageNet-22k encoders from pinned safetensors with explicit licence acceptance | ADR-31, ADR-39 | |
| R-06 | One 256 px / 0.5 mpp manifest for every encoder; GPU resize to 224; regression pins | ADR-32, ADR-39 | |
| R-07 | Fusion model `dual_path_abmil` and checkpoint format 1.1 | ADR-32, ADR-41 | |
| R-08 | Composite `inference_id`; one pipeline-version bump, in Phase 9 | ADR-40 | |
| R-09 | TCGA-NSCLC cohort: GDC metadata labels, institution sites, balanced draw, site-disjoint test | ADR-35 | |
| R-10 | Site-preserved 5x3 CV for selection; one held-out unlock after the freeze | ADR-33, ADR-36, ADR-57 | |
| R-11 | Training configuration and its paper mapping | ADR-36, ADR-38 | ADR-36 records the pilot learning rate; ADR-38 the refit rule that replaced the refit early stopping |
| R-12 | v1 corpus allowlist, registry `sources/1.0`, dosage dropped at three layers | ADR-49, ADR-50 | |
| R-13 | Hydrated in-memory Qdrant, bge-m3 through Ollama, two-level index identity, chunker | ADR-30, ADR-51, ADR-53, ADR-55 | |
| R-14 | Hand-curated KG with a verbatim quote on every edge | ADR-52 | |
| R-15 | Pinned Qwen through Ollama, schema-constrained cite enum, code-written fixed blocks | ADR-28, ADR-29, ADR-47 | |
| R-16 | Structured answer contract; the UI renders text nodes and cite chips only | ADR-47, ADR-60 | |
| R-17 | Identifier prefixes and their derivations (`vec_`, `idx_`, `ins_`, `ans_`, `rep_`) | ADR-48, ADR-53, ADR-54, ADR-59 | each ADR fixes the derivation of the identifier it introduces |
| R-18 | Assistant and audit SQLite stores; raw LLM output never served | ADR-48 | ADR-48 covers the audit store and raw output; the assistant store layout is in ARCHITECTURE |
| R-19 | Server-rendered 1 px/cell heatmap PNG and keyed overlays | ADR-43 | |
| R-20 | WeasyPrint PDF in a torch-free cpu-lane worker | ADR-31, ADR-59 | |
| R-21 | In-house typed i18n; safety texts served by the backend; Vietnamese unverified until reviewed | ADR-44, ADR-60, ADR-61 | |
| R-22 | In-house evaluation harness; pinned NLI model; Selene as secondary judge | ADR-65, ADR-66 | |
| R-23 | Honesty levels mandatory on every requirement and reported number | SUMMARY only | a project-wide labelling rule, applied inside ADR-35, ADR-42 and ADR-64 rather than decided once |
| R-24 | Paper deviations documented, not hidden | ADR-41, ADR-42 | |
| R-25 | Paths resolve from `WSI_*` or the repository root, never from the working directory | ADR-34 | |
| R-26 | Order for every GPU consumer: lease, unload Ollama, check headroom, then CUDA | ADR-25, ADR-34 | |
| R-27 | Pseudonymous patient key in every output | ADR-35, ADR-58 | |
| R-28 | One public-payload leak scanner | ADR-26, ADR-35, ADR-58 | ADR-35 records the two-scanner gap; ADR-58 uses the scanner on the held-out outputs |
| R-29 | The tested checkpoint is the registered checkpoint | ADR-36, ADR-37, ADR-38, ADR-42, ADR-57, ADR-58, ADR-72 | ADR-72 check 3 compares the registry and evaluated weights hashes at release |
| R-30 | Model-confidence contract and `model_confidence()` helper | ADR-37, ADR-40 | |
| R-31 | One text normaliser; alias collisions fail the KG build | ADR-50, ADR-52 | |
| R-32 | Fixture and synthetic source prefixes and refusals | ADR-49, ADR-69 | |
| R-33 | Live-LLM tests behind the `ollama` pytest marker | SUMMARY only | a test-configuration convention (marker and `addopts`), not an architectural choice |
| R-34 | Answer render order | ADR-47, ADR-60 | |
| R-35 | The sanitised question travels with the generation request | ADR-46 | ADR-46 records the sanitiser; carrying it on the request and persisting it is not an ADR of its own |
| R-36 | One implementation of the paired statistics, delegated to by later phases | ADR-36, ADR-42 | |
| R-37 | GSD waves are per plan; every plan states `depends_on` | SUMMARY only | a planning-process rule, not a product decision |
| R-38 | The gold-set authorship label must be truthful | ADR-56, ADR-64 | ADR-64 extends the same honesty rule to label provenance |
| R-39 | One source for the dataset acknowledgement text | ADR-35 | |
| R-40 | Test isolation: every test Settings builder points at temporary directories | SUMMARY only | a test-suite rule enforced by fixtures and an autouse guard |
| R-41 | The Phase 5 training and evaluation contracts are authoritative; the test lock is content-keyed | ADR-33, ADR-36, ADR-57 | |
| R-42 | One path module and one environment policy | ADR-31, ADR-34 | |
| R-43 | Committed artefacts carry no internal identifiers | ADR-26, ADR-31, ADR-35 | |
| R-44 | One confidence display formatter | ADR-37, ADR-60 | |
| R-45 | A separate gate for fixture evidence | ADR-69 | |
| R-46 | RAG index verification ownership: public verifier and opener | ADR-53 | |
| R-47 | Refuse to persist results of a stale inference pipeline version | ADR-40 | |
| R-48 | No exceptions to the alias-collision rule | ADR-52 | |
| R-49 | One path to held-out attention | ADR-45, ADR-57 | |
| R-50 | One implementation of evidence I/O | ADR-47, ADR-54 | |
| R-51 | Offline reproduction of the corpus in a clean clone | SUMMARY only | the Phase 18 reproduction plans (18-15, 18-16, 18-31) are deferred (2026-10-28), so no reproduction is claimed; the registry commands it would call belong to ADR-49 |
| R-52 | Small contract details settled during reconciliation | SUMMARY only | a list of details, each owned by the ADR of its area (for example ADR-34 and ADR-53), not one decision |
