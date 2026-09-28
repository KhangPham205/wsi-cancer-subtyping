# Phase 8: Dual-path encoders & cohort features - Context

**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** ENC-01, ENC-02, ENC-03, ENC-04, ENC-05 · **Honesty target:** ENC-01 I+S+R · ENC-02 I+S+R · ENC-03 I+S · ENC-04 I+S+R · ENC-05 R. "R" means measured on CMU-1, on one 40× TCGA development slide, and over the full cohort (caches, throughput, VRAM, thermal behaviour). No TRAINED-ON-REAL claim is made: no feature is evaluated for classification in this phase. · **Depends on:** Phase 4 (SPK-03 timm spike, HYG-01 `.gitignore data/*`, HYG-02 MPP tolerance), Phase 5 (checkpoint 1.1 `encoders[]`, regression pins, `GpuLease` + Ollama unload + CUDA headroom check, `gpu_busy`), Phase 6 (cohort on disk, label CSV, task YAML, `slides_qc.csv`). Plan 08-03's cohort run also consumes Phase 7 outputs (`cohort_extractions_v1.json`, frozen `cv_split_v1.json`, resnet caches, the pilot JSON, `wsi_ai.datasets.cohort_batch`), following the Track-A order 6 → 7 → 8.

<domain>
## Phase Boundary

**Delivers** (D1, R-05, R-06):
1. Two metadata-only encoder specs, appended after the unchanged default `resnet50_trunc_imagenet`:
   - `convnextv2_tiny_in22k_imagenet`: timm `convnextv2_tiny.fcmae_ft_in22k_in1k`, CC-BY-NC-4.0;
   - `swin_tiny_in22k_imagenet`: timm `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k`, MIT.

   Each spec carries a pinned revision URL, the full SHA-256, the file size and the licence. timm goes in `[ml]` only.
2. An offline timm builder: timm is imported lazily, `HF_HUB_OFFLINE=1` is set, the 768-d GAP output is asserted, and a golden-embedding test catches timm code drift.
3. A weights CLI with `--accept-license`, an `accept` subcommand, a licence-acceptance record, and licence and size in `status`. CC-BY-NC weights count as *unavailable* until the licence is accepted.
4. A raw-uint8 dataset mode and a single device-agnostic preprocessing function: GPU bicubic-antialias resize 256→224 followed by ImageNet normalisation.
5. `extract_features_multi`: one patch read serves N encoders, and writes one cache per encoder. It skips cached encoders individually, splits on OOM per encoder, publishes all-or-nothing, and reports progress across all encoders.
6. The `feature_extraction` job and `POST /api/slides/{slide_id}/features/extract` accept `encoder_ids`; the legacy `encoder_id` still works. Jobs dedup on a composite key.
   - The encoder catalogue gains licence fields, and `ModelInfo` gains `encoder_ids`.
   - AnalysisPanel derives the required encoders from the selected model instead of `encoders[0]`.
7. Measured benchmarks on CMU-1 and on one 40× TCGA development slide (including a 30-min thermal run).
8. ConvNeXtV2 and Swin caches for every cohort slide, built on the **Phase 7 extraction IDs**. The phase produces a coverage registry and a failure report that is empty or explained.

**Explicitly NOT in this phase (owner):**
- `dual_path_abmil`, V1–V7, dual-path contract validation, training, the ablation, the deployed V4, and model-card licences → **Phase 9** (FUS-01..05).
- Multi-encoder inference → **Phase 9** (09-02, R-08). This covers predict extracting the missing roles, `bag_feature_key` in `inference_id`, `result.json` `encoder_ids`/`feature_cache_ids`, `class_contribution`, and the single `INFERENCE_PIPELINE_VERSION` bump. Phase 8 only adds an explicit refusal guard (D-33), which 09-02 removes.
- The Swin 2×2 spec (`swin_tiny_in22k_imagenet_avg2x2`, V7) and the ConvNeXtV2-Nano fallback are **not registered**. 09-CONTEXT lists V7 as optional/v2.
- `GpuLease`, Ollama unload and the headroom check → **Phase 5** (RUN-01). Job lanes, priority, lease acquisition in the worker `main()`, and cooperative yield in `prepare_features.py` → **Phase 14** (SVC-02).
- Cohort download, QC and labels → **Phase 6**. Cohort Phase 2 manifests, resnet caches, the extraction registry and the CV split → **Phase 7** (BAS-01/02).
- Heatmap, Screening tab, model-card UI and i18n of the AnalysisPanel strings → **Phase 10**.
- Pathology foundation encoders → **v2** (V2-01).
</domain>

<decisions>
## Implementation Decisions

### A. Interface audit
- **D-01.** 08-01 Task 0 reads the Phase 4/5/6/7 SUMMARY files and records in `08-01-SUMMARY.md` the real symbols and paths below. The decisions in this file use the *expected* names; adapt them to the audited names without changing semantics.
  - The SPK-03 benchmark JSON path and the installed timm version.
  - The `wsi_ai.runtime.gpu_lease` API. Expected names, as in 14-CONTEXT's D-01 table:
    - `GpuLease(lock_path, *, holder_kind, holder_id, purpose)`;
    - `GpuBusyError` (`error_code="gpu_busy"`);
    - `unload_ollama_models(host, timeout_s=10.0)`;
    - `check_cuda_headroom(required_bytes, retry_s=30)`.
  - Where Phase 5 wired the lease and unload for the `feature_extraction` kind.
  - The checkpoint-1.1 accessor for `encoders[]`, and whether `CheckpointContract.summary()` emits `encoder_ids`.
  - The Phase 7 `prepare_features.py` flags (`--gpu-lease`, `--partition`, `--mpp-tolerance`, `--allow-cpu`, `--slide-ids`, `--limit`, exit code 75).
  - The `wsi_ai.datasets.cohort_batch` functions.
  - The registry paths under `data/splits/tcga_nsclc_luad_lusc/`.

### B. Encoder registry (ENC-01; R-05; values VERIFIED in VISION §2.1/§2.4 on 2026-09-28)
- **D-02.** Append to `ENCODER_SPECS` (`src/ai/wsi_ai/features/encoder_specs.py:85-111`) in this order, after resnet.
  - Common values for both: `encoder_version="1.0.0"`, `category="ImageNet-pretrained engineering baseline"`, `pretraining_domain="natural_images"`, `embedding_dim=768`, `library="timm"`, `weights_filename="model.safetensors"`, and `preprocessing=DUAL_PATH_PREPROCESSING` (D-07).
  - `notes` reads: "AGDPF-WSI branch (D1); frozen ImageNet backbone; not a pathology foundation model; 256→224 resize keeps the full field of view (≈0.571 µm/px)."

  | field | `convnextv2_tiny_in22k_imagenet` | `swin_tiny_in22k_imagenet` |
  |---|---|---|
  | `library_model_name` | `convnextv2_tiny.fcmae_ft_in22k_in1k` | `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` |
  | `weights_url` | `https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k/resolve/b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817/model.safetensors` | `https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k/resolve/d80a6aa3419a7f825d780d7dfe7fbf78f4a65039/model.safetensors` |
  | `weights_revision` | `b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817` | `d80a6aa3419a7f825d780d7dfe7fbf78f4a65039` |
  | `weights_sha256_prefix` (full 64-hex) | `6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9` | `ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f` |
  | `weights_size_bytes` | 114561694 | 114286722 |
  | `license` | `CC-BY-NC-4.0 (Meta ConvNeXt-V2 ImageNet weights; non-commercial use only)` | `MIT (Microsoft Swin Transformer weights via timm)` |
  | `license_id` / `license_requires_acceptance` | `cc-by-nc-4.0` / `True` | `mit` / `False` |
  | `license_url` | `https://creativecommons.org/licenses/by-nc/4.0/` | `https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` |
  | `pooling` | `gap_prelogits` (GAP + head LayerNorm) | `gap` (final LN, then GAP) |
  | `display_name` | `ConvNeXt V2-Tiny (FCMAE, IN-22k→1k) — dual-path CNN branch` | `Swin-T (IN-22k→1k) — dual-path transformer branch` |
  | `source` | `timm/convnextv2_tiny.fcmae_ft_in22k_in1k@b1dd4623 (Hugging Face)` | `timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k@d80a6aa3 (Hugging Face)` |
- **D-03.** `DEFAULT_ENCODER_ID` stays `resnet50_trunc_imagenet` (`:113`), and `FeatureExtractionRequest.encoder_id` keeps its default (`schemas/analysis.py:104`). Specs are only appended, because `test_catalogues_without_weights_or_models` asserts `encoders[0]` is the default (`src/backend/tests/test_analysis_api.py:98-103`).
  - The resnet spec gains only descriptive values: `library="torchvision"`, `license_id="bsd-3-clause"`. Its other new fields stay at their defaults.
- **D-04.** ConvNeXtV2-Nano and Swin avg2x2 are not registered. The Nano spec is a contingency that needs a user decision and an ADR (D-43), because it changes V1 to 640-d.

### C. Spec and preprocessing contract (cache-identity safety; R-06; CODEBASE F6/F7/§5)
- **D-05.** New `EncoderSpec` fields are appended after `notes`, all with defaults:
  `library: str = "torchvision"`, `library_model_name: str | None = None`, `weights_revision: str | None = None`, `weights_size_bytes: int | None = None`, `license_id: str | None = None`, `license_url: str | None = None`, `license_requires_acceptance: bool = False`, `pooling: str = "gap"`, `auto_precision: str | None = None` (D-18).
  - `EncoderSpec` is never hashed. `FeatureCacheIdentity` hashes only id, version, weights sha and preprocessing fingerprint (`feature_store.py:66-105`), and `EncoderSpec.to_dict()` (`encoder_specs.py:79-82`) has no other caller.
  - A spec test asserts that `library == "timm"` implies a `.safetensors` file, a `library_model_name`, and a 64-hex sha.
- **D-06.** Full pinning reuses `weights_sha256_prefix`, which holds the full 64-hex digest. `startswith` (`encoder_specs.py:167`) then means equality, and `torch.hub` `hash_prefix` (`weights.py:42-44`) compares the full digest. There is no rename and no new hash field.
- **D-07.** `PreprocessingConfig` (`encoder_specs.py:37-57`) gains `antialias: bool | None = None` and `resize_backend: str | None = None`, with allowed values `None`, `"pil"` and `"torch"`.
  - `to_dict()` drops **only these two keys** when they are None. `resize_to: None` stays serialised for resnet.
  - Constant: `DUAL_PATH_PREPROCESSING = PreprocessingConfig(resize_to=224, interpolation="bicubic", mean=IMAGENET_MEAN, std=IMAGENET_STD, antialias=True, resize_backend="torch")`.
  - Pinned fingerprints, **computed today** by hashing the planned dicts with the existing `fingerprint()` rule:
    - resnet `527fffca099d25b1` (unchanged);
    - both new encoders `9762f2843cec838d`. If the implementation changes the dict, re-pin it and record why.
  - `__post_init__` validation, which raises ValueError:
    - `resize_backend == "torch"` requires `resize_to` and `interpolation ∈ {bilinear, bicubic}`;
    - `antialias is not None` requires `resize_backend == "torch"`.
  - `FeatureCacheIdentity`, `FEATURE_ALGORITHM_VERSION = "1.0.0"` (`feature_store.py:49`) and `FEATURE_FORMAT_VERSION` are **not changed**. The CMU-1 cache `feat_4f087f39734f8c14` (`data/processed/slide_f1b85e66658ec8c9/features/`, manifest `ext_8517d0cebf0b6e74`, 4,524 × 1024, inspected today) must stay reproducible.
- **D-08.** `preprocess_uint8_batch(batch: torch.Tensor, config: PreprocessingConfig) -> torch.Tensor` in `src/ai/wsi_ai/features/encoder.py` is the only implementation of new-encoder preprocessing. It runs on the batch's device, in fp32, outside autocast.
  1. Input `[B,3,H,W]` uint8 → `x.float() / 255`.
  2. If `resize_to` is set and ≠ H or W: `F.interpolate(x, size=(r, r), mode=config.interpolation, antialias=bool(config.antialias), align_corners=False).clamp_(0, 1)`.
  3. `(x - mean) / std`.

  Rules around it:
  - A config with `resize_to` set and `resize_backend in (None, "pil")` raises `UnsupportedPreprocessingError(EncoderUnavailableError)`, a new class in `encoder.py`. With `resize_to=None` (resnet) the batch is accepted: it is only normalised, which is the same arithmetic as `preprocess_patch`.
  - `preprocess_patch` (`encoder.py:50-61`) keeps its PIL path for legacy specs. For `resize_backend == "torch"` it converts the patch to a 1-batch uint8 tensor and calls `preprocess_uint8_batch` on CPU, so previews and tests share one code path.
- **D-09 (VISION §3, R-24).**
  - Resize 256→224 keeps 100 % of the field of view, at an effective 0.571 µm/px.
  - No centre crop. There is no new 224-px manifest; one Phase 2 manifest serves every encoder.
  - No stain normalisation and no augmentation (P5).
  - The double resample (Phase 2 LANCZOS, then bicubic) is accepted and documented, and so is the missing re-quantisation to uint8 after the resize.

### D. timm builder and offline loading (ENC-01, ENC-04)
- **D-10.** `src/ai/pyproject.toml` `[ml]` (`:24-27`) gains `"timm>=1.0.30,<1.1"` and `"safetensors>=0.4"`. safetensors is declared explicitly because the tests call `safetensors.torch.save_file`. Neither package is ever a core dependency. `encoder_specs.py`, `feature_store.py`, `weights.py` (top level) and everything the API imports stay free of torch and timm.
- **D-11.** New torch module `src/ai/wsi_ai/features/timm_backbones.py`. Only `load_encoder` imports it, and only lazily.
  - At module top, **before** `import timm`, assign `os.environ["HF_HUB_OFFLINE"] = "1"` and `os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"`. This is a plain assignment, not `setdefault`: the worker never needs the Hub.
  - `build_timm_backbone(spec: EncoderSpec, weights_path: Path) -> nn.Module` does three things:
    1. `timm.create_model(spec.library_model_name, pretrained=True, pretrained_cfg_overlay={"file": str(weights_path)})`. This is a strict load of the 1000-class checkpoint through timm's `checkpoint_filter_fn`, and safetensors is read without pickle (VISION §2.5).
    2. `model.reset_classifier(0)`.
    3. Wrap the model in `TimmPooledBackbone(nn.Module)`, whose `forward(x)` returns `model.forward_head(model.forward_features(x), pre_logits=True)`, shape `[B,768]`.
  - `pooling ∉ {gap, gap_prelogits}` raises `EncoderUnavailableError`.
  - The shape is enforced by the existing check at `encoder.py:115-118`. That both models yield exactly 768-d through `forward_head(pre_logits=True)` on timm 1.0.x is **UNVERIFIED** until SPK-03 and the tests confirm it.
- **D-12.** `load_encoder` (`encoder.py:156-175`) checks availability first: sha, then licence (D-15). It then dispatches on `spec.library`:
  - `"timm"` → `build_timm_backbone`;
  - the resnet branch (`:164-171`) is unchanged;
  - anything else → `EncoderUnavailableError` (`:172-173`).
- **D-13.** `extractor.software_versions()` (`extractor.py:250-269`) adds `timm` and `safetensors` through `importlib.metadata.version()`, which does not import them; the value is None if absent.
  - The golden file `src/ai/tests/data/encoder_golden.json` is committed and holds numbers only. Per encoder it records: weights sha256, timm and torch versions, and the recipe (`torch.Generator().manual_seed(1234)`, uint8 `[2,3,256,256]` → `preprocess_uint8_batch` → CPU fp32 forward).
  - Stored values: `row_l2[2]`, `row_sum[2]` and `row0_first8[8]`. They are compared with atol 1e-4 / rtol 1e-4.
  - The file is written once with `WSI_TEST_WRITE_GOLDEN=1` and compared on every other run.
  - Rule: a timm upgrade that breaks the golden test requires bumping `encoder_version`, which changes `feature_id` on purpose.

### E. Weights CLI and licence acceptance ("reported, never bypassed")
- **D-14.** The CLI is `python -m wsi_ai.features.weights download --encoder ID --dest DIR [--accept-license LICENSE_ID]`.
  - If `spec.license_requires_acceptance` and the flag does not equal `spec.license_id` (case-insensitive), the CLI prints the notice to stderr and **exits 3 before any network access**. The notice gives the licence, `license_url`, `source`, and "non-commercial use only; any checkpoint trained on these features inherits the restriction".
  - Exit codes: 0 installed or already verified · 2 verification or download failure · 3 licence not accepted.
  - The flag is optional for non-NC specs.
- **D-15.** The acceptance record is `DIR/<encoder_id>/LICENSE_ACCEPTED.json`, written atomically (tmp + `os.replace`) after a verified install.
  - Schema `license-acceptance/1.0`: `{encoder_id, license_id, license, license_url, weights_url, weights_sha256, accepted_at (UTC ISO), accepted_via: "download"|"accept"}`.
  - `encoder_availability` (`encoder_specs.py:151-172`, torch-free) adds `license_accepted: bool | None`, which is None when no acceptance is needed. The record counts only if its `weights_sha256` equals the installed file's digest.
  - Reason precedence: not installed → checksum failed → licence not accepted. The last reason reads "Licence cc-by-nc-4.0 has not been accepted. Run: python -m wsi_ai.features.weights accept --encoder ID --dest <weights_dir> --accept-license cc-by-nc-4.0". No reason ever contains a filesystem path.
  - `accept --encoder ID --dest DIR --accept-license ID` verifies a file already in place (for example a copy from the Phase 4 spike) and writes the record.
- **D-16.** `status --dest DIR` prints a JSON list: the availability keys plus `license`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted`, `expected_size_bytes`, `installed_size_bytes`, `weights_revision`, `library` and `library_model_name`.
- **D-17.** Downloads and layout.
  - Layout: `data/models/encoders/<encoder_id>/model.safetensors`. It is git-ignored (`data/models/`, `.gitignore:230`) and never committed.
  - `download` keeps `torch.hub.download_url_to_file(url, dst, hash_prefix=<full sha>)`.
  - If the HF 302 → CDN redirect is not followed (**UNVERIFIED**; CODEBASE §6), replace it inside `weights.py` with a stdlib `urllib.request` streaming downloader with the same semantics: tmp file, streamed sha256, size check, `os.replace`.
  - There is never a retry against another revision, and the loader never downloads.

### F. Precision (ENC-04)
- **D-18.** Default precision stays `auto`, which means fp16 autocast on CUDA (`runtime/device.py:92-109`). For each encoder, the effective precision is `spec.auto_precision` when `config.precision == "auto"`, the device is CUDA and `auto_precision` is set; otherwise it is `config.precision`.
  - Gate: for each encoder, the minimum per-patch cosine between fp16 and fp32 embeddings on ≥ 256 real CMU-1 patches must be ≥ 0.999.
  - If an encoder fails, set `auto_precision="bf16"` on that spec (Ampere supports it) and record an ADR. The test then asserts bf16 ≥ 0.999.
  - If bf16 also fails, set `auto_precision="fp32"` and record the throughput cost.
  - Precision is runtime-only (ADR-19) and is recorded per encoder.

### G. Raw dataset and multi-encoder extraction (ENC-02)
- **D-19.** New signature: `ManifestPatchDataset(slide_path, manifest, preprocessing: PreprocessingConfig | None = None, indices=None, *, raw: bool = False)` (`patch_dataset.py:30-58`). Positional callers (`extractor.py:140`, benchmark `:45,:60`) keep working.
  - With `raw=True`, `__getitem__` returns `(torch.from_numpy(np.asarray(read_patch(...), np.uint8)).permute(2,0,1).contiguous(), row)`: the exact Phase 2 pixels.
  - With `raw=False`, behaviour is unchanged, and a missing `preprocessing` raises ValueError.
- **D-20.** `extract_features_multi(*, slide_path, current_slide_version, manifest, encoders: Sequence[Encoder], processed_dir, config: FeatureExtractionConfig, progress=None, force=False) -> list[ExtractionOutcome]` goes in `extractor.py` and returns outcomes in input order.
  - Preconditions:
    - the stale and empty checks of `extractor.py:117-123`;
    - unique `encoder_id`s (ValueError otherwise);
    - one shared `resolved_device.device`;
    - every encoder has `resize_to is None or resize_backend == "torch"`, otherwise `UnsupportedPreprocessingError`.
  - Encoders whose cache hits are skipped, using `find_feature_cache` as in `:126-134`. If every encoder hits, the function emits `progress("cache_hit", n, n)` and returns **without building a DataLoader**.
  - New constant: `MULTI_ENCODER_MIN_FREE_BYTES = 2 * 2**30` (VISION §7.3).
- **D-21.** Loop. One raw DataLoader uses the kwargs of `extractor.py:141-153`. For each batch:
  1. Move the uint8 batch to the device **once** (`non_blocking` when pinned).
  2. Preprocess **once per distinct preprocessing fingerprint**: ConvNeXtV2 and Swin share `9762f2843cec838d`.
  3. For each missing encoder, call the existing `_encode_resilient(enc, x, autocast_i, config, stats_i)` (`extractor.py:221-247`) with per-encoder autocast (D-18) and **per-encoder stats**. The OOM split therefore applies per encoder and per batch.
  4. `writer_i.write_batch(rows.numpy(), emb.cpu().numpy())`.

  An OOM during preprocessing raises `ExtractionOOMError` with no split. The multi path never sets `cudnn.benchmark` unless D-40's measurement triggers the discretion rule.
- **D-22.** `FeatureCacheWriter` (`feature_store.py:299-452`) gets two new methods, and `commit(runtime)` becomes `finalize(runtime)` followed by `publish()`, so its behaviour is unchanged.
  - `finalize(runtime)`: checks that every row was written, flushes and closes the h5 file, and writes the manifest JSON into the tmp dir.
  - `publish() -> FeatureCacheEntry`: runs `atomic_publish_dir`, releases the lock, then re-opens and verifies the cache.
  - The multi extractor opens all writers in an `ExitStack`, so each writer holds its own per-feature lock. An error in the loop or in any `finalize` aborts **every** writer, and nothing is published.
  - Publishing starts only after all writers are finalized, and runs in input order.
  - Documented semantics: if the process dies between two publishes, it leaves complete, independently valid caches plus `.tmp-*`, and a rerun cache-hits the finished ones.
  - A busy lock raises `FeatureCacheBusyError`, and every writer is aborted.
- **D-23.** Progress: `("loading_encoder", i, k)` while encoders load; `("feature_extraction", done, patch_count)`, where `done` counts patches that **all** missing encoders have embedded. This is the unit the UI shows (`AnalysisPanel.tsx:311`). Progress still goes through the existing `ThrottledProgress` (`analysis_worker.py:34-49`).
- **D-24.** Each cache's runtime block keeps the keys of `extractor.py:191-211`.
  - Per-encoder values: `precision`, `oom_events`, `smallest_batch_used`, `encode_seconds` (forward + `.cpu()`).
  - Pass-wide values: `runtime_seconds`, `patches_per_second`, `main_process_wait_for_data_seconds`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes`, `software`.
  - Added: `multi_encoder_pass: {pass_id: uuid4().hex[:16], written_encoder_ids, cache_hit_encoder_ids, shared_read: true, rows_loaded, preprocess_seconds}`.
  - The feature manifest's `encoder` metadata additionally gets `library`, `library_model_name`, `weights_revision`, `license_id` and `pooling`. These keys are written **only by the multi path**, and none of them is a path.
- **D-25.** `extract_features` (`extractor.py:105-218`) delegates to `extract_features_multi([encoder], …)[0]` when `encoder.preprocessing.resize_backend == "torch"`. Otherwise its body is **unchanged**, so Phase 3 behaviour and tests stay identical. The single-encoder inference path (`inference/pipeline.py:123`) therefore works for new-encoder caches with no Phase 8 edit.

### H. Worker job (ENC-03)
- **D-26.** The kind stays `feature_extraction` (`analysis_worker.py:29-31`), with no new job type.
  - Spec: `encoder_ids: list[str]` (≤ 4, unique) and `feature_ids: list[str]`, aligned with each other. The legacy `encoder_id` is kept and equals `encoder_ids[0]`. The worker reads `spec.get("encoder_ids") or [spec["encoder_id"]]`.
  - Result: the legacy part-0 keys (`feature_id, cache_hit, patch_count, embedding_dim, encoder_id, extraction_id, runtime`), plus `feature_ids, encoder_ids, cache_hits, embedding_dims` in spec order.
- **D-27.** Changes to `run_feature_extraction_job` (`:60-104`):
  1. Resolve specs and availability for **all** ids, then compute identities and hits before loading any network.
  2. Check that the recomputed `feature_ids == spec["feature_ids"]`. On mismatch, raise `EncoderUnavailableError("Installed encoder weights changed after the job was submitted.")`.
  3. Handle CPU fallback: if `resolve_device` fell back to CPU (`fallback_reason` set) and any timm encoder is requested, raise `DeviceUnavailableError`, with a message saying that `device=cpu` must be set explicitly to force CPU. This never happens silently.
  4. On CUDA with any timm encoder, call Phase 5 `check_cuda_headroom(MULTI_ENCODER_MIN_FREE_BYTES)` before loading. Failure raises `gpu_busy`.
  5. Load only the missing encoders, then call `extract_features_multi`. In `finally`, delete the encoders and call `release_cuda_memory()`.

  Lease acquisition and Ollama unload stay wherever Phase 5 wired them for this job kind; Phase 14 later moves them into `main()`. **Phase 8 adds no second lease acquisition.**
- **D-28.** `classify_error` (`:136-176`) gets **no new code**. `UnsupportedPreprocessingError` and licence-not-accepted both surface as `encoder_unavailable` through the existing `EncoderUnavailableError` row. `gpu_busy` is mapped by Phase 5.

### I. Backend API (ENC-03)
- **D-29.** `FeatureExtractionRequest` (`schemas/analysis.py:102-104`) gains `encoder_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)`.
  - Items must match `^[a-z0-9][a-z0-9_]{0,63}$` and be unique.
  - A `model_validator` rejects a request that sets **both** `encoder_id` (explicitly, via `model_fields_set`) and `encoder_ids`.
  - Validation failures return FastAPI's default 422. Unknown ids return 422 `unknown_encoder` (`errors.py:99-101`), and unavailable encoders return 409 `encoder_unavailable` (`:104-106`), naming the first failing id.
- **D-30.** `submit_feature_extraction` (`analysis_service.py:224-247`):
  - `ids = req.encoder_ids or [req.encoder_id]`. It validates every id with `_encoder()` (`:191-199`), then computes identities and hits.
  - If all hit, it returns 200 COMPLETED.
  - Otherwise it submits **one** job whose dedup key is `feature_job_key(missing_feature_ids)`. This new torch-free helper in `feature_store.py` returns `"+".join(sorted(set(ids)))`, or the id itself when there is one, so single-encoder keys are unchanged.
  - The spec carries the missing encoders only, in request order.
  - Behaviour of the key: a repeat request, or a superset whose extra parts are cached, maps to the same job. Overlapping but different sets create separate jobs. That is safe because the GPU runs one job at a time (max 1) and the later job cache-hits.
- **D-31.** Response and schema additions, all optional with defaults, and mirrored in `src/frontend/src/services/api.ts`:
  - `FeatureStatusResponse` (`:119-126`, TS `:323-331`) gains `feature_ids: list[str] = []`, `encoder_ids: list[str] = []` and `caches: list[FeatureCacheInfo] = []`, in request order. `feature_id`, `encoder_id` and `cache` stay as part 0.
  - `EncoderInfo` (`:47-57`, TS `:265-276`) gains `library`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted` and `weights_size_bytes`.
  - `ModelInfo` (`:60-72`, TS `:278-291`) gains `encoder_ids: list[str] = []`. The value is `summary().get("encoder_ids")`, falling back to `[encoder_id]` if one is set. If Phase 5 did not add `encoder_ids` to `CheckpointContract.summary()` (`checkpoint.py:149-165`), 08-02 adds it there, torch-free.
- **D-32.** `get_feature` (`:249-267`) falls back to `JobService.latest_for_feature(feature_id)`, which calls the new `JobStore.latest_containing(token, job_type="feature_extraction")`.
  - SQL: `WHERE job_type = ? AND (dedup_key = ? OR instr('+' || dedup_key || '+', '+' || ? || '+') > 0) ORDER BY created_at DESC, rowid DESC LIMIT 1`.
  - It runs only after `FEATURE_ID_PATTERN` validation.
  - The encoder id is looked up as `spec["encoder_ids"][spec["feature_ids"].index(feature_id)]`, falling back to `spec["encoder_id"]`.
- **D-33.** A refusal guard stays in place until Phase 9. `submit_prediction` (`:270-311`) raises `IncompatibleModelError` (422 `incompatible_model`) with the message "Multi-encoder inference is not available in this version." when the contract has more than one `encoders[]` entry. `run_slide_inference` raises the same message as `IncompatibleCheckpointError`. This stops `contract.encoder` (= part 0, `:284`, `pipeline.py:94-103`) from being used silently. 09-02 removes both guards.
- **D-34.** No new `WSI_` settings, so `.env.example` (blocked for agents) needs no edit. `HF_HUB_OFFLINE` is set in code (D-11).

### J. Frontend (ENC-03)
- **D-35.** In `AnalysisPanel.tsx`, `const encoder = status?.encoders[0]` (`:83`) becomes `requiredEncoderIds`. Its value is:
  1. `selectedModel.encoder_ids` if non-empty;
  2. else `[selectedModel.encoder_id]` if set;
  3. else `[status.encoders[0].encoder_id]`, the default encoder the API lists first.

  Readiness means "every required encoder is available". It replaces `encoderReady` (`:105`), which gates Extract (`:227`) and Predict (`:267`). Features are ready only when a cache exists for every (extraction_id, encoder_id) pair (`:91-94`).
- **D-36.** Request body. With one required encoder it is exactly `{extraction_id, encoder_id}`, which keeps the existing vitest assertion (`AnalysisPanel.test.tsx:98-101`). With several it is `{extraction_id, encoder_ids: [all required]}`; the backend skips the hits. `startFeatureExtraction` (`api.ts:404-409`) accepts `encoder_ids?`.
- **D-37.** The Features section shows one row per required encoder, `data-testid="analysis-encoder-row-<encoder_id>"`, with display_name, category badge and cache status.
  - Encoders with `license_requires_acceptance` get `data-testid="analysis-license-badge-<encoder_id>"` with the text "Non-commercial licence: CC-BY-NC-4.0".
  - The existing testids `analysis-encoder-unavailable`, `analysis-features-ready`, `analysis-features-missing` and `analysis-extract-features` are kept.
  - Strings stay English; Phase 10 moves them to i18n.

### K. Experiments, benchmarks and the cohort run (ENC-05)
- **D-38.** `experiments/prepare_features.py` changes, on top of Phase 7's flags:
  - **Repeatable `--encoder-id`.** `action="append"`, default None, filled with `[DEFAULT_ENCODER_ID]` after parsing (this avoids the argparse append-to-default bug). Duplicates exit 2. All encoders load once (`:130`), and each slide calls `extract_features_multi` instead of `:144-146`.
  - **`--extractions-in PATH`** (Phase 7's `cohort_extractions_v1.json`, schema `cohort-extractions/1.0`).
    - For each slide, the CLI computes the extraction id exactly as `prepare_manifest` (`:53-83`) does, but **never writes**.
    - It fails with `manifest_mismatch` if the id differs from the registry, and with `manifest_missing` if the directory or manifest is absent or stale.
    - This guarantees the Phase 7 grid, and with it the CTR-02 alignment.
  - **`--split-file PATH`.** The file must match its `.sha256` sidecar, which Phase 7 writes; otherwise the CLI exits 2. The sha256 is recorded in the report (EVALUATION §3.2: the split is frozen before new-encoder extraction).
  - **`--verify-only`.** Loads no encoders and no torch model (D-39).
  - **`--features-out PATH`**, used together with `--verify-only`.
  - **`--min-free-gb 20`.** The CLI refuses to start below this much free disk.
  - **Lease.** Phase 7's `--gpu-lease {auto,on,off}` acquires the lease once, before CUDA init, for the whole run (07-CONTEXT D-06). Phase 14 adds the yield.
  - **Report rows** gain `feature_ids {encoder_id: feat_id}`, `cache_hits {…}`, per-encoder `encode_seconds` and `error_code`. Error codes come from Phase 7's `cohort_batch.classify_failure`, which Phase 8 extends with `manifest_missing`, `manifest_mismatch`, `encoder_unavailable`, `device_unavailable` and `gpu_busy`.
  - Exit codes: 0 · 1 some slides failed · 2 usage/config · 75 `gpu_busy`.
- **D-39.** Verification and the registry. New torch-free function `verify_cohort_features(processed_dir, extraction_rows, encoder_identities) -> dict` in `src/ai/wsi_ai/datasets/cohort_batch.py`.
  - Per slide, it requires exactly one completed cache per encoder, with identical `extraction_id`, `manifest_fingerprint`, `slide_version` and `patch_count`, checked through `open_feature_cache` validation.
  - Output `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (git-ignored), schema `cohort-features/1.0`: `{task_id, dataset_sha256, cohort_extractions_sha256, cv_split_sha256, created_at, encoders:[{encoder_id, encoder_version, weights_sha256, preprocessing_fingerprint, embedding_dim, license_id}], slides:[{slide_id, partition, extraction_id, patch_count, feature_ids:{…}, status: ok|missing|misaligned, error_code}], summary:{n_slides, n_ok, n_failed, bytes_by_encoder}}`.
  - It contains no paths, file names or barcodes.
- **D-40.** `experiments/benchmarks/benchmark_feature_extraction.py` changes. The benchmark imports `wsi_ai` functions only; there is no duplicated extraction logic.
  - `--encoder-id` becomes repeatable, replacing the hard-coded `DEFAULT_ENCODER_ID` at `:35,:58,:106,:142`.
  - **`--multi`**, in raw mode, measures:
    - read throughput with 0, 2 and 4 workers;
    - each single encoder;
    - the dual pair (ConvNeXtV2 + Swin);
    - the triple set, at bs 32 (`--batch-sizes 32,64` and `--num-workers-list 2,4` are optional).
  - It then runs a cold triple `extract_features_multi` into a temp `--processed-dir`, measures the cache-hit time, and measures precision parity (fp32 vs the D-18 precision, 256 seeded rows).
  - `--expect-feature-id resnet50_trunc_imagenet=feat_…` asserts the ID is unchanged. `--compare-cache DIR` reports the min and mean cosine of resnet embeddings against the existing cache.
  - `--thermal-minutes N` loops the dual config over the slide. Every 30 s it records the window's patches/s and `nvidia-smi --query-gpu=temperature.gpu,clocks.sm,power.draw,utilization.gpu --format=csv,noheader,nounits` (this query works on this machine today).
  - `--auto-select 40x --task-config … --extractions-in … --qc-csv …` picks the TCGA slide by the D-42 rule.
  - Phase 7's `--gpu-lease` semantics apply.
  - `"slide": args.slide.name` (`:108`) is replaced by `slide_id` everywhere.
- **D-41.** Committed artifacts hold measurements only: `experiments/benchmarks/phase8_multi_encoder_cmu1.json` and `experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, schema `phase8_multi_encoder_benchmark/1.0`.
  - Top-level keys: `honesty_level: "REAL-VERIFIED"`, `measured_at`, `slide_id`, `extraction_id`, `patch_count`, `slide{mpp_x, mag_class, objective_power, compression}`, `host`, `software`, `gpu_idle_snapshot`, `lease{used, wait_seconds, hold_seconds}` and `read_throughput[]`.
  - `configs[]`: `{encoders, batch_size, num_workers, precision{}, patches, seconds, patches_per_second, read_wait_share, per_encoder_encode_seconds{}, preprocess_seconds, peak_gpu_memory_allocated_mib, peak_gpu_memory_reserved_mib, process_peak_rss_mib}`.
  - `full_extraction`: `{cold_wall_seconds, cache_hit_seconds, rows_loaded, feature_ids{}, cache_size_mb{}, runtime{}}`.
  - Parity and thermal: `resnet_parity{expected_feature_id, feature_id_equal, min_cos, mean_cos}|null`, `precision_parity{enc:{rows, candidate, min_cos, mean_cos, passes}}`, and `thermal{minutes, samples[], rate_first_5min, rate_last_5min, drift_pct}|null`.
  - Also `cohort_projection{total_patches, projected_hours_dual}|null` and `comparison_to_research`, which holds the VISION §7.1 numbers.
  - `read_wait_share = main_process_wait_for_data_seconds / runtime_seconds`. **No slide file name, barcode or path** is written (DATA-06).
- **D-42.** 40× slide selection. New `select_benchmark_slide(qc_rows, extraction_rows, *, mag_class="40x", compression="JPEG") -> str` in `cohort_batch.py`.
  - Candidates: `partition == "dev"`, `qc_status == ok`, matching `mag_class` and `compression`, extraction status ok.
  - It picks the candidate whose `patch_count` is closest to the candidates' median, breaking ties by the smallest `slide_id`.
  - If there is no JPEG candidate, compression is ignored. If there is still none, the result is BLOCKED and reported.
  - Test slides are never used.
- **D-43.** Cohort run protocol: **user-run, overnight**.
  - Preconditions:
    - Phase 7's `cohort_extractions_v1.json` lists every cohort slide as ok, and `cv_split_v1.json` is frozen;
    - both new encoders are `available` with the licence accepted;
    - the 40× benchmark is done;
    - Ollama is idle;
    - the laptop is on AC power in performance mode.
  - Settings: batch 32, precision `auto` (D-18), `--partition all`, since test features are extracted label-free, as in 07-CONTEXT D-03.
  - `--num-workers 4` if the 40× `read_wait_share` at 2 workers is > 0.10 and peak RSS at 4 workers is ≤ 3.5 GiB; otherwise 2.
  - Pass all three encoders. resnet cache-hits, so only the dual pass runs.
  - If `cohort_projection.projected_hours_dual` is > 8 h, the default is to split the run across nights with Phase 7's `--slide-ids`/`--limit`. Nano (D-04) is used only with a user decision and an ADR.
  - To resume, rerun the identical command; cached encoders are skipped.
  - Outputs: `experiments/runs/features_tcga_nsclc_v1/{prepare_report.json, verify_report.json, failures.json}` (git-ignored) and `cohort_features_v1.json`.
- **D-44.** `docs/phase8-report.md` is written in English. It puts an honesty label (MEASURED/REAL-VERIFIED vs E) on every number.
  - Contents: measured vs VISION §7.1 tables, the precision decision, the chosen cohort parameters, wall time and lease hold time, storage used, and the failure table using slide_id only.
  - It makes no classification claims.

### L. Docs and ADRs
- **D-45.** One ADR: "Dual-path frozen encoders: IN-22k matched ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction". It takes the next free number in `docs/DECISIONS.md`, which currently ends at ADR-24. **ADR-25 is not used**; 14-03 reserves it.
  - A conditional ADR is added only for a bf16/fp32 precision change (D-18) or for Nano (D-04).
  - Docs to update: `docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md`, `experiments/README.md`, `docs/TODO.md`, `AGENTS.md` and a README licence note (see the exit checklist).

### Claude's Discretion
- Internal helper names beyond the public signatures above, and whether `TimmPooledBackbone` lives in `timm_backbones.py` or `encoder.py`.
- The architectures used by the synthetic offline-load test. Suggested: random-init `swin_tiny_patch4_window7_224` and `convnextv2_atto` (or `convnextv2_tiny`) saved to tmp safetensors with a synthetic spec. Whether `convnextv2_atto` exists in the installed timm is **UNVERIFIED**.
- The stdlib downloader of D-17: implement it only if the redirect fails.
- `cudnn.benchmark`: measure on/off once on CMU-1. If it gains ≥ 10 %, enable it inside `extract_features_multi` on CUDA and record it in the runtime block (runtime-only, ADR-19).
- An extra J2K read-throughput measurement on one development slide, if present, recorded as an additional `configs[]` entry.
- Benchmark subset sizes, sampling cadence (≤ 60 s) and the JSON layout beyond the required keys.
- Memoising the `LICENSE_ACCEPTED.json` read by mtime. AnalysisPanel markup and CSS within the D-35..D-37 testids.
- Whether `--verify-only` also checksums the h5 files: optional, and slow.
</decisions>

<plan_breakdown>
## Plan Breakdown

### 08-01: Encoder specs + timm builders + weights CLI + offline-load tests
- **Objective:** Register the two pinned, licensed timm encoders without changing any existing ID. Load them offline through one preprocessing function. Gate the NC weights behind explicit acceptance. Settle fp16 vs bf16 on real patches.
- **Requirements:** ENC-01 (I,S,R). ENC-04: no-network load, dims, golden, wrong sha, fp16 cosine. The API import-guard part of ENC-04 is finished in 08-02.
- **Files to modify:** `src/ai/pyproject.toml`, `src/ai/wsi_ai/features/{encoder_specs,encoder,weights,extractor}.py` (`extractor.py` only in `software_versions`), `src/ai/tests/conftest.py`, `docs/DEV_GUIDE.md` §Encoder weights.
- **Files to create:** `src/ai/wsi_ai/features/timm_backbones.py`, `src/ai/tests/test_encoder_specs_dual.py`, `src/ai/tests/test_timm_encoders.py`, `src/ai/tests/data/encoder_golden.json` (written in task 8).
- **Tasks:**
  0. Interface audit (D-01). Verify: `08-01-SUMMARY.md` table filled in.
  1. Add the timm/safetensors pins (D-10) and run `pip install -e "../ai[ml,dev]"`. Verify: `python -c "import timm; print(timm.__version__)"` is in range and matches SPK-03.
  2. `PreprocessingConfig` fields, `to_dict` rule and validation; `DUAL_PATH_PREPROCESSING` (D-07). Verify: the pinned-fingerprint tests.
  3. `EncoderSpec` fields and the two specs, appended (D-02/D-03/D-05/D-06). Verify: the pin and order tests.
  4. `preprocess_uint8_batch`, `UnsupportedPreprocessingError` and the torch branch of `preprocess_patch` (D-08). Verify: the parity, shape and range tests.
  5. `timm_backbones.py` and the `load_encoder` dispatch (D-11/D-12). Verify: the synthetic offline-load test (`requires_timm`).
  6. Weights CLI `--accept-license`, `accept`, the `status` fields, the acceptance record and the availability rule (D-14..D-16). Verify: CLI tests with a mocked downloader; the licence check never reaches it.
  7. `software_versions` additions (D-13).
  8. **User action:** install the weights. Then run the real tests:
     - 768-d output with the socket patched;
     - write the golden file once, then re-run and compare;
     - fp16 cosine on CMU-1; decide `auto_precision` (D-18) and draft the ADR text.
  9. DEV_GUIDE weights section: commands, licence note and exit codes.
- **Tests to add:**
  - `test_encoder_specs_dual.py` (torch-free except the mocked CLI):
    - `test_resnet_fingerprint_pinned` (== `527fffca099d25b1`);
    - `test_resnet_preprocessing_dict_unchanged` (exact keys and values as today);
    - `test_dual_encoders_share_pinned_fingerprint` (== `9762f2843cec838d`);
    - `test_registry_order_default_first` ([resnet, convnextv2, swin]);
    - `test_dual_spec_pins` (parametrised: 64-hex sha, revision inside the URL, size, dim 768, `library="timm"`, `.safetensors`, licence ids);
    - `test_preprocessing_config_validation` (parametrised invalid combinations);
    - `test_encoder_specs_and_weights_import_torch_free` (subprocess: no torch/timm in `sys.modules`);
    - `test_download_nc_refused_without_accept_license` (exit 3; downloader not called);
    - `test_accept_license_value_must_match`;
    - `test_download_mit_needs_no_flag`;
    - `test_status_reports_license_and_size`;
    - `test_tampered_weights_refused` (reason "checksum");
    - `test_nc_weights_unavailable_without_acceptance_record`;
    - `test_acceptance_record_bound_to_sha`;
    - `test_accept_subcommand_records_acceptance_for_verified_file`;
    - `test_unavailable_reason_contains_no_path`.
  - `test_timm_encoders.py`:
    - `test_uint8_preprocess_matches_preprocess_patch_cpu` (atol 1e-6);
    - `test_uint8_preprocess_resize_224_shape_and_range`;
    - `test_torch_backend_preprocess_patch_uses_uint8_path`;
    - `test_legacy_pil_resize_rejected_on_uint8_path`;
    - `requires_timm`: `test_timm_offline_load_from_local_safetensors` (socket connect patched to raise; strict load; `[B,768]`), `test_encoder_module_import_does_not_import_timm`, `test_unknown_pooling_rejected`;
    - `requires_dual_weights`: `test_real_dual_encoders_output_768_offline`, `test_golden_embeddings`;
    - `requires_cuda` + `cmu1_manifest`: `test_fp16_matches_fp32_on_real_cmu1_patches` (≥ 256 rows, min cos ≥ 0.999, or the D-18 fallback) and `test_gpu_resize_matches_cpu_resize` (atol 1e-4).
  - `conftest.py` additions:
    - `requires_timm` and `requires_dual_weights` markers;
    - `gpu_lease_free`, which skips real CUDA tests with the reason "GPU lease held by …" when `GpuLease.read_holder()` reports a holder;
    - the `cmu1_manifest` fixture (`data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74`; skip if absent);
    - new `make_tiny_encoder(..., encoder_id=, resize_to=, resize_backend=, weights_sha256=)` keywords, keeping the current defaults (`conftest.py:91`).
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_encoder_specs_dual.py tests/test_timm_encoders.py -q -rs`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `cd src/backend && .venv/bin/python -m wsi_ai.features.weights status --dest ../../data/models/encoders`
- **Done when:**
  - `status` shows both encoders with `available: true`, `license_accepted: true` (ConvNeXtV2) and `installed_size_bytes` equal to the expected size.
  - The real tests pass without skips on this machine.
  - The resnet fingerprint and the CMU-1 id are unchanged.
  - The golden file is committed and the precision decision is recorded.
- **Wave:** 1. It needs Phase 4 (timm installed) and Phase 5 (pins), plus CMU-1 only. It can run while Phase 6 downloads or Phase 7 trains; real CUDA tests skip while the lease is held. Tasks 1–7 are code only; task 8 blocks on the user.

### 08-02: Raw-uint8 dataset + GPU preprocessing + `extract_features_multi` + job/API `encoder_ids` + AnalysisPanel encoder selection
- **Objective:** Read each patch once, preprocess on the device per fingerprint, and write one atomic cache per encoder. Expose this through the worker, API and panel with no torch or timm in the API process.
- **Requirements:** ENC-02 (I,S; R on CMU-1), ENC-03 (I,S), ENC-04 (import guards).
- **Files to modify:**
  - `src/ai/wsi_ai/features/{patch_dataset,extractor,feature_store}.py`, `src/ai/wsi_ai/workers/{analysis_worker,job_store}.py`, `src/ai/wsi_ai/inference/pipeline.py` (D-33 guard only), `src/ai/wsi_ai/models/checkpoint.py` (only if `summary()` lacks `encoder_ids`);
  - `src/backend/app/services/{analysis_service,job_service}.py`, `src/backend/app/schemas/analysis.py`;
  - `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` and `.test.tsx`;
  - `src/backend/tests/test_analysis_api.py`, `src/ai/tests/test_worker.py`;
  - `docs/ARCHITECTURE.md` (§Data flows "Phase 3 feature extraction", §API contracts, §On-disk artifacts).
- **Files to create:** `src/ai/tests/test_multi_encoder_extraction.py`, `src/ai/tests/test_features_import_guard.py`, `src/backend/tests/test_multi_encoder_api.py`.
- **Tasks:**
  1. Raw dataset mode (D-19). Verify: the pixel-equality and loader-order tests.
  2. Writer `finalize`/`publish` split (D-22). Verify: the existing 19 cache tests pass unchanged, plus the new tests.
  3. `extract_features_multi`, the `extract_features` delegation and the runtime block (D-20..D-25). Verify: the tiny-encoder CPU suite and the CUDA test.
  4. `feature_job_key`, `JobStore.latest_containing` and `JobService.latest_for_feature` (D-30/D-32). Verify: the unit tests.
  5. Worker multi spec and result, the CPU-fallback refusal and the headroom call (D-26..D-28). Verify: in-process tests with a monkeypatched `load_encoder`.
  6. Backend schema, service and the D-33 guards. Extend the no-torch subprocess test (`test_analysis_api.py:178-196`) to assert that `torch`, `torchvision`, `timm` and `safetensors.torch` are all absent, and add a `POST /features/extract` with `encoder_ids` inside it.
  7. Frontend types and AnalysisPanel (D-35..D-37). Verify: vitest, `tsc` and build.
  8. REAL-VERIFIED on CMU-1 through the running app. Submit `encoder_ids=[resnet, convnextv2, swin]` for `ext_8517d0cebf0b6e74`.
     - Expected: resnet cache-hits `feat_4f087f39734f8c14`, one job writes two caches, and `GET /api/slides/{id}/features` lists three caches with the same `extraction_id`.
     - With no dual model registered, the panel shows only the default encoder row, which is correct; the multi-row UI is covered by vitest.
     - Record the outcome in `docs/phase8-report.md`.
  9. Update ARCHITECTURE.
- **Tests to add:**
  - `test_multi_encoder_extraction.py`:
    - `test_raw_dataset_returns_phase2_uint8_pixels`;
    - `test_raw_multiworker_loader_preserves_order`;
    - `test_multi_single_read_writes_one_cache_per_encoder` (`read_patch` counter == patch_count, workers 0);
    - `test_multi_feature_ids_and_values_equal_single_path` (allclose atol 1e-5);
    - `test_multi_skips_cached_encoder`;
    - `test_multi_all_hit_builds_no_loader`;
    - `test_multi_failure_publishes_nothing` (no cache, no `.tmp-*`, locks free, rerun succeeds);
    - `test_multi_finalize_failure_aborts_all`;
    - `test_multi_oom_split_is_per_encoder` (via `CountingEncoder`, `test_feature_cache_and_extraction.py:57`);
    - `test_multi_preprocess_once_per_fingerprint`;
    - `test_multi_progress_counts_patches_through_all_encoders`;
    - `test_multi_rejects_legacy_pil_resize_spec`;
    - `test_multi_rejects_duplicate_encoder_ids`;
    - `test_multi_runtime_block_per_encoder_and_pathless`;
    - `test_extract_features_delegates_for_torch_backend`;
    - `test_writer_commit_equals_finalize_then_publish`;
    - `test_feature_job_key`;
    - `test_pipeline_refuses_multi_encoder_contract`;
    - `requires_cuda`: `test_multi_cuda_extraction_records_per_encoder_precision`;
    - `requires_real_encoder` + `cmu1_manifest`: `test_resnet_identity_via_multi_equals_pinned_cmu1_id`.
  - `test_features_import_guard.py::test_torch_free_modules_import_without_torch_or_timm` (subprocess over `encoder_specs`, `feature_store`, `weights`, `workers.analysis_worker`, `workers.job_store`, `datasets.cohort_batch`).
  - `test_worker.py`:
    - `test_worker_multi_encoder_job_result_shape`;
    - `test_worker_legacy_encoder_id_spec_unchanged`;
    - `test_worker_rejects_weights_changed_after_submit`;
    - `test_worker_refuses_timm_encoder_on_cpu_fallback`;
    - `test_classify_unsupported_preprocessing_as_encoder_unavailable`;
    - `test_job_store_latest_containing_exact_token`.
  - `test_multi_encoder_api.py` (synthetic specs through `monkeypatch.setitem(ENCODER_SPECS, …)`, dummy weight files, worker disabled):
    - `test_encoders_catalogue_lists_dual_specs_after_default`;
    - `test_extract_accepts_encoder_ids_and_legacy_encoder_id`;
    - `test_encoder_ids_validation` (duplicates, > 4, bad pattern, both fields set);
    - `test_multi_dedup_uses_sorted_missing_feature_ids`;
    - `test_all_cached_returns_200_completed`;
    - `test_get_feature_finds_composite_job`;
    - `test_models_expose_encoder_ids` (Phase 5 synthetic 1.1 two-encoder fixture);
    - `test_predict_refuses_multi_encoder_model` (422 `incompatible_model`);
    - `test_nc_encoder_without_acceptance_is_409_encoder_unavailable`;
    - `requires_dual_weights`: `test_real_worker_multi_encoder_extraction_end_to_end` (the resnet id equals the single-run id).
  - `AnalysisPanel.test.tsx`: `requests every encoder the selected model needs`, `shows a non-commercial licence badge for CC-BY-NC encoders`, `disables extraction and prediction when any required encoder is unavailable`, `treats features as ready only when every required cache exists`. The 6 existing tests stay unchanged.
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `cd src/backend && .venv/bin/python -m pytest -q`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
- **Done when:**
  - All suites are green.
  - The CMU-1 app run produced two new caches in one job, with the resnet cache hit and its id unchanged.
  - The API subprocess guard passes with timm absent.
- **Wave:** 2, after 08-01 tasks 2–4 (D-07/D-08). Within the plan:
  - tasks 4–6 run in parallel after task 3;
  - task 7 (frontend) runs in parallel once the D-29..D-31 schema is fixed;
  - Phase 9's 09-01 may run in parallel with this plan.

### 08-03: Benchmarks (CMU-1, TCGA 40×) + cohort multi-encoder extraction run + failure report
- **Objective:** Replace the VISION §7 estimates with measurements taken through the real multi path. Produce aligned ConvNeXtV2 and Swin caches for every cohort slide.
- **Requirements:** ENC-05 (R); ENC-02 at R on the TCGA slide and the cohort.
- **Files to modify:** `experiments/prepare_features.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `src/ai/wsi_ai/datasets/cohort_batch.py` (Phase 7 module), `src/ai/tests/test_cohort_batch.py`, `experiments/tests/test_experiment_scripts.py`, `experiments/README.md`, `docs/DEV_GUIDE.md` §Benchmarks, `docs/DECISIONS.md`, `docs/TODO.md`, `AGENTS.md`, `README.md`.
- **Files to create:** `experiments/tests/test_prepare_features_multi.py`, `experiments/benchmarks/phase8_multi_encoder_cmu1.json`, `experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, `docs/phase8-report.md`.
- **Git-ignored outputs:** `experiments/runs/features_tcga_nsclc_v1/*` and `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`.
- **Tasks:**
  1. `cohort_batch` additions: `select_benchmark_slide`, `verify_cohort_features` and the new failure codes (D-39/D-42). Verify: unit tests.
  2. `prepare_features.py` (D-38). Verify: the experiments tests.
  3. Benchmark script (D-40/D-41). Verify: a CMU-1 dry run with `--subset 256 --thermal-minutes 0`.
  4. CMU-1 benchmark (verification command below). Verify: `jq` shows the required keys, `resnet_parity.feature_id_equal == true`, and no file name.
  5. **User present:** the 40× benchmark with `--auto-select 40x --thermal-minutes 30`, written to `phase8_multi_encoder_tcga40x.json`.
  6. Fix the cohort parameters by the D-43 rules and record them in the report.
  7. **User runs** the overnight command (see user actions). Rerun it for transient failures.
  8. `--verify-only --features-out …`, then write `failures.json`.
  9. Phase report (D-44), ADR (D-45), docs, new test counts; run every suite.
- **Tests to add:**
  - `test_cohort_batch.py`: `test_select_benchmark_slide_rule` (dev only, 40×, JPEG, closest to median, tie by slide_id), `test_verify_cohort_features_detects_misalignment`, `test_cohort_features_schema_has_no_paths`, `test_classify_failure_new_codes`.
  - `experiments/tests/test_prepare_features_multi.py` (in-process, with monkeypatched `load_encoder` returning tiny encoders and synthetic specs, so no weights are needed): `test_prepare_features_rejects_duplicate_encoder_ids`, `test_prepare_features_extractions_in_mismatch_fails_loudly`, `test_prepare_features_split_sha_mismatch_exits_2`, `test_prepare_features_multi_then_verify_only_ok`, `test_benchmark_multi_dry_run_schema_has_no_filenames`.
- **Verification:**
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_cohort_batch.py -q`
  - `cd src/backend && .venv/bin/python ../../experiments/benchmarks/benchmark_feature_extraction.py --slide ../../data/raw/CMU-1.svs --manifest ../../data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --weights-dir ../../data/models/encoders --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet --multi --expect-feature-id resnet50_trunc_imagenet=feat_4f087f39734f8c14 --compare-cache ../../data/processed --thermal-minutes 0 --output ../../experiments/benchmarks/phase8_multi_encoder_cmu1.json`
  - The cohort and verify commands under User Actions.
  - `grep -c "TCGA-" experiments/benchmarks/phase8_*.json` must give 0 for both files.
- **Done when:**
  - Both benchmark JSONs are committed with measured patches/s, read_wait_share, peak VRAM, thermal drift (40×) and precision parity.
  - `cohort_features_v1.json` has `n_ok == n_slides`, or every `failures.json` entry is explained in `docs/phase8-report.md`.
  - The ADR is added and all suites are green, with the counts recorded.
- **Wave:** 3.
  - Tasks 1–3 can be coded in parallel with 08-02 tasks 6–7 once `extract_features_multi` exists.
  - Tasks 4–5 need 08-01 task 8 (the weights).
  - Tasks 6–8 need the Phase 6 slides, Phase 7 BAS-01 (`cohort_extractions_v1.json`, resnet caches), the frozen `cv_split_v1.json`, and the user.
  - Phase 9's 09-03 real runs wait for task 8.
</plan_breakdown>

<specifics>
## Specific Ideas

- **Paper element reproduced (PAPER §3):** AGDPF-Net's two frozen ImageNet branches, "ConvNeXtV2 … fixed feature extractor → GAP" and the Swin Transformer, fed the same 224×224 ImageNet-normalised input. On WSIs they become per-patch 768-d GAP embeddings, cached per encoder on one shared patch grid. Phase 9 fuses them per instance.
- **Paper deviations (PAPER §8; R-24):**
  - **P1:** CT image → WSI patches (MIL).
  - **P5:** no image augmentation and no stain normalisation for cached features (VISION §3, arXiv:2311.11772).
  - **GAP instead of the flattened Swin map.** 37,632-d features would take 113 GB fp16 for the cohort, need a 9.6 M-parameter first layer, and be orientation-sensitive (VISION §4).
  - **Resize 256→224, bicubic antialias on the GPU,** at 0.571 µm/px effective. resnet stays at 256 native. This is a documented V0-vs-V1..V4 confound, not one within V1..V4.
  - **Sizes and pretraining tags are our choice.** The paper names neither, so Tiny and the IN-22k matched pair are chosen for a clean ablation; that the paper used Tiny is **UNVERIFIED**. timm's default Swin tag is `ms_in1k`; R-05 keeps IN-22k, and a switch would be a one-line spec change.
  - **Frozen Swin:** the paper does not say whether Swin is frozen; D1 fixes it as frozen.
- **Reference values:**
  - **VISION §7.1, MEASURED GPU-only.** Random-init reference implementations (ConvNeXtV2 was a re-implementation, not timm); bs 32/64:

    | Encoder set | patches/s at bs 32 / bs 64 |
    |---|---|
    | resnet | 529 / 552 |
    | ConvNeXtV2-T@224 | 256 / 250 |
    | Swin-T | 367 / 375 |
    | dual | 140–151 / 149–154 |
    | triple | 117–118 |

    Peak allocated memory for the triple set is 742 / 1,224 MiB, plus ≈ 0.3–0.4 GiB CUDA context.
  - **Phase 3 production resnet on CMU-1** (MEASURED today, read from the `feat_4f087f39734f8c14` manifest): 4,524 patches, 503.71 p/s, read wait 0.179 s of 8.981 s, peak allocated 294.6 MB, RSS 1.56 GB, bs 32, 2 workers, fp16.
    - Read-only DataLoader rates: 336 / 730 / 1,233 p/s at 0 / 2 / 4 workers (`perf_results/phase3_feature_extraction.json`).
  - **Estimates (E):**
    - CMU-1 cold triple pass ≈ 40 s.
    - Cohort dual pass ≈ 2.9 h at 10k patches/slide, plus 10–30 % for 40× reads (≈ 508² level-0 reads, DATASET §4.1) and thermal effects.
    - Storage ≈ 30.7 MB per encoder per 10k patches in fp32, so ≈ 9.2 GB for both new encoders over 150 slides.
  - **Thresholds:** fp16 cosine ≥ 0.999 (ADR-19 practice; the existing resnet test `test_cuda_fp16_matches_fp32` uses the same bound); VRAM headroom ≥ 2 GiB; free disk ≥ 20 GB.
  - **Licence consequence:** CC-BY-NC propagates to every checkpoint trained on ConvNeXtV2 features (V1, V3–V5). It is shown in the spec, `/api/encoders`, the AnalysisPanel badge, and later the model card and PDF.
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Milestone decisions and scope
- `.planning/research/SUMMARY.md`: R-05 (encoder pair), R-06 (preprocessing, pins, single pass), R-02 (GPU lease), R-07/R-08 (what Phase 9 consumes), R-23 (honesty), R-24 (deviations), Q-C.
- `.planning/ROADMAP.md` §Phase 8 (goal, success criteria, plans 08-01..03) and §Phase 9 (the boundary).
- `.planning/REQUIREMENTS.md` §Dual-path encoders ENC-01..05 and §FUS-01/02 (the boundary).
- `.planning/PROJECT.md` §Constraints (no torch/timm in the API, pinned weights, licences reported).

### Vision research
- `.planning/research/VISION.md` §0, §2.1–§2.5 (pins, builder, tests), §3 (preprocessing), §4 (pooling and storage), §7 (throughput, VRAM, single-pass design), §10 (risks), §11 V-A/V-B.
- `.planning/research/CODEBASE-INTEGRATION.md` §1 (invariants), §2.4 (features extension points), §2.6 (worker checklist), §2.7 (schemas), §2.8 (AnalysisPanel), §2.9 (experiments), §3 (dependency deltas), §5 (backward-compatibility risks), §6 (unverified items).
- `.planning/research/PAPER.md` §3 and §8 (P1, P5). `.planning/research/EVALUATION.md` §3.2 (split frozen before new-encoder extraction) and §9 (time budget). `.planning/research/DATASET.md` §4.1–§4.5 (40× reads, patches per slide, time and disk budgets).

### Neighbouring phases (exist now)
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-05..D-10 and D-12: prepare flags, lease, failure codes, pilot, `cohort_extractions_v1.json`, the fixed patch definition, `cv_split_v1.json`.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` D-09..D-18: what Phase 9 consumes (specs, `extract_features_multi`, `ModelInfo.encoder_ids`) and the guard removal.
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` D-01 (expected Phase 5 lease API), D-12..D-15 (lease in the worker, unload, yield in `prepare_features.py`).
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md` D-27 (label CSV, `slide_ref`) and D-41 (`qc/slides_qc.csv` columns).

### Created by earlier phases (read when present)
- Phase 4: `.planning/phases/04-*/04-CONTEXT.md` and the SUMMARY files, plus the SPK-03 JSON under `experiments/benchmarks/` (its name is set by 04-04).
- Phase 5: `.planning/phases/05-*/05-CONTEXT.md` and the SUMMARY files; `src/ai/wsi_ai/runtime/gpu_lease.py`; the 1.1 checkpoint fixtures; the CTR-03 pin tests.
- Phase 6: `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `data/raw/tcga_nsclc/{slides,labels,qc}/`.
- Phase 7: `src/ai/wsi_ai/datasets/cohort_batch.py`, `data/splits/tcga_nsclc_luad_lusc/{cohort_extractions_v1.json, cv_split_v1.json, cv_split_v1.json.sha256}`, `experiments/benchmarks/tcga_resnet_pilot.json`.

### Project docs and ADRs
- `docs/DECISIONS.md`: ADR-17 (API never imports torch), ADR-18 (ImageNet baseline encoder), ADR-19 (cache identity and integrity), ADR-21 (worker processes), ADR-24 (deterministic IDs, honest unavailable).
- `docs/ARCHITECTURE.md` §Data flows, §API contracts, §On-disk artifacts. `docs/DEV_GUIDE.md` §Encoder weights, §Testing, §Benchmarks. `docs/phase3-report.md`. `AGENTS.md`. `experiments/README.md`.

### Source files (read before editing)
- `src/ai/wsi_ai/features/{encoder_specs,encoder,weights,patch_dataset,extractor,feature_store}.py`, `src/ai/wsi_ai/workers/{analysis_worker,job_store}.py`, `src/ai/wsi_ai/runtime/device.py`, `src/ai/wsi_ai/inference/pipeline.py`, `src/ai/wsi_ai/models/checkpoint.py`, `src/ai/pyproject.toml`, `src/ai/tests/{conftest,test_feature_cache_and_extraction,test_encoder_and_dataset,test_worker}.py`.
- `src/backend/app/services/{analysis_service,job_service}.py`, `src/backend/app/schemas/analysis.py`, `src/backend/app/api/routes/analysis.py`, `src/backend/app/errors.py`, `src/backend/tests/test_analysis_api.py`.
- `src/frontend/src/features/analysis/AnalysisPanel.tsx` (+ `.test.tsx`), `src/frontend/src/services/api.ts`.
- `experiments/prepare_features.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `experiments/tests/test_experiment_scripts.py`.
</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `FeatureCacheWriter` (`feature_store.py:299-452`) provides a per-feature lock, tmp dir and atomic publish. The multi path uses one writer per encoder, with the format unchanged. `_FileLock` (`:259-296`) is also the basis of Phase 5's `GpuLease`.
- `_encode_resilient` (`extractor.py:221-247`) splits on OOM for an already-preprocessed tensor; it is reused per encoder unchanged.
- `find_feature_cache` (`feature_store.py:215-234`) and `list_feature_caches` (`:237-253`) already support several caches per slide keyed by `feature_id`, so no on-disk change is needed.
- `encoder_availability` and the memoised `file_sha256` (`encoder_specs.py:133-172`) are torch-free and used by the API.
- `ManifestPatchDataset` (`patch_dataset.py:30-94`) opens a lazy per-process OpenSlide handle and is pickling-safe (`:84-88`). The raw mode reuses it.
- Test helpers: `make_tiny_encoder` (`src/ai/tests/conftest.py:91`), `requires_real_encoder` (`:141`), `requires_cuda` (`:156`), `CountingEncoder` (`test_feature_cache_and_extraction.py:57-76`, which simulates failures and OOMs), and `requires_weights` (`src/backend/tests/test_analysis_api.py:28`).
- `prepare_manifest` (`experiments/prepare_features.py:53-83`) computes `extraction_id` from `compute_extraction_id(slide_id, patch_cfg, None, mask_id)`. This is the basis of the `--extractions-in` check.

### Established Patterns
- **Identity vs runtime (ADR-19).** `PreprocessingConfig.fingerprint()` hashes `to_dict()` (`encoder_specs.py:49-57`), and `FeatureCacheIdentity.feature_id()` hashes every field (`feature_store.py:82-84`), re-checked at `:193-194`. Runtime settings are recorded but never hashed. Adding a serialised field changes every ID, hence the omission rule in D-07.
- **Row alignment.** Embedding row i is manifest row i, checked at `feature_store.py:209-211`. The multi path writes every encoder from the same loader rows.
- **Explicit weights.** The loader never downloads (`encoder.py:156-162`). The CLI's `choices=sorted(ENCODER_SPECS)` (`weights.py:57`) picks up new ids automatically.
- **Worker isolation.** The worker module's top level imports only `job_store` (`analysis_worker.py:25`). Heavy imports happen inside the job functions (`:61-69`). Errors map to stable codes (`:148-176`), and CUDA is released in `finally` (`:200-206`).
- **API honesty.** IDs are computed from metadata only (`analysis_service.py:201-209`). The API returns 200 for a cached result and 202 for a job (`routes/analysis.py:60-70`). Error codes and statuses are in `errors.py:99-131`.
- **Tests skip, never fake.** Real-weight and CUDA tests skip with a reason, and synthetic fixtures are labelled.

### Integration Points (verified by reading the tree at `8b2dd35` + working copy, 2026-09-28)
- `encoder_specs.py`:
  - `:37-57` `PreprocessingConfig` (`to_dict` `:49-53`, `fingerprint` `:55-57`);
  - `:60-82` `EncoderSpec`;
  - `:85-111` `ENCODER_SPECS` (append after `:110`), `:113` `DEFAULT_ENCODER_ID`;
  - `:125-126` `encoder_weights_path`;
  - `:151-172` `encoder_availability`, with the prefix check at `:167`.
- `encoder.py`: `:50-61` `preprocess_patch`; `:101-119` `encode_batch` (shape check `:115-118`); `:121-131` `identity()`; `:156-175` `load_encoder` (resnet branch `:164-171`, "No builder" `:172-173`).
- `weights.py`: `:25-50` `download` (`torch.hub` call `:42-44`); `:53-68` argparse (`choices` `:57`).
- `patch_dataset.py`: `:30-50` `__init__`; `:55-58` `__getitem__`, where the raw branch goes.
- `extractor.py`:
  - `:65-86` `FeatureExtractionConfig`;
  - `:95-102` `build_feature_identity`;
  - `:105-218` `extract_features` (stale/empty `:117-123`, hit `:126-134`, dataset `:140`, loader `:141-153`, writer and runtime `:170-212`);
  - `:221-247` `_encode_resilient`; `:250-269` `software_versions`.
- `feature_store.py`: `:49` `FEATURE_ALGORITHM_VERSION`; `:66-105` identity; `:403-440` `commit`, to be split; `:442-452` `abort`.
- `analysis_worker.py`: `:29-31` job types (imported by `analysis_service.py:51`); `:60-104` `run_feature_extraction_job` (single `load_encoder` at `:82`); `:136-176` `classify_error`.
- `job_store.py`: `:35-59` schema (`dedup_key` `:40`, index `:56`); `:165-185` `submit` (dedup on active jobs, `:171`); `:200-206` `latest` (exact match). `job_service.py:103-116`: `submit` / `find_active` / `latest`.
- `analysis_service.py`:
  - `:101-117` `list_encoders`; `:119-137` `list_models` (`encoder_id` `:132`);
  - `:191-199` `_encoder`; `:224-247` `submit_feature_extraction` (dedup `feature_id` at `:237`);
  - `:249-267` `get_feature` (`latest` `:260`, `spec["encoder_id"]` `:265`);
  - `:270-311` `submit_prediction` (`contract.encoder` `:284`).
- `schemas/analysis.py`: `:47-57` `EncoderInfo`, `:60-72` `ModelInfo`, `:102-104` `FeatureExtractionRequest`, `:107-116` `FeatureCacheInfo`, `:119-126` `FeatureStatusResponse`.
- `checkpoint.py`: `:39` `CHECKPOINT_FORMAT_VERSION="1.0"`, `:43` `SUPPORTED_ARCHITECTURES`, `:149-165` `summary()` (`encoder_id` `:159`). Phase 5 changes these; read the Phase 5 version first.
- `inference/pipeline.py`: `:94-103` single-encoder spec/sha/fingerprint checks (the D-33 guard goes before them); `:117-133` extract-on-miss (`extract_features` at `:123`). `results.py:25` has `INFERENCE_PIPELINE_VERSION="1.0.0"`, which is **not bumped here**.
- `src/backend/tests/test_analysis_api.py`: `:98-103` catalogue order and "not installed" asserts; `:178-196` no-torch subprocess guard (assert at `:191`).
- `AnalysisPanel.tsx`: `:83` `encoders[0]`; `:91-94` cache match; `:95-96` job filters; `:105` `encoderReady`; `:107-123` POST body (`:112-115`); `:196-206` encoder display; `:227`/`:267` button gating. `AnalysisPanel.test.tsx:83-102` asserts the exact body `{extraction_id, encoder_id}`, and the fixtures use `models: []` (`:36`).
- `api.ts`: `:265-276` `EncoderInfo`, `:278-291` `ModelInfo`, `:311-321` `FeatureCacheInfo`, `:323-331` `FeatureStatusResponse`, `:404-409` `startFeatureExtraction`.
- `experiments/prepare_features.py`: `:92` single `--encoder-id`; `:125-130` extraction config and encoder load; `:134-154` per-slide loop (the yield hook goes here in Phase 14); `:156-173` summary.
- `benchmark_feature_extraction.py`: `:35,:58,:106,:142` hard-coded default encoder; `:108` `args.slide.name`.
- `src/ai/pyproject.toml:24-27`: the `[ml]` extra. `.gitignore:225-232`: `data/raw/*`, `data/processed/`, `data/models/`, `data/jobs/`, `experiments/runs/`. Phase 4 generalises these to `data/*`.
- **Verified today:**
  - resnet fingerprint `527fffca099d25b1`; planned dual fingerprint `9762f2843cec838d`;
  - the CMU-1 cache `feat_4f087f39734f8c14` (4,524 × 1024, `ext_8517d0cebf0b6e74`, native level 0, 256 px, `max_patch_count` 5000);
  - `timm` and `safetensors` are **not installed** in `src/backend/.venv` (torch 2.14.0+cu130, torchvision 0.29.0+cu130);
  - only resnet weights exist under `data/models/encoders/`.
</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| timm 1.0.x incompatible with torch 2.14 (**UNVERIFIED**) | Both encoders blocked | Phase 4 SPK-03 pre-check; pin `>=1.0.30,<1.1`; golden test | 08-01 task 1 smoke import; `test_timm_offline_load_from_local_safetensors` |
| `forward_head(pre_logits=True)` does not give 768-d, or omits the ConvNeXt head LN (**UNVERIFIED**) | Wrong features | Shape check (`encoder.py:115-118`); `pooling` field; golden test | `test_real_dual_encoders_output_768_offline` |
| `torch.hub` does not follow the HF 302 redirect (**UNVERIFIED**) | Download fails | Stdlib streaming fallback with identical verification (D-17) | First real `download` |
| A new `PreprocessingConfig` field is serialised for resnet | Every `feat_*` and checkpoint invalidated | Omission rule (D-07); pinned fingerprint and CMU-1 id tests | `test_resnet_fingerprint_pinned`, Phase 5 CTR-03 pins |
| fp16 drift in ConvNeXtV2 GRN or Swin attention | Silently altered features | Real-patch cosine gate; per-spec `auto_precision` + ADR (D-18) | `test_fp16_matches_fp32_on_real_cmu1_patches`; benchmark `precision_parity` |
| Crash between two publishes | Some caches published, others not | Each published cache is complete and valid; rerun cache-hits it; verify step (D-22, D-39) | `cohort_features_v1.json` |
| Cohort caches built on different grids than the V0 caches | Misaligned bags; the ablation breaks | `--extractions-in` recomputes and compares the ids, never writes; the verify step checks id, fingerprint, version and count | `manifest_mismatch` / `manifest_missing` codes; `status: misaligned` |
| Real CUDA tests or benchmarks run while Phase 7 training holds the GPU | OOM or false failures | `gpu_lease_free` skip fixture; benchmarks take the lease; headroom check | Skip reason; `gpu_busy` |
| 40× read bottleneck (≈ 508² level-0 reads + LANCZOS) | +30–50 % run time | Measure `read_wait_share`; 4-worker rule (D-43) | `phase8_multi_encoder_tcga40x.json` |
| Laptop thermal throttling overnight | Longer, unstable run | 30-min thermal benchmark; AC power and performance mode; resumable rerun; split across nights beyond 8 h | `thermal.drift_pct`; per-slide rates in `prepare_report.json` |
| Ollama or a desktop app holding VRAM | OOM or `gpu_busy` | Phase 5 lease + unload + ≥ 2 GiB headroom; no CPU fallback | `error_code=gpu_busy`; `gpu_idle_snapshot` |
| RAM pressure (4 loader workers, 3 encoders, ~4–5 GiB free) | Swapping | uint8 batches (4× smaller than float); RSS recorded; fall back to 2 workers | `process_peak_rss_bytes` |
| CC-BY-NC licence overlooked downstream | Non-commercial terms violated | Acceptance record bound to the sha; API fields; UI badge; ADR; Phase 9 model card | `test_download_nc_refused_without_accept_license`; catalogue test |
| HF revision removed or rewritten | Weights unobtainable | sha256 pin, never substituted; report BLOCKED | CLI exit 2 with its reason |
| timm or huggingface_hub reaches the API process | Violates ADR-17 | Metadata-only specs; lazy builder; two import guards | `test_api_process_does_not_import_torch` (extended); `test_torch_free_modules_import_without_torch_or_timm` |
| Composite dedup mismatches jobs | Duplicate or orphaned jobs | Sorted missing-set key; exact-token SQL filtered by `job_type`; FIFO single GPU slot makes overlaps safe | `test_multi_dedup_uses_sorted_missing_feature_ids`, `test_job_store_latest_containing_exact_token` |
| Phase 5/7 symbol names differ from the expected ones | Plan stalls or duplicates logic | Task 0 interface audit (D-01); adapt names, keep semantics | `08-01-SUMMARY.md` table |
| Disk: ≈ 9–15 GB of new caches | Run aborts midway | 20 GB guard; 589 GB free | Guard message |
</risks>

<user_actions>
## User Actions & Approvals

1. **Q-C: confirm strictly non-commercial use of the CC-BY-NC-4.0 ConvNeXtV2 weights.**
   - Default applied: yes (course project, SUMMARY Q-C).
   - The licence flag stays an explicit user act. An agent passes `--accept-license cc-by-nc-4.0` only after the user confirms Q-C in their own message.
   - **Blocked until done:** every real-weight test (they skip), ENC-01/ENC-04 at R, and all of 08-03 tasks 4–8.
2. **Approve the dependency install:** `cd src/backend && .venv/bin/pip install -e "../ai[ml,dev]"`. It adds or re-resolves `timm>=1.0.30,<1.1` and `safetensors>=0.4`; Phase 4 already approved timm. **Blocks:** 08-01 task 1 onwards.
3. **Approve and run the weight downloads** (≈ 229 MB from huggingface.co, pinned revisions):
   ```bash
   cd src/backend
   .venv/bin/python -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet --dest ../../data/models/encoders --accept-license cc-by-nc-4.0
   .venv/bin/python -m wsi_ai.features.weights download --encoder swin_tiny_in22k_imagenet --dest ../../data/models/encoders
   .venv/bin/python -m wsi_ai.features.weights status --dest ../../data/models/encoders
   ```
   If Phase 4 already holds verified copies, copying them to `data/models/encoders/<id>/model.safetensors` and running `weights accept --encoder <id> --dest ../../data/models/encoders --accept-license <licence>` is equivalent.
4. **Benchmarks** (the user is present):
   - CMU-1 takes ≈ 10 min.
   - The 40× TCGA slide takes ≈ 45–60 min, including the 30-min thermal run.
   - Conditions: laptop on AC power in performance mode, no GPU-heavy apps, Ollama idle, no Phase 7 run holding the lease.
5. **Overnight cohort extraction** (≈ 3–4 h estimated, resumable by rerunning). The command runs from the repo root; `--num-workers` is fixed by 08-03 task 6, and the patch flags are Phase 7 D-10 verbatim:
   ```bash
   src/backend/.venv/bin/python experiments/prepare_features.py \
     --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
     --data-dir data/raw --processed-dir data/processed --weights-dir data/models/encoders \
     --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
     --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-tissue-fraction 0.1 --max-patches 100000 \
     --partition all --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
     --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
     --device cuda --precision auto --batch-size 32 --num-workers <2|4> --gpu-lease on \
     --report experiments/runs/features_tcga_nsclc_v1/prepare_report.json
   ```
   Then rerun the same command with `--verify-only --features-out data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json --report experiments/runs/features_tcga_nsclc_v1/verify_report.json`.
   - **Blocks:** ENC-05 and Phase 9's real runs (09-03 task 9).
6. **Review `failures.json`** and confirm the explanations in `docs/phase8-report.md`. ENC-05 is not closed until every failure is explained.
7. **Contingency decision, only if triggered.**
   - If the projected dual time is > 8 h, the default is a multi-night split, with no Nano.
   - If fp16 **and** bf16 fail the cosine gate, fp32 is used for that encoder, and its slower throughput is reported.
8. No `.env.example` edit is needed, because there are no new `WSI_` settings (D-34).
</user_actions>

<exit_checklist>
## Exit Checklist

- **ENC-01 (I,S,R):**
  - I,S: `test_encoder_specs_dual.py` (pins, order, licence gating, acceptance bound to the sha, tampered refusal) and `test_timm_offline_load_from_local_safetensors` pass. timm and safetensors appear only in `[ml]` of `src/ai/pyproject.toml`.
  - R: `weights status` shows both encoders `available: true`, with licence and `installed_size_bytes` equal to 114561694 / 114286722. `test_real_dual_encoders_output_768_offline` passes with the socket patched.
- **ENC-02 (I,S,R):**
  - S: the `test_multi_encoder_extraction.py` suite passes (single read, per-encoder hit skip, per-encoder OOM split, all-or-nothing, progress).
  - R on CMU-1: `phase8_multi_encoder_cmu1.json` `full_extraction.rows_loaded == 4524`, with three caches from one pass, and `resnet_parity.feature_id_equal == true` (`feat_4f087f39734f8c14`).
  - R on the cohort: `cohort_features_v1.json` has `n_ok == n_slides`.
- **ENC-03 (I,S):** `test_multi_encoder_api.py` passes (legacy `encoder_id`, `encoder_ids`, composite dedup, composite GET, `ModelInfo.encoder_ids`, the predict guard, NC → 409). The worker multi tests pass. The 4 new AnalysisPanel vitests pass and the 6 existing ones are unchanged.
- **ENC-04 (I,S,R):**
  - no-network load; 768-d output;
  - `test_golden_embeddings`, with `src/ai/tests/data/encoder_golden.json` committed;
  - `test_tampered_weights_refused`;
  - `test_fp16_matches_fp32_on_real_cmu1_patches`: min cosine ≥ 0.999, or the D-18 fallback plus an ADR;
  - the extended `test_api_process_does_not_import_torch` (timm, torchvision, safetensors.torch) and `test_torch_free_modules_import_without_torch_or_timm`.
- **ENC-05 (R):**
  - Both `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` files hold patches/s, read_wait_share, peak VRAM, precision parity and, for 40×, 30-min thermal drift. `grep "TCGA-"` finds 0 matches.
  - The cohort has ConvNeXtV2 and Swin caches for every slide, aligned with the resnet caches. `failures.json` is empty, or each entry is explained in `docs/phase8-report.md`.
- **Regression:**
  - the resnet fingerprint `527fffca099d25b1` and the CMU-1 `feat_4f087f39734f8c14` are unchanged;
  - `FEATURE_ALGORITHM_VERSION == "1.0.0"`;
  - `INFERENCE_PIPELINE_VERSION` is not bumped; that bump belongs to Phase 9.
- **Suites:** wsi_ai, backend, experiments, vitest, `tsc`, `vite build` and Playwright are all green. Record the collected counts in `AGENTS.md` and `docs/TODO.md` as the Phase 8 start count plus the planned additions:
  - wsi_ai ≈ +58 test functions (some parametrised or skipped without weights/CUDA);
  - backend ≈ +10;
  - experiments +5;
  - vitest +4;
  - Playwright +0.

  The v0.3 baseline was 207 / 88 / 4 / 16 / 1.
- **Docs updated:**
  - `docs/ARCHITECTURE.md`: the multi-encoder data flow, API fields, encoder registry, `LICENSE_ACCEPTED.json` and `cohort_features_v1.json` in on-disk artifacts;
  - `docs/DEV_GUIDE.md`: weights with `--accept-license`, `accept`, `status` and exit codes; the multi benchmark commands;
  - `experiments/README.md`: repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only`;
  - `docs/TODO.md`; `AGENTS.md` (encoder convention: three encoders, CC-BY-NC note, test counts); the README licence note; the new `docs/phase8-report.md`.
- **ADRs added:** one per D-45, taking the next free number and not 25. A conditional ADR only for a precision change (D-18) or Nano (D-04).
- **Honesty:** every number in the phase report is labelled MEASURED/REAL-VERIFIED or E. No classification or quality claim is made for any encoder.
</exit_checklist>

<deferred>
## Deferred Ideas

- **Phase 9:**
  - `dual_path_abmil` (V1–V5, optional V6) and dual-path contract validation;
  - multi-encoder inference (`extract_features_multi` for the missing roles, `bag_feature_key`, `result.json` `encoder_ids`/`feature_cache_ids`, removal of the D-33 guards, the single pipeline-version bump);
  - model-card licences;
  - an fp16 feature-cache format (`format_version 1.1`) or an in-RAM per-fold bag cache, only if pilot G shows I/O-bound training.
- **Phase 9 optional / v2:** `swin_tiny_in22k_imagenet_avg2x2` for V7 (3,072-d, +≈18 GB fp32).
- **Phase 10:** encoder and licence display in the Screening tab and model card; i18n of the AnalysisPanel strings.
- **Phase 14:** gpu/cpu lanes, priority, lease acquisition in the worker `main()`, and cooperative yield of `prepare_features.py` at slide boundaries. This phase holds the lease for the whole CLI run.
- **Phase 16:** the held-out use of the test-slide features extracted here; nothing is evaluated on them in Phase 8.
- **Contingency (ADR only if triggered):** the ConvNeXtV2-Nano fallback (640-d, ≈ 1.6× faster).
- **v2:**
  - pathology foundation encoders (UNI2-h, Virchow2, …) as new `EncoderSpec`s after user licence acceptance (V2-01);
  - SwinV2-T/8 @256;
  - a separate 224-px @ 0.5-mpp manifest study;
  - stain-normalised or augmented cached-feature experiments;
  - the CT reproduction track (V2-08).
</deferred>

---
*Phase: 08-dual-path-encoders-cohort-features*
*Context gathered: 2026-09-28*
