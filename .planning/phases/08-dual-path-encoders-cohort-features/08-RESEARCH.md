# Phase 8: Dual-path encoders & cohort features - Research

**Researched:** 2026-10-17
**Domain:** frozen timm ImageNet encoders (ConvNeXtV2-T, Swin-T) on a read-once multi-encoder WSI feature-extraction path, offline loading, licence gating, GPU preprocessing parity, fp16 numerics, VRAM/throughput/thermal measurement, cohort-scale caching
**Confidence:** HIGH (stack, numerics and offline loading verified on this machine; cohort-throughput projection is MEDIUM, an estimate)

<user_constraints>
## User Constraints (from CONTEXT.md)

> Copied verbatim from `08-CONTEXT.md` (§Implementation Decisions D-01..D-50, §Claude's Discretion, §Deferred Ideas). Locked decisions are not re-decided here; where current evidence contradicts one, the item is listed in "Locked decisions vs current evidence" below and is flagged, not overridden.

### Locked Decisions

### A. Interface audit
- **D-01.** 08-01 Task 0 reads the Phase 4/5/6/7 SUMMARY files and records in `08-01-SUMMARY.md` the real symbols and paths below. The decisions in this file use the *expected* names; adapt them to the audited names without changing semantics.
  - The SPK-03 benchmark JSON path and the installed timm version.
  - The `wsi_ai.runtime.gpu_lease` API. Expected names, as in 14-CONTEXT's D-01 table:
    - `GpuLease(lock_path, *, holder_kind, holder_id, purpose)`;
    - `GpuBusyError` (`error_code="gpu_busy"`);
    - `unload_ollama_models(host, timeout_s=10.0)`;
    - `check_cuda_headroom(required_bytes, retry_s=30)`;
    - `read_holder(lock_path)`: a module function per R-26, or `GpuLease.read_holder` per 14-CONTEXT.
  - The R-25/R-42 helper `wsi_ai.runtime.paths` (created only by 05-04; names per 05 D-01): `repo_root()`, `raw_data_dir()` (`$WSI_DATA_DIR`, the raw-slide dir; **not** `data_root()`, which R-42 says `data_dir()` means), `data_root()`, `processed_dir()`, `encoder_weights_dir()`, `jobs_dir()`, `gpu_lock_path()`, `experiments_runs_dir()`, and the `data/splits` resolver that 07 D-02 adds (else `data_root() / "splits"`). A relative `WSI_*` value raises `PathConfigError` (R-42). Also record that 05 D-03 pins backend `jobs_dir` to the same `gpu.lock`.
  - Whether 05 D-25's pipeline guard (`run_slide_inference` refuses a contract with ≥ 2 encoders; `test_inference.py::test_multi_encoder_contract_refused_before_extraction`) has landed. Phase 8 relies on it and does not add a second one (D-33).
  - Where Phase 5 wired the lease and unload for the `feature_extraction` kind, and whether that wiring runs before `resolve_device` (D-47).
  - Whether Phase 5 already added a dead-host Ollama autouse fixture (`WSI_OLLAMA_HOST=http://127.0.0.1:9`) to the conftests (D-48).
  - The checkpoint-1.1 accessor for `encoders[]`, and whether `CheckpointContract.summary()` emits `encoder_ids`.
  - **Phase 6 vocabulary** (06-CONTEXT D-43 `qc/slides_qc.csv`, D-28 label CSV):
    - `qc_status ∈ {pass, fail}`;
    - `mag_class ∈ {40x, 20x, other, unknown}`;
    - `compression ∈ {JPEG, J2K, other, unknown}`;
    - `split ∈ {train, val, test}`;
    - join key `slide_id`; `slide_ref` is relative to `data/raw`.

    Also record the R-28/R-43 helpers of `wsi_ai.privacy` (06 D-56): `scan_public_payload(obj, *, url_fields=(), forbid_internal_ids=False)`, `assert_public_payload_clean`, `scan_committed_json` / `assert_committed_json_clean`, `artifact_ref(name, sha256)` and `ARTIFACT_NAME`, plus the shape fixture `src/ai/tests/fixtures/committed_artifact_shapes.py`. **Phase 8 uses both R-43 profiles (reconciled 2026-09-29; replaces "Phase 8 artifacts keep `forbid_internal_ids=False`"):**
    - committed `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json`: `assert_committed_json_clean` (`forbid_internal_ids=True` plus the committed-only checks), so role labels and aggregates only (D-41);
    - git-ignored registries and run files (`data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`, `experiments/runs/features_tcga_nsclc_v1/*.json`, the benchmark id sidecars under `experiments/runs/phase8_benchmarks/`): `assert_public_payload_clean` (`forbid_internal_ids=False`), which allows `slide_`/`ext_`/`feat_` ids but still rejects barcodes, GDC UUIDs, file names and paths (D-39, D-41, D-43).
  - **Phase 7 artifacts, flags and codes** (07-CONTEXT as revised 2026-09-29; 09 and 16 use the same names):
    - **The pinned-extraction registry**, the input to `--extractions-in`: `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` plus `.sha256`, schema `cohort-extractions/1.0` (07 D-09). It is written by `cohort_batch.write_cohort_extractions` **only when every slide is ok**. Phase 8 reads only `slides[].{slide_id, partition ∈ {dev, test}, extraction_id, patch_count, feature_id}` (resnet `feature_id`; dev = `split ∈ {train, val}`).
    - **The frozen split:** `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` plus a `cv_split_v1.json.sha256` sidecar (07 D-13).
    - **The exit-code table:** the shared 07 D-05 table, which R-41 applies to every CLI in Phases 5–9 and 16: 2 config, 3 integrity, 4 test access refused, **5 `gpu_busy`**, **6 missing or misaligned features**. Phase 8's use of it is D-50. This draft used 75 for `gpu_busy` before revision.
    - **The `prepare_features.py` flags:** `--gpu-lease`, `--lease-wait-s`, `--ollama-host`, `--partition`, `--mpp-tolerance`, `--min-patches` (default 1; real commands pass 50), `--allow-cpu`, `--slide-ids`, `--limit`, `--preflight`.
      - There is no `--jobs-dir`: the lock is `gpu_lock_path()`.
      - Path defaults come from `wsi_ai.runtime.paths`, and relative arguments are resolved against the repo root (07 D-02/D-10).
    - **The patch flags of 07 D-10.**
  - The `wsi_ai.datasets.cohort_batch` functions: `classify_failure`, `redact_error`, `assert_public_json` (which wraps `wsi_ai.privacy`), `read_wait_share`, `write_cohort_extractions`.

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
  - If `spec.license_requires_acceptance` and the flag does not equal `spec.license_id` (case-insensitive), the CLI prints the notice to stderr and **exits 2 before any network access** (a usage error: the consent flag is missing or wrong). The notice gives the licence, `license_url`, `source`, and "non-commercial use only; any checkpoint trained on these features inherits the restriction".
  - Exit codes (D-50, the shared table; reconciled 2026-09-29 from "2 verification or download failure · 3 licence not accepted", which reused 3 with a non-integrity meaning): 0 installed or already verified · 1 download failed (network/HTTP; nothing installed; rerun) · 2 usage: licence not accepted, unknown encoder, or (for `accept`) no file installed · 3 integrity: the downloaded or installed file fails the pinned checksum (the file is removed after a download).
  - The flag is optional for non-NC specs.
  - **Verification is checksum-only, never licence-aware.** Today `download()` checks "already installed" (`weights.py:36`) and verifies after download (`:45-48`, unlink + "Verification failed") through `encoder_availability`. Under D-15 that function returns `available=False` until the record exists. So the first `download --accept-license` would delete the freshly verified 114 MB file, and every retry would exit 2.
    - New torch-free helper `verify_weights_file(spec, dest) -> str | None` in `encoder_specs.py`. It returns the digest when the file exists and matches the pin (D-06), otherwise None. `encoder_availability` uses it for its checksum step.
    - `download` flow:
      1. Run the licence gate: exit 2, no network.
      2. If `verify_weights_file` returns a digest, report "already installed and verified" and skip the download.
      3. Otherwise download (a transport or HTTP failure exits 1), then call `verify_weights_file` again. If it returns None, unlink the file and exit 3.
      4. If the spec needs acceptance, write the D-15 record with that digest.
      5. Print `encoder_availability`. If it is still not available, exit 3 with its reason.
    - An installed, verified file without a record is therefore never re-downloaded: `download --accept-license` on it only writes the record.
- **D-15.** The acceptance record is `DIR/<encoder_id>/LICENSE_ACCEPTED.json`, written atomically (tmp + `os.replace`) after a verified install.
  - Schema `license-acceptance/1.0`: `{encoder_id, license_id, license, license_url, weights_url, weights_sha256, accepted_at (UTC ISO), accepted_via: "download"|"accept"}`.
  - `encoder_availability` (`encoder_specs.py:151-172`, torch-free) adds `license_accepted: bool | None`, which is None when no acceptance is needed. The record counts only if its `weights_sha256` equals the installed file's digest.
  - Reason precedence: not installed → checksum failed → licence not accepted. The last reason reads "Licence cc-by-nc-4.0 has not been accepted. Run: python -m wsi_ai.features.weights accept --encoder ID --dest <weights_dir> --accept-license cc-by-nc-4.0". No reason ever contains a filesystem path.
  - `accept --encoder ID --dest DIR --accept-license ID` handles a file already in place (for example a copy from the Phase 4 spike).
    - It verifies the file with `verify_weights_file`: no file exits 2 ("not installed"), a checksum mismatch exits 3 ("checksum failed").
    - It checks the licence flag; on mismatch it exits 2.
    - It then writes the record with `accepted_via: "accept"`.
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
- **D-23.** Progress has two forms, both in **patch units**:
  - `("loading_encoder", 0, patch_count)`, emitted once before the missing encoders load. This is today's form (`analysis_worker.py:81`, `pipeline.py:120`). An encoder count would render as "1 / 3 patches", because `JobProgress` always appends "patches" (`AnalysisPanel.tsx:311`).
  - `("feature_extraction", done, patch_count)`, where `done` counts patches that **all** missing encoders have embedded.

  Progress still goes through the existing `ThrottledProgress` (`analysis_worker.py:34-49`). The frontend needs no change.
- **D-24.** Each cache's runtime block keeps the keys of `extractor.py:191-211`.
  - Per-encoder values: `precision`, `oom_events`, `smallest_batch_used`, `encode_seconds` (forward + `.cpu()`).
  - Pass-wide values: `runtime_seconds`, `patches_per_second`, `main_process_wait_for_data_seconds`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes`, `software`.
  - `process_peak_rss_bytes` stays as is. It is `RUSAGE_SELF` (`extractor.py:272-280`), so it covers the **main process only**; DataLoader workers are not counted. Docs and reports label it that way, and no RAM decision uses it (D-49).
  - Added: `multi_encoder_pass: {pass_id: uuid4().hex[:16], written_encoder_ids, cache_hit_encoder_ids, shared_read: true, rows_loaded, preprocess_seconds}`.
  - The feature manifest's `encoder` metadata additionally gets `library`, `library_model_name`, `weights_revision`, `license_id` and `pooling`. These keys are written **only by the multi path**, and none of them is a path.
- **D-25.** `extract_features` (`extractor.py:105-218`) delegates to `extract_features_multi([encoder], …)[0]` when `encoder.preprocessing.resize_backend == "torch"`. Otherwise its body is **unchanged**, so Phase 3 behaviour and tests stay identical. The single-encoder inference path (`inference/pipeline.py:123`) therefore works for new-encoder caches with no Phase 8 edit.

### H. Worker job (ENC-03)
- **D-26.** The kind stays `feature_extraction` (`analysis_worker.py:29-31`), with no new job type.
  - Spec: `encoder_ids: list[str]` (≤ 4, unique) and `feature_ids: list[str]`, aligned with each other. The legacy `encoder_id` is kept and equals `encoder_ids[0]`. The worker reads `spec.get("encoder_ids") or [spec["encoder_id"]]`.
  - Result: the legacy part-0 keys (`feature_id, cache_hit, patch_count, embedding_dim, encoder_id, extraction_id, runtime`), plus `feature_ids, encoder_ids, cache_hits, embedding_dims` in spec order.
- **D-27.** Changes to `run_feature_extraction_job` (`:60-104`):
  1. Resolve specs and availability for **all** ids, then compute identities and hits before loading any network. This step is torch-free.
  2. **Only when the spec carries `feature_ids`**, check that the recomputed list equals `spec["feature_ids"]`. On mismatch, raise `EncoderUnavailableError("Installed encoder weights changed after the job was submitted.")`. Legacy specs, including the `test_worker.py:22-33` `extraction_spec` helper, have no `feature_ids` and skip the check. An unconditional lookup would raise KeyError and surface as `internal_error`.
  3. If every part hits, return the result. No device work and no encoder load happen.
  4. Decide the device **without initialising CUDA** (R-26), using only `config.device` and `torch.cuda.is_available()`.
     - If the request would fall back to CPU (`auto` with no CUDA) and any missing encoder is timm, raise `DeviceUnavailableError`. Its message says that `device=cpu` must be set explicitly to force CPU. This never happens silently.
     - An explicit `cpu` is allowed.
  5. For a CUDA request, follow the D-47 order:
     - Phase 5's lease and Ollama unload for this kind (wherever Phase 5 wired them) must already have run.
     - Then, if any missing encoder is timm, call `check_cuda_headroom(MULTI_ENCODER_MIN_FREE_BYTES)`. Failure raises `gpu_busy`.
     - Only then call `resolve_device`, which calls `torch.cuda.get_device_properties` (`device.py:70-71`).

     Today `resolve_device` runs first (`analysis_worker.py:80`). If the audit (D-01) finds Phase 5's wiring after it, 08-02 moves `resolve_device` below the wiring.
  6. Load only the missing encoders, then call `extract_features_multi`. In `finally`, delete the encoders and call `release_cuda_memory()`.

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
- **D-31.** Response and schema additions, all optional with defaults, and mirrored in `src/frontend/src/services/api.ts`.
  - **Every new TypeScript field is optional:** `library?: string`, `license_id?: string | null`, `license_url?: string | null`, `license_requires_acceptance?: boolean`, `license_accepted?: boolean | null`, `weights_size_bytes?: number | null`, `encoder_ids?: string[]`, `feature_ids?: string[]`, `caches?: FeatureCacheInfo[]`.
  - Reason: `tsconfig` includes `src`, so test files are type-checked. The existing fixtures (`AnalysisPanel.test.tsx:8-19`, `:135-136`) lack these fields, and they must stay unchanged and pass `tsc --noEmit`.
  - The panel treats a missing value as its default (`[]`, `false`, `null`).

  The additions:
  - `FeatureStatusResponse` (`:119-126`, TS `:323-331`) gains `feature_ids: list[str] = []`, `encoder_ids: list[str] = []` and `caches: list[FeatureCacheInfo] = []`, in request order. `feature_id`, `encoder_id` and `cache` stay as part 0.
  - `EncoderInfo` (`:47-57`, TS `:265-276`) gains `library`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted` and `weights_size_bytes`.
  - `ModelInfo` (`:60-72`, TS `:278-291`) gains `encoder_ids: list[str] = []`. The value is `summary().get("encoder_ids")`, falling back to `[encoder_id]` if one is set. If Phase 5 did not add `encoder_ids` to `CheckpointContract.summary()` (`checkpoint.py:149-165`), 08-02 adds it there, torch-free.
- **D-32.** `get_feature` (`:249-267`) falls back to `JobService.latest_for_feature(feature_id)`, which calls the new `JobStore.latest_containing(token, job_type="feature_extraction")`.
  - SQL: `WHERE job_type = ? AND (dedup_key = ? OR instr('+' || dedup_key || '+', '+' || ? || '+') > 0) ORDER BY created_at DESC, rowid DESC LIMIT 1`.
  - It runs only after `FEATURE_ID_PATTERN` validation.
  - The encoder id is looked up as `spec["encoder_ids"][spec["feature_ids"].index(feature_id)]`, falling back to `spec["encoder_id"]`.
- **D-33.** An **API-side** refusal stays in place until Phase 9. `submit_prediction` (`:270-311`) raises `IncompatibleModelError` (422 `incompatible_model`) with the message "Multi-encoder inference is not available in this version." when the contract has more than one `encoders[]` entry, before any job is submitted.
  - **The pipeline-side refusal is Phase 5's** (reconciled 2026-09-29, per the Phase 5 coordination note "only the API-side 422 remains Phase 8's"): 05 D-25 makes `run_slide_inference` refuse such a contract right after `load_contract`, with the same message as `IncompatibleCheckpointError`, tested by `test_inference.py::test_multi_encoder_contract_refused_before_extraction`. Phase 8 adds no pipeline guard and no pipeline test; D-01 records that it landed. Together the two guards stop `contract.encoder` (= part 0, `:284`, `pipeline.py:94-103`) from being used silently.
  - **Hand-off to Phase 9.** In the commits that land multi-encoder inference, 09-02 deletes or inverts:
    - the API guard and `test_predict_refuses_multi_encoder_model` (Phase 8): 09-02 task 5 already rewrites it as `test_predict_multi_encoder_model_submits_one_job`;
    - the pipeline guard and `test_multi_encoder_contract_refused_before_extraction` (Phase 5): 09 D-19 / 09-02 task 3. 09-CONTEXT still names Phase 8's former `test_pipeline_refuses_multi_encoder_contract`, which no longer exists (pending edit in canonical_refs).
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
  - **`--extractions-in PATH`**: the Phase 7 pinned-extraction registry `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` (07 D-09).
    - An absent file exits 2 (`precondition_missing`, naming 07-01; XR-17). A file that does not match its `.sha256` sidecar or lacks `schema == "cohort-extractions/1.0"` exits 3 (integrity; D-50).
    - The CLI reads only the D-01 row fields.
    - For each slide, it computes the extraction id exactly as `prepare_manifest` (`:53-83`) does, but **never writes**.
    - It fails with `manifest_mismatch` if the id differs from the registry, and with `manifest_missing` if the directory or manifest is absent or stale.
    - This guarantees the Phase 7 grid, and with it the CTR-02 alignment.
  - **`--split-file PATH`**: the Phase 7 frozen split `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (07 D-13), read through Phase 5 `load_cv_split` (R-41). An absent file exits 2 (`precondition_missing`, naming the 07-02 split freeze; XR-17); a sidecar mismatch exits 3 (D-50). The sha256 is recorded in the git-ignored report and in `cohort_features_v1.json` (EVALUATION §3.2: the split is frozen before new-encoder extraction).
  - **`--verify-only` is not a GPU consumer** (D-47).
    - It skips lease acquisition, Ollama unload, device resolution and encoder loading, and never imports torch (D-39).
    - It has its own command without `--gpu-lease`, `--device` or `--num-workers` (user action 5b).
    - `--gpu-lease on` together with `--verify-only` exits 2.
  - **`--features-out PATH`** is **required** with `--verify-only` and has no default. The file is written atomically (tmp + `os.replace`) after `assert_public_payload_clean` (registry profile, R-43).
    - If `n_ok < n_slides`, the registry is still written, with each slide's `status`, and the CLI exits **6** (`missing_features`; stderr JSON `{"error": "missing_features", "reason": "missing|misaligned", "n_missing", "n_misaligned"}`; D-50). Phase 9 requires N/N and refuses such a file.
    - Phase 8's evidence is `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`, consumed by 09 D-02(e).
    - Phase 16 calls `verify_cohort_features` directly (16-CONTEXT), so this file is never overwritten by accident.
  - **`--min-free-gb 20`.** The CLI refuses to start below this much free disk.
  - **Lease.** Phase 7's `--gpu-lease {auto,on,off}` acquires the lease once for the whole run, in the D-47 order (07-CONTEXT D-06), on the lock `wsi_ai.runtime.paths.gpu_lock_path()` (D-46). `off` is accepted only with `--device cpu` (R-26). Phase 14 adds the yield.
  - **Report rows** gain `feature_ids {encoder_id: feat_id}`, `cache_hits {…}`, per-encoder `encode_seconds` and `error_code`.
    - Error codes come from Phase 7's `cohort_batch.classify_failure`. Phase 8 extends it with `manifest_missing`, `manifest_mismatch`, `encoder_unavailable`, `device_unavailable` and `gpu_busy`.
    - Rows carry no slide path, file name or raw exception text (R-27). A message, if kept, goes through Phase 7's `cohort_batch.redact_error`. The report is git-ignored (`experiments/runs/**`) and uses the R-43 registry profile.
    - The report's top level adds the D-49 `memory` aggregate.
  - **Exit codes: the shared table, as D-50 applies it** (0 · 1 ≥ 1 slide failed · 2 usage, config or missing precondition · 3 integrity · **5 `gpu_busy`** · **6 missing or misaligned features**). This draft previously said 75 for `gpu_busy` and had no 3 or 6.
- **D-39.** Verification and the registry. New torch-free function `verify_cohort_features(processed_dir, extraction_rows, encoder_identities) -> dict` in `src/ai/wsi_ai/datasets/cohort_batch.py`.
  - Per slide, it requires exactly one completed cache per encoder, with identical `extraction_id`, `manifest_fingerprint`, `slide_version` and `patch_count`, checked through `open_feature_cache` validation.
  - Output: the coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`, git-ignored (`data/*`), beside the Phase 7 registries. This is the path 09 D-02(e) consumes; 09 calls it "`coverage.json` in earlier drafts". The directory is resolved through `wsi_ai.runtime.paths` (D-46). Schema `cohort-features/1.0`:
    ```
    {task_id, dataset_sha256, cohort_extractions_sha256, cv_split_sha256, created_at,
     encoders:[{encoder_id, encoder_version, weights_sha256, preprocessing_fingerprint, embedding_dim, license_id}],
     slides:[{slide_id, partition, extraction_id, patch_count, feature_ids:{…}, status: ok|missing|misaligned, error_code}],
     summary:{n_slides, n_ok, n_failed, bytes_by_encoder}}
    ```
  - It contains no paths, file names or barcodes. It is a **git-ignored registry** under R-43: before writing it passes `privacy.assert_public_payload_clean` (`forbid_internal_ids=False`; `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID` still apply), and internal `slide_`/`ext_`/`feat_` ids are allowed. It is never committed. A committed file that needs it cites it only as `artifact_ref("cohort_features_v1", sha256)`.
- **D-40.** `experiments/benchmarks/benchmark_feature_extraction.py` changes. The benchmark imports `wsi_ai` functions only; there is no duplicated extraction logic.
  - `--encoder-id` becomes repeatable. It replaces the hard-coded `DEFAULT_ENCODER_ID` at `:35,:58,:106,:113,:142` (`:113` is `"encoder_id": DEFAULT_ENCODER_ID` in the report).
  - **Slide source: exactly one of two modes**, in an argparse mutually exclusive group. `--slide`/`--manifest` lose `required=True` (`:93-94`); giving both modes, or neither, exits 2.
    - `--slide PATH --manifest DIR` (CMU-1 or ad hoc). The two flags must be given together.
    - `--auto-select 40x`. It requires `--task-config`, `--extractions-in` (D-38 registry), `--split-file` and `--qc-csv`.
  - **`--auto-select` resolution.**
    1. D-42 picks the `slide_id`.
    2. The label CSV named by the task config's `dataset_manifest` is loaded with `load_labeled_dataset(..., data_dir=--data-dir)`. That loader checks `slide_id == compute_slide_id(slide_ref)`. The slide path is `--data-dir / slide_ref`.
    3. The manifest dir is `--manifests-root / <slide_id> / <extraction_id>`, using the registry row. An absent manifest dir or resnet cache exits 6 (`missing_features`); a manifest that reports another slide_id or extraction_id exits 3 (integrity; D-50).
    4. The expected resnet feature id for `resnet_parity` is the registry row's `feature_id`.

    The slide path and file name are never printed or written (R-27).
  - **Directory flags.**
    - `--manifests-root` (new, read-only) is where Phase 2 manifests and the existing caches live.
    - `--processed-dir` keeps its current meaning (`:96`, `:139-140`): the output of the cold extraction, a temporary directory by default. The benchmark never writes into `data/processed`.
    - The defaults come from `wsi_ai.runtime.paths` (D-46): `--data-dir` = `raw_data_dir()`, `--manifests-root` = `processed_dir()`, `--weights-dir` = `encoder_weights_dir()`.
  - **`--split-file`** is verified against its sidecar (absent → exit 2 `precondition_missing`; mismatch → exit 3; D-50). Its sha is recorded as the committed `inputs[]` entry `artifact_ref("cv_split_v1", sha256)` (D-41). This gates the 40× run on the frozen split (EVALUATION §3.2). `--extractions-in` and `--qc-csv` are checked the same way (absent → exit 2 naming 07-01 / 06-03).
  - **`--multi`**, in raw mode, measures:
    - read throughput with 0, 2 and 4 workers;
    - each single encoder;
    - the dual pair (ConvNeXtV2 + Swin);
    - the triple set, at bs 32. `--batch-sizes 32,64` is optional. `--num-workers-list 2,4` is **required for the 40× run**, because the D-43 worker rule needs the dual config at both 2 and 4 workers.
  - It then runs a cold triple `extract_features_multi` into `--processed-dir`, measures the cache-hit time, and measures precision parity (fp32 vs the D-18 precision, 256 seeded rows).
  - `--expect-feature-id resnet50_trunc_imagenet=feat_…` asserts the ID is unchanged. `--compare-cache DIR` reports the min and mean cosine of resnet embeddings against the existing cache.
  - `--thermal-minutes N` loops the dual config over the slide. Every 30 s it records the window's patches/s and `nvidia-smi --query-gpu=temperature.gpu,clocks.sm,power.draw,utilization.gpu --format=csv,noheader,nounits` (this query works on this machine today).
  - **GPU order (D-47).**
    1. Parse the arguments and select the slide (torch-free).
    2. Decide the lease from `--device` and `torch.cuda.is_available()` only. Then take `GpuLease(gpu_lock_path(), holder_kind="cli", holder_id=f"benchmark_feature_extraction:{pid}", purpose="benchmark")`, then `unload_ollama_models(host)`, then `check_cuda_headroom(MULTI_ENCODER_MIN_FREE_BYTES)`.
    3. Take `gpu_idle_snapshot` (nvidia-smi, no context in this process).
    4. Only then call `resolve_device`, the `host.gpu` probe `torch.cuda.get_device_name` (`:115`, which creates a context) and the encoder loads.

    Every mode that touches CUDA takes the lease first, including the legacy CPU+CUDA loop. `--gpu-lease {auto,on,off}` defaults to `auto`; `off` is accepted only with `--device cpu`. `gpu_busy` exits 5 with stderr JSON `{"error": "gpu_busy", "reason", "message"}` (05 D-46), never falling back to CPU (D-50).
  - **Memory.** Every `read_throughput[]` and `configs[]` run and the thermal loop run inside the D-49 sampler.
  - `"slide": args.slide.name` (`:108`) is replaced by the role label `slide_role` in the committed JSON; the `slide_id` goes only to stdout and to the git-ignored id sidecar (D-41, R-43).
  - The exact commands are in user action 4. All Phase 8 commands run from the repo root (D-46).
- **D-41 (reconciled 2026-09-29: XR-09, R-43).** Committed artifacts hold **role labels and measurements only**: `experiments/benchmarks/phase8_multi_encoder_cmu1.json` and `experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, schema `phase8_multi_encoder_benchmark/1.0`. The earlier draft wrote `slide_id`, `extraction_id` and `feature_ids` into them and checked them with `forbid_internal_ids=False`. That contradicted the owner's committed-JSON rule (06 D-56), so those ids now live in a git-ignored sidecar.
  - Top-level keys: `honesty_level: "REAL-VERIFIED"`, `measured_at`, `slide_role` (`"cmu1"` | `"tcga_40x_bench_a"`), `patch_count`, `slide{mpp_x, mag_class, objective_power, compression}`, `host` (GPU/CPU model and RAM; no hostname), `software`, `gpu_idle_snapshot` (numbers only: memory used/total, utilisation, temperature; no process names or paths), `lease{used, wait_seconds, hold_seconds}`, `read_throughput[]` and `inputs[]`.
  - `inputs[]` holds `privacy.artifact_ref`s only (06 D-56): in both files `artifact_ref("phase8_bench_ids_<role>", <sha256 of the sidecar bytes>)`; in the 40× file also `artifact_ref("cv_split_v1", …)` and `artifact_ref("cohort_extractions_v1", …)`, which replace the earlier top-level `cv_split_sha256` / `cohort_extractions_sha256`. There is no `slide_id`, `extraction_id`, `feature_id(s)`, `patient_key` or path anywhere in the file.
  - 40× file only (null for CMU-1): `selection{rule: "D-42", mag_class, compression, compression_relaxed, n_candidates}`.
  - **Id sidecar (git-ignored; R-43 registry profile).** `experiments/runs/phase8_benchmarks/phase8_bench_ids_<role>.json` (role `cmu1` or `tcga_40x_bench_a`), schema `phase8-benchmark-ids/1.0`: `{schema, slide_role, slide_id, extraction_id, patch_count, feature_ids{encoder_id: feat_id}, resnet_parity{expected_feature_id, feature_id}|null, partition|null, cv_split_sha256|null, cohort_extractions_sha256|null}`.
    - Canonical JSON (sorted keys, no timestamps), written atomically **before** the committed file, whose `inputs[]` carries its sha256. The directory is resolved through `experiments_runs_dir()` and checked with `assert_run_dir_allowed` (R-25).
    - A rerun of the same role overwrites it, and the committed ref changes with it.
  - **Checks before writing; a finding writes nothing and exits 3 (integrity, D-50):** the sidecar passes `privacy.assert_public_payload_clean` (registry profile: internal ids allowed; barcodes, GDC UUIDs, file names and paths rejected); the committed file passes `privacy.assert_committed_json_clean` (no `slide_`/`ext_`/`feat_`/`inf_`/`job_` ids, `patient_key`, barcodes, GDC UUIDs, file names or `data/`/`experiments/runs/`/absolute paths; well-formed refs).
  - The benchmark writer test compares both key trees with the 06 D-56 shape fixture (`PHASE8_BENCH_CMU1`, `PHASE8_BENCH_TCGA40X`, `PHASE8_BENCH_IDS_SIDECAR`).
  - `configs[]`: `{encoders, batch_size, num_workers, precision{}, patches, seconds, patches_per_second, read_wait_share, per_encoder_encode_seconds{}, preprocess_seconds, peak_gpu_memory_allocated_mib, peak_gpu_memory_reserved_mib, main_process_peak_rss_mib, memory{}}`. `memory` holds the D-49 summary; `read_throughput[]` entries carry it too.
  - Resolved absolute paths go to stdout only (R-25), never into these committed files (R-28).
  - `full_extraction`: `{cold_wall_seconds, cache_hit_seconds, rows_loaded, cache_size_mb{encoder_id: MB}, runtime{}}`. The per-encoder `feature_ids` are in the sidecar. Encoder ids such as `resnet50_trunc_imagenet` are catalogue names, not internal ids, and stay.
  - Parity and thermal: `resnet_parity{feature_id_equal, min_cos, mean_cos}|null` (the expected and actual `feat_` ids are in the sidecar), `precision_parity{enc:{rows, candidate, min_cos, mean_cos, passes}}`, and `thermal{minutes, samples[], rate_first_5min, rate_last_5min, drift_pct}|null`.
  - Also `cohort_projection{total_patches, projected_hours_dual}|null` and `comparison_to_research`, which holds the VISION §7.1 numbers.
  - `read_wait_share = main_process_wait_for_data_seconds / runtime_seconds`. **No slide file name, barcode or path** is written to either file (DATA-06, R-27), and no internal id to the committed one (R-43).
- **D-42.** 40× slide selection. New torch-free `select_benchmark_slide(qc_rows, extraction_rows, *, mag_class="40x", compression="JPEG") -> str` in `cohort_batch.py`.
  - **Vocabulary is Phase 6's `qc/slides_qc.csv`** (06-CONTEXT D-43):
    - `qc_status ∈ {pass, fail}`, **not** `ok`;
    - `mag_class ∈ {40x, 20x, other, unknown}`;
    - `compression ∈ {JPEG, J2K, other, unknown}`;
    - `split ∈ {train, val, test}`.

    Any other value raises ValueError, so vocabulary drift fails loudly instead of ending as BLOCKED.
  - Rows are joined on `slide_id`. **`partition` comes from the Phase 7 registry rows** (`dev|test`); qc rows carry `split`, not a partition.
  - Candidates must satisfy all of:
    - registry `partition == "dev"`. Every registry row is ok by construction (07 D-09);
    - qc `qc_status == "pass"`;
    - qc `split ∈ {train, val}`. A registry/qc disagreement raises ValueError.
    - matching `mag_class` and `compression`.
  - It picks the candidate whose registry `patch_count` is closest to the candidates' median, breaking ties by the smallest `slide_id`.
  - If there is no JPEG candidate, the compression filter is dropped and `compression_relaxed: true` is recorded. If there is still none, it raises `LookupError`; the benchmark reports BLOCKED and exits 2.
  - Test slides are never used. The function returns only a `slide_id`; barcodes and `gdc_file_id` from the qc rows never leave it.
- **D-43.** Cohort run protocol: **user-run, overnight**.
  - Preconditions:
    - the Phase 7 registry `cohort_extractions_v1.json` exists and matches its sidecar; it is written only when every cohort slide is ok;
    - `cv_split_v1.json` is frozen and matches its sidecar;
    - both new encoders are `available` with the licence accepted;
    - the 40× benchmark is done;
    - Ollama is idle (the lease step unloads resident models);
    - the laptop is on AC power in performance mode.
  - Settings: batch 32, precision `auto` (D-18), `--partition all`, since test features are extracted label-free, as in 07-CONTEXT D-03.
  - **Worker rule.** Use `--num-workers 4` only if **all** of these hold in the 40× benchmark; otherwise use 2:
    - `read_wait_share` at 2 workers is > 0.10;
    - the 4-worker dual config kept all three D-49 memory limits: `memory.system_mem_available_min_mib ≥ 1024`, `memory.process_tree_peak_pss_mib ≤ 3584` (3.5 GiB) and `memory.swap_used_delta_mib == 0`.

    `process_peak_rss_bytes` (main process only) plays no part in this decision.
  - Pass all three encoders. resnet cache-hits, so only the dual pass runs.
  - If `cohort_projection.projected_hours_dual` is > 8 h, the default is to split the run across nights with Phase 7's `--slide-ids`/`--limit`. Nano (D-04) is used only with a user decision and an ADR.
  - To resume, rerun the identical command; cached encoders are skipped.
  - **Closure rule: one rule for ENC-02 R and ENC-05.**
    - `cohort_features_v1.json` must reach `n_ok == n_slides` (N/N) over every registry slide, dev and test, and `failures.json` must be **empty at close**.
    - Failures during the run (transient OOM, `gpu_busy`, disk) are resolved by rerunning. They are listed with their resolution in the phase report.
    - A failure that survives reruns keeps ENC-05 **BLOCKED** and goes to the user. Phase 6 reserve replacement is closed once the split is frozen (07 D-07), so the remedy is a user decision recorded in DECISIONS, for example a new split version under Phase 7's procedure.
    - A slide is never skipped silently: Phase 9 pairing needs N/N (09 D-02(e)).
  - `failures.json` rows: `{slide_id, partition, error_code, missing_encoder_ids}`, with no exception text (R-27). It is a git-ignored registry and passes `assert_public_payload_clean` (R-43 registry profile) before writing.
  - Outputs, all git-ignored:
    - `experiments/runs/features_tcga_nsclc_v1/{prepare_report.json, verify_report.json, failures.json}`, inside `experiments/runs/` (R-25);
    - `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (D-39).
- **D-44.** `docs/phase8-report.md` is written in English. It puts an honesty label (MEASURED/REAL-VERIFIED vs E) on every number.
  - Contents: measured vs VISION §7.1 tables, the precision decision, the chosen cohort parameters (with the D-43 memory evidence), wall time and lease hold time, storage used, and a table of failures that occurred during the run with how each was resolved. That table gives error_code, partition, count and resolution, with **no `slide_id`**: the report is a committed artifact (R-43). The per-slide detail stays in the git-ignored run reports, cited by logical name + sha256 (`artifact_ref`).
  - It makes no classification claims.

### L. Docs and ADRs
- **D-45.** One ADR: "Dual-path frozen encoders: IN-22k matched ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction". It takes the next free number in `docs/DECISIONS.md`, which currently ends at ADR-24. **ADR-25 is not used**; 14-03 reserves it.
  - A conditional ADR is added only for a bf16/fp32 precision change (D-18) or for Nano (D-04).
  - Docs to update: `docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md`, `experiments/README.md`, `docs/TODO.md`, `AGENTS.md` and a README licence note (see the exit checklist).

### M. Paths, GPU order, memory measurement and test isolation (R-25, R-26, R-40)
- **D-46 Paths (R-25).**
  - Every Phase 8 CLI path (the benchmark, and the Phase 8 additions to `prepare_features.py`) takes its default from `wsi_ai.runtime.paths`, never from the CWD.
  - **The GPU lock is always `gpu_lock_path()`** (`$WSI_JOBS_DIR/gpu.lock`, otherwise `<repo>/data/jobs/gpu.lock`). There is no `--jobs-dir` flag and no lock path in any config. A benchmark run from `src/backend` and a cohort run from the repo root therefore exclude each other.
  - Relative path arguments are resolved against the repo root, not the CWD, exactly as 07 D-10 does for `prepare_features.py`. The new flags and the benchmark follow the same rule.
  - The documented Phase 8 commands are written repo-relative and run from the repo root. Their arguments and lock would resolve the same way from any other directory.
  - The weights CLI keeps its explicit required `--dest`.
  - CLIs print the resolved absolute paths on stdout (R-25); committed JSON never contains them (R-28).
  - Run outputs live inside `experiments/runs/`, including the benchmark id sidecars (`experiments/runs/phase8_benchmarks/`, D-41). Cohort registries live under `data/splits/tcga_nsclc_luad_lusc/` (07 D-09/D-13, D-39). Both roots are git-ignored, which is what R-43 requires of files that carry internal ids.
  - `WSI_*` directory values must be absolute (R-42); tests always set absolute tmp paths.
- **D-47 GPU order (R-26)** for every Phase 8 GPU consumer: the worker job (D-27), `prepare_features.py` (D-38) and the benchmark (D-40).
  1. Acquire `GpuLease`.
  2. `unload_ollama_models`.
  3. `check_cuda_headroom` (`MULTI_ENCODER_MIN_FREE_BYTES` whenever a timm encoder is loaded).
  4. Only then `resolve_device`, CUDA init and encoder loads.

  Rules:
  - Whether a lease is needed is decided only from the requested device string and `torch.cuda.is_available()`, which creates no context.
  - `--gpu-lease off` is accepted only with `--device cpu`; any other combination exits 2.
  - `--verify-only` and the torch-free CLIs are not GPU consumers and never take the lease.
- **D-48 Test isolation (R-40; Ollama).**
  - Phase 8 tests point every data directory they touch (processed, models/encoders, jobs, report and features outputs) at tmp.
    - Backend tests build Settings only through the existing isolating `settings` fixture (`src/backend/tests/conftest.py:64-78`).
    - Experiments tests set `WSI_JOBS_DIR` to tmp and run `--device cpu --gpu-lease off`.
  - **Dead Ollama host.** Phase 8 tests reach the Phase 5 lease + unload wiring. Phase 14 D-16's isolation arrives later, so without this they could unload the developer's real models.
    - Phase 5 provides it: 05 D-04's autouse `_isolate_wsi_env` sets `WSI_OLLAMA_HOST=http://127.0.0.1:9` and tmp `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR` and `WSI_EXPERIMENTS_RUNS_DIR` in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` and a new `experiments/tests/conftest.py`. Phase 8 adds no second fixture; 08-01 task 0 records that it landed (D-01). Only if the audit finds it missing do 08-01/08-02/08-03 add the dead-host fixture themselves. Tests marked `ollama` (R-33) are exempt.
    - Worker specs and Settings built by tests carry that host whenever the audited API reads it from them.
    - Tests that assert unload order monkeypatch `unload_ollama_models` with a recorder.
  - Real-CUDA tests never acquire the real lease. `gpu_lease_free` only reads the holder of the real `gpu_lock_path()` (`read_holder`) and skips with "GPU lease held by …". The small race with a CLI starting afterwards is accepted and documented.
- **D-49 Memory measurement.**
  - New torch-free `wsi_ai.runtime.memory.ProcessTreeMemorySampler`: a context manager with a background thread sampling every 0.5 s from `/proc`. Its `summary()` returns:
    - `system_mem_available_min_mib`: the minimum of `MemAvailable` in `/proc/meminfo`;
    - `process_tree_peak_rss_mib`: the peak summed `VmRSS` of the main pid plus all descendants (DataLoader workers), from `/proc/<pid>/status`. It is an upper bound, because copy-on-write pages are shared;
    - `process_tree_peak_pss_mib`: the same sum from `/proc/<pid>/smaps_rollup` `Pss`;
    - `swap_used_delta_mib`: `SwapTotal − SwapFree` at the end minus at the start.

    Off Linux, every field is None.
  - Users:
    - the benchmark, per `read_throughput[]` / `configs[]` entry and for the thermal loop;
    - `prepare_features.py`, one run-level `memory` aggregate in the report.
  - The D-43 worker rule uses these values. `process_peak_rss_bytes` stays, labelled main-process only (D-24).

### N. Exit codes (XR-12, R-41; added 2026-09-29)
- **D-50.** Every Phase 8 CLI follows the shared 07 D-05 table, which R-41 applies to every CLI in Phases 5–9 and 16. No number is reused with another meaning. Every non-zero exit prints a machine-readable stderr JSON `{"error": <reason code>, "reason", "message"}`, so callers switch on the reason code, and a `gpu_busy` never turns into a CPU run.

  | Code | `prepare_features.py` (Phase 8 additions) | `benchmark_feature_extraction.py` | weights CLI (D-14) |
  |---|---|---|---|
  | 0 | ok (`--verify-only`: N/N) | ok | installed or already verified |
  | 1 | ≥ 1 slide failed; rows carry `error_code` (`manifest_missing`, `manifest_mismatch`, `cuda_out_of_memory`, …); rerun resumes | — | download failed (network/HTTP; nothing installed) |
  | 2 | usage, config or preflight: duplicate `--encoder-id`; `--gpu-lease off` without `--device cpu`; `--gpu-lease on` with `--verify-only`; `--verify-only` without `--features-out`; free disk below `--min-free-gb`; `precondition_missing` (absent registry, split or QC file, naming 07-01 / 07-02 / 06-03; XR-17); relative `WSI_*` (R-42) | both or neither slide mode; `--slide` without `--manifest`; `--gpu-lease off` without `--device cpu`; `precondition_missing`; D-42 finds no candidate (BLOCKED) | licence not accepted; unknown encoder; `accept` with no installed file |
  | 3 | integrity: `--extractions-in` / `--split-file` sidecar or schema mismatch; an R-43 privacy finding in an output (nothing written) | integrity: sidecar mismatch; manifest reports another slide or extraction id; `--expect-feature-id` differs; an R-43 privacy finding (nothing written) | integrity: pinned checksum fails |
  | 4 | never (no test access; test features are extracted label-free, as in 07 D-03) | never | never |
  | 5 | **`gpu_busy`**: lease timeout, Ollama unload failure or headroom failure (D-47); no encoder loaded, no CPU fallback | **`gpu_busy`**, same rule | never |
  | 6 | **missing or misaligned features**: `--verify-only` with `n_ok < n_slides` (the registry is still written; D-38) | **missing features**: the registry row's manifest dir or resnet cache is absent | never |
  | 7, 8 | never (register only) | never | never |

  The earlier draft used 75 for `gpu_busy`, exited 2 on sha mismatches and privacy findings, and used 3 for "licence not accepted" in the weights CLI; all of these are superseded.

### Claude's Discretion

- Internal helper names beyond the public signatures above, and whether `TimmPooledBackbone` lives in `timm_backbones.py` or `encoder.py`.
- The architectures used by the synthetic offline-load test. Suggested: random-init `swin_tiny_patch4_window7_224` and `convnextv2_atto` (or `convnextv2_tiny`) saved to tmp safetensors with a synthetic spec. Whether `convnextv2_atto` exists in the installed timm is **UNVERIFIED**.
- The stdlib downloader of D-17: implement it only if the redirect fails.
- `cudnn.benchmark`: measure on/off once on CMU-1. If it gains ≥ 10 %, enable it inside `extract_features_multi` on CUDA and record it in the runtime block (runtime-only, ADR-19).
- An extra J2K read-throughput measurement on one development slide, if present, recorded as an additional `configs[]` entry.
- Benchmark subset sizes, sampling cadence (≤ 60 s) and the JSON layout beyond the required keys.
- Memoising the `LICENSE_ACCEPTED.json` read by mtime. AnalysisPanel markup and CSS within the D-35..D-37 testids.
- Whether `--verify-only` also checksums the h5 files: optional, and slow.

### Deferred Ideas (OUT OF SCOPE)

- **Phase 9:**
  - `dual_path_abmil` (V1–V5, optional V6) and dual-path contract validation;
  - multi-encoder inference (`extract_features_multi` for the missing roles, `bag_feature_key`, `result.json` `encoder_ids`/`feature_cache_ids`, removal of the D-33 API guard and of Phase 5's pipeline guard (05 D-25), the single pipeline-version bump);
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
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| ENC-01 | Two encoder specs (`convnextv2_tiny_in22k_imagenet`, `swin_tiny_in22k_imagenet`) with pinned revision URLs, full sha256 and licences; weights CLI `--accept-license`; `status` shows licence and size; timm in `[ml]` only; offline load; 768-d asserted | Both weight files are already on disk and match the pinned sha256/size (re-verified today); offline load via `pretrained_cfg_overlay={"file": ...}` reproduced today with sockets disabled (shape `(2, 768)`); `torch.hub.download_url_to_file` follows the HF redirect (Phase 4 fetch exit 0) and raises `RuntimeError` on a hash mismatch; licences confirmed on the HF model cards |
| ENC-02 | Read-once multi-encoder extraction: raw uint8 dataset mode, per-encoder GPU preprocessing, one cache per encoder, all-or-nothing commit, per-encoder hit skip and OOM split, progress across encoders | `FeatureCacheWriter` split into `finalize`/`publish` is feasible (read in full); `_encode_resilient` is reusable per encoder; torch bicubic+antialias resize measured against PIL (max abs diff 0.0067 on a 0-1 scale); fingerprints `527fffca099d25b1` / `9762f2843cec838d` reproduced today |
| ENC-03 | Jobs and API accept `encoder_ids`; legacy `encoder_id` kept; composite dedup; AnalysisPanel derives required encoders from the selected model | Phase 5 already landed `encoder_ids` in `CheckpointContract.summary()` and the pipeline multi-encoder refusal; worker `main()` already wraps every job in `gpu_session`; current `submit_feature_extraction`, `get_feature`, `submit_prediction` and AnalysisPanel read for exact insertion points |
| ENC-04 | Tests: no-network load, dims, golden checksum, wrong-sha refusal, fp16 vs fp32 cosine >= 0.999 (bf16 fallback documented), API imports neither torch nor timm | SPK-03 already measured fp16 min cosine 0.99998 / 0.99992 (pass) and bf16 0.9953 / 0.9983 (fail); the existing API subprocess guard already asserts `timm` is absent; `HF_HUB_OFFLINE` is read at import time (cited) |
| ENC-05 | Benchmarks on CMU-1 and one 40x TCGA slide (patches/s, read-wait share, peak VRAM, 30-min thermal); ConvNeXtV2 and Swin caches for every cohort slide (N/N); failure report empty at close | The 06-03 / 07-01 / 07-02 gate is already open (registry, split and QC files exist, 150 slides, 1,534,322 patches); Phase 7 pilot shows the TCGA run is read-bound, J2K is 51 % of patches; projected dual run 2.8-3.9 h (E); `nvidia-smi` thermal and clock-event queries confirmed to work |
</phase_requirements>

## Project Constraints (from CLAUDE.md)

`CLAUDE.md` delegates to `AGENTS.md`, which carries these directives (all treated as locked; none is contradicted by the recommendations below):

- Algorithms and models live in `wsi_ai`; backend orchestrates, `experiments/` imports; **the FastAPI process must not import torch** (tested). Heavy AI work only in worker subprocesses, one GPU job at a time.
- IDs, never paths, in APIs (`slide_id`, `extraction_id`, `feature_id`, `model_id`, `inference_id`, `job_id`); feature caches keyed by slide version + manifest fingerprint + encoder weights + preprocessing, written atomically, row i == manifest row i.
- Encoders: weights installed explicitly, never auto-downloaded; `resnet50_trunc_imagenet` is an engineering baseline, not a pathology foundation model.
- TCGA names/paths never exposed; public payloads go through `wsi_ai.privacy`; barcodes, GDC UUIDs and slide file names only under `data/raw/tcga_nsclc/**` and in memory.
- Paths come from `WSI_*` (absolute only) or the repo root via `wsi_ai.runtime.paths`, never CWD-relative.
- Every GPU consumer holds the lease (`gpu_session`); `gpu_busy` is exit 5, never a silent CPU fallback.
- Synthetic fixtures are never reported as performance; never commit secrets, patient data, slides, embeddings or checkpoints.
- Verify code before modifying; if code and docs disagree, inspect the code and fix the docs.

## Summary

Phase 8 is largely an integration phase on a codebase that has moved substantially since `08-CONTEXT.md` was written (2026-09-28/29). Phases 4-7 are complete, so the "expected names" of the D-01 interface audit can now be audited directly. Four facts dominate planning. (1) The SPK-03 spike already installed both weight files under the exact target layout, with the pinned sha256 and size, loaded them offline with `(B, 768)` output, and measured fp16 as sufficient (bf16 fails the 0.999 rule), so ENC-01/ENC-04 reduce to productionising a verified builder and writing the licence-acceptance record. (2) Phase 5 already wired `gpu_session` (lease, Ollama unload, 2 GiB headroom, post-init policy) into the worker `main()`, so the explicit headroom call and ordering test planned in D-27/08-02 are redundant. (3) The real TCGA cohort is read-bound, not GPU-bound: the Phase 7 pilot measured 166-182 patches/s (JPEG) and 69-96 patches/s (J2K) for resnet alone at 2 workers, with read-wait shares of 0.66-0.87, and J2K slides carry 786,770 of 1,534,322 patches; the D-42 JPEG-preferring benchmark slide is therefore not representative of half the cohort. (4) Several as-built artifacts constrain how D-38/D-41/D-49/D-50 can be implemented without breaking existing tests (exit code 4 for leaks in `prepare_features.py`, the 11-code pin on `FAILURE_CODES`, and the key-tree shape fixtures for the committed benchmarks).

The design in CONTEXT is sound and needs no re-decision. The main planning risks are the seven reconciliation items below (F-01..F-07): none requires changing a locked semantic, but each changes where or how the code lands, and F-02 (exit 4) needs a user/planner choice. The remaining work is mechanical but wide (about +64 ai tests, +9 backend, +9 experiments, +4 vitest) and the real-data tasks are unblocked today.

**Primary recommendation:** Productionise the SPK-03 builder exactly as D-11 specifies (`pretrained_cfg_overlay={"file": ...}` + `reset_classifier(0)` + `forward_head(..., pre_logits=True)`, `HF_HUB_OFFLINE` set before `import timm`), keep fp16 for both encoders, drop the redundant worker headroom call (use Phase 5's `gpu_session`), and promote a J2K read-throughput measurement from "optional" to "required" so the cohort projection and the worker-count rule rest on representative data.

## Locked decisions vs current evidence

Items where a locked decision, an expected name or a number in CONTEXT is contradicted or made moot by code or measurements read this session. None changes a decision's intent; each is a flag for the planner (and, for F-02, the user).

| # | Locked item | Current evidence | Recommendation |
|---|-------------|------------------|----------------|
| F-01 | D-27 steps 4-5, D-47 (worker), 08-02 test `test_worker_checks_headroom_before_resolving_device`: worker calls `check_cuda_headroom(MULTI_ENCODER_MIN_FREE_BYTES)` before `resolve_device` | Phase 5 landed the wiring in `workers/analysis_worker.py` `main()`: `with gpu_session(` (line 212), `mode="on",` (214), `min_free_bytes=spec.get("min_free_vram_bytes", DEFAULT_MIN_FREE_BYTES),` (221), all before `run_job`. `runtime/gpu_lease.py:39` `DEFAULT_MIN_FREE_BYTES = 2 * 1024**3` equals D-20's `MULTI_ENCODER_MIN_FREE_BYTES = 2 * 2**30`. `resolve_device` additionally enforces the post-init policy set by `gpu_session`. [VERIFIED: analysis_worker.py:212-221, gpu_lease.py:39, device.py `_HEADROOM_POLICY`] | Do **not** add a second headroom call in `run_feature_extraction_job`. Define `MULTI_ENCODER_MIN_FREE_BYTES = DEFAULT_MIN_FREE_BYTES` (or drop the constant) and replace the headroom-order test with one that asserts the equality and that the in-process job function never calls `check_cuda_headroom`. Keep D-27 steps 1-3, the conditional `feature_ids` check, the CPU-fallback refusal (step 4) and load-only-missing (step 6). D-01 already permits this ("adapt to the audited names without changing semantics"). |
| F-02 | D-38/D-50/exit checklist: "No Phase 8 CLI uses 4"; an R-43 privacy finding exits 3 | As-built `experiments/prepare_features.py:108` `EXIT_LEAK = 4`, raised at lines 698, 766, 780, 967, 982 for `run_dir_scan`, `benchmark_leak`, `report_leak`, `extractions_leak`. 07-CONTEXT D-05 table: `4 \| test access refused, or a test id leaked`. So the same CLI exits 4 for an identifier leak in the Phase 7 outputs and (per D-50) would exit 3 for one in the Phase 8 `--features-out` output. [VERIFIED: prepare_features.py:108,698,967] | **Needs a planner/user choice.** Default: follow locked D-50 for **new** Phase 8 writers (`--features-out`, benchmark JSON/sidecar, `failures.json`: exit 3) and leave the Phase 7 leak paths untouched, and reword the exit-checklist/test claim to "no Phase 8 *addition* exits 4; Phase 7's existing leak paths are unchanged". Alternative: reuse `EXIT_LEAK = 4` for all identifier leaks in `prepare_features.py` and keep 3 only for the new benchmark and weights CLIs. Record the choice in 08-01 Task 0 audit notes. |
| F-03 | D-38: "Phase 8 extends `classify_failure` with `manifest_missing`, `manifest_mismatch`, `encoder_unavailable`, `device_unavailable`, `gpu_busy`" | `tests/test_cohort_batch.py:311` `assert len(cb.FAILURE_CODES) == 11` and `:337` `assert set(cb.FAILURE_CODES) == set(tcga_nsclc.PREPARE_FAILURE_REASONS) \| tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES`; `route_failure` raises ValueError for any code outside those sets; `test_foreign_exception_class_names_exist_in_their_modules` reads class names as text. [VERIFIED: test_cohort_batch.py:285-340] | Keep the 11-code `FAILURE_CODES` (Phase 6 coupling) frozen. Add a separate Phase 8 tuple (e.g. `FEATURE_FAILURE_CODES = FAILURE_CODES + (the five new codes)`) and extend `_FOREIGN_CLASS_CODES`/own `PrepareCheckError` subclasses for the new codes, and extend the class-name drift test with `EncoderUnavailableError` (features/encoder.py), `DeviceUnavailableError` (runtime/device.py), `GpuBusyError` (runtime/gpu_lease.py). Route all five to `fix_and_rerun`; never to `replace`. |
| F-04 | D-49 `memory{}` keys (`system_mem_available_min_mib`, `process_tree_peak_rss_mib`, `process_tree_peak_pss_mib`, `swap_used_delta_mib`) and D-41 key trees "equal to the 06 D-56 shape fixture" | The fixture's `configs[].memory` is `{"sampler_interval_s": 0.25, "rss_peak_mib": 1900.0, "gpu_used_peak_mib": 2310.0}` (committed_artifact_shapes.py:126); `software` is `{"python", "torch", "timm"}` (:145); `thermal` is `None`. The test helper `_key_tree` (test_cohort_batch.py:127) compares full-depth key trees; `test_privacy.py:387-400` iterates the fixtures. The fixture's own docstring says a deliberate schema change edits the fixture in the same commit as the writer. | 08-03 Task 3 must edit `committed_artifact_shapes.py` in the same commit as the benchmark writer: memory keys per D-49 (plus an optional `gpu_used_peak_mib` from `nvidia-smi`, see Pitfall 9), the `software` key set the writer really emits, and a `thermal` shape. Re-run `test_privacy.py` after the edit. Alternatively the writer emits exactly the fixture's three `software` keys. Do not weaken `assert_committed_json_clean`. |
| F-05 | D-43 worker rule: 4 workers only if `read_wait_share` at 2 workers > 0.10 **and** `swap_used_delta_mib == 0` | Every Phase 7 pilot TCGA 40x row had read-wait 0.66-0.87 with 2 workers (resnet only), so the first condition is trivially true; Phase 7 already adopted 4 workers (`adopted_num_workers: 4`). SPK-03 recorded `swap_used_delta_bytes` of -139264, 0 and -131072: a *decrease* is normal and fails `== 0`, while CONTEXT's own wording elsewhere says "no swap growth". [VERIFIED: tcga_resnet_pilot.json rows, timm_encoders.json real_path] | Keep the rule but state the swap condition as `swap_used_delta_mib <= 0` (or a small tolerance, e.g. <= 16 MiB) to match the stated intent; record the effective rule in the report. Treat the 4-worker decision as memory-gated, not read-gated. |
| F-06 | D-45: "next free number in `docs/DECISIONS.md`, which currently ends at ADR-24; ADR-25 is not used" | `docs/DECISIONS.md` now ends at ADR-38 (`## ADR-38: Protocol v3 refit rule ...`, line 1386); ADR-25 stays reserved by 14-03. [VERIFIED: grep of `^## ADR-` in docs/DECISIONS.md] | The Phase 8 ADR is **ADR-39** (re-check at write time; a conditional precision/Nano ADR would be ADR-40). |
| F-07 | Exit checklist: "the 6 existing AnalysisPanel tests ... unchanged"; baseline "207 / 88 / 4 / 16 / 1" | `AnalysisPanel.test.tsx` now has 13 `it(` blocks (Phase 7 added model-card/confidence tests); `AGENTS.md` records 1427 passed + 1 skipped (wsi_ai), 177 (backend), 426 (experiments), 24 (vitest). [VERIFIED: grep of `it(` in AnalysisPanel.test.tsx; AGENTS.md; `pytest --collect-only` experiments: 426] | Use the AGENTS.md counts as the Phase 8 start baseline, and require that all 13 existing panel tests pass unchanged (fixtures in them lack the new optional TS fields, D-31). |

Smaller notes (no decision impact):

- D-17 "HF 302 redirect UNVERIFIED" is **resolved**: `timm_encoders.json#/decision/recommended/download_method` is `"torch_hub"` and the Phase 4 fetch exited 0 for both pins. The stdlib streaming fallback is not needed (keep it as an untested contingency only if a future revision breaks).
- D-11 "768-d via `forward_head(pre_logits=True)` UNVERIFIED" is **resolved**: reproduced today for both models: shape `(2, 768)`, `forward_head(pre_logits=True)` equal to `model(x)` after `reset_classifier(0)` (max abs diff 0.0). SPK-03 recorded `head_equivalence_max_abs_diff` 0.0.
- D-18's bf16 branch is moot unless TCGA parity disagrees: SPK-03 measured bf16 min cosine 0.9953 (ConvNeXtV2) and 0.9983 (Swin), both failing 0.999, and fp16 0.99998 / 0.99992, passing. Expected 08-01 outcome: `auto_precision=None` (auto = fp16) for both, no conditional ADR. The SPK-03 "golden_like" numbers used **no clamp** and must not be reused for the committed golden: D-08 clamps to [0, 1] after the resize, so `encoder_golden.json` must be written fresh with the D-08 recipe.
- `experiments/conftest.py` (not `experiments/tests/conftest.py`) holds the Phase 5 `_isolate_wsi_env` autouse fixture; the dead-host Ollama fixture exists in all three conftests (D-48 resolved by Phase 5).
- The weight files already exist under `data/models/encoders/<id>/model.safetensors` with the exact pinned sha256 and size, but **no** `LICENSE_ACCEPTED.json`. User action 3 becomes record-only (`weights accept ...` or `download --accept-license` on a verified file); Q-C must still be confirmed in the user's own message (the Phase 4 acceptance was an orchestrator-run fetch on explicit instruction and is not a Phase 8 acceptance record).
- `CheckpointContract.summary()` already emits `"encoder_ids": [e.get("encoder_id") for e in self.encoders or []],` (checkpoint.py:273) and the pipeline guard `if len(contract.encoders or []) >= 2:` (pipeline.py:88) and its test `test_multi_encoder_contract_refused_before_extraction` (test_inference.py:232) exist: 08-02 touches neither file.
- D-38 `--extractions-in` "computes the extraction id exactly as `prepare_manifest` does, but never writes": the id does **not** depend on the tissue mask pixels, because `prepare_features.py:157` is `mask_id = compute_mask_id(slide_id, version, tissue_cfg.cache_key())` (metadata only). Refactor `prepare_manifest` into a shared id-resolver plus the writer, so the read-only path costs one OpenSlide header open per slide and cannot drift from the writing path.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Encoder metadata (specs, pins, licence fields), availability + licence-acceptance check | API / Backend (torch-free `wsi_ai.features.encoder_specs`) | Database / Storage (weights dir, `LICENSE_ACCEPTED.json`) | The API lists encoders and 409s unavailable ones without importing torch/timm (ADR-17) |
| Weights install and licence acceptance | CLI (`wsi_ai.features.weights`) | Storage | Explicit, user-run, offline afterwards; never in the API or loader |
| timm model build, GPU preprocessing, per-encoder forward | Worker process (GPU) | — | Owns CUDA context and OpenSlide handles; torch/timm only here |
| Raw patch read (one read, N encoders) | Worker DataLoader subprocesses | — | `read_patch` is the single source of Phase 2 pixels |
| Per-encoder cache writing, all-or-nothing publish | Storage (`FeatureCacheWriter`) driven by the worker | — | Atomic dir publish + per-feature lock already live in `feature_store.py` |
| `encoder_ids` job submission, composite dedup, catalogue fields | API / Backend (`analysis_service`, `schemas`) | Worker job store (SQLite) | Pure metadata and ID computation; no heavy imports |
| Required-encoder derivation and licence badge | Browser / Client (AnalysisPanel) | API (`ModelInfo.encoder_ids`) | The panel only reflects what the API reports; no authority over availability |
| Cohort extraction, verification, registry | Experiments CLI (`prepare_features.py`) holding the lease | Storage (`data/splits/...`) | Long unattended run; one lease for the run (Phase 14 adds yielding) |
| Benchmarks and thermal run | Experiments CLI (`benchmark_feature_extraction.py`) holding the lease | Storage (git-ignored sidecars) | Measurement needs exclusive GPU; committed JSON carries only role labels |
| Memory sampling | Torch-free runtime module (`wsi_ai.runtime.memory`) | — | Reads `/proc`; must be importable without torch |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| timm | 1.0.30 (`>=1.0.30,<1.1` per D-10) | Build ConvNeXtV2-T / Swin-T, load pinned safetensors | The only builder that reproduces the `fcmae_ft_in22k_in1k` / `ms_in22k_ft_in1k` heads; already installed and measured in SPK-03 |
| safetensors | 0.8.0 (`>=0.4`) | Pickle-free weight file format (read by timm's loader) | Weights ship as `model.safetensors`; tests also call `safetensors.torch.save_file` |
| torch | 2.14.0+cu130 (existing `[ml]`) | Forward passes, `F.interpolate` bicubic antialias, autocast | Project baseline |
| torchvision | 0.29.0 (existing) | resnet branch only | Unchanged |
| huggingface_hub | 2.2.0 (transitive of timm; not declared) | Imported by timm; must be offline | Pin nothing; control via `HF_HUB_OFFLINE` |
| h5py / numpy | 3.16.0 / 2.5.3 (existing) | Cache writer | Unchanged |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pytest | 9.1.1 | ai/backend/experiments suites | All Python tests |
| Vitest / Playwright | existing | AnalysisPanel tests / e2e | Frontend (D-35..D-37) |
| `nvidia-smi` (system) | driver 595.91.07 | Thermal, clocks, power, VRAM samples | Benchmarks only (fixed argv, no shell) |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| timm builder | torchvision / HF `transformers` ConvNeXtV2 | Different head/pooling and weights packaging; rejected by R-05 |
| `pretrained_cfg_overlay={"file": ...}` | Manual `create_model(pretrained=False)` + `load_state_dict` | The spike used both; the overlay goes through timm's `checkpoint_filter_fn` and strict load, which is what D-11 specifies |
| `torch.hub.download_url_to_file` | stdlib `urllib` streaming downloader | Only if the redirect breaks; not needed today (see the D-17 note under the reconciliation table) |

**Installation:**
```bash
cd src/backend && .venv/bin/pip install -e "../ai[ml,dev]"   # after adding timm>=1.0.30,<1.1 and safetensors>=0.4 to [ml]
```
Both packages are already installed in `src/backend/.venv` (timm 1.0.30, safetensors 0.8.0); the install step only re-resolves and records them in `pyproject.toml`.

**Version verification:** `pip index versions timm` -> latest 1.0.30 (installed); `pip index versions safetensors` -> latest 0.8.0 (installed). The seam reports timm's latest release published 2026-09-22 and safetensors 0.8.0 published 2026-06-09. [VERIFIED: pip index versions in src/backend/.venv; package-legitimacy seam]

## Package Legitimacy Audit

| Package | Registry | Age | Downloads | Source Repo | Verdict | Disposition |
|---------|----------|-----|-----------|-------------|---------|-------------|
| timm | PyPI | years (0.1.x line; latest 1.0.30 published 2026-09-22) | not reported by seam | not reported by seam (the project is huggingface/pytorch-image-models) | [SUS] (reasons: too-new latest release, unknown downloads, no repository metadata) | Flagged, **checkpoint satisfied**: already installed and user-approved in Phase 4 (ADR-31 Accepted 2026-10-11); User Action 2 re-confirms before 08-01 Task 1 |
| safetensors | PyPI | years (0.0.1 line; 0.8.0 published 2026-06-09) | not reported by seam | github.com/huggingface/safetensors | [SUS] (reason: unknown downloads only) | Flagged, **checkpoint satisfied** by the same User Action 2; already installed as a timm dependency |

**Packages removed due to [SLOP] verdict:** none
**Packages flagged as suspicious [SUS]:** `timm` [WARNING: flagged as suspicious by the legitimacy seam (heuristics: latest release is recent, no download/repo metadata) - verify before using], `safetensors` [WARNING: flagged as suspicious (no download metadata) - verify before using]. The flags are metadata artefacts: both packages are long-established Hugging Face projects, their versions appear in `pip index versions`, and both are already in the project venv from the approved Phase 4 install. The planner should still include the `checkpoint:human-verify` step, which is exactly User Action 2 ("Approve the dependency install"). Package names come from CONTEXT/ADR-31 (user-approved), not from web search.

No package with a `postinstall` concern applies (PyPI; the seam reports `postinstall: null`).

## Architecture Patterns

### System Architecture Diagram

```
                              (user, CLI)                         (user, browser)
 weights CLI: download/accept/status                       AnalysisPanel: select model
   |  --accept-license <licence_id>                                |
   v                                                               v  POST /features/extract {extraction_id, encoder_ids[]}
 data/models/encoders/<id>/model.safetensors                FastAPI (NO torch/timm)
 data/models/encoders/<id>/LICENSE_ACCEPTED.json              |  encoder_availability + licence record  -> 409 encoder_unavailable
   ^ (sha256 + licence record,                                |  identities/hits per encoder (metadata only)
   |  read torch-free)                                        |  all hit -> 200 COMPLETED
   |                                                          v  else ONE job, dedup key = sorted missing feature_ids
   |                                                    SQLite job store  ---> dispatcher ---> worker subprocess
   |                                                                                |
   +-----------------------------------------------------------------------------   | gpu_session (Phase 5): lease -> unload Ollama -> 2 GiB headroom -> policy
                                                                                    v
                                                          load ONLY missing encoders (timm_backbones, HF_HUB_OFFLINE=1)
                                                                                    |
 slide (.svs) --OpenSlide read_patch--> DataLoader workers: raw uint8 [B,3,256,256] (read ONCE)
                                                                                    v
                                         main proc: pinned batch -> GPU once -> preprocess_uint8_batch ONCE per fingerprint
                                           (resnet: normalise only | dual: bicubic-aa 256->224, clamp, normalise)
                                                                                    |
                                      for each missing encoder: _encode_resilient(autocast per D-18) --OOM--> split THIS encoder's batch
                                                                                    v
                                                    per-encoder FeatureCacheWriter.write_batch (h5 in .tmp-*, per-feature lock)
                                                                                    |
                                             all rows seen -> finalize() every writer -> publish() in input order (atomic dir rename)
                                                                                    v
                                               N caches, same extraction_id/manifest_fingerprint/patch_count; runtime block per encoder

 Cohort run:  prepare_features.py --encoder-id x3 --extractions-in registry --split-file split   (one lease for the whole run)
              -> per slide: recompute extraction id (read-only) == registry? -> extract_features_multi -> row {feature_ids, cache_hits}
              verify (separate command, torch-free, no lease): verify_cohort_features -> cohort_features_v1.json (N/N or exit 6)
 Benchmarks:  benchmark_feature_extraction.py --multi -> committed JSON (role labels) + git-ignored id sidecar (sha256 cited in inputs[])
```

### Recommended Project Structure

```
src/ai/wsi_ai/features/
  encoder_specs.py      # + EncoderSpec fields, PreprocessingConfig fields, DUAL_PATH_PREPROCESSING, verify_weights_file, license_accepted (torch-free)
  encoder.py            # + preprocess_uint8_batch, UnsupportedPreprocessingError, library dispatch in load_encoder
  timm_backbones.py     # NEW (torch+timm; sets HF_HUB_OFFLINE before import timm; build_timm_backbone, TimmPooledBackbone)
  weights.py            # + --accept-license, accept subcommand, status fields, exit codes 0/1/2/3 (top level stays torch-free)
  patch_dataset.py      # + raw=True mode
  extractor.py          # + extract_features_multi, software_versions() adds timm/safetensors via importlib.metadata
  feature_store.py      # + FeatureCacheWriter.finalize/publish, feature_job_key (torch-free)
src/ai/wsi_ai/runtime/memory.py            # NEW torch-free ProcessTreeMemorySampler (/proc)
src/ai/wsi_ai/datasets/cohort_batch.py     # + select_benchmark_slide, verify_cohort_features, Phase 8 failure codes
src/ai/wsi_ai/workers/{analysis_worker,job_store}.py  # encoder_ids spec/result, latest_containing
src/backend/app/{schemas,services}/        # encoder_ids, catalogue fields, composite dedup, predict API guard
src/frontend/src/{services/api.ts,features/analysis/AnalysisPanel.tsx}
experiments/{prepare_features.py,benchmarks/benchmark_feature_extraction.py}
src/ai/tests/data/encoder_golden.json      # NEW, numbers only
```

### Pattern 1: Offline timm builder (verified today and in SPK-03)
**What:** create the model through timm's pretrained path pointed at a local safetensors file, strip the classifier, pool through `forward_head`.
**When to use:** both new encoders; `pooling in {gap, gap_prelogits}` only.
**Example:**
```python
# Source: reproduced on this machine 2026-10-17 (timm 1.0.30, sockets patched to raise); API per
# https://huggingface.co/docs/timm/feature_extraction (reset_classifier(0), forward_features, forward_head)
import os
os.environ["HF_HUB_OFFLINE"] = "1"            # plain assignment, BEFORE the first timm/huggingface_hub import
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
import timm, torch

class TimmPooledBackbone(torch.nn.Module):
    def __init__(self, model):
        super().__init__(); self.model = model
    def forward(self, x):
        return self.model.forward_head(self.model.forward_features(x), pre_logits=True)  # [B, 768]

def build_timm_backbone(spec, weights_path):
    m = timm.create_model(spec.library_model_name, pretrained=True,
                          pretrained_cfg_overlay={"file": str(weights_path)})   # strict load via checkpoint_filter_fn
    m.reset_classifier(0)
    return TimmPooledBackbone(m)
```
Measured today: ConvNeXtV2-T head is `NormMlpClassifierHead`, Swin-T head is `ClassifierHead`, both `(2, 768)`, `forward_head(pre_logits=True)` equals `model(x)` after `reset_classifier(0)` (diff 0.0), `pretrained_cfg` mean/std equal the ImageNet constants the spec uses.

### Pattern 2: Single device-side preprocessing function
**What:** `preprocess_uint8_batch(batch, config)` runs `uint8 -> float/255 -> F.interpolate(bicubic, antialias=True, align_corners=False) -> clamp_(0,1) -> (x-mean)/std` on the batch's device in fp32, outside autocast. One implementation for CPU previews, GPU extraction and tests (D-08).
**Example:**
```python
# Source: D-08; torch docs https://docs.pytorch.org/docs/2.14/generated/torch.nn.functional.interpolate.html
def preprocess_uint8_batch(batch, config):
    x = batch.float() / 255.0
    r = config.resize_to
    if r is not None and (x.shape[-2] != r or x.shape[-1] != r):
        x = F.interpolate(x, size=(r, r), mode=config.interpolation,
                          antialias=bool(config.antialias), align_corners=False).clamp_(0, 1)
    mean = torch.tensor(config.mean, device=x.device).view(1, 3, 1, 1)
    std = torch.tensor(config.std, device=x.device).view(1, 3, 1, 1)
    return (x - mean) / std
```

### Pattern 3: Read once, preprocess per fingerprint, encode per encoder, publish all-or-nothing
**What:** one raw DataLoader; per batch move to device once, preprocess once per distinct fingerprint (cache by fingerprint in a local dict), run `_encode_resilient` per missing encoder with its own stats/autocast, write to that encoder's writer; open all writers in an `ExitStack`; `finalize()` all, then `publish()` in input order (D-20..D-22).
**Reuse:** `_encode_resilient` unchanged; `FeatureCacheWriter.commit()` becomes `finalize()` + `publish()` so single-encoder behaviour and the existing 19 cache tests stay identical.

### Pattern 4: Metadata-only catalogue + lazy heavy path
**What:** specs, pins, licence fields, `verify_weights_file`, `license_accepted` and `feature_job_key` live in torch-free modules; `timm_backbones.py` is imported only inside `load_encoder` (D-11, D-12). Enforced by the subprocess import guards.

### Anti-Patterns to Avoid
- **Second headroom/lease wiring in the job function:** Phase 5 owns it in `main()` (F-01).
- **Licence-aware verification inside the downloader:** the first `download --accept-license` would delete the freshly verified 114 MB file (D-14); use the checksum-only helper.
- **Skipping the resize for ConvNeXtV2:** ConvNeXtV2 accepts a 256 px input without error and returns 768-d, silently producing different embeddings; only Swin asserts (measured today: `AssertionError: Input height (256) doesn't match model (224)`). Guard with `UnsupportedPreprocessingError` plus a test that the dual preprocess output is 224 px.
- **Duplicating `prepare_manifest` id logic:** share one resolver (see F notes).
- **Reading CWD-relative paths or a CLI `--jobs-dir`:** the lock is `gpu_lock_path()` (D-46).
- **Reusing SPK-03 "golden_like" numbers** for the committed golden file: recipe differs (no clamp).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| ConvNeXtV2/Swin architecture + head handling | Custom module or state-dict key remapping | `timm.create_model(..., pretrained_cfg_overlay={"file": ...})` + `reset_classifier(0)` + `forward_head(pre_logits=True)` | timm's `checkpoint_filter_fn` handles key remaps and strict loading; head LayerNorm placement is model-specific |
| Resize 256->224 antialias | A custom separable filter or PIL on the hot path | `F.interpolate(mode="bicubic", antialias=True, align_corners=False)` | Matches PIL downsampling semantics on-device (docs); one implementation for CPU and GPU |
| Safe weight deserialisation | `torch.load` pickle for the new encoders | safetensors via timm (resnet keeps `weights_only=True`) | No pickle execution |
| Atomic multi-file publish | Ad hoc rename sequences | Existing `FeatureCacheWriter` + `atomic_publish_dir` + per-feature `_FileLock` | Already crash-safe; Phase 8 only splits `commit()` |
| GPU arbitration | New lock files or `nvidia-smi` polling in the job | Phase 5 `gpu_session`, `GpuLease`, `check_cuda_headroom`, `lease_required`, `read_holder` | One lock, one order (R-26) |
| Public-payload leak scanning | New regexes | `wsi_ai.privacy` (`assert_public_payload_clean`, `assert_committed_json_clean`, `artifact_ref`) | R-43 profiles are the owner contract |
| Path resolution | `Path.cwd()`/relative defaults | `wsi_ai.runtime.paths` (`gpu_lock_path`, `splits_dir`, `experiments_runs_dir`, `assert_run_dir_allowed`) | R-25/R-42 |
| Process-tree memory | `psutil` dependency | `/proc/<pid>/status` (`VmRSS`) and `smaps_rollup` (`Pss`), `/proc/meminfo` | Verified readable for child processes today; no new dependency; keep torch-free |
| Cohort-extraction id | A second implementation in the CLI | Refactored shared resolver extracted from `prepare_manifest` | Drift here breaks CTR-02 alignment |

**Key insight:** every hard part (identity, atomicity, arbitration, leak scanning, id computation) already has an owner module; Phase 8's risk is wiring and test fidelity, not algorithms.

## Runtime State Inventory

Not a rename/refactor/migration phase (it adds encoders and caches). One migration-like invariant is checked instead: existing identities must not change.

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| Stored data | 150 resnet caches + manifests (6.2 GB under `data/processed`), V0 checkpoint pinning `preprocessing_fingerprint` `527fffca099d25b1` | None if `PreprocessingConfig.to_dict()` omits `antialias`/`resize_backend` when None (D-07); pinned-fingerprint test guards this |
| Live service config | None - verified: no external service stores encoder ids (Ollama is only unloaded) | None |
| OS-registered state | None - verified: no systemd/cron entries for this project | None |
| Secrets/env vars | None; `HF_HUB_OFFLINE` / `HF_HUB_DISABLE_TELEMETRY` are set in code (D-34), no `.env.example` edit | None |
| Build artifacts | `src/ai` editable install; `pyproject.toml` gains two `[ml]` lines | Re-run `pip install -e "../ai[ml,dev]"` (User Action 2) |

## Common Pitfalls

### Pitfall 1: `HF_HUB_OFFLINE` set too late
**What goes wrong:** the flag is ignored and timm/huggingface_hub may attempt Hub calls.
**Why:** "All environment variables are read at import time of `huggingface_hub`. Any modification made afterwards will not be taken into account" [CITED: huggingface.co/docs/huggingface_hub/package_reference/environment_variables]. `huggingface_hub` 2.2.0 is a transitive import of timm.
**How to avoid:** assign both variables at the top of `timm_backbones.py` before `import timm`; never import `timm` elsewhere first; add a subprocess test that imports the module in a clean interpreter and asserts `huggingface_hub.is_offline_mode()` is true.
**Warning signs:** a socket-patched load test that passes in isolation but fails when run after another test imported timm.

### Pitfall 2: Treating PIL and torch resize as equal
**What goes wrong:** a tight tolerance against `preprocess_patch`'s PIL path fails or masks a real bug.
**Why:** PIL returns a re-quantised uint8; torch keeps float. Measured today on a textured 256 px patch: max abs diff 0.0067, mean 0.0012 (0-1 scale), i.e. about 0.03 after /std. The docs say antialias bicubic with `align_corners=False` "would match Pillow result for downsampling" but do not promise bit equality [CITED: docs.pytorch.org/docs/2.14/generated/torch.nn.functional.interpolate.html].
**How to avoid:** a PIL sanity test with atol about 1e-2 (0-1 scale) / 4e-2 (normalised); the exact-equality tests are torch-CPU vs torch-GPU (atol 1e-4) and resnet (`resize_to=None`) vs `preprocess_patch` (atol 1e-6, same float32 arithmetic).

### Pitfall 3: Bicubic overshoot and the clamp
**What goes wrong:** values outside [0, 1] enter the normaliser; golden numbers differ between recipes.
**Why:** bicubic produces negative lobes (measured on random noise: min -0.099, max 1.110). D-08 clamps; SPK-03's golden-like numbers did not.
**How to avoid:** implement the clamp as locked; write `encoder_golden.json` only from the D-08 recipe; note the recipe in the file.

### Pitfall 4: torch.hub error types in the weights CLI
**What goes wrong:** exit codes 1 vs 3 are swapped.
**Why:** `torch.hub.download_url_to_file` raises `RuntimeError('invalid hash value (expected ..., got ...)')` on a digest mismatch and removes its `.partial` temp file in `finally`, so **no bad file is ever installed**; transport failures raise `urllib` errors (`URLError`/`HTTPError`). [VERIFIED: inspect.getsource(torch.hub.download_url_to_file), torch 2.14.0]
**How to avoid:** map `RuntimeError` with "invalid hash" and a post-download `verify_weights_file` miss to exit 3; `OSError`-family transport errors to exit 1; keep the "unlink on failure" branch for the already-present-file case (`accept`) and for mocked downloaders in tests.

### Pitfall 5: Cold vs warm reads and the thermal loop
**What goes wrong:** benchmark read rates overstate the cohort run.
**Why:** the slides total 114 GB against 15 GB RAM (about 8 GiB available), so the overnight run reads cold from NVMe, while a benchmark that re-reads one slide (and the 30-min thermal loop does so repeatedly) hits the OS page cache; Phase 7's own pilot notes "slide bytes may be in the OS page cache ... the gain is an upper bound".
**How to avoid:** call `os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)` on the slide file before each *cold* measurement (available on this Python; works unprivileged for clean pages), label results cold/warm, and record `read_wait_share` per thermal window so a rising rate caused by cache warming is not mistaken for absence of drift.

### Pitfall 6: Representativeness of the 40x benchmark slide (J2K)
**What goes wrong:** the projected cohort time comes from a JPEG slide and understates the J2K half.
**Why:** J2K slides: 81 of 150, 786,770 of 1,534,322 patches (51 %); resnet-only pilot rates were 69-96 p/s (read-wait 0.82-0.87) versus 166-182 p/s for JPEG 40x. The dual GPU rate is about 155-165 p/s (SPK-03 bs 32: 163.7), so J2K slides are read-bound even for the dual pair. [VERIFIED: tcga_resnet_pilot.json, slides_qc.csv + cohort_extractions_v1.json join]
**How to avoid:** make the J2K read-throughput/`configs[]` measurement required (it is "if present" discretion in CONTEXT); compute `projected_hours_dual` from the registry patch counts split by compression. My estimate (E, not a measurement): 2.8 h (J2K at about 150 p/s with 4 workers) to 3.9 h (J2K at about 85 p/s with 2 workers), well under the 8 h split threshold.

### Pitfall 7: Effective VRAM requirement is 2.5 GiB, not 2 GiB
**What goes wrong:** `gpu_busy` (exit 5 / job `gpu_busy`) on a machine that "has 2 GiB free".
**Why:** `check_cuda_headroom` requires `free >= required + CUDA_CONTEXT_RESERVE_BYTES` where `CUDA_CONTEXT_RESERVE_BYTES = 512 * 1024**2` (gpu_lease.py:41, 416-440). This GPU reports 4096 MiB total, about 424 MiB used idle (browser/desktop), so margin is roughly 1 GiB. The triple set peaks at about 0.7-1.2 GiB allocated plus context (SPK-03).
**How to avoid:** document it in the DEV_GUIDE; run the overnight command with GPU-heavy apps closed; the retry window is 30 s, then exit 5 with reason `insufficient_vram`.

### Pitfall 8: fp16 overflow turns a slide into `feature_cache_error`
**What goes wrong:** one slide fails permanently at the same batch.
**Why:** `FeatureCacheWriter.write_batch` raises `FeatureCacheError("Encoder produced non-finite embeddings (NaN/Inf).")` and the multi path aborts all writers (nothing published). SPK-03 validated fp16 on 256 CMU-1 rows only.
**How to avoid:** the 40x benchmark's `precision_parity` on 256 seeded TCGA rows is the early signal. If a slide still fails, rerun that slide with `--precision fp32` (precision is runtime-only, ADR-19, so the `feature_id` is unchanged) and record the exception in the phase report; never skip the slide (D-43).

### Pitfall 9: "Peak VRAM" understates the footprint
**What goes wrong:** SC3 "peak VRAM" is reported as `max_memory_allocated` only.
**Why:** allocated excludes the CUDA context (about 0.3-0.4 GiB) and allocator slack; SPK-03 reported allocated only.
**How to avoid:** record `peak_gpu_memory_allocated_mib`, `peak_gpu_memory_reserved_mib` (both already in the shape fixture) and a sampled `nvidia-smi memory.used` peak; call `torch.cuda.reset_peak_memory_stats()` once at the start of the multi pass, not per encoder.

### Pitfall 10: Thermal drift needs attribution
**What goes wrong:** a rate decline cannot be attributed to thermal throttling versus power cap or competing work.
**Why:** the CONTEXT thermal sample records temperature, SM clock, power and utilisation only.
**How to avoid:** also query `clocks_event_reasons.active`, `clocks_event_reasons.hw_thermal_slowdown`, `clocks_event_reasons.sw_thermal_slowdown`, `clocks_event_reasons.sw_power_cap` (accepted by `nvidia-smi` on driver 595.91.07 today: header `clocks_event_reasons.active, ...`; values `0x0000000000000001`, `Not Active`). Record the AC state and power profile (`powerprofilesctl get` returned `performance`; AC `online` = 1).

### Pitfall 11: Test and fixture drift in cohort_batch (F-03/F-04)
**What goes wrong:** adding five codes or a `memory` key set breaks pinned Phase 6/7 tests.
**How to avoid:** see F-03 and F-04; run `src/ai/tests/test_cohort_batch.py`, `test_privacy.py` after each edit.

### Pitfall 12: Composite dedup edge cases
**What goes wrong:** a single-encoder job and a composite job overlap.
**Why/How:** locked D-30 accepts it (the GPU runs one job at a time, the later job cache-hits). Test the exact-token SQL (`instr('+' || dedup_key || '+', '+' || ? || '+')`) with a token that is a prefix of another; the ids are 16-hex so there are no LIKE wildcards. Validate `FEATURE_ID_PATTERN` before querying.

### Pitfall 13: Status polling cost
**What goes wrong:** `analysis-status` is polled every second and now evaluates three encoders including a licence-record read.
**How to avoid:** `file_sha256` is already memoised by (path, size, mtime); memoise the `LICENSE_ACCEPTED.json` read by mtime (discretion item) and keep the record comparison against the memoised digest.

## Code Examples

### Weights CLI exit mapping (D-14, D-50)
```python
# Source: D-14/D-15/D-50 + torch.hub behaviour verified 2026-10-17
def download_cmd(spec, dest, accept):
    if spec.license_requires_acceptance and (accept or "").lower() != spec.license_id:
        print_notice(spec, file=sys.stderr); return 2          # before any network access
    if verify_weights_file(spec, dest):                        # checksum-only, never licence-aware
        record_if_needed(spec, dest, via="download"); return finish(spec, dest)
    try:
        torch.hub.download_url_to_file(spec.weights_url, str(target), hash_prefix=spec.weights_sha256_prefix)
    except RuntimeError as exc:                                # "invalid hash value"
        target.unlink(missing_ok=True); return 3
    except OSError:                                            # URLError/HTTPError subclass OSError
        return 1
    if not verify_weights_file(spec, dest):
        target.unlink(missing_ok=True); return 3
    record_if_needed(spec, dest, via="download"); return finish(spec, dest)
```

### Process-tree memory sampler core (D-49)
```python
# Source: verified readable today: /proc/<child>/smaps_rollup "Pss:" and /proc/<child>/status "VmRSS:"
def _pss_kib(pid):
    with open(f"/proc/{pid}/smaps_rollup") as f:
        for line in f:
            if line.startswith("Pss:"): return int(line.split()[1])
def _descendants(root):   # walk /proc/*/stat ppid links; skip pids that vanish (ProcessLookupError/FileNotFoundError)
    ...
# summary(): system_mem_available_min_mib (MemAvailable), process_tree_peak_rss_mib, process_tree_peak_pss_mib,
#            swap_used_delta_mib = (SwapTotal-SwapFree)_end - (SwapTotal-SwapFree)_start; all None off Linux
```

### Thermal/clock sample (D-40, extended per Pitfall 10)
```bash
nvidia-smi --query-gpu=temperature.gpu,clocks.sm,power.draw,utilization.gpu,memory.used,\
clocks_event_reasons.active,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.sw_thermal_slowdown,\
clocks_event_reasons.sw_power_cap --format=csv,noheader,nounits
```
(the first four fields were confirmed today; the `clocks_event_reasons.*` names resolved on driver 595.91.07; run with a fixed argv list from Python, never `shell=True`).

### Cold-read measurement helper
```python
# Source: os.posix_fadvise (POSIX, available in this Python on Linux)
def drop_page_cache(path):
    fd = os.open(path, os.O_RDONLY)
    try: os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally: os.close(fd)
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `torch.load` pickle checkpoints | safetensors + timm pretrained-cfg overlay | timm 1.x | No pickle for the new encoders; resnet stays `weights_only=True` |
| nvidia-smi `clocks_throttle_reasons.*` | `clocks_event_reasons.*` | recent drivers (595 resolves the new names; the old header name was also accepted) | Use the new names for thermal attribution |
| `huggingface_hub` 0.x/1.x | 2.2.0 installed (transitive) | 2026 | Offline behaviour is controlled by the import-time env flag (cited); `is_offline_mode()` exists |
| timm default eval at 256/288 crop | Project resizes 256 -> 224 with no crop | D-09 | Documented V0-vs-V1..V4 confound; timm model cards list test size 288 for ConvNeXtV2, the project deliberately uses the 224 train size |

**Deprecated/outdated:**
- CONTEXT's "next ADR after ADR-24": superseded (ADR-39, F-06).
- CONTEXT's expectation of a bf16 fallback: SPK-03 shows bf16 fails; fp16 passes.
- CONTEXT's "6 existing AnalysisPanel tests": 13 now.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Cohort dual-pass projection 2.8-3.9 h (J2K at about 85-150 p/s, dual GPU about 155 p/s, JPEG 40x read about 175 p/s) | Pitfall 6 | Overnight run takes longer; the 8 h split rule (D-43) still catches it; benchmark measures it for real |
| A2 | `posix_fadvise(DONTNEED)` is sufficient to obtain cold-read numbers without root | Pitfall 5 | Benchmark reads stay partly cached; label results warm and treat them as upper bounds |
| A3 | fp16 parity measured on CMU-1 (20x) carries to TCGA 40x/J2K patches | Pitfall 8 | A slide fails with non-finite embeddings; the TCGA `precision_parity` in the 40x benchmark is the check, fp32 rerun is the remedy |
| A4 | CPU-vs-GPU resize parity (atol 1e-4) holds for the real CUDA kernel | Validation | Not measured here (no GPU lease taken during research); the planned `test_gpu_resize_matches_cpu_resize` is the check |
| A5 | A 0.5 s `/proc` sampler adds negligible overhead to the 4-worker run | D-49 | Throughput numbers would be slightly pessimistic; negligible expected |
| A6 | Existing Phase 7 leak paths should keep exit 4 (F-02 default). **Confirmed by user decision 1, 2026-10-17** | F-02 | User may prefer uniform 3; one-line change per site |

## Open Questions (RESOLVED)

All five questions were closed during `/gsd-plan-phase` on 2026-10-17. The amended CONTEXT wording is in 08-CONTEXT.md `## Session amendments (2026-10-17, plan-phase)`.

1. **F-02: exit code for identifier leaks inside `prepare_features.py`**
   - Known: Phase 7 code uses 4 (`EXIT_LEAK`); D-50 says 3 and "never 4" for Phase 8.
   - Unclear: whether the owner wants uniformity within the CLI or the D-50 wording scoped to Phase 8 additions.
   - Recommendation: scope D-50 to Phase 8 additions (new outputs exit 3, existing Phase 7 paths unchanged) and record it in the 08-01 Task 0 audit.
   - **RESOLVED (user decision 1, 2026-10-17):** new Phase 8 writers exit 3; the Phase 7 `EXIT_LEAK = 4` paths in `experiments/prepare_features.py` are unchanged; "no Phase 8 CLI uses 4" applies to Phase 8 additions only (amends D-41/D-50). Plans 08-04 (audit record), 08-13, 08-14, 08-15, 08-17 (docs) and 08-18 (exit check).
2. **Should the J2K measurement be required?**
   - Known: 51 % of cohort patches are J2K and read-bound; CONTEXT lists it as optional.
   - Recommendation: required `configs[]` entry on one development J2K slide (dual pair, workers 2 and 4); extra ~10 min of the benchmark session.
   - **RESOLVED (user decision 2, 2026-10-17):** the J2K TCGA measurement is REQUIRED, in addition to the JPEG-preferring 40× slide (amends D-42). Plans 08-11 (strict J2K pick, no relaxation), 08-12 (fixture `j2k` block), 08-15 (implementation) and 08-16 (real run).
3. **Q-C confirmation** (user act, not research): the user must confirm strictly non-commercial use in their own message before an agent passes `--accept-license cc-by-nc-4.0`.
   - **RESOLVED (process):** the confirmation is taken at the blocking human checkpoint in plan 08-01 Task 1 (`checkpoint:decision`, `gate="blocking-human"`) and quoted verbatim in 08-01-SUMMARY.md. No agent passes `--accept-license cc-by-nc-4.0` before the user's own message, and on "decline" the plan stops.
4. **Memory-gate tolerance** for `swap_used_delta_mib` (F-05): `<= 0` versus a small positive tolerance; recommend `<= 0`.
   - **RESOLVED (researcher default F-05, adopted 2026-10-17):** the D-43 swap gate is `swap_used_delta_mib <= 0` with no positive tolerance. Plan 08-12 (`cohort_parameters`) and plan 08-03 (the cohort run).
5. **Fixture ownership** (F-04): edit `committed_artifact_shapes.py` (Phase 6 file) in the 08-03 commit, or constrain the writer to the fixture's current key sets; recommend editing the fixture.
   - **RESOLVED (user decision 3, 2026-10-17):** `src/ai/tests/fixtures/committed_artifact_shapes.py` is edited to match the D-49 payload and the D-02 encoder ids (`convnextv2_tiny_in22k_imagenet`, `swin_tiny_in22k_imagenet`) in the same commit as the benchmark writer. Plan 08-12.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python (venv) | all | yes | 3.12.3 (`src/backend/.venv`) | - |
| torch / torchvision | worker, tests | yes | 2.14.0+cu130 / 0.29.0 | - |
| timm / safetensors / huggingface_hub | encoders | yes | 1.0.30 / 0.8.0 / 2.2.0 | - |
| Encoder weights (ConvNeXtV2, Swin) | real tests, benchmarks, cohort run | yes, sha256 and size match the pins | 114561694 / 114286722 bytes | - |
| `LICENSE_ACCEPTED.json` | ConvNeXtV2 availability | **no** | - | `weights accept` after Q-C (user action) |
| NVIDIA GPU + driver | real CUDA tests, benchmarks | yes | RTX 3050 Laptop, 4096 MiB, driver 595.91.07 | CPU tests only (real-CUDA tests skip) |
| GPU lease free | real CUDA tests | yes (`{"held": false}`) | - | `gpu_lease_free` skip |
| Ollama | unload step | running, idle (`{"models":[]}`) | - | unload is a no-op |
| Disk | caches (about 9.4 GB for two encoders) | yes, 365 GB free | - | `--min-free-gb 20` guard |
| RAM / swap | 4-worker run | 15 GiB total, about 8 GiB available (4 free), swap 3 GiB with about 1 used | - | 2 workers (D-43 rule) |
| Node (vitest/tsc/vite) | frontend tests | yes | v24.18.0 | - |
| AC power / performance profile | thermal, overnight run | yes (AC online, `powerprofilesctl get` = performance) | - | - |
| Phase 6/7 real-data gate | 08-03 tasks 5-8 | **open**: `qc_final_v1.json` status `complete`, `cohort_extractions_v1.json` (+ sha256), `cv_split_v1.json` (+ sha256) exist; 150 slides, 120 dev / 30 test | - | - |

**Missing dependencies with no fallback:** none for planning. `LICENSE_ACCEPTED.json` is a user act.
**Missing dependencies with fallback:** none blocking.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.1.1 (wsi_ai, backend, experiments); Vitest + Playwright (frontend) |
| Config file | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` (`testpaths=["tests"]`, `addopts="-ra -q"`); `experiments/pytest.ini`; backend `pytest.ini`; `experiments/conftest.py` (autouse `_isolate_wsi_env`, present) |
| Quick run command | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_encoder_specs_dual.py tests/test_timm_encoders.py tests/test_multi_encoder_extraction.py -q -rs` |
| Full suite command | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` ; `cd src/backend && .venv/bin/python -m pytest -q` ; `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` ; `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| Start baseline (AGENTS.md) | wsi_ai 1427 passed + 1 skipped; backend 177; experiments 426 (collect-only confirmed today); vitest 24; Playwright 1 |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| ENC-01 | Spec pins, order, fingerprints, licence gating, NC install with record, record-only reinstall, tampered refusal, exit codes (D-50) | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_encoder_specs_dual.py -q` | Wave 0 |
| ENC-01 | Offline load from local safetensors, strict, `[B,768]`, socket patched | unit (`requires_timm`) | `... pytest tests/test_timm_encoders.py -q -rs` | Wave 0 |
| ENC-01/04 (R) | Real weights 768-d offline; golden embeddings; `status` available + licence accepted | real (`requires_dual_weights`) | same file; `src/backend/.venv/bin/python -m wsi_ai.features.weights status --dest data/models/encoders` | Wave 0 |
| ENC-02 | Raw dataset pixel equality and loader order; single read; per-encoder hit skip; all-hit builds no loader; all-or-nothing; per-encoder OOM split; progress in patch units; legacy PIL spec rejected; delegation | unit | `... pytest tests/test_multi_encoder_extraction.py -q` | Wave 0 |
| ENC-02 (R, SC2) | One worker job, three caches, `rows_loaded == 4524`, resnet id `feat_4f087f39734f8c14` | real (`requires_dual_weights`+`requires_cuda`+`cmu1_manifest`+`gpu_lease_free`) | `... pytest tests/test_worker.py -k real_worker_multi_encoder -q -rs` | Wave 0 |
| ENC-03 | `encoder_ids` + legacy `encoder_id`, validation 422, composite dedup, all-cached 200, composite GET, `ModelInfo.encoder_ids`, predict guard 422, NC -> 409 | integration (TestClient) | `cd src/backend && .venv/bin/python -m pytest tests/test_multi_encoder_api.py -q` | Wave 0 |
| ENC-03 | Panel requests every needed encoder, licence badge, disabled when any unavailable, ready only when every cache exists; 13 existing tests unchanged | vitest | `cd src/frontend && npx vitest run src/features/analysis` | extend existing |
| ENC-04 | fp16 vs fp32 cosine >= 0.999 on >= 256 real CMU-1 rows per encoder; GPU resize vs CPU resize atol 1e-4 | real (`requires_cuda`+`cmu1_manifest`) | `... pytest tests/test_timm_encoders.py -k "fp16 or gpu_resize" -q -rs` | Wave 0 |
| ENC-04 | API process imports no torch/torchvision/timm/safetensors.torch; torch-free modules import clean | subprocess | `cd src/backend && .venv/bin/python -m pytest tests/test_analysis_api.py -k no_torch -q` ; `cd src/ai && ... pytest tests/test_features_import_guard.py -q -rs` | extend existing + Wave 0 |
| ENC-05 | `select_benchmark_slide` rule + vocabulary rejection; `verify_cohort_features` misalignment; registry schema (registry profile); new failure codes | unit | `cd src/ai && ... pytest tests/test_cohort_batch.py -q` | extend existing |
| ENC-05 | Process-tree sampler counts children (>= 48 MiB over main-only) | unit (Linux) | `... pytest tests/test_runtime_memory.py -q` | Wave 0 |
| ENC-05 (R) | CMU-1 and 40x benchmark JSONs; `resnet_parity.feature_id_equal == true`; cohort `cohort_features_v1.json` N/N; `failures.json` empty | real (user runs) | commands in 08-CONTEXT User Actions 4, 5a, 5b; `jq` and the `assert_committed_json_clean` one-liner of 08-03 | after runs |
| XR-09 (R-43) | Committed benchmark = role labels + `inputs[]` refs; key trees equal shape fixture; injected `slide_id` exits 3 and writes neither file; sidecar passes registry profile; `inputs[0].sha256 == sha256(sidecar)` | unit + real | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_prepare_features_multi.py -k committed_json -q` ; grep gates `grep -c "TCGA-" experiments/benchmarks/phase8_*.json` and `grep -cE '(slide\|ext\|feat\|inf\|job\|pat)_[0-9a-f]{16}' experiments/benchmarks/phase8_*.json docs/phase8-report.md` = 0 | Wave 0 |
| XR-12 (R-41) | Held lease -> exit 5 `gpu_busy` (no encoder load, no CPU fallback, both CLIs); `--verify-only` missing cache -> exit 6 `missing_features`; misaligned -> 6 `reason=misaligned`; sidecar mismatch -> 3; `--gpu-lease off --device cuda` -> 2; weights CLI table | unit | `... pytest tests/test_prepare_features_multi.py -k exit_codes -q` ; `... pytest tests/test_encoder_specs_dual.py -k exit_codes -q` | Wave 0 |
| XR-17 | Missing registry -> exit 2 naming 07-01; missing split -> exit 2 naming the 07-02 freeze; `--auto-select` without QC CSV -> exit 2 naming 06-03; nothing extracted, no lease taken | unit | `... pytest tests/test_prepare_features_multi.py -k upstream -q` | Wave 0 |
| Regression | resnet fingerprint `527fffca099d25b1`; CMU-1 id unchanged; `FEATURE_ALGORITHM_VERSION == "1.0.0"`; `INFERENCE_PIPELINE_VERSION` unchanged; Phase 5 pipeline guard test green | unit | `cd src/ai && ... pytest tests/test_encoder_specs_dual.py tests/test_inference.py tests/test_contract_regression_pins.py -q` | exists / Wave 0 |

### Sampling Rate
- **Per task commit:** the task's own quick command (each plan task names one) plus `pytest tests/test_cohort_batch.py tests/test_privacy.py -q` when touching `cohort_batch.py` or the shape fixture (F-03/F-04).
- **Per wave merge:** the full wsi_ai, backend and experiments suites; frontend vitest + `tsc --noEmit` + `vite build` for 08-02.
- **Phase gate:** all suites green (including Playwright), real-run checklist items satisfied, grep gates = 0, before `/gsd-verify-work`.

### Wave 0 Gaps
- [ ] `src/ai/tests/test_encoder_specs_dual.py` - ENC-01 (+ weights CLI D-50 exit-code test)
- [ ] `src/ai/tests/test_timm_encoders.py` - ENC-01/04 (markers `requires_timm`, `requires_dual_weights`)
- [ ] `src/ai/tests/test_multi_encoder_extraction.py` - ENC-02
- [ ] `src/ai/tests/test_features_import_guard.py` - ENC-04 (skip-with-reason rule for modules not yet present; `runtime.memory` added in 08-03)
- [ ] `src/ai/tests/test_runtime_memory.py` - ENC-05
- [ ] `src/backend/tests/test_multi_encoder_api.py` - ENC-03
- [ ] `experiments/tests/test_prepare_features_multi.py` - ENC-05, XR-09/12/17
- [ ] `src/ai/tests/conftest.py` additions: markers `requires_timm`, `requires_dual_weights`; `gpu_lease_free` (reads `wsi_ai.runtime.gpu_lease.read_holder(gpu_lock_path())`, module-level form, never acquires); `cmu1_manifest` fixture (`data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74`); extend `make_tiny_encoder` with `encoder_id=`, `resize_to=`, `resize_backend=`, `weights_sha256=` keywords (current default `resize_to=64`, PIL path, stays)
- [ ] `src/ai/tests/data/encoder_golden.json` - written once with `WSI_TEST_WRITE_GOLDEN=1` (D-13), D-08 recipe
- [ ] `src/ai/tests/fixtures/committed_artifact_shapes.py` edit (F-04) in the same commit as the benchmark writer
- [ ] Framework install: none (`pytest`, `timm`, `safetensors` already present)

## Security Domain

Security enforcement is enabled (`security_enforcement: true`, ASVS level 1, block on `high`).

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | The API is a local single-user viewer; Phase 8 adds no auth surface |
| V3 Session Management | no | No sessions added |
| V4 Access Control | yes (narrow) | NC-licensed encoders are *unavailable* until the sha-bound acceptance record exists (D-15); API returns 409 `encoder_unavailable` |
| V5 Input Validation | yes | Pydantic: `encoder_ids` pattern `^[a-z0-9][a-z0-9_]{0,63}$`, unique, max 4, mutual exclusion with `encoder_id` (D-29); catalogue lookup (`UnknownEncoderError` -> 422) happens before any path is built; `FEATURE_ID_PATTERN` before SQL |
| V6 Cryptography | yes | SHA-256 via `hashlib` only (never hand-rolled); full 64-hex pins, tamper refusal |
| V8 Data Protection | yes | R-43 profiles: `assert_committed_json_clean` for committed JSON, `assert_public_payload_clean` for git-ignored registries; no barcodes/UUIDs/file names/paths in outputs or errors (R-27) |
| V10 Malicious Code / V14 Config (supply chain) | yes | Pinned HF revision + sha256; `safetensors` (no pickle); `HF_HUB_OFFLINE=1` + telemetry off; never download in the loader |
| V12 Files | yes | Weights path is `DIR/<catalogue encoder_id>/<fixed filename>`; no user-supplied path segment; `LICENSE_ACCEPTED.json` written atomically; reasons never contain a filesystem path |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Tampered or swapped weights | Tampering | Full sha256 pin checked by `verify_weights_file` at download, `accept` and every availability check; wrong digest -> exit 3 / `unavailable` |
| Redirect from HF to an unexpected host during download | Tampering / Spoofing | The sha256 pin makes the content authoritative regardless of host; the revision commit is in the URL |
| Pickle code execution on load | Elevation of privilege | safetensors for new encoders; resnet keeps `weights_only=True` |
| Licence-restricted weights used without acceptance | Repudiation / compliance | `license_requires_acceptance` + sha-bound record; CLI exit 2 before network access; API 409; UI badge; model-card propagation in Phase 9 |
| SQL injection via the composite-key lookup | Tampering | Bound parameters in `latest_containing`; token validated by `FEATURE_ID_PATTERN` first |
| Job-queue amplification via `encoder_ids` | Denial of service | max 4 ids, unique, composite dedup, single GPU slot |
| Identifier/barcode leak into committed benchmark, report or logs | Information disclosure | Role labels + git-ignored sidecars; scanners run before writing; `redact_error`; grep gates |
| Hub telemetry or network egress from the worker | Information disclosure | `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1` set before import; socket-patched offline test |
| Command injection via `nvidia-smi` sampling | Tampering | Fixed argv list, no shell, no user input in the command |
| Tests unloading the developer's models or touching real `data/jobs` | Denial of service | Phase 5 autouse `_isolate_wsi_env` (dead Ollama host, tmp dirs); `gpu_lease_free` only reads |

## Sources

### Primary (HIGH confidence)
- Repository files read in full or in the cited ranges this session: `src/ai/wsi_ai/features/{encoder_specs,encoder,weights,patch_dataset,extractor,feature_store}.py`, `runtime/{gpu_lease,gpu_session,device,paths}.py`, `workers/analysis_worker.py`, `datasets/cohort_batch.py`, `privacy.py`, `models/checkpoint.py` (summary), `inference/pipeline.py:84-96`, `src/backend/app/services/analysis_service.py`, `experiments/prepare_features.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `src/ai/tests/fixtures/committed_artifact_shapes.py`, `src/ai/tests/test_cohort_batch.py`, `src/ai/tests/conftest.py`, `AnalysisPanel.tsx`/`api.ts`
- `experiments/benchmarks/timm_encoders.json` (SPK-03, REAL-VERIFIED), `experiments/benchmarks/tcga_resnet_pilot.json` (Phase 7 pilot), `.planning/phases/04-feasibility-spikes-repo-hygiene/04-04-SUMMARY.md`
- Reproduced on this machine 2026-10-17: fingerprints, offline timm load with sockets patched, 256-px behaviour, torch-vs-PIL resize difference, torch.hub source inspection, sha256 of installed weights, `nvidia-smi` queries, `/proc` smaps_rollup
- https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables (import-time env vars, `HF_HUB_OFFLINE`)
- https://huggingface.co/docs/timm/feature_extraction (`forward_features`, `forward_head`, `reset_classifier`)
- https://docs.pytorch.org/docs/2.14/generated/torch.nn.functional.interpolate.html (`antialias`, bicubic overshoot, uint8 saturating cast)
- https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k (licence cc-by-nc-4.0, 28.6M params, 4.5 GMACs); https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k (MIT, 28.3M params)

### Secondary (MEDIUM confidence)
- Cohort throughput projection computed from registry patch counts, QC compression mix and Phase 7/SPK-03 rates (labelled E)

### Tertiary (LOW confidence)
- None used for recommendations.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - installed, pinned and measured here; legitimacy seam flags are heuristic and already user-approved.
- Architecture: HIGH - every insertion point read in current code; Phase 5/7 wiring confirmed.
- Pitfalls: HIGH for code/test interactions (read and reproduced); MEDIUM for throughput/thermal behaviour (to be measured in 08-03).

**Research date:** 2026-10-17
**Valid until:** 2026-11-16 (30 days; re-check `pip index versions timm` and the HF revisions if planning slips, and re-read `gpu_session`/`prepare_features.py` if Phase 14 starts first)
