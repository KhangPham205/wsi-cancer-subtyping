# Phase 8: Dual-path encoders & cohort features - Context

**Gathered:** 2026-09-28 (revised 2026-09-29) (reconciled 2026-09-29) (amended 2026-10-17 at plan-phase: see `## Session amendments (2026-10-17, plan-phase)` at the end of this file)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** ENC-01, ENC-02, ENC-03, ENC-04, ENC-05 · **Honesty target:** ENC-01 I+S+R · ENC-02 I+S+R · ENC-03 I+S · ENC-04 I+S+R · ENC-05 R. "R" means measured on CMU-1, on one 40× TCGA development slide, and over the full cohort (caches, throughput, VRAM, thermal behaviour). No TRAINED-ON-REAL claim is made: no feature is evaluated for classification in this phase. · **Depends on:** Phase 4 (SPK-03 timm spike, HYG-01 `.gitignore data/*`, HYG-02 MPP tolerance), Phase 5 (checkpoint 1.1 `encoders[]`, regression pins, `GpuLease` + Ollama unload + CUDA headroom check, `gpu_busy`, `wsi_ai/runtime/paths.py` per R-25), Phase 6 (cohort on disk, label CSV, task YAML, `qc/slides_qc.csv`). **Plan 08-03 also requires Phase 7, in two steps (XR-17, reconciled 2026-09-29):**
- its synthetic and CMU-1 work (tasks 1–4) needs only 07-01's code (tasks 1–2: `wsi_ai.datasets.cohort_batch` and the Phase 7 prepare flags);
- its real-data work (tasks 5–8) sits behind an explicit gate: 06-03 (real QC complete), 07-01 complete (the real prepare run that writes the pinned-extraction registry `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` and the resnet caches) and 07-02's split freeze (`data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` + sidecar).

This follows the Track-A order 6 → 7 → 8 without holding the synthetic and CMU-1 work behind Phase 7's real runs. ROADMAP §Phase 8 must record the gate as a partial-phase gate (orchestrator; see canonical_refs). Per-plan `depends_on` lists are in the plan breakdown (R-37). **Reconciled 2026-09-29** with the cross-phase review (SUMMARY R-41..R-43): committed benchmark JSON with role labels and git-ignored id sidecars (XR-09, R-43; D-41), the shared exit-code table (XR-12, R-41; D-50), the real-data gate (XR-17; 08-03), and the Phase 5 names (R-42 paths; 05 D-25 pipeline guard; 05 D-04 test isolation).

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
7. Measured benchmarks on CMU-1 and on one 40× TCGA development slide (including a 30-min thermal run). The committed benchmark JSON carries only role labels (`cmu1`, `tcga_40x_bench_a`) and aggregates; the slide and extraction ids go to git-ignored sidecars that the committed file cites by logical name + sha256 (R-43, D-41).
8. ConvNeXtV2 and Swin caches for every cohort slide, built on the **Phase 7 extraction IDs**. The phase produces a coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` that must be N/N, and a failure report that is **empty at close**. Failures that occur during the run are resolved by rerunning and explained in the phase report (D-43).

**Explicitly NOT in this phase (owner):**
- `dual_path_abmil`, V1–V7, dual-path contract validation, training, the ablation, the deployed V4, and model-card licences → **Phase 9** (FUS-01..05).
- Multi-encoder inference → **Phase 9** (09-02, R-08). This covers predict extracting the missing roles, `bag_feature_key` in `inference_id`, `result.json` `encoder_ids`/`feature_cache_ids`, `class_contribution`, and the single `INFERENCE_PIPELINE_VERSION` bump. Phase 8 only adds the API-side refusal (D-33). The pipeline-side refusal is Phase 5's (05 D-25). 09-02 removes both.
- The Swin 2×2 spec (`swin_tiny_in22k_imagenet_avg2x2`, V7) and the ConvNeXtV2-Nano fallback are **not registered**. 09-CONTEXT lists V7 as optional/v2.
- `GpuLease`, Ollama unload, the headroom check and `wsi_ai/runtime/paths.py` (R-25) → **Phase 5** (RUN-01). Job lanes, priority, lease acquisition in the worker `main()`, and cooperative yield in `prepare_features.py` → **Phase 14** (SVC-02).
- Cohort download, QC and labels → **Phase 6**. Cohort Phase 2 manifests, resnet caches, the extraction registry and the CV split → **Phase 7** (BAS-01/02).
- Heatmap, Screening tab, model-card UI and i18n of the AnalysisPanel strings → **Phase 10**.
- Pathology foundation encoders → **v2** (V2-01).
</domain>

<decisions>
## Implementation Decisions

### A. Interface audit
- **D-01:** 08-01 Task 0 reads the Phase 4/5/6/7 SUMMARY files and records in `08-01-SUMMARY.md` the real symbols and paths below. The decisions in this file use the *expected* names; adapt them to the audited names without changing semantics.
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
- **D-02:** Append to `ENCODER_SPECS` (`src/ai/wsi_ai/features/encoder_specs.py:85-111`) in this order, after resnet.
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
- **D-03:** `DEFAULT_ENCODER_ID` stays `resnet50_trunc_imagenet` (`:113`), and `FeatureExtractionRequest.encoder_id` keeps its default (`schemas/analysis.py:104`). Specs are only appended, because `test_catalogues_without_weights_or_models` asserts `encoders[0]` is the default (`src/backend/tests/test_analysis_api.py:98-103`).
  - The resnet spec gains only descriptive values: `library="torchvision"`, `license_id="bsd-3-clause"`. Its other new fields stay at their defaults.
- **D-04:** ConvNeXtV2-Nano and Swin avg2x2 are not registered. The Nano spec is a contingency that needs a user decision and an ADR (D-43), because it changes V1 to 640-d.

### C. Spec and preprocessing contract (cache-identity safety; R-06; CODEBASE F6/F7/§5)
- **D-05:** New `EncoderSpec` fields are appended after `notes`, all with defaults:
  `library: str = "torchvision"`, `library_model_name: str | None = None`, `weights_revision: str | None = None`, `weights_size_bytes: int | None = None`, `license_id: str | None = None`, `license_url: str | None = None`, `license_requires_acceptance: bool = False`, `pooling: str = "gap"`, `auto_precision: str | None = None` (D-18).
  - `EncoderSpec` is never hashed. `FeatureCacheIdentity` hashes only id, version, weights sha and preprocessing fingerprint (`feature_store.py:66-105`), and `EncoderSpec.to_dict()` (`encoder_specs.py:79-82`) has no other caller.
  - A spec test asserts that `library == "timm"` implies a `.safetensors` file, a `library_model_name`, and a 64-hex sha.
- **D-06:** Full pinning reuses `weights_sha256_prefix`, which holds the full 64-hex digest. `startswith` (`encoder_specs.py:167`) then means equality, and `torch.hub` `hash_prefix` (`weights.py:42-44`) compares the full digest. There is no rename and no new hash field.
- **D-07:** `PreprocessingConfig` (`encoder_specs.py:37-57`) gains `antialias: bool | None = None` and `resize_backend: str | None = None`, with allowed values `None`, `"pil"` and `"torch"`.
  - `to_dict()` drops **only these two keys** when they are None. `resize_to: None` stays serialised for resnet.
  - Constant: `DUAL_PATH_PREPROCESSING = PreprocessingConfig(resize_to=224, interpolation="bicubic", mean=IMAGENET_MEAN, std=IMAGENET_STD, antialias=True, resize_backend="torch")`.
  - Pinned fingerprints, **computed today** by hashing the planned dicts with the existing `fingerprint()` rule:
    - resnet `527fffca099d25b1` (unchanged);
    - both new encoders `9762f2843cec838d`. If the implementation changes the dict, re-pin it and record why.
  - `__post_init__` validation, which raises ValueError:
    - `resize_backend == "torch"` requires `resize_to` and `interpolation ∈ {bilinear, bicubic}`;
    - `antialias is not None` requires `resize_backend == "torch"`.
  - `FeatureCacheIdentity`, `FEATURE_ALGORITHM_VERSION = "1.0.0"` (`feature_store.py:49`) and `FEATURE_FORMAT_VERSION` are **not changed**. The CMU-1 cache `feat_4f087f39734f8c14` (`data/processed/slide_f1b85e66658ec8c9/features/`, manifest `ext_8517d0cebf0b6e74`, 4,524 × 1024, inspected today) must stay reproducible.
- **D-08:** `preprocess_uint8_batch(batch: torch.Tensor, config: PreprocessingConfig) -> torch.Tensor` in `src/ai/wsi_ai/features/encoder.py` is the only implementation of new-encoder preprocessing. It runs on the batch's device, in fp32, outside autocast.
  1. Input `[B,3,H,W]` uint8 → `x.float() / 255`.
  2. If `resize_to` is set and ≠ H or W: `F.interpolate(x, size=(r, r), mode=config.interpolation, antialias=bool(config.antialias), align_corners=False).clamp_(0, 1)`.
  3. `(x - mean) / std`.

  Rules around it:
  - A config with `resize_to` set and `resize_backend in (None, "pil")` raises `UnsupportedPreprocessingError(EncoderUnavailableError)`, a new class in `encoder.py`. With `resize_to=None` (resnet) the batch is accepted: it is only normalised, which is the same arithmetic as `preprocess_patch`.
  - `preprocess_patch` (`encoder.py:50-61`) keeps its PIL path for legacy specs. For `resize_backend == "torch"` it converts the patch to a 1-batch uint8 tensor and calls `preprocess_uint8_batch` on CPU, so previews and tests share one code path.
- **D-09:** (VISION §3, R-24).
  - Resize 256→224 keeps 100 % of the field of view, at an effective 0.571 µm/px.
  - No centre crop. There is no new 224-px manifest; one Phase 2 manifest serves every encoder.
  - No stain normalisation and no augmentation (P5).
  - The double resample (Phase 2 LANCZOS, then bicubic) is accepted and documented, and so is the missing re-quantisation to uint8 after the resize.

### D. timm builder and offline loading (ENC-01, ENC-04)
- **D-10:** `src/ai/pyproject.toml` `[ml]` (`:24-27`) gains `"timm>=1.0.30,<1.1"` and `"safetensors>=0.4"`. safetensors is declared explicitly because the tests call `safetensors.torch.save_file`. Neither package is ever a core dependency. `encoder_specs.py`, `feature_store.py`, `weights.py` (top level) and everything the API imports stay free of torch and timm.
- **D-11:** New torch module `src/ai/wsi_ai/features/timm_backbones.py`. Only `load_encoder` imports it, and only lazily.
  - At module top, **before** `import timm`, assign `os.environ["HF_HUB_OFFLINE"] = "1"` and `os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"`. This is a plain assignment, not `setdefault`: the worker never needs the Hub.
  - `build_timm_backbone(spec: EncoderSpec, weights_path: Path) -> nn.Module` does three things:
    1. `timm.create_model(spec.library_model_name, pretrained=True, pretrained_cfg_overlay={"file": str(weights_path)})`. This is a strict load of the 1000-class checkpoint through timm's `checkpoint_filter_fn`, and safetensors is read without pickle (VISION §2.5).
    2. `model.reset_classifier(0)`.
    3. Wrap the model in `TimmPooledBackbone(nn.Module)`, whose `forward(x)` returns `model.forward_head(model.forward_features(x), pre_logits=True)`, shape `[B,768]`.
  - `pooling ∉ {gap, gap_prelogits}` raises `EncoderUnavailableError`.
  - The shape is enforced by the existing check at `encoder.py:115-118`. That both models yield exactly 768-d through `forward_head(pre_logits=True)` on timm 1.0.x is **UNVERIFIED** until SPK-03 and the tests confirm it.
- **D-12:** `load_encoder` (`encoder.py:156-175`) checks availability first: sha, then licence (D-15). It then dispatches on `spec.library`:
  - `"timm"` → `build_timm_backbone`;
  - the resnet branch (`:164-171`) is unchanged;
  - anything else → `EncoderUnavailableError` (`:172-173`).
- **D-13:** `extractor.software_versions()` (`extractor.py:250-269`) adds `timm` and `safetensors` through `importlib.metadata.version()`, which does not import them; the value is None if absent.
  - The golden file `src/ai/tests/data/encoder_golden.json` is committed and holds numbers only. Per encoder it records: weights sha256, timm and torch versions, and the recipe (`torch.Generator().manual_seed(1234)`, uint8 `[2,3,256,256]` → `preprocess_uint8_batch` → CPU fp32 forward).
  - Stored values: `row_l2[2]`, `row_sum[2]` and `row0_first8[8]`. They are compared with atol 1e-4 / rtol 1e-4.
  - The file is written once with `WSI_TEST_WRITE_GOLDEN=1` and compared on every other run.
  - Rule: a timm upgrade that breaks the golden test requires bumping `encoder_version`, which changes `feature_id` on purpose.

### E. Weights CLI and licence acceptance ("reported, never bypassed")
- **D-14:** The CLI is `python -m wsi_ai.features.weights download --encoder ID --dest DIR [--accept-license LICENSE_ID]`.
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
- **D-15:** The acceptance record is `DIR/<encoder_id>/LICENSE_ACCEPTED.json`, written atomically (tmp + `os.replace`) after a verified install.
  - Schema `license-acceptance/1.0`: `{encoder_id, license_id, license, license_url, weights_url, weights_sha256, accepted_at (UTC ISO), accepted_via: "download"|"accept"}`.
  - `encoder_availability` (`encoder_specs.py:151-172`, torch-free) adds `license_accepted: bool | None`, which is None when no acceptance is needed. The record counts only if its `weights_sha256` equals the installed file's digest.
  - Reason precedence: not installed → checksum failed → licence not accepted. The last reason reads "Licence cc-by-nc-4.0 has not been accepted. Run: python -m wsi_ai.features.weights accept --encoder ID --dest <weights_dir> --accept-license cc-by-nc-4.0". No reason ever contains a filesystem path.
  - `accept --encoder ID --dest DIR --accept-license ID` handles a file already in place (for example a copy from the Phase 4 spike).
    - It verifies the file with `verify_weights_file`: no file exits 2 ("not installed"), a checksum mismatch exits 3 ("checksum failed").
    - It checks the licence flag; on mismatch it exits 2.
    - It then writes the record with `accepted_via: "accept"`.
- **D-16:** `status --dest DIR` prints a JSON list: the availability keys plus `license`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted`, `expected_size_bytes`, `installed_size_bytes`, `weights_revision`, `library` and `library_model_name`.
- **D-17:** Downloads and layout.
  - Layout: `data/models/encoders/<encoder_id>/model.safetensors`. It is git-ignored (`data/models/`, `.gitignore:230`) and never committed.
  - `download` keeps `torch.hub.download_url_to_file(url, dst, hash_prefix=<full sha>)`.
  - If the HF 302 → CDN redirect is not followed (**UNVERIFIED**; CODEBASE §6), replace it inside `weights.py` with a stdlib `urllib.request` streaming downloader with the same semantics: tmp file, streamed sha256, size check, `os.replace`.
  - There is never a retry against another revision, and the loader never downloads.

### F. Precision (ENC-04)
- **D-18:** Default precision stays `auto`, which means fp16 autocast on CUDA (`runtime/device.py:92-109`). For each encoder, the effective precision is `spec.auto_precision` when `config.precision == "auto"`, the device is CUDA and `auto_precision` is set; otherwise it is `config.precision`.
  - Gate: for each encoder, the minimum per-patch cosine between fp16 and fp32 embeddings on ≥ 256 real CMU-1 patches must be ≥ 0.999.
  - If an encoder fails, set `auto_precision="bf16"` on that spec (Ampere supports it) and record an ADR. The test then asserts bf16 ≥ 0.999.
  - If bf16 also fails, set `auto_precision="fp32"` and record the throughput cost.
  - Precision is runtime-only (ADR-19) and is recorded per encoder.

### G. Raw dataset and multi-encoder extraction (ENC-02)
- **D-19:** New signature: `ManifestPatchDataset(slide_path, manifest, preprocessing: PreprocessingConfig | None = None, indices=None, *, raw: bool = False)` (`patch_dataset.py:30-58`). Positional callers (`extractor.py:140`, benchmark `:45,:60`) keep working.
  - With `raw=True`, `__getitem__` returns `(torch.from_numpy(np.asarray(read_patch(...), np.uint8)).permute(2,0,1).contiguous(), row)`: the exact Phase 2 pixels.
  - With `raw=False`, behaviour is unchanged, and a missing `preprocessing` raises ValueError.
- **D-20:** `extract_features_multi(*, slide_path, current_slide_version, manifest, encoders: Sequence[Encoder], processed_dir, config: FeatureExtractionConfig, progress=None, force=False) -> list[ExtractionOutcome]` goes in `extractor.py` and returns outcomes in input order.
  - Preconditions:
    - the stale and empty checks of `extractor.py:117-123`;
    - unique `encoder_id`s (ValueError otherwise);
    - one shared `resolved_device.device`;
    - every encoder has `resize_to is None or resize_backend == "torch"`, otherwise `UnsupportedPreprocessingError`.
  - Encoders whose cache hits are skipped, using `find_feature_cache` as in `:126-134`. If every encoder hits, the function emits `progress("cache_hit", n, n)` and returns **without building a DataLoader**.
  - New constant: `MULTI_ENCODER_MIN_FREE_BYTES = 2 * 2**30` (VISION §7.3).
- **D-21:** Loop. One raw DataLoader uses the kwargs of `extractor.py:141-153`. For each batch:
  1. Move the uint8 batch to the device **once** (`non_blocking` when pinned).
  2. Preprocess **once per distinct preprocessing fingerprint**: ConvNeXtV2 and Swin share `9762f2843cec838d`.
  3. For each missing encoder, call the existing `_encode_resilient(enc, x, autocast_i, config, stats_i)` (`extractor.py:221-247`) with per-encoder autocast (D-18) and **per-encoder stats**. The OOM split therefore applies per encoder and per batch.
  4. `writer_i.write_batch(rows.numpy(), emb.cpu().numpy())`.

  An OOM during preprocessing raises `ExtractionOOMError` with no split. The multi path never sets `cudnn.benchmark` unless D-40's measurement triggers the discretion rule.
- **D-22:** `FeatureCacheWriter` (`feature_store.py:299-452`) gets two new methods, and `commit(runtime)` becomes `finalize(runtime)` followed by `publish()`, so its behaviour is unchanged.
  - `finalize(runtime)`: checks that every row was written, flushes and closes the h5 file, and writes the manifest JSON into the tmp dir.
  - `publish() -> FeatureCacheEntry`: runs `atomic_publish_dir`, releases the lock, then re-opens and verifies the cache.
  - The multi extractor opens all writers in an `ExitStack`, so each writer holds its own per-feature lock. An error in the loop or in any `finalize` aborts **every** writer, and nothing is published.
  - Publishing starts only after all writers are finalized, and runs in input order.
  - Documented semantics: if the process dies between two publishes, it leaves complete, independently valid caches plus `.tmp-*`, and a rerun cache-hits the finished ones.
  - A busy lock raises `FeatureCacheBusyError`, and every writer is aborted.
- **D-23:** Progress has two forms, both in **patch units**:
  - `("loading_encoder", 0, patch_count)`, emitted once before the missing encoders load. This is today's form (`analysis_worker.py:81`, `pipeline.py:120`). An encoder count would render as "1 / 3 patches", because `JobProgress` always appends "patches" (`AnalysisPanel.tsx:311`).
  - `("feature_extraction", done, patch_count)`, where `done` counts patches that **all** missing encoders have embedded.

  Progress still goes through the existing `ThrottledProgress` (`analysis_worker.py:34-49`). The frontend needs no change.
- **D-24:** Each cache's runtime block keeps the keys of `extractor.py:191-211`.
  - Per-encoder values: `precision`, `oom_events`, `smallest_batch_used`, `encode_seconds` (forward + `.cpu()`).
  - Pass-wide values: `runtime_seconds`, `patches_per_second`, `main_process_wait_for_data_seconds`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes`, `software`.
  - `process_peak_rss_bytes` stays as is. It is `RUSAGE_SELF` (`extractor.py:272-280`), so it covers the **main process only**; DataLoader workers are not counted. Docs and reports label it that way, and no RAM decision uses it (D-49).
  - Added: `multi_encoder_pass: {pass_id: uuid4().hex[:16], written_encoder_ids, cache_hit_encoder_ids, shared_read: true, rows_loaded, preprocess_seconds}`.
  - The feature manifest's `encoder` metadata additionally gets `library`, `library_model_name`, `weights_revision`, `license_id` and `pooling`. These keys are written **only by the multi path**, and none of them is a path.
- **D-25:** `extract_features` (`extractor.py:105-218`) delegates to `extract_features_multi([encoder], …)[0]` when `encoder.preprocessing.resize_backend == "torch"`. Otherwise its body is **unchanged**, so Phase 3 behaviour and tests stay identical. The single-encoder inference path (`inference/pipeline.py:123`) therefore works for new-encoder caches with no Phase 8 edit.

### H. Worker job (ENC-03)
- **D-26:** The kind stays `feature_extraction` (`analysis_worker.py:29-31`), with no new job type.
  - Spec: `encoder_ids: list[str]` (≤ 4, unique) and `feature_ids: list[str]`, aligned with each other. The legacy `encoder_id` is kept and equals `encoder_ids[0]`. The worker reads `spec.get("encoder_ids") or [spec["encoder_id"]]`.
  - Result: the legacy part-0 keys (`feature_id, cache_hit, patch_count, embedding_dim, encoder_id, extraction_id, runtime`), plus `feature_ids, encoder_ids, cache_hits, embedding_dims` in spec order.
- **D-27:** *(amended 2026-10-17; see Session amendments B, F-01)* Changes to `run_feature_extraction_job` (`:60-104`):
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
- **D-28:** `classify_error` (`:136-176`) gets **no new code**. `UnsupportedPreprocessingError` and licence-not-accepted both surface as `encoder_unavailable` through the existing `EncoderUnavailableError` row. `gpu_busy` is mapped by Phase 5.

### I. Backend API (ENC-03)
- **D-29:** `FeatureExtractionRequest` (`schemas/analysis.py:102-104`) gains `encoder_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)`.
  - Items must match `^[a-z0-9][a-z0-9_]{0,63}$` and be unique.
  - A `model_validator` rejects a request that sets **both** `encoder_id` (explicitly, via `model_fields_set`) and `encoder_ids`.
  - Validation failures return FastAPI's default 422. Unknown ids return 422 `unknown_encoder` (`errors.py:99-101`), and unavailable encoders return 409 `encoder_unavailable` (`:104-106`), naming the first failing id.
- **D-30:** `submit_feature_extraction` (`analysis_service.py:224-247`):
  - `ids = req.encoder_ids or [req.encoder_id]`. It validates every id with `_encoder()` (`:191-199`), then computes identities and hits.
  - If all hit, it returns 200 COMPLETED.
  - Otherwise it submits **one** job whose dedup key is `feature_job_key(missing_feature_ids)`. This new torch-free helper in `feature_store.py` returns `"+".join(sorted(set(ids)))`, or the id itself when there is one, so single-encoder keys are unchanged.
  - The spec carries the missing encoders only, in request order.
  - Behaviour of the key: a repeat request, or a superset whose extra parts are cached, maps to the same job. Overlapping but different sets create separate jobs. That is safe because the GPU runs one job at a time (max 1) and the later job cache-hits.
- **D-31:** Response and schema additions, all optional with defaults, and mirrored in `src/frontend/src/services/api.ts`.
  - **Every new TypeScript field is optional:** `library?: string`, `license_id?: string | null`, `license_url?: string | null`, `license_requires_acceptance?: boolean`, `license_accepted?: boolean | null`, `weights_size_bytes?: number | null`, `encoder_ids?: string[]`, `feature_ids?: string[]`, `caches?: FeatureCacheInfo[]`.
  - Reason: `tsconfig` includes `src`, so test files are type-checked. The existing fixtures (`AnalysisPanel.test.tsx:8-19`, `:135-136`) lack these fields, and they must stay unchanged and pass `tsc --noEmit`.
  - The panel treats a missing value as its default (`[]`, `false`, `null`).

  The additions:
  - `FeatureStatusResponse` (`:119-126`, TS `:323-331`) gains `feature_ids: list[str] = []`, `encoder_ids: list[str] = []` and `caches: list[FeatureCacheInfo] = []`, in request order. `feature_id`, `encoder_id` and `cache` stay as part 0.
  - `EncoderInfo` (`:47-57`, TS `:265-276`) gains `library`, `license_id`, `license_url`, `license_requires_acceptance`, `license_accepted` and `weights_size_bytes`.
  - `ModelInfo` (`:60-72`, TS `:278-291`) gains `encoder_ids: list[str] = []`. The value is `summary().get("encoder_ids")`, falling back to `[encoder_id]` if one is set. If Phase 5 did not add `encoder_ids` to `CheckpointContract.summary()` (`checkpoint.py:149-165`), 08-02 adds it there, torch-free.
- **D-32:** `get_feature` (`:249-267`) falls back to `JobService.latest_for_feature(feature_id)`, which calls the new `JobStore.latest_containing(token, job_type="feature_extraction")`.
  - SQL: `WHERE job_type = ? AND (dedup_key = ? OR instr('+' || dedup_key || '+', '+' || ? || '+') > 0) ORDER BY created_at DESC, rowid DESC LIMIT 1`.
  - It runs only after `FEATURE_ID_PATTERN` validation.
  - The encoder id is looked up as `spec["encoder_ids"][spec["feature_ids"].index(feature_id)]`, falling back to `spec["encoder_id"]`.
- **D-33:** An **API-side** refusal stays in place until Phase 9. `submit_prediction` (`:270-311`) raises `IncompatibleModelError` (422 `incompatible_model`) with the message "Multi-encoder inference is not available in this version." when the contract has more than one `encoders[]` entry, before any job is submitted.
  - **The pipeline-side refusal is Phase 5's** (reconciled 2026-09-29, per the Phase 5 coordination note "only the API-side 422 remains Phase 8's"): 05 D-25 makes `run_slide_inference` refuse such a contract right after `load_contract`, with the same message as `IncompatibleCheckpointError`, tested by `test_inference.py::test_multi_encoder_contract_refused_before_extraction`. Phase 8 adds no pipeline guard and no pipeline test; D-01 records that it landed. Together the two guards stop `contract.encoder` (= part 0, `:284`, `pipeline.py:94-103`) from being used silently.
  - **Hand-off to Phase 9.** In the commits that land multi-encoder inference, 09-02 deletes or inverts:
    - the API guard and `test_predict_refuses_multi_encoder_model` (Phase 8): 09-02 task 5 already rewrites it as `test_predict_multi_encoder_model_submits_one_job`;
    - the pipeline guard and `test_multi_encoder_contract_refused_before_extraction` (Phase 5): 09 D-19 / 09-02 task 3. 09-CONTEXT still names Phase 8's former `test_pipeline_refuses_multi_encoder_contract`, which no longer exists (pending edit in canonical_refs).
- **D-34:** No new `WSI_` settings, so `.env.example` (blocked for agents) needs no edit. `HF_HUB_OFFLINE` is set in code (D-11).

### J. Frontend (ENC-03)
- **D-35:** In `AnalysisPanel.tsx`, `const encoder = status?.encoders[0]` (`:83`) becomes `requiredEncoderIds`. Its value is:
  1. `selectedModel.encoder_ids` if non-empty;
  2. else `[selectedModel.encoder_id]` if set;
  3. else `[status.encoders[0].encoder_id]`, the default encoder the API lists first.

  Readiness means "every required encoder is available". It replaces `encoderReady` (`:105`), which gates Extract (`:227`) and Predict (`:267`). Features are ready only when a cache exists for every (extraction_id, encoder_id) pair (`:91-94`).
- **D-36:** Request body. With one required encoder it is exactly `{extraction_id, encoder_id}`, which keeps the existing vitest assertion (`AnalysisPanel.test.tsx:98-101`). With several it is `{extraction_id, encoder_ids: [all required]}`; the backend skips the hits. `startFeatureExtraction` (`api.ts:404-409`) accepts `encoder_ids?`.
- **D-37:** The Features section shows one row per required encoder, `data-testid="analysis-encoder-row-<encoder_id>"`, with display_name, category badge and cache status.
  - Encoders with `license_requires_acceptance` get `data-testid="analysis-license-badge-<encoder_id>"` with the text "Non-commercial licence: CC-BY-NC-4.0".
  - The existing testids `analysis-encoder-unavailable`, `analysis-features-ready`, `analysis-features-missing` and `analysis-extract-features` are kept.
  - Strings stay English; Phase 10 moves them to i18n.

### K. Experiments, benchmarks and the cohort run (ENC-05)
- **D-38:** *(amended 2026-10-17; see Session amendments A1 and B, F-03)* `experiments/prepare_features.py` changes, on top of Phase 7's flags:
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
- **D-39:** Verification and the registry. New torch-free function `verify_cohort_features(processed_dir, extraction_rows, encoder_identities) -> dict` in `src/ai/wsi_ai/datasets/cohort_batch.py`.
  - Per slide, it requires exactly one completed cache per encoder, with identical `extraction_id`, `manifest_fingerprint`, `slide_version` and `patch_count`, checked through `open_feature_cache` validation.
  - Output: the coverage registry `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`, git-ignored (`data/*`), beside the Phase 7 registries. This is the path 09 D-02(e) consumes; 09 calls it "`coverage.json` in earlier drafts". The directory is resolved through `wsi_ai.runtime.paths` (D-46). Schema `cohort-features/1.0`:
    ```
    {task_id, dataset_sha256, cohort_extractions_sha256, cv_split_sha256, created_at,
     encoders:[{encoder_id, encoder_version, weights_sha256, preprocessing_fingerprint, embedding_dim, license_id}],
     slides:[{slide_id, partition, extraction_id, patch_count, feature_ids:{…}, status: ok|missing|misaligned, error_code}],
     summary:{n_slides, n_ok, n_failed, bytes_by_encoder}}
    ```
  - It contains no paths, file names or barcodes. It is a **git-ignored registry** under R-43: before writing it passes `privacy.assert_public_payload_clean` (`forbid_internal_ids=False`; `PATH_LIKE`, `TCGA_BARCODE`, `GDC_UUID` still apply), and internal `slide_`/`ext_`/`feat_` ids are allowed. It is never committed. A committed file that needs it cites it only as `artifact_ref("cohort_features_v1", sha256)`.
- **D-40:** `experiments/benchmarks/benchmark_feature_extraction.py` changes. The benchmark imports `wsi_ai` functions only; there is no duplicated extraction logic.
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
- **D-41:** *(amended 2026-10-17; see Session amendments A1, A2, A3)* (reconciled 2026-09-29: XR-09, R-43). Committed artifacts hold **role labels and measurements only**: `experiments/benchmarks/phase8_multi_encoder_cmu1.json` and `experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, schema `phase8_multi_encoder_benchmark/1.0`. The earlier draft wrote `slide_id`, `extraction_id` and `feature_ids` into them and checked them with `forbid_internal_ids=False`. That contradicted the owner's committed-JSON rule (06 D-56), so those ids now live in a git-ignored sidecar.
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
- **D-42:** *(amended 2026-10-17: a J2K slide is also REQUIRED; see Session amendments A2)* 40× slide selection. New torch-free `select_benchmark_slide(qc_rows, extraction_rows, *, mag_class="40x", compression="JPEG") -> str` in `cohort_batch.py`.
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
- **D-43:** *(amended 2026-10-17; see Session amendments B, F-05)* Cohort run protocol: **user-run, overnight**.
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
    - the 4-worker dual config kept all three D-49 memory limits: `memory.system_mem_available_min_mib ≥ 1024`, `memory.process_tree_peak_pss_mib ≤ 3584` (3.5 GiB) and `memory.swap_used_delta_mib == 0`. *(amended 2026-10-17: read as `<= 0`; see Session amendments B, F-05)*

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
- **D-44:** `docs/phase8-report.md` is written in English. It puts an honesty label (MEASURED/REAL-VERIFIED vs E) on every number.
  - Contents: measured vs VISION §7.1 tables, the precision decision, the chosen cohort parameters (with the D-43 memory evidence), wall time and lease hold time, storage used, and a table of failures that occurred during the run with how each was resolved. That table gives error_code, partition, count and resolution, with **no `slide_id`**: the report is a committed artifact (R-43). The per-slide detail stays in the git-ignored run reports, cited by logical name + sha256 (`artifact_ref`).
  - It makes no classification claims.

### L. Docs and ADRs
- **D-45:** *(amended 2026-10-17; see Session amendments B, F-06: the number is ADR-39)* One ADR: "Dual-path frozen encoders: IN-22k matched ConvNeXtV2-T/Swin-T via timm, explicit licence acceptance, GPU 224 resize, read-once multi-encoder extraction". It takes the next free number in `docs/DECISIONS.md`, which currently ends at ADR-24. **ADR-25 is not used**; 14-03 reserves it.
  - A conditional ADR is added only for a bf16/fp32 precision change (D-18) or for Nano (D-04).
  - Docs to update: `docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md`, `experiments/README.md`, `docs/TODO.md`, `AGENTS.md` and a README licence note (see the exit checklist).

### M. Paths, GPU order, memory measurement and test isolation (R-25, R-26, R-40)
- **D-46:** Paths (R-25).
  - Every Phase 8 CLI path (the benchmark, and the Phase 8 additions to `prepare_features.py`) takes its default from `wsi_ai.runtime.paths`, never from the CWD.
  - **The GPU lock is always `gpu_lock_path()`** (`$WSI_JOBS_DIR/gpu.lock`, otherwise `<repo>/data/jobs/gpu.lock`). There is no `--jobs-dir` flag and no lock path in any config. A benchmark run from `src/backend` and a cohort run from the repo root therefore exclude each other.
  - Relative path arguments are resolved against the repo root, not the CWD, exactly as 07 D-10 does for `prepare_features.py`. The new flags and the benchmark follow the same rule.
  - The documented Phase 8 commands are written repo-relative and run from the repo root. Their arguments and lock would resolve the same way from any other directory.
  - The weights CLI keeps its explicit required `--dest`.
  - CLIs print the resolved absolute paths on stdout (R-25); committed JSON never contains them (R-28).
  - Run outputs live inside `experiments/runs/`, including the benchmark id sidecars (`experiments/runs/phase8_benchmarks/`, D-41). Cohort registries live under `data/splits/tcga_nsclc_luad_lusc/` (07 D-09/D-13, D-39). Both roots are git-ignored, which is what R-43 requires of files that carry internal ids.
  - `WSI_*` directory values must be absolute (R-42); tests always set absolute tmp paths.
- **D-47:** *(amended 2026-10-17; see Session amendments B, F-01)* GPU order (R-26) for every Phase 8 GPU consumer: the worker job (D-27), `prepare_features.py` (D-38) and the benchmark (D-40).
  1. Acquire `GpuLease`.
  2. `unload_ollama_models`.
  3. `check_cuda_headroom` (`MULTI_ENCODER_MIN_FREE_BYTES` whenever a timm encoder is loaded).
  4. Only then `resolve_device`, CUDA init and encoder loads.

  Rules:
  - Whether a lease is needed is decided only from the requested device string and `torch.cuda.is_available()`, which creates no context.
  - `--gpu-lease off` is accepted only with `--device cpu`; any other combination exits 2.
  - `--verify-only` and the torch-free CLIs are not GPU consumers and never take the lease.
- **D-48:** Test isolation (R-40; Ollama).
  - Phase 8 tests point every data directory they touch (processed, models/encoders, jobs, report and features outputs) at tmp.
    - Backend tests build Settings only through the existing isolating `settings` fixture (`src/backend/tests/conftest.py:64-78`).
    - Experiments tests set `WSI_JOBS_DIR` to tmp and run `--device cpu --gpu-lease off`.
  - **Dead Ollama host.** Phase 8 tests reach the Phase 5 lease + unload wiring. Phase 14 D-16's isolation arrives later, so without this they could unload the developer's real models.
    - Phase 5 provides it: 05 D-04's autouse `_isolate_wsi_env` sets `WSI_OLLAMA_HOST=http://127.0.0.1:9` and tmp `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR` and `WSI_EXPERIMENTS_RUNS_DIR` in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` and a new `experiments/tests/conftest.py`. Phase 8 adds no second fixture; 08-01 task 0 records that it landed (D-01). Only if the audit finds it missing do 08-01/08-02/08-03 add the dead-host fixture themselves. Tests marked `ollama` (R-33) are exempt.
    - Worker specs and Settings built by tests carry that host whenever the audited API reads it from them.
    - Tests that assert unload order monkeypatch `unload_ollama_models` with a recorder.
  - Real-CUDA tests never acquire the real lease. `gpu_lease_free` only reads the holder of the real `gpu_lock_path()` (`read_holder`) and skips with "GPU lease held by …". The small race with a CLI starting afterwards is accepted and documented.
- **D-49:** *(amended 2026-10-17: shape fixture follows this payload; see Session amendments A3)* Memory measurement.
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
- **D-50:** *(amended 2026-10-17: "never 4" covers Phase 8 additions only; Phase 7's `EXIT_LEAK = 4` paths are unchanged; see Session amendments A1)* Every Phase 8 CLI follows the shared 07 D-05 table, which R-41 applies to every CLI in Phases 5–9 and 16. No number is reused with another meaning. Every non-zero exit prints a machine-readable stderr JSON `{"error": <reason code>, "reason", "message"}`, so callers switch on the reason code, and a `gpu_busy` never turns into a CPU run.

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
- An extra J2K read-throughput measurement on one development slide, if present, recorded as an additional `configs[]` entry. *(amended 2026-10-17: no longer discretionary; the J2K measurement is REQUIRED; see Session amendments A2)*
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
  6. Weights CLI `--accept-license`, `accept`, the `status` fields, the acceptance record, `verify_weights_file` and the availability rule (D-14..D-16). Verify: CLI tests with a mocked downloader, including the successful NC install path. The licence check never reaches the downloader.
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
    - `test_download_nc_refused_without_accept_license` (exit 2; downloader not called; D-50);
    - `test_weights_cli_exit_codes_follow_shared_table` (D-50: a mocked transport error → 1 and no file; a wrong-digest payload → 3 and the file removed; `accept` with no file → 2; never 4–8);
    - `test_download_nc_with_accept_license_installs_and_records` (the mocked downloader writes the synthetic spec's pinned bytes; exit 0; file kept; record sha == file sha; availability True);
    - `test_download_nc_already_installed_only_writes_record` (verified file, no record; downloader not called; record written; exit 0);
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
    - `gpu_lease_free`, which skips real CUDA tests with the reason "GPU lease held by …" when `GpuLease.read_holder(gpu_lock_path())` reports a holder (the 07/14 form; D-01 records whether R-26's module-level `read_holder` landed instead). It only reads and never acquires (D-48);
    - the dead-host Ollama autouse fixture, unless Phase 5 already added one (D-48);
    - the `cmu1_manifest` fixture (`data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74`; skip if absent);
    - new `make_tiny_encoder(..., encoder_id=, resize_to=, resize_backend=, weights_sha256=)` keywords, keeping the current defaults (`conftest.py:91`).
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_encoder_specs_dual.py tests/test_timm_encoders.py -q -rs`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `src/backend/.venv/bin/python -m wsi_ai.features.weights status --dest data/models/encoders` (from the repo root)
- **Done when:**
  - `status` shows both encoders with `available: true`, `license_accepted: true` (ConvNeXtV2) and `installed_size_bytes` equal to the expected size.
  - The real tests pass without skips on this machine.
  - The resnet fingerprint and the CMU-1 id are unchanged.
  - The golden file is committed and the precision decision is recorded.
- **Wave:** 1.
  - **depends_on:** 04-01 (`data/*` ignore), 04-04 (SPK-03 timm), 05-02 (checkpoint 1.1, CTR-03 pins), 05-04 (`GpuLease`, `read_holder`, unload, headroom, and `runtime/paths.py`, which only 05-04 creates, R-42). Beyond these it needs only CMU-1.
  - Tasks run in order. Tasks 1–7 are code only. Task 8 is a user checkpoint, and **the plan is complete only after it**: weights installed, golden file written, precision decided.
  - It can run while Phase 6 downloads or Phase 7 trains. Real CUDA tests skip while the real lease is held.

### 08-02: Raw-uint8 dataset + GPU preprocessing + `extract_features_multi` + job/API `encoder_ids` + AnalysisPanel encoder selection
- **Objective:** Read each patch once, preprocess on the device per fingerprint, and write one atomic cache per encoder. Expose this through the worker, API and panel with no torch or timm in the API process.
- **Requirements:** ENC-02 (I,S; R on CMU-1), ENC-03 (I,S), ENC-04 (import guards).
- **Files to modify:**
  - `src/ai/wsi_ai/features/{patch_dataset,extractor,feature_store}.py`, `src/ai/wsi_ai/workers/{analysis_worker,job_store}.py`, `src/ai/wsi_ai/models/checkpoint.py` (only if `summary()` lacks `encoder_ids`). `inference/pipeline.py` is **not** modified: its multi-encoder refusal is 05 D-25 (D-33);
  - `src/backend/app/services/{analysis_service,job_service}.py`, `src/backend/app/schemas/analysis.py`;
  - `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` and `.test.tsx`;
  - `src/backend/tests/test_analysis_api.py`, `src/ai/tests/test_worker.py`, and `src/backend/tests/conftest.py` (only for the D-48 Ollama fixture, if Phase 5 did not add it);
  - `docs/ARCHITECTURE.md` (§Data flows "Phase 3 feature extraction", §API contracts, §On-disk artifacts).
- **Files to create:** `src/ai/tests/test_multi_encoder_extraction.py`, `src/ai/tests/test_features_import_guard.py`, `src/backend/tests/test_multi_encoder_api.py`.
- **Tasks:**
  1. Raw dataset mode (D-19). Verify: the pixel-equality and loader-order tests.
  2. Writer `finalize`/`publish` split (D-22). Verify: the existing 19 cache tests pass unchanged, plus the new tests.
  3. `extract_features_multi`, the `extract_features` delegation and the runtime block (D-20..D-25). Verify: the tiny-encoder CPU suite and the CUDA test.
  4. `feature_job_key`, `JobStore.latest_containing` and `JobService.latest_for_feature` (D-30/D-32). Verify: the unit tests.
  5. Worker multi spec and result, the conditional `feature_ids` check, the CPU-fallback refusal, and the headroom call in the D-47 order (D-26..D-28). Verify: in-process tests with a monkeypatched `load_encoder` and recorders for headroom and `resolve_device`.
  6. Backend schema, service and the D-33 API guard (the pipeline guard is 05 D-25's). Extend the no-torch subprocess test (`test_analysis_api.py:178-196`) to assert that `torch`, `torchvision`, `timm` and `safetensors.torch` are all absent, and add a `POST /features/extract` with `encoder_ids` inside it.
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
    - (no pipeline-guard test here: Phase 5's `test_inference.py::test_multi_encoder_contract_refused_before_extraction` covers it, D-33);
    - `requires_cuda`: `test_multi_cuda_extraction_records_per_encoder_precision`;
    - `requires_real_encoder` + `cmu1_manifest`: `test_resnet_identity_via_multi_equals_pinned_cmu1_id`.
  - `test_features_import_guard.py::test_torch_free_modules_import_without_torch_or_timm`: a subprocess, parametrised over `encoder_specs`, `feature_store`, `weights`, `workers.analysis_worker`, `workers.job_store`, `datasets.cohort_batch` and `runtime.paths`.
    - A module whose spec is absent (`importlib.util.find_spec`) skips with a reason, for example "Phase 7 07-01 not merged" for `cohort_batch`. 08-02 therefore has no Phase 7 dependency.
    - 08-03 adds `runtime.memory` and runs the test with no skips.
  - `test_worker.py`:
    - `test_worker_multi_encoder_job_result_shape`;
    - `test_worker_legacy_encoder_id_spec_unchanged` (the existing `extraction_spec` helper has no `feature_ids`: no KeyError and no mismatch check; result keys as today);
    - `test_worker_checks_headroom_before_resolving_device` (D-47 order, via recorders; an all-hit spec calls neither);
    - `requires_dual_weights` + `requires_cuda` + `cmu1_manifest` + `gpu_lease_free`: `test_real_worker_multi_encoder_extraction_end_to_end`. This is **SC2 evidence** and moved here from `test_multi_encoder_api.py`. It runs one `feature_extraction` job with the three `encoder_ids` on CMU-1 (`ext_8517d0cebf0b6e74`) into a tmp `processed_dir`, and asserts:
      - three caches written in one pass (`cache_hits == [false, false, false]`);
      - `runtime.multi_encoder_pass.rows_loaded == 4524`;
      - `written_encoder_ids` lists all three;
      - the resnet `feature_id == feat_4f087f39734f8c14`;
      - every cache has the same `extraction_id`.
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
    - `test_nc_encoder_without_acceptance_is_409_encoder_unavailable`.

    Every test uses the isolating `settings` fixture (D-48).
  - `AnalysisPanel.test.tsx`: `requests every encoder the selected model needs`, `shows a non-commercial licence badge for CC-BY-NC encoders`, `disables extraction and prediction when any required encoder is unavailable`, `treats features as ready only when every required cache exists`. The 6 existing tests and their fixtures stay unchanged, because the new TS fields are optional (D-31).
- **Verification:**
  - `cd src/ai && ../backend/.venv/bin/python -m pytest -q`
  - `cd src/backend && .venv/bin/python -m pytest -q`
  - `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
- **Done when:**
  - All suites are green.
  - The CMU-1 app run produced two new caches in one job, with the resnet cache hit and its id unchanged.
  - `test_real_worker_multi_encoder_extraction_end_to_end` passed without a skip: three caches from one job and one read, which is SC2.
  - The API subprocess guard passes with timm absent.
- **Wave:** 2.
  - **depends_on:** 08-01 (the **whole** plan), 05-02 (the synthetic 1.1 two-encoder fixture, `summary()`), 05-04 (lease/unload wiring, headroom).
  - The whole of 08-01 is needed because:
    - the licence-aware availability and `license_accepted` (08-01 task 6) feed the D-31 `EncoderInfo` fields and `test_nc_encoder_without_acceptance_is_409_encoder_unavailable`;
    - the weights and the precision decision (08-01 task 8) come first, so no 08-02 cache (task 8's CMU-1 app run) is persisted before the precision decision. Precision is runtime-only (ADR-19), so caches written before and after a bf16 switch would share `feature_id`s.
  - Tasks run in order; there is no task-level parallelism (R-37).
  - No Phase 7 dependency: see the import-guard skip rule.
  - Phase 9's 09-01 may run in parallel with this plan.

### 08-03: Benchmarks (CMU-1, TCGA 40×) + cohort multi-encoder extraction run + failure report
- **Objective:** Replace the VISION §7 estimates with measurements taken through the real multi path. Produce aligned ConvNeXtV2 and Swin caches for every cohort slide.
- **Requirements:** ENC-05 (R); ENC-02 at R on the TCGA slide and the cohort.
- **Files to modify:** `experiments/prepare_features.py`, `experiments/benchmarks/benchmark_feature_extraction.py`, `src/ai/wsi_ai/datasets/cohort_batch.py` (Phase 7 module), `src/ai/tests/test_cohort_batch.py`, `src/ai/tests/test_features_import_guard.py` (adds `runtime.memory`), `experiments/tests/test_experiment_scripts.py`, `experiments/README.md`, `docs/DEV_GUIDE.md` §Benchmarks, `docs/DECISIONS.md`, `docs/TODO.md`, `AGENTS.md`, `README.md`.
- **Files to create:** `src/ai/wsi_ai/runtime/memory.py` (D-49; create, or extend it if 07-01 adopted it as the Phase 8 cross-phase note suggested), `src/ai/tests/test_runtime_memory.py`, `experiments/tests/test_prepare_features_multi.py`, `experiments/tests/conftest.py` (created by 05 D-04; only if absent, D-48), `experiments/benchmarks/phase8_multi_encoder_cmu1.json`, `experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, `docs/phase8-report.md`.
- **Git-ignored outputs** (R-43 registry profile): `experiments/runs/features_tcga_nsclc_v1/{prepare_report.json, verify_report.json, failures.json}`, `experiments/runs/phase8_benchmarks/phase8_bench_ids_{cmu1,tcga_40x_bench_a}.json` (D-41 id sidecars) and `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`.
- **Tasks** (1–4 = synthetic and CMU-1 work, which starts once the start edges below are met; 5–8 = real TCGA data, behind the real-data gate):
  1. `cohort_batch` additions (D-39/D-42): `select_benchmark_slide` with the Phase 6 vocabulary, `verify_cohort_features`, and the new failure codes. Also `runtime/memory.py` (D-49). Verify: unit tests.
  2. `prepare_features.py` (D-38, D-46, D-47, D-50 exit codes, precondition checks). Verify: the experiments tests.
  3. Benchmark script (D-40/D-41/D-50): committed JSON with `slide_role` + `inputs[]` refs, id sidecar under `experiments/runs/phase8_benchmarks/`, both checked with their R-43 profile before writing. Verify: a CMU-1 dry run with `--subset 256 --thermal-minutes 0`, and the committed-shape test.
  4. CMU-1 benchmark (command in user action 4). Verify: `jq` shows the required keys, `slide_role == "cmu1"`, `resnet_parity.feature_id_equal == true`, `privacy.assert_committed_json_clean` passes on the committed file, and `inputs[0].sha256` equals the sha256 of `phase8_bench_ids_cmu1.json`.
  - **Real-data gate (`checkpoint:gate` before task 5; XR-17).** Tasks 5–8 start only when **all** of these are complete, and the CLIs re-check them at run time (absent → exit 2 `precondition_missing`, mismatch → exit 3; D-50):
    - **06-03**: real QC complete (`data/raw/tcga_nsclc/qc/slides_qc.csv`, `qc_final_v1.json.status == "complete"`), read directly by D-42;
    - **07-01**: complete, i.e. the real prepare run wrote `data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json` + `.sha256` and the resnet caches;
    - **07-02 split freeze**: `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` + `.sha256`, frozen by 07-02's real `freeze_cv_split.py` checkpoint (task 6 in the 2026-09-29 07-CONTEXT) with its sha pinned in `tcga_nsclc_v0_cv.yaml`.
  5. **User present:** the 40× benchmark (command in user action 4), written to `phase8_multi_encoder_tcga40x.json` with its sidecar `phase8_bench_ids_tcga_40x_bench_a.json`.
     - The benchmark refuses without the frozen split and records it as `inputs[]` `artifact_ref("cv_split_v1", sha256)` (EVALUATION §3.2).
  6. Fix the cohort parameters by the D-43 rules, including the memory evidence, and record them in the report.
  7. **User runs** the overnight command (user action 5a). Rerun it for transient failures.
  8. Run the separate verify command (user action 5b), then write `failures.json`, which must be empty at close (D-43).
  9. Phase report (D-44), ADR (D-45), docs, new test counts; run every suite.
- **Tests to add:**
  - `test_cohort_batch.py`:
    - `test_select_benchmark_slide_rule`, built with Phase 6 vocabulary rows: `qc_status` pass/fail, `mag_class` 40x/20x, `compression` JPEG/J2K, `split` train/val/test, plus registry rows with `partition` dev/test. It checks: fail, test and 20x rows excluded; JPEG preferred; J2K fallback flagged `compression_relaxed`; closest to median; tie by slide_id; `LookupError` when empty;
    - `test_select_benchmark_slide_rejects_unknown_vocabulary` (`qc_status="ok"` → ValueError);
    - `test_verify_cohort_features_detects_misalignment`;
    - `test_cohort_features_schema_has_no_paths` (R-43 registry profile: passes `assert_public_payload_clean` with its `slide_`/`ext_`/`feat_` ids; a barcode, UUID or path is refused; the key tree equals `PHASE8_COHORT_FEATURES` from the 06 D-56 shape fixture);
    - `test_classify_failure_new_codes`.
  - `test_runtime_memory.py::test_process_tree_sampler_counts_children`: a child process allocates about 64 MiB, and the tree RSS/PSS exceeds main-only by at least 48 MiB. It skips off Linux.
  - `experiments/tests/test_prepare_features_multi.py`: in-process, with monkeypatched `load_encoder` returning tiny encoders (`resize_backend="torch"`) and synthetic specs, so no weights are needed; `--device cpu --gpu-lease off`; tmp `WSI_JOBS_DIR`.
    - `test_prepare_features_rejects_duplicate_encoder_ids`;
    - `test_prepare_features_extractions_in_mismatch_fails_loudly` (exit 3);
    - `test_prepare_features_split_sha_mismatch_exits_3` (D-50; was `…_exits_2`);
    - `test_prepare_features_multi_then_verify_only_ok`. It asserts that `--verify-only` constructs no `GpuLease`, calls no `load_encoder` and no `resolve_device`, and that `--gpu-lease on --verify-only` exits 2;
    - `test_phase8_cli_exit_codes_follow_shared_table` (**XR-12 acceptance**, parametrised): (a) a lease held by a helper process on the tmp `gpu_lock_path()` with `--gpu-lease on --lease-wait-s 0` → exit 5, stderr `error == "gpu_busy"`, no `load_encoder`, no `resolve_device`, no report row processed (no CPU fallback), for both `prepare_features.py` and the benchmark; (b) `--verify-only` after deleting one encoder's cache → exit 6, stderr `error == "missing_features"`, and the written registry marks that slide `missing`; (c) a misaligned cache (wrong `patch_count`) → exit 6 with `reason == "misaligned"`; (d) a split sidecar mismatch → exit 3; (e) `--gpu-lease off --device cuda` → exit 2. Codes 4, 7 and 8 never occur;
    - `test_phase8_clis_refuse_missing_upstream_artifacts` (**XR-17 runtime check**): no registry → exit 2 naming 07-01; registry present but no split → exit 2 naming the 07-02 split freeze; `--auto-select` without the QC CSV → exit 2 naming 06-03; nothing is extracted and no lease is taken;
    - `test_benchmark_committed_json_role_labels_and_sidecar_ref` (**XR-09 acceptance**; replaces `test_benchmark_multi_dry_run_schema_has_no_filenames`). On a synthetic dry run: the committed JSON's key tree equals `PHASE8_BENCH_CMU1` from the 06 D-56 shape fixture, it passes `privacy.assert_committed_json_clean`, and it contains no `slide_`/`ext_`/`feat_` id, `patient_key`, barcode, UUID, file name or path. The sidecar's key tree equals `PHASE8_BENCH_IDS_SIDECAR`, it passes `assert_public_payload_clean` (registry profile) and holds the real `slide_id`/`extraction_id`/`feature_ids`, and `inputs[]` carries `artifact_ref("phase8_bench_ids_cmu1", sha256(sidecar bytes))`. Injecting a `slide_id` into the committed payload makes the writer exit 3 and write neither file;
    - `test_benchmark_cli_guards`: `--auto-select` together with `--slide`/`--manifest` exits 2, neither mode exits 2, and `--gpu-lease off` without `--device cpu` exits 2;
    - `test_benchmark_lock_path_independent_of_cwd`: the lock resolved from CWD = tmp and from CWD = `src/backend` is `gpu_lock_path()` under a tmp `WSI_JOBS_DIR`.
- **Verification** (from the repo root unless a `cd` is shown):
  - `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_cohort_batch.py tests/test_runtime_memory.py tests/test_features_import_guard.py -q -rs` (no skips once 07-01 has landed)
  - The CMU-1 and 40× benchmark commands, and the cohort and verify commands, under User Actions 4–5.
  - `grep -c "TCGA-" experiments/benchmarks/phase8_*.json` and `grep -cE '(slide|ext|feat|inf|job|pat)_[0-9a-f]{16}' experiments/benchmarks/phase8_*.json docs/phase8-report.md` must give 0 for every file. The R-43 checks also run inside the writers.
  - `src/backend/.venv/bin/python -c "import json,glob;from wsi_ai.privacy import assert_committed_json_clean;[assert_committed_json_clean(json.load(open(p))) for p in glob.glob('experiments/benchmarks/phase8_multi_encoder_*.json')]"`
- **Done when:**
  - Both benchmark JSONs are committed with measured patches/s, read_wait_share, peak VRAM, the D-49 memory fields, thermal drift (40×) and precision parity, carry only `slide_role` + aggregates + `inputs[]` refs, and pass `assert_committed_json_clean`; their id sidecars exist under `experiments/runs/phase8_benchmarks/` with matching sha256.
  - `cohort_features_v1.json` has `n_ok == n_slides` (N/N) and `failures.json` is empty (D-43). Failures that occurred during the run are explained in `docs/phase8-report.md`.
  - The ADR is added and all suites are green, with the counts recorded.
- **Wave:** 3. **Scheduling edges (R-37, XR-17; reconciled 2026-09-29):**
  - **depends_on (plan start; tasks 1–4):** 08-01, 08-02, and **07-01 tasks 1–2** (code only: `cohort_batch` and the Phase 7 `prepare_features.py` flags). This is a partial-plan code edge of the same form as 10-01's edge on 07-03 tasks 1–2. 05-04 comes transitively through 08-02.
    - 07-01 itself depends on 06-01..03, so these code tasks land after Phase 6. What the edge buys is that 08-03's synthetic and CMU-1 work does not wait for Phase 7's real runs (07-01 tasks 3–5, all of 07-02).
  - **Real-data gate (tasks 5–8; `checkpoint:gate`, recorded in ROADMAP as a partial-phase gate):** **06-03** (real QC; also transitive through 07-01, but listed because D-42 reads `slides_qc.csv` directly), **07-01** complete (registry + resnet caches) and the **07-02 split freeze** (`data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` + sidecar). The CLIs re-check the same artifacts at run time (D-50, `test_phase8_clis_refuse_missing_upstream_artifacts`), so a topological schedule that ignored the gate would still refuse, never extract early.
  - Because GSD waves are per plan (R-37), 08-03 is never split across waves. The gate is a checkpoint inside it: the plan pauses after task 4 until the gate holds.
  - Tasks run in order. Tasks 4, 5, 7 and 8 are user checkpoints.
  - Phase 9's 09-03 real runs wait for task 8 (`cohort_features_v1.json` N/N).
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
  - **Thresholds:**
    - fp16 cosine ≥ 0.999 (ADR-19 practice; the existing resnet test `test_cuda_fp16_matches_fp32` uses the same bound);
    - VRAM headroom ≥ 2 GiB;
    - free disk ≥ 20 GB;
    - 4 loader workers only with `MemAvailable` min ≥ 1 GiB, process-tree PSS ≤ 3.5 GiB and no swap growth (D-43/D-49).
  - **Licence consequence:** CC-BY-NC propagates to every checkpoint trained on ConvNeXtV2 features (V1, V3–V5). It is shown in the spec, `/api/encoders`, the AnalysisPanel badge, and later the model card and PDF.
</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Milestone decisions and scope
- `.planning/research/SUMMARY.md`: R-05 (encoder pair), R-06 (preprocessing, pins, single pass), R-02 (GPU lease), R-07/R-08 (what Phase 9 consumes), R-23 (honesty), R-24 (deviations), Q-C. **Cross-phase interface decisions, which win over this file:** R-25 (paths, `gpu_lock_path()`; D-46), R-26 (GPU order; D-47), R-27 (no barcodes or file names in outputs), R-28 (leak patterns), R-33 (`ollama` marker), R-37 (waves per plan, explicit `depends_on`), R-40 (test isolation; D-48). **Contract reconciliation (2026-09-29), which wins over both:** R-41 (the shared exit-code table; D-50), R-42 (one path module, absolute `WSI_*` values; D-01/D-40/D-46), R-43 (committed artifacts carry no internal IDs; D-01/D-39/D-41/D-44).
- `.planning/reviews/2026-09-29-cross-phase/findings.json` XR-09, XR-12, XR-17 (and `08-REVIEWS.md`), closed here by D-41, D-50 and the 08-03 scheduling edges.
- `.planning/phases/05-training-evaluation-contracts/05-CONTEXT.md`: D-01 (`paths.py` names), D-04 (`_isolate_wsi_env`, dead Ollama host), D-25 (pipeline multi-encoder guard), D-46 (`gpu_busy` stderr JSON, exit 5) and the 07 D-05 table it adopts.
- `.planning/ROADMAP.md` §Phase 8 (goal, success criteria, plans 08-01..03) and §Phase 9 (the boundary).
- `.planning/REQUIREMENTS.md` §Dual-path encoders ENC-01..05 and §FUS-01/02 (the boundary).
- `.planning/PROJECT.md` §Constraints (no torch/timm in the API, pinned weights, licences reported).

### Vision research
- `.planning/research/VISION.md` §0, §2.1–§2.5 (pins, builder, tests), §3 (preprocessing), §4 (pooling and storage), §7 (throughput, VRAM, single-pass design), §10 (risks), §11 V-A/V-B.
- `.planning/research/CODEBASE-INTEGRATION.md` §1 (invariants), §2.4 (features extension points), §2.6 (worker checklist), §2.7 (schemas), §2.8 (AnalysisPanel), §2.9 (experiments), §3 (dependency deltas), §5 (backward-compatibility risks), §6 (unverified items).
- `.planning/research/PAPER.md` §3 and §8 (P1, P5). `.planning/research/EVALUATION.md` §3.2 (split frozen before new-encoder extraction) and §9 (time budget). `.planning/research/DATASET.md` §4.1–§4.5 (40× reads, patches per slide, time and disk budgets).

### Neighbouring phases (exist now)
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md`:
  - D-05: prepare flags, report `prepare-report/1.0`, and the shared exit-code table (5 `gpu_busy`, 6 missing features; R-41, D-50);
  - D-06: lease;
  - D-07: failure codes, and reserve replacement only before the freeze;
  - D-08: pilot;
  - D-09: the stable prepare report and the derived pinned-extraction registry `cohort_extractions_v1.json`, written only when every slide is ok;
  - D-10: the fixed patch definition;
  - D-13: the frozen split and its sidecar.

  09 and 16 use the same names (D-01).
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`:
  - D-02(e): coverage N/N;
  - D-19: the `run_slide_inference` per-part loop;
  - D-23: backend. It removes the API guard, and 09-02 task 5 rewrites `test_predict_refuses_multi_encoder_model`.

  09 D-19 removes the pipeline guard too. That guard and its test are Phase 5's (05 D-25), not Phase 8's, and 09-CONTEXT's test name is stale (D-33 hand-off; pending edit below).
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` D-01 (expected Phase 5 lease API), D-12..D-15 (lease in the worker, unload, yield in `prepare_features.py`).
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md`:
  - D-28: label CSV, `slide_ref` relative to `data/raw`;
  - D-25: `split` values;
  - D-43: `qc/slides_qc.csv` columns and the vocabulary `qc_status pass|fail`, `mag_class`, `compression`. This is the locked contract for the D-42 slide pick;
  - D-56 (reconciled 2026-09-29): the R-43 artifact policy of `wsi_ai.privacy`: `assert_committed_json_clean` for committed JSON, `assert_public_payload_clean` for git-ignored registries, `artifact_ref`, and the shape fixture `src/ai/tests/fixtures/committed_artifact_shapes.py` (`PHASE8_BENCH_CMU1`, `PHASE8_BENCH_TCGA40X`, `PHASE8_BENCH_IDS_SIDECAR`, `PHASE8_COHORT_FEATURES`).

### Created by earlier phases (read when present)
- Phase 4: `.planning/phases/04-*/04-CONTEXT.md` and the SUMMARY files, plus the SPK-03 JSON under `experiments/benchmarks/` (its name is set by 04-04).
- Phase 5: `.planning/phases/05-*/05-CONTEXT.md` and the SUMMARY files; `src/ai/wsi_ai/runtime/{gpu_lease,paths}.py` (R-25/R-26); the 1.1 checkpoint fixtures; the CTR-03 pin tests.
- Phase 6: `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `data/raw/tcga_nsclc/{slides,labels,qc}/`.
- Phase 7: `src/ai/wsi_ai/datasets/cohort_batch.py`, `data/splits/tcga_nsclc_luad_lusc/{cohort_extractions_v1.json, cv_split_v1.json}` (each with a `.sha256` sidecar), `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`, `experiments/benchmarks/tcga_resnet_pilot.json`.

### Pending edits in other planning files (not made here)
- **ROADMAP §Phase 8 "Depends on" (XR-17/XR-18, orchestrator):** add "Phase 7: 07-01 tasks 1–2 (code) for 08-03 tasks 1–4; partial-phase gate for 08-03 tasks 5–8 = 06-03 + 07-01 complete (registry + resnet caches) + the 07-02 split freeze (`cv_split_v1.json`)".
- **REQUIREMENTS ENC-05:** "the failure report is empty or explained" should become "the failure report is empty at close; run-time failures and their resolution are explained" (D-43 closure rule, which aligns with 09 D-02(e) N/N).
- **09-CONTEXT 09-02 task 3 (D-19):** the pipeline guard it removes is Phase 5's (05 D-25), and so is its test, `test_inference.py::test_multi_encoder_contract_refused_before_extraction`. 09-CONTEXT still names `test_pipeline_refuses_multi_encoder_contract`, which Phase 8 no longer creates (D-33). 09-02 task 5 already rewrites the API test. 09-CONTEXT's canonical_refs/code_context also still cite `experiments/runs/features_tcga_nsclc_v1/coverage.json`; the registry is `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json` (D-39), as 09 D-02(e) already says.
- **07-CONTEXT:**
  - one stale Phase 8 number remains: "Phase 8 D-34 replaces `encoders[0]`" should read D-35 (code_context);
  - R-43: key the committed pilot rows (07 D-08) by role labels `pilot_01`..`pilot_10`, not `patient_key` (06 D-56/D-58).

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

### Integration Points (verified by reading the tree at `8b2dd35` + working copy, 2026-09-28; review claims re-verified 2026-09-29, code unchanged at `72ea79c`)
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
- `inference/pipeline.py`: `:94-103` single-encoder spec/sha/fingerprint checks (05 D-25's multi-encoder guard goes before them; Phase 8 does not edit this file, D-33); `:117-133` extract-on-miss (`extract_features` at `:123`). `results.py:25` has `INFERENCE_PIPELINE_VERSION="1.0.0"`, which is **not bumped here**.
- `src/backend/tests/test_analysis_api.py`: `:98-103` catalogue order and "not installed" asserts; `:178-196` no-torch subprocess guard (assert at `:191`).
- `AnalysisPanel.tsx`: `:83` `encoders[0]`; `:91-94` cache match; `:95-96` job filters; `:105` `encoderReady`; `:107-123` POST body (`:112-115`); `:196-206` encoder display; `:227`/`:267` button gating. `AnalysisPanel.test.tsx:83-102` asserts the exact body `{extraction_id, encoder_id}`, and the fixtures use `models: []` (`:36`).
- `api.ts`: `:265-276` `EncoderInfo`, `:278-291` `ModelInfo`, `:311-321` `FeatureCacheInfo`, `:323-331` `FeatureStatusResponse`, `:404-409` `startFeatureExtraction`.
- `experiments/prepare_features.py`: `:92` single `--encoder-id`; `:125-130` extraction config and encoder load; `:134-154` per-slide loop (the yield hook goes here in Phase 14); `:156-173` summary.
- `benchmark_feature_extraction.py`:
  - `:35,:58,:106,:113,:142`: hard-coded default encoder;
  - `:93-94`: `--slide`/`--manifest` `required=True`;
  - `:96`, `:139-140`: `--processed-dir` is the cold-extraction output (temp by default);
  - `:108`: `args.slide.name`;
  - `:115`: `torch.cuda.get_device_name`, which creates a CUDA context and moves after the D-47 GPU order.
- `src/ai/pyproject.toml:24-27`: the `[ml]` extra. `.gitignore:225-232`: `data/raw/*`, `data/processed/`, `data/models/`, `data/jobs/`, `experiments/runs/`. Phase 4 generalises these to `data/*`.
- **Verified today:**
  - resnet fingerprint `527fffca099d25b1`; planned dual fingerprint `9762f2843cec838d`;
  - the CMU-1 cache `feat_4f087f39734f8c14` (4,524 × 1024, `ext_8517d0cebf0b6e74`, native level 0, 256 px, `max_patch_count` 5000);
  - `timm` and `safetensors` are **not installed** in `src/backend/.venv` (torch 2.14.0+cu130, torchvision 0.29.0+cu130);
  - only resnet weights exist under `data/models/encoders/`.
- **Re-verified 2026-09-29 (review round):**
  - `_peak_rss_bytes` uses `RUSAGE_SELF`, so it covers the main process only (`extractor.py:272-280`);
  - `weights.download` checks "already installed" (`:36`) and verifies after download (`:45-48`, unlink) through `encoder_availability`;
  - `JobProgress` renders `${done} / ${total} patches` (`AnalysisPanel.tsx:311`);
  - `test_worker.py:22-33` `extraction_spec` has no `feature_ids`;
  - `tsconfig` includes `src`;
  - `resolve_device` calls `torch.cuda.get_device_properties` (`device.py:70-71`) and runs before `load_encoder` (`analysis_worker.py:80-82`);
  - the backend `settings` fixture already isolates processed/models/encoders/jobs to tmp (`src/backend/tests/conftest.py:64-78`);
  - `experiments/tests/` has no `conftest.py`;
  - `/tmp` is on ext4, not tmpfs.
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
| RAM pressure (4 loader workers, each with its own OpenSlide handle and 40× decode buffers, 3 encoders, ~4–5 GiB free) | Swapping during the unattended run | uint8 batches (4× smaller than float). The whole process tree and `MemAvailable` are measured, not main-process `ru_maxrss` (D-49). 4 workers only under the D-43 memory rule, otherwise 2 | `memory.{system_mem_available_min_mib, process_tree_peak_pss_mib, swap_used_delta_mib}` in the benchmark and the prepare report. `process_peak_rss_bytes` is main-process only |
| Phase 6/7 vocabulary or artifact names drift (`qc_status` pass vs ok; registry schema or row fields; exit codes) | 40× pick finds nothing (BLOCKED); CLIs read the wrong file | D-01 audits the Phase 6 vocabulary and the Phase 7 artifacts; `select_benchmark_slide` validates the vocabulary; `--extractions-in` checks `schema` | `test_select_benchmark_slide_rejects_unknown_vocabulary`; exit 2 on a schema mismatch |
| Lock path depends on the CWD (benchmark from `src/backend`, cohort run from the repo root) | Two GPU consumers do not exclude each other | The lock is always `gpu_lock_path()` (D-46) | `test_benchmark_lock_path_independent_of_cwd` |
| Tests unload the developer's Ollama models or touch the real `data/jobs` | Lost work; flaky tests | Dead-host autouse fixture; tmp data dirs; `gpu_lease_free` only reads the real lock (D-48) | Fixture present in all three conftests; R-40 guard (Phase 14) |
| Weights CLI verifies through licence-aware availability | First `download --accept-license` deletes the verified NC file; every retry fails | Checksum-only `verify_weights_file`; record written after the checksum passes (D-14) | `test_download_nc_with_accept_license_installs_and_records`, `test_download_nc_already_installed_only_writes_record` |
| CC-BY-NC licence overlooked downstream | Non-commercial terms violated | Acceptance record bound to the sha; API fields; UI badge; ADR; Phase 9 model card | `test_download_nc_refused_without_accept_license`; catalogue test |
| HF revision removed or rewritten | Weights unobtainable | sha256 pin, never substituted; report BLOCKED | CLI exit 1 (download failed) or 3 (checksum) with its reason (D-50) |
| Committed benchmark JSON carries `slide_id`/`extraction_id`/`feature_id`s (XR-09) | Contradicts the owner's committed-JSON rule; publication fails or the check is silently disabled | Role labels + aggregates + `inputs[]` refs; ids in git-ignored sidecars; `assert_committed_json_clean` before writing; key trees pinned to the 06 D-56 shape fixture (D-41) | `test_benchmark_committed_json_role_labels_and_sidecar_ref`; the internal-id grep in 08-03 verification |
| Exit numbers diverge from the shared table (XR-12) | A wrapper retries a deterministic missing-cache failure as contention, or misses real contention | D-50 table: 5 `gpu_busy`, 6 missing/misaligned features, 3 integrity; stderr reason codes; no CPU fallback | `test_phase8_cli_exit_codes_follow_shared_table` |
| The scheduler starts real-data work before Phase 7's registry or split exists (XR-17) | Caches on an unpinned grid, or a benchmark against an unfrozen split | 08-03 start edge on 07-01 code only; real-data `checkpoint:gate` on 06-03, 07-01 and the 07-02 split freeze; ROADMAP partial-phase gate; runtime precondition checks | `test_phase8_clis_refuse_missing_upstream_artifacts`; exit 2 `precondition_missing` |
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
   - **Blocked until done:** every real-weight test (they skip), ENC-01/ENC-04 at R, the completion of 08-01 and therefore all of 08-02 (`depends_on: 08-01`, R-37), and 08-03 tasks 4–8.
2. **Approve the dependency install:** `cd src/backend && .venv/bin/pip install -e "../ai[ml,dev]"`. It adds or re-resolves `timm>=1.0.30,<1.1` and `safetensors>=0.4`; Phase 4 already approved timm. **Blocks:** 08-01 task 1 onwards.
3. **Approve and run the weight downloads** (≈ 229 MB from huggingface.co, pinned revisions), from the repo root:
   ```bash
   src/backend/.venv/bin/python -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet --dest data/models/encoders --accept-license cc-by-nc-4.0
   src/backend/.venv/bin/python -m wsi_ai.features.weights download --encoder swin_tiny_in22k_imagenet --dest data/models/encoders
   src/backend/.venv/bin/python -m wsi_ai.features.weights status --dest data/models/encoders
   ```
   If Phase 4 already holds verified copies, copying them to `data/models/encoders/<id>/model.safetensors` and running `weights accept --encoder <id> --dest data/models/encoders --accept-license <licence>` is equivalent. Rerunning `download --accept-license` on a verified copy only writes the record (D-14).
4. **Benchmarks** (the user is present), from the repo root. *(amended 2026-10-17: the TCGA run also measures the required J2K slide; see Session amendments A2)* The lock is `gpu_lock_path()` whatever the CWD (D-46).
   - CMU-1 takes ≈ 10 min:
     ```bash
     src/backend/.venv/bin/python experiments/benchmarks/benchmark_feature_extraction.py \
       --slide data/raw/CMU-1.svs --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 \
       --weights-dir data/models/encoders \
       --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
       --multi --device cuda --gpu-lease on \
       --expect-feature-id resnet50_trunc_imagenet=feat_4f087f39734f8c14 --compare-cache data/processed \
       --thermal-minutes 0 --output experiments/benchmarks/phase8_multi_encoder_cmu1.json
     ```
   - The 40× TCGA slide takes ≈ 45–60 min, including the 30-min thermal run. It waits for the 08-03 real-data gate (06-03 QC, 07-01 registry, 07-02 split freeze). It writes the committed JSON plus its git-ignored id sidecar `experiments/runs/phase8_benchmarks/phase8_bench_ids_tcga_40x_bench_a.json` (D-41):
     ```bash
     src/backend/.venv/bin/python experiments/benchmarks/benchmark_feature_extraction.py \
       --auto-select 40x --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
       --data-dir data/raw --manifests-root data/processed --weights-dir data/models/encoders \
       --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
       --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
       --qc-csv data/raw/tcga_nsclc/qc/slides_qc.csv \
       --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
       --multi --num-workers-list 2,4 --device cuda --gpu-lease on \
       --compare-cache data/processed --thermal-minutes 30 \
       --output experiments/benchmarks/phase8_multi_encoder_tcga40x.json
     ```
     `--processed-dir` is omitted, so the cold extraction writes to a temp dir. The expected resnet id comes from the registry row.
   - Conditions: laptop on AC power in performance mode, no GPU-heavy apps, Ollama idle, no Phase 7 run holding the lease.
5. **Overnight cohort extraction** (≈ 3–4 h estimated, resumable by rerunning), from the repo root.
   - **5a. Extraction.** `--num-workers` is fixed by 08-03 task 6. The patch flags are Phase 7 D-10's as landed (D-01); `--extractions-in` rejects any grid drift.
     ```bash
     src/backend/.venv/bin/python experiments/prepare_features.py \
       --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
       --data-dir data/raw --processed-dir data/processed --weights-dir data/models/encoders \
       --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
       --target-mpp 0.5 --mpp-tolerance 0.05 --output-size 256 --min-tissue-fraction 0.1 --max-patches 100000 --min-patches 50 \
       --partition all --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
       --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
       --device cuda --precision auto --batch-size 32 --num-workers <2|4> --gpu-lease on \
       --report experiments/runs/features_tcga_nsclc_v1/prepare_report.json
     ```
   - **5b. Verification.** This is a separate command. It is not a GPU consumer: no `--gpu-lease`, `--device` or `--num-workers`, no lease, no torch (D-38).
     ```bash
     src/backend/.venv/bin/python experiments/prepare_features.py \
       --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \
       --data-dir data/raw --processed-dir data/processed --weights-dir data/models/encoders \
       --encoder-id resnet50_trunc_imagenet --encoder-id convnextv2_tiny_in22k_imagenet --encoder-id swin_tiny_in22k_imagenet \
       --partition all --extractions-in data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json \
       --split-file data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json \
       --verify-only --features-out data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json \
       --report experiments/runs/features_tcga_nsclc_v1/verify_report.json
     ```
   - **Blocks:** ENC-05 and Phase 9's 09-03 real runs.
6. **Review `failures.json` and `cohort_features_v1.json`.** ENC-05 closes only at N/N with `failures.json` empty (D-43). Command 5b exits 0 only at N/N; it exits 6 (`missing_features`) otherwise, and 5a exits 5 if the lease is busy (D-50). Rerun 5a/5b for transient failures. A failure that survives reruns is escalated as BLOCKED for a user decision, recorded in DECISIONS; it is never skipped.
7. **Contingency decision, only if triggered.**
   - If the projected dual time is > 8 h, the default is a multi-night split, with no Nano.
   - If fp16 **and** bf16 fail the cosine gate, fp32 is used for that encoder, and its slower throughput is reported.
8. No `.env.example` edit is needed, because there are no new `WSI_` settings (D-34).
</user_actions>

<exit_checklist>
## Exit Checklist

- **ENC-01 (I,S,R):**
  - I,S: `test_encoder_specs_dual.py` (pins, order, licence gating, successful NC install with record, record-only reinstall, acceptance bound to the sha, tampered refusal) and `test_timm_offline_load_from_local_safetensors` pass. timm and safetensors appear only in `[ml]` of `src/ai/pyproject.toml`.
  - R: `weights status` shows both encoders `available: true`, with licence and `installed_size_bytes` equal to 114561694 / 114286722. `test_real_dual_encoders_output_768_offline` passes with the socket patched.
- **ENC-02 (I,S,R):**
  - S: the `test_multi_encoder_extraction.py` suite passes (single read, per-encoder hit skip, per-encoder OOM split, all-or-nothing, progress).
  - R on CMU-1, ROADMAP SC2 ("one extraction **job** … three caches … single patch read"):
    - `test_real_worker_multi_encoder_extraction_end_to_end` passes without a skip: one `feature_extraction` job, 3 caches written, `rows_loaded == 4524`, resnet id `feat_4f087f39734f8c14`;
    - `phase8_multi_encoder_cmu1.json` has `full_extraction.rows_loaded == 4524` with three caches from one pass, and `resnet_parity.feature_id_equal == true`;
    - the 08-02 app run adds the cache-hit case: two caches written, resnet hit.
  - R on the cohort: `cohort_features_v1.json` has `n_ok == n_slides` (N/N; D-43).
- **ENC-03 (I,S):** `test_multi_encoder_api.py` passes (legacy `encoder_id`, `encoder_ids`, composite dedup, composite GET, `ModelInfo.encoder_ids`, the predict guard, NC → 409). The worker multi tests pass. The 4 new AnalysisPanel vitests pass and the 6 existing ones are unchanged. *(amended 2026-10-17: all 13 existing panel tests; see Session amendments B, F-07)*
- **ENC-04 (I,S,R):**
  - no-network load; 768-d output;
  - `test_golden_embeddings`, with `src/ai/tests/data/encoder_golden.json` committed;
  - `test_tampered_weights_refused`;
  - `test_fp16_matches_fp32_on_real_cmu1_patches`: min cosine ≥ 0.999, or the D-18 fallback plus an ADR;
  - the extended `test_api_process_does_not_import_torch` (timm, torchvision, safetensors.torch) and `test_torch_free_modules_import_without_torch_or_timm`.
- **ENC-05 (R):**
  - Both `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json` files hold patches/s, read_wait_share, peak VRAM, the D-49 memory fields, precision parity and, for 40×, 30-min thermal drift and the `cv_split_v1` input ref. *(amended 2026-10-17: the 40× file also holds the required J2K block; see Session amendments A2)* They carry only `slide_role` + aggregates + `inputs[]` refs and pass `assert_committed_json_clean`. `grep "TCGA-"` and the internal-id grep find 0 matches.
  - The cohort has ConvNeXtV2 and Swin caches for every slide, aligned with the resnet caches. Under the **same rule as ENC-02 R** (D-43), `cohort_features_v1.json` is N/N and `failures.json` is **empty at close**. `docs/phase8-report.md` explains every failure that occurred during the run and its resolution. A failure that cannot be resolved leaves ENC-05 BLOCKED (reported), never closed.
- **Cross-phase reconciliation (2026-09-29):**
  - **XR-09 (R-43):** `test_benchmark_committed_json_role_labels_and_sidecar_ref` passes: the committed key trees equal the 06 D-56 fixture shapes, `assert_committed_json_clean` passes, and an injected `slide_id` exits 3 with nothing written. On the real files, `assert_committed_json_clean` passes on both `phase8_multi_encoder_*.json`. Each `inputs[]` sidecar sha equals the sha256 of `experiments/runs/phase8_benchmarks/phase8_bench_ids_<role>.json`, and each sidecar passes `assert_public_payload_clean`. `cohort_features_v1.json` and `failures.json` pass the registry profile. `docs/phase8-report.md` has no internal id (grep = 0). The same payload shapes pass and fail as expected in Phase 6's `test_committed_json_allowed_shapes_pass` / `test_committed_json_rejects_ids_and_identifiers`.
  - **XR-12 (R-41):** `test_phase8_cli_exit_codes_follow_shared_table` passes: held lease → 5 `gpu_busy` with no encoder load and no CPU fallback; missing or misaligned cache under `--verify-only` → 6 `missing_features`; sidecar mismatch → 3; misuse → 2. `test_weights_cli_exit_codes_follow_shared_table` passes. No Phase 8 CLI uses 4, 7, 8 or 75. *(amended 2026-10-17: scoped to Phase 8 additions; Phase 7's `EXIT_LEAK = 4` paths are unchanged; see Session amendments A1)*
  - **XR-17:** 08-03's start edge is 08-01 + 08-02 + 07-01 tasks 1–2, and its real-data gate is 06-03 + 07-01 + the 07-02 split freeze, as written in the plan breakdown. The ROADMAP partial-phase gate is recorded (orchestrator). `test_phase8_clis_refuse_missing_upstream_artifacts` passes. Task 5 did not start before `cv_split_v1.json` and its sidecar existed; the 40× file's `cv_split_v1` ref proves it.
  - **05 D-25:** `test_inference.py::test_multi_encoder_contract_refused_before_extraction` (Phase 5) is green. Phase 8 added only the API guard, and `inference/pipeline.py` is untouched by Phase 8.
- **Regression:**
  - the resnet fingerprint `527fffca099d25b1` and the CMU-1 `feat_4f087f39734f8c14` are unchanged;
  - `FEATURE_ALGORITHM_VERSION == "1.0.0"`;
  - `INFERENCE_PIPELINE_VERSION` is not bumped; that bump belongs to Phase 9.
- **Suites:** wsi_ai, backend, experiments, vitest, `tsc`, `vite build` and Playwright are all green. Record the collected counts in `AGENTS.md` and `docs/TODO.md` as the Phase 8 start count plus the planned additions:
  - wsi_ai ≈ +64 test functions (some parametrised or skipped without weights/CUDA). The real worker test moved here from the backend;
  - backend ≈ +9;
  - experiments +9 (including the D-50 exit-code and XR-17 precondition tests);
  - vitest +4;
  - Playwright +0.

  The v0.3 baseline was 207 / 88 / 4 / 16 / 1. *(amended 2026-10-17: the Phase 8 start baseline is the AGENTS.md count; see Session amendments B, F-07)*
- **Docs updated:**
  - `docs/ARCHITECTURE.md`: the multi-encoder data flow, API fields, encoder registry, and in on-disk artifacts `LICENSE_ACCEPTED.json` and `data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json`;
  - `docs/DEV_GUIDE.md`: weights with `--accept-license`, `accept`, `status` and exit codes; the multi benchmark commands from the repo root; the `gpu_lock_path()` rule; memory fields labelled (main process vs process tree);
  - `experiments/README.md`: repeatable `--encoder-id`, `--extractions-in`, `--split-file`, `--verify-only` (separate command, requires `--features-out`), `--auto-select` / `--manifests-root`;
  - `docs/TODO.md`; `AGENTS.md` (encoder convention: three encoders, CC-BY-NC note, test counts); the README licence note; the new `docs/phase8-report.md`.
- **ADRs added:** one per D-45, taking the next free number and not 25. A conditional ADR only for a precision change (D-18) or Nano (D-04).
- **Honesty:** every number in the phase report is labelled MEASURED/REAL-VERIFIED or E. No classification or quality claim is made for any encoder.
</exit_checklist>

<deferred>
## Deferred Ideas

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
</deferred>

<amendments>
## Session amendments (2026-10-17, plan-phase)

The `/gsd-plan-phase` orchestrator recorded these on 2026-10-17 from the user's answers to the open questions in 08-RESEARCH.md (`## Open Questions (RESOLVED)`). Each entry amends the decisions it cites. **Where the original wording above conflicts with an entry here, this section wins.** The original D-NN text is kept unchanged and carries an inline marker *(amended 2026-10-17; see Session amendments …)*. The section is placed at the end of the file so that the CONTEXT line ranges cited by the 08-NN plans stay valid. In the plans, "session decision N" and "user decision N" refer to A1–A3 below.

### A. User decisions (2026-10-17)

- **A1. Leak exit code: amends D-41 and D-50, and the XR-12 exit-checklist item.**
  - New Phase 8 writers exit **3** on a privacy or identifier finding and write nothing. These writers are `--features-out` (`cohort_features_v1.json`), the `--verify-only` report, `failures.json`, and the benchmark committed JSON with its id sidecars.
  - The existing Phase 7 `EXIT_LEAK = 4` paths in `experiments/prepare_features.py` (`run_dir_scan`, `benchmark_leak`, `report_leak`, `extractions_leak`) are **unchanged**.
  - "never" in the D-50 table's code-4 row and "No Phase 8 CLI uses 4, 7, 8 or 75" in the exit checklist cover **Phase 8 additions only**. No new Phase 8 code path exits 4, and no Phase 8 change edits the Phase 7 leak paths. The weights CLI and the benchmark CLI are entirely Phase 8 code, so they never exit 4.
  - Plans: 08-04 (records the scope in the D-01 audit), 08-13 (`test_phase8_writers_exit_3_not_4`), 08-14, 08-15, 08-17 (docs) and 08-18 (exit check: no new `EXIT_LEAK` use in the Phase 8 diff).
- **A2. J2K benchmark: amends D-42, and with it the D-41 TCGA file, user action 4, the ENC-05 exit item and the J2K bullet under Claude's Discretion.**
  - A measurement on one J2K TCGA development slide is **REQUIRED**, in addition to the JPEG-preferring 40× slide. It is no longer at Claude's discretion.
  - The J2K slide is picked with `select_benchmark_slide(..., compression="J2K", allow_relax=False)`. The D-42 candidate rules are unchanged: dev partition, qc pass, split train/val, the patch count closest to the median, and ties broken by the smallest `slide_id`. The pick never relaxes to JPEG. If there is no candidate, the benchmark reports BLOCKED and exits 2.
  - The committed `phase8_multi_encoder_tcga40x.json` gains three things:
    - a `j2k` block with role label `tcga_j2k_bench_b`, read throughput, dual configs at workers 2 and 4, and its own `selection{}`;
    - a second id sidecar `phase8_bench_ids_tcga_j2k_bench_b.json`, with its `inputs[]` ref;
    - a `cohort_projection.by_compression{JPEG, J2K}` split.

    The D-41 R-43 rules apply unchanged.
  - Plans: 08-11, 08-12, 08-15 and 08-16.
- **A3. Shape fixture: amends D-49, together with the D-41 shape-fixture note.**
  - `src/ai/tests/fixtures/committed_artifact_shapes.py` (06 D-56) is edited **in the same commit as the benchmark writer**. The edit matches:
    - the D-49 `memory{}` payload;
    - the D-02 encoder ids (`resnet50_trunc_imagenet`, `convnextv2_tiny_in22k_imagenet`, `swin_tiny_in22k_imagenet`);
    - the `software`, `thermal`, `cohort_projection` and `j2k` shapes that the writer emits.

    `assert_committed_json_clean` is not weakened.
  - Plan: 08-12.

### B. Researcher technical defaults adopted (2026-10-17; intent unchanged)

These come from 08-RESEARCH.md `## Locked decisions vs current evidence`.

- **F-01 (D-27, D-47):** the worker job makes no second `check_cuda_headroom` call. Phase 5's `gpu_session` in `workers/analysis_worker.py` already runs lease → Ollama unload → headroom before `run_job`, and `MULTI_ENCODER_MIN_FREE_BYTES == DEFAULT_MIN_FREE_BYTES`. The D-47 order itself is unchanged. Plans: 08-07 and 08-08.
- **F-03 (D-38):** the Phase 6 11-code `FAILURE_CODES` stays frozen. The five new codes live in a separate `FEATURE_FAILURE_CODES` tuple and route to `fix_and_rerun`, never to `replace`. Plan: 08-11.
- **F-05 (D-43):** the swap condition of the worker rule is `memory.swap_used_delta_mib <= 0`, so a negative delta (swap released) passes. The other two memory limits are unchanged. Plans: 08-12 and 08-03.
- **F-06 (D-45):** the Phase 8 ADR is **ADR-39**, because `docs/DECISIONS.md` now ends at ADR-38; ADR-25 stays reserved by 14-03. A conditional precision or Nano ADR would be ADR-40. Re-check the number at write time. Plan: 08-17.
- **F-07 (exit checklist):** the Phase 8 start baseline is the AGENTS.md count (wsi_ai 1427 passed + 1 skipped, backend 177, experiments 426, vitest 24, Playwright 1), not the v0.3 baseline. All 13 existing AnalysisPanel tests must pass unchanged, not 6. Plans: 08-10 and 08-18.

### C. Not amended

- **Q-C:** the CC-BY-NC-4.0 confirmation still comes from the user's own message, at the blocking checkpoint of plan 08-01 Task 1.
</amendments>

---
*Phase: 08-dual-path-encoders-cohort-features*
*Context gathered: 2026-09-28; revised 2026-09-29 (adversarial review 08-REVIEW-ISSUES.json + SUMMARY R-25..R-40); reconciled 2026-09-29 (cross-phase review XR-09/XR-12/XR-17; SUMMARY R-41..R-43); amended 2026-10-17 (plan-phase session decisions A1–A3 and researcher defaults F-01/F-03/F-05/F-06/F-07)*
