# Codebase Integration Map — ClinicGraphRAG-on-WSI milestone

**Area:** CODEBASE-INTEGRATION · **Date:** 2026-09-28 · **Input spec:** `.planning/research/PAPER.md`
**Method:** every contract below was read in source at commit `8b2dd35` (file:line refers to that
tree). Test counts come from `pytest --collect-only` (collection only, nothing was run).
External facts carry an inline URL; anything not confirmed is marked **UNVERIFIED**.
No repository file other than this one was modified; nothing was installed or downloaded.

---

## 0. Executive summary (decision-relevant findings)

| # | Finding | Consequence |
|---|---------|-------------|
| F1 | Splitting supports a **single** train/val/test split only (`tasks/splits.py:35-48`, strategies `stratified_group`, `predefined`). No k-fold, no site grouping. | New `CVConfig` + `make_cv_split` is needed (a held-out test plus K folds), with leakage checks for each fold. |
| F2 | Class weights already equal the paper's `w_c = N/(K·n_c)` on the training set (`training/trainer.py:86-94`). AdamW and restore-best are present. **No LR scheduler.** Defaults differ from the paper (lr 2e-4, wd 1e-4, patience 10, dropout 0.25, selection `val_macro_f1`). | Adding ReduceLROnPlateau is a small change. The other paper settings are config values. |
| F3 | Bags hold **one** feature cache (`training/bag_dataset.py:70-78,160`). `resolve_bags` picks the newest compatible cache for each slide (`:102-104`). | Dual encoders need multi-part bags. If each encoder's cache were picked on its own, rows could come from **different extractions** and be silently misaligned, so parts must be grouped by `extraction_id`. |
| F4 | The checkpoint contract names a single `encoder` (`models/checkpoint.py:72,141-143,198-201`). `SUPPORTED_ARCHITECTURES=("abmil",)` (`:43`). `load_checkpoint` hard-codes `ABMIL` (`:285`). The format check rejects anything that is not `"1.0"` (`:120-121`). | We need contract **1.1**: an ordered `encoders[]` list, an architecture factory, and acceptance of both 1.0 and 1.1. |
| F5 | The ABMIL `instance_encoder` is per-instance (`models/abmil.py:73-77`). Exact chunked pooling calls it again (`:108-119`). | A fusion front-end that sits **inside** `instance_encoder` (subclass `FusionABMIL(ABMIL)`) keeps the predictor, trainer and chunked inference unchanged. |
| F6 | `PreprocessingConfig.fingerprint()` hashes **all** dataclass fields (`features/encoder_specs.py:49-57`). The current fingerprint is `527fffca099d25b1`. `FeatureCacheIdentity.feature_id()` hashes all fields (`feature_store.py:79-84`), and `open_feature_cache` re-hashes and compares them (`:193-194`). | Adding a field to either dataclass **invalidates every existing cache and checkpoint**. New encoders need new spec *values*, not new fields. |
| F7 | Weight pinning compares the SHA-256 **prefix** (`encoder_specs.py:167`, `weights.py:42-44`). A full 64-hex value in `weights_sha256_prefix` already gives full pinning, with no code change. | Pinned revision URLs and SHA-256 values for the timm safetensors files are verified in §3.4. |
| F8 | ConvNeXtV2 is **not in torchvision 0.29**: the local `list_models()` shows `convnext_*` (V1) and `swin_*` only. timm is required. timm Swin-T has `fixed_input_size: true` at 224. ConvNeXtV2 weights are **CC-BY-NC-4.0**. | Add timm (with `safetensors`) to the `[ml]` extra only. Resize 256→224. The non-commercial licence must be reported. |
| F9 | The API has **no attention endpoint**. `attention.h5` is written (`inference/pipeline.py:204-212`) but never served. The patch-preview route finds patches only in the **in-memory** Phase 2 grid cache (`services/patch_service.py:237-255`), so persisted or batch manifests return 404 after a restart. | Heatmap and top-k patches need new torch-free endpoints that read `attention.h5` and the persisted manifest. |
| F10 | The tissue-overlay effect calls `viewer.clearOverlays()` (`WSIViewer.tsx:157`). That would erase any heatmap overlay. `AnalysisPanel` hard-codes `status.encoders[0]` (`AnalysisPanel.tsx:83`). | The frontend needs keyed overlays and encoder selection driven by the model. |
| F11 | Every worker job imports torch at exit: `release_cuda_memory()` runs in `finally` (`workers/analysis_worker.py:200-206`, `runtime/device.py:121-128`). `classify_error` imports torch modules (`:138-146`). | Torch-free job kinds (report generation, index build) should guard this with `if "torch" in sys.modules`. |
| F12 | The repo disk is **ntfs3 on NVMe** (`findmnt`). `.gitignore` ignores only `data/{raw/*,processed,cache,models,jobs}` (`.gitignore:224-232`) and, at line 17, `lib/` anywhere. | New `data/kb`, `data/indexes`, `data/rag` directories would be **committed** unless they are added to `.gitignore`. No frontend or ai folder may be named `lib/`. |
| F13 | GPU snapshot at 2026-09-28 22:5x: 1991 MiB of 4096 used. Desktop apps use about 540 MiB, and a concurrent `bench_encoders.py` process used 862 MiB. RAM available is about 4 GiB. Ollama 0.32.4 is active with no model loaded. | `qwen2.5:7b-instruct-q4_K_M` is 4.7 GB ([ollama tags](https://ollama.com/library/qwen2.5/tags)), so it cannot sit next to an encoder job. VRAM and RAM arbitration is mandatory. |
| F14 | FastAPI 0.141 already ships `fastapi.sse.EventSourceResponse` (checked locally with `import fastapi.sse`; [docs](https://fastapi.tiangolo.com/tutorial/server-sent-events/)). `httpx` is installed only through the backend `[dev]` extra. `jinja2` is only a torch dependency. `networkx` comes through scikit-image. | Streaming needs no new dependency. `httpx` (and `jinja2` if used) must be declared as runtime dependencies. |

---

## 1. Invariants every change must keep

1. The API process never imports torch. The test `src/backend/tests/test_analysis_api.py:178-196` starts a subprocess, calls `create_app(... ai_worker_enabled=True)`, sends GET requests to `/api/encoders`, `/api/models` and `/analysis-status`, then asserts `"torch" not in sys.modules`.
2. The API process imports only torch-free modules: `encoder_specs`, `feature_store`, `patch_manifest`, `inference/results`, `models/checkpoint` (it imports torch lazily at `:237,265`), `model_registry`, `workers/job_store`, and the job-type constants in `workers/analysis_worker.py:29-31`. That module's top level imports only `job_store`.
3. Row i of a feature cache is row i of the manifest (checked at `feature_store.py:209-211`). This invariant must extend to *all parts* of a multi-encoder bag.
4. IDs, never paths, appear in APIs. The job `spec` holds paths and is never exposed (`job_store.py:91-109`).
5. There is one worker at a time, FIFO (`job_service.py:156-164`), with a SQLite WAL store. There must be one uvicorn process: the dispatcher thread and every in-process lock assume it.

---

## 2. Extension points by area

### 2.1 `wsi_ai.tasks` — labels, grouping, k-fold

| Contract today | Location | Change required |
|---|---|---|
| `GroupingStrategy {PATIENT, SLIDE}` | `task_config.py:42-47` | Add `SITE = "site"`. It needs a `site_id` column; patients stay nested inside sites. |
| `TaskConfig.to_dict()` **drops `extra`** | `task_config.py:80-93` (and `extra` is filled at `:137`) | Emit `extra` (for example `label_provenance: {gdc_query, response_sha256, retrieved_at}`). Otherwise label provenance never reaches `checkpoint.json` or `report.json`. |
| CSV required columns `slide_id, slide_ref, class_label` (+`patient_id`); optional `split`; other columns go to `LabeledSample.extra` | `labels.py:34-35,128,183` | Promote `site_id` to a first-class optional column. Validate that it is present when `grouping=site`, and that each patient maps to exactly one site. |
| `LabeledDataset.group_id()` → patient or slide | `labels.py:67-72` | Add a site branch. Keep a separate `patient_id()` accessor, because the patient-leak assertion must *always* run. |
| `SplitConfig(strategy, val_fraction, test_fraction, seed=1337)` | `splits.py:34-48` | Unchanged. It remains the single-split path. |
| `DatasetSplit(train, val, test, strategy, seed, grouping, warnings)` | `splits.py:50-87` | Unchanged. |
| `_stratified_group_split` (seeded permutation per class, majority-label strata) | `splits.py:140-196` | Reuse its per-class logic in a new `_assign_folds`. |
| `assert_no_group_leakage` | `splits.py:104-120` | Generalise it to an arbitrary list of named partitions. |

**Missing today:** k-fold. Add these to `splits.py`, torch-free, reusing the NumPy seeded RNG. scikit-learn is not installed; `StratifiedGroupKFold` would add a dependency for about 40 lines of logic.

```python
@dataclass(frozen=True)
class CVConfig:
    n_folds: int = 5; test_fraction: float = 0.2; seed: int = 42
    grouping: str = "patient"          # "patient" | "site"
    test_strategy: str = "stratified_group"   # or "predefined" (CSV split == "test")
@dataclass
class CrossValidationSplit:
    test: list[str]; folds: list[DatasetSplit]   # fold.test == [] ; fold.val == fold k
    config: CVConfig; grouping: str; warnings: list[str]
    def describe(self, ds) -> dict: ...          # per fold: slides, groups, class counts
def make_cv_split(ds: LabeledDataset, cfg: CVConfig) -> CrossValidationSplit
```

The algorithm has three steps:
1. Carve out a stratified, group-disjoint test set with the existing per-class permutation.
2. Deal the remaining groups round-robin into K folds, one class at a time, from a seeded permutation.
3. Assert, for every fold, that no group appears in both train and val and that no fold group overlaps the test groups. Assert this at the **patient** level too, even when `grouping=site`.

Record `dataset_sha256` and the fold assignment in `cv_split.json`.

**Site caveat.** Site-specific stain signatures inflate TCGA metrics; this motivates site-preserved cross-validation ([Howard et al., Nat Commun 2021](https://www.nature.com/articles/s41467-021-24698-1)). In TCGA, tissue-source-site codes are largely project-specific, so a site will tend to carry a single label. **UNVERIFIED for our 100–150-slide subset.** Site-grouped folds may therefore be hard to stratify. `make_cv_split` must report per-fold class counts, and it must warn or fail instead of producing a fold with no examples of a class.

### 2.2 `wsi_ai.training` — trainer vs. paper configuration; multi-feature bags

`TrainingConfig` (`trainer.py:36-58`): `seed=1337, epochs=50, learning_rate=2e-4, weight_decay=1e-4, early_stopping_patience=10, selection_metric="val_macro_f1", class_weighting="inverse_frequency", max_instances_train=None, device="auto", deterministic=True`.

| Paper (PAPER.md §3) | Repo today | Change |
|---|---|---|
| AdamW | AdamW, `trainer.py:114` | none |
| lr 1e-4 (best run) / 5e-4 (Table 2) | 2e-4 default | Set in config. Treat as a small grid selected on validation (P2). |
| weight decay 5e-4 | 1e-4 | config |
| ReduceLROnPlateau | **absent** | Add `lr_scheduler: "none" \| "reduce_on_plateau"`, `scheduler_factor` (default 0.5) and `scheduler_patience` (default 2); the paper gives no values for either, so that must be documented. Call `scheduler.step(val_loss)` after `evaluate_bags` (`:142`) and log `lr` in `history`. |
| Early stopping, patience 5 on val loss, restore best | Restore-best is implemented (`:156-160,174`); patience and metric are configurable (`:153-171`) | config: `selection_metric: val_loss`, `early_stopping_patience: 5` |
| dropout 0.35 | ABMIL `dropout=0.25` (`abmil.py:41`) | Set `model.dropout: 0.35`. The fusion block gets its own `fusion_dropout`. |
| `w_c = N/(K·n_c)` on the training fold | `compute_class_weights` computes exactly `counts.sum()/(present.sum()*counts)` on `train_ds.labels()` (`:86-94,112`) | None. Fix the docstring, which wrongly says "mean 1". Note that val loss also uses these weights (`:142,209-210`); record this. |
| batch 16/32 | One bag per optimizer step (`:131-138`) | Keep, because bags have variable length. Optionally add `grad_accumulation_steps`. Document it as a deviation (P5). |
| ≤100 epochs, seed 42 | 50 / 1337 | config |

**Model factory.** `train_mil()` builds `ABMIL(model_config)` directly (`:111`), and `TrainingResult.model: ABMIL` (`:63`). Add `wsi_ai.models.build_model(architecture, config_dict)` and pass `architecture` in. `evaluate_bags` (`:190-226`) works unchanged for any `ABMIL` subclass.

**Multi-feature bags** (`bag_dataset.py`):
- `FeatureSelector` (`:38-67`) is unchanged. It still describes one encoder.
- `BagRecord` (`:70-78`) becomes `BagRecord(slide_id, label_index, parts: tuple[BagPart,...], patch_count, extraction_id)`. Each `BagPart(feature_id, feature_dir, embedding_dim, feature_manifest, encoder_id)`. The concatenated dimension is `sum(dims)`.
- `resolve_bags(processed_dir, dataset, slide_ids, selectors: list[FeatureSelector])`: for each slide, group the candidate caches by `identity.extraction_id` and `identity.manifest_fingerprint`. Keep only extractions that have **one match for every selector**, then pick the newest such extraction. Keep the dimension check (`:122-124`) for each part.
- `FeatureBagDataset.__getitem__` (`:156-165`) loads each part, asserts equal row counts, draws **one** `keep` index set per bag (`:162-164`) and applies it to every part, then concatenates in selector order. Single-selector behaviour stays byte-identical.
- I/O note: each epoch re-reads every bag from HDF5 (`feature_store.py:133-137`). With NVMe, 768-d float32 data and about 10k patches, a bag is about 30 MB; 5 arms × 5 folds × about 30 epochs is feasible. **UNVERIFIED — measure.** If it is too slow, read only the sampled rows (h5py sorted fancy indexing) instead of the full bag.

### 2.3 `wsi_ai.models` — fusion front-end, contract 1.1

**Where the fusion goes:** a new module `wsi_ai/models/fusion.py` (torch), imported lazily by the factory and never by `checkpoint.py` at module level.

```python
@dataclass(frozen=True)
class FusionABMILConfig(ABMILConfig):          # in_dim == sum(branch_dims) keeps checkpoint.validate() rule :139
    branch_dims: tuple[int, ...] = (768, 768)  # order == contract.encoders order
    fusion: str = "concat_channel_attention"   # "concat" | "concat_channel_attention"
    ca_reduction: int = 16; fusion_dropout: float = 0.0
    branch_proj_dim: int | None = None         # optional per-branch "alignment MLP" (paper Fig. 1)
class ChannelAttentionFusion(nn.Module):       # per instance: x' = x ⊙ σ(W2·ReLU(W1·x))
class FusionABMIL(ABMIL):
    architecture = "fusion_abmil"              # keep attribute names: classifier, instance_encoder
    # instance_encoder = Sequential(ChannelAttentionFusion, Linear(sum,h), ReLU, Dropout)
```

Because the fusion is per instance and lives in `instance_encoder`, three things hold. `_chunked_pool` stays exact (`abmil.py:108-119`). `MILPredictor.predict` works unchanged: it needs `model.classifier` (`predictor.py:79`), as does `train_mil.py:172`. `ABMILOutput(logits, attention, bag_embedding)` is unchanged. Optionally expose the last per-instance channel gates, for attention.h5 statistics for each branch.

**Ablation arms on cached features (Table 5):**

| Arm | Architecture | Encoders |
|---|---|---|
| Baseline | `abmil` | `resnet50_trunc_imagenet` |
| CNN-only | `abmil` | `convnextv2_tiny_in22k` |
| Swin-only | `abmil` | `swin_tiny_in1k` |
| Concat | `fusion_abmil`, `fusion=concat` (≡ `abmil` with in_dim 1536) | both |
| Concat + channel attention | `fusion_abmil`, `fusion=concat_channel_attention` | both |

**Checkpoint contract** (`checkpoint.py:64-83`). Bump `CHECKPOINT_FORMAT_VERSION` to `"1.1"` and accept `("1.0","1.1")` at `:120-121`.

| Field | 1.0 | 1.1 |
|---|---|---|
| `encoder` | the single identity (`encoder_id, encoder_version, encoder_weights_sha256, preprocessing_fingerprint`) | Kept, equal to `encoders[0]`. `experiments/tests/test_experiment_scripts.py` asserts `contract["encoder"]["encoder_id"]`. |
| `encoders` | — (normalised to `[encoder]` on read) | Ordered list; each entry adds `embedding_dim` and `slice: [start, end)`. |
| `feature_composition` | — | `"concat_in_encoder_order"` |
| `architecture` | `abmil` | `abmil` \| `fusion_abmil` (`SUPPORTED_ARCHITECTURES`, `:43`) |
| `training.cv` | — | fold id, CV config, per-fold metrics, `dataset_sha256` |

The following functions change:
- `validate()` (`:141-143`) loops over `encoders`, checks that `sum(dims) == embedding_dim` and that slices are contiguous.
- `summary()` (`:149-165`) adds `encoder_ids`.
- `check_feature_compatibility` (`:194-214`) becomes `check_features_compatibility(contract, manifests: list[dict])`. It checks the same length and order, runs the per-part checks of `:197-211`, and requires **identical `source_patch_manifest.extraction_id` + `manifest_fingerprint`** across parts, plus the existing patch-signature check (`:212-213`). Keep the old name as a wrapper for one part.
- `load_checkpoint` (`:263-290`) dispatches through `build_model(contract.architecture, contract.model_config)` instead of the hard-coded `ABMIL` at `:285`.
- `ModelRegistry` (`model_registry.py:55-75`) needs no change: it relies on `read_contract` and `summary`.

Old code reading a 1.1 checkpoint lists it as `invalid` ("Unsupported format_version"). That is a safe failure mode.

### 2.4 `wsi_ai.features` — new encoder specs, dual-encoder single pass

**Encoder specs** (`encoder_specs.py:85-111`). Append the new entries **after** `resnet50_trunc_imagenet`: dict order drives `status.encoders[0]` in the UI, and `test_catalogues_without_weights_or_models` asserts `encoders[0] == DEFAULT_ENCODER_ID` (`test_analysis_api.py:98-103`). Verified values from the HF API (`/api/models/<id>?blobs=true`), with `x-linked-etag` confirmed by HEAD on the pinned revision URL:

| encoder_id (proposed) | timm model / tag | Revision | model.safetensors SHA-256 | Size | Dim | Input | Licence |
|---|---|---|---|---|---|---|---|
| `convnextv2_tiny_in22k` | `convnextv2_tiny.fcmae_ft_in22k_in1k` | `b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817` | `6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9` | 114,561,694 B | 768 | 224, `fixed_input_size: false`, bicubic | **CC-BY-NC-4.0** ([HF](https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k), [upstream README](https://github.com/facebookresearch/ConvNeXt-V2): "MIT … except ImageNet pre-trained and fine-tuned models … CC-BY-NC") |
| (alt) `convnextv2_tiny_in1k` | `convnextv2_tiny.fcmae_ft_in1k` | `508caf1bc24fd02c69d15778b994e808670dbc28` | `fdfb4edfa5abb3b4ea29ab17e6fae5c117dc6cc32ecfb1d0726a156f40a4c1a5` | 114,561,694 B | 768 | 224 | CC-BY-NC-4.0 |
| `swin_tiny_in1k` | `swin_tiny_patch4_window7_224.ms_in1k` | `4cc3a7275b50b53a7bec45f32c236ebe64227cff` | `fb01861f793143135fa0d6cd97b1631e4b33eaa3ee162bbea9e62de1c76ebac1` | 114,286,722 B | 768 | **224, `fixed_input_size: true`**, bicubic | MIT ([HF](https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in1k)) |
| (alt) `swin_tiny_in22k_ft1k` | `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` | `d80a6aa3419a7f825d780d7dfe7fbf78f4a65039` | `ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f` | 114,286,722 B | 768 | 224 | MIT |

- `weights_url = https://huggingface.co/timm/<name>/resolve/<revision>/model.safetensors`. The URL is pinned by revision and redirects (302) to the HF CDN. Whether `torch.hub.download_url_to_file` follows that redirect is **UNVERIFIED**; the ResNet URL was a direct link.
- Put the full 64-hex SHA-256 in `weights_sha256_prefix`, because `startswith` then means equality. Optionally rename the field to `weights_sha256`, but keep the old attribute name as an alias; do not add a new dataclass field that feeds the fingerprint.
- `weights_filename = "model.safetensors"`, `license` as in the table, `category = "ImageNet-pretrained dual-path branch (natural images)"`.
- Paired single-encoder alternatives: torchvision `swin_t` (`IMAGENET1K_V1`, `swin_t-704ceda3.pth`, 28.3 M, min 224) and `convnext_tiny` (ConvNeXt **V1**), verified locally. Neither is ConvNeXt**V2**.

**Preprocessing: 224 vs 256.** Phase 2 patches are 256 px at 0.5 mpp. Swin-T needs 224 px. Use one shared `PreprocessingConfig(resize_to=224, interpolation="bicubic", mean=IMAGENET_MEAN, std=IMAGENET_STD)` for both new encoders:
- Both encoders then consume the **same tensor**, so preprocessing runs once.
- The ablation stays on identical inputs.
- Heatmap geometry is unaffected, because the manifest footprint is unchanged.
- The effective scale becomes about 0.571 µm/px. Document this.
- Do not centre-crop: that would drop about 23 % of the patch and misalign the heatmap with the manifest footprint.
- `preprocess_patch` (`encoder.py:50-61`) already supports this. Do **not** add crop fields to `PreprocessingConfig` (F6).

**Builder** (`encoder.py:156-175`). Add a `timm` branch for the new ids:
1. `timm.create_model(name_without_tag, pretrained=False)`.
2. `safetensors.torch.load_file(path)` and `load_state_dict(strict=True)`.
3. `model.reset_classifier(0)`, which gives pooled 768-d pre-logits. That this includes the head LayerNorm for ConvNeXt is **UNVERIFIED — assert the shape in a spike**.
4. Wrap the result in the existing `Encoder`.

Never call `pretrained=True`. Set `HF_HUB_OFFLINE=1` in the worker environment as a belt-and-braces guard. Pin `timm` exactly in `[ml]` (latest is 1.0.30, Apache-2.0, deps torch/torchvision/pyyaml/huggingface_hub/safetensors; [PyPI](https://pypi.org/project/timm/)) and record `timm.__version__` in `extractor.software_versions()` (`extractor.py:250-269`). `encoder_version` should encode the timm major/minor, because architecture code is outside the weights hash.

**Single pass, two encoders** (`extractor.py:105-218` handles one encoder today). Add `extract_features_multi(encoders: list[Encoder], ...) -> list[ExtractionOutcome]`:
1. Compute an identity for each encoder (`build_feature_identity`, `:95-102`). Keep only the encoders whose cache misses (`find_feature_cache`, `:126-134`).
2. Group encoders by `preprocessing.fingerprint()`. Make `ManifestPatchDataset` (`patch_dataset.py:30-58`) accept `preprocessings: list[PreprocessingConfig]` and return `(tuple[tensor,...], row)`. With one config, keep the old `(tensor, row)` shape.
3. Wrap one `FeatureCacheWriter` per missed encoder (`feature_store.py:299-452`) in an `ExitStack`. For each batch, run `_encode_resilient(enc_i, …)` (`:221-247`) per encoder, then call `writer_i.write_batch`.
4. Commit each writer. Abort all writers on error; each cache is atomic on its own.

Feature identities are **unchanged**: every cache remains one encoder's frozen features, and runtime settings are excluded (ADR-19), so `FEATURE_ALGORITHM_VERSION` (`:48-50`) must **not** be bumped. VRAM for both tiny models at batch 32 with fp16 autocast: **UNVERIFIED — to be measured**. A concurrent `bench_encoders.py` run is doing this now. Throughput is expected to fall below the 467–504 patches/s measured for ResNet (about 4.5 GFLOPs per model; [ConvNeXt-V2 README](https://github.com/facebookresearch/ConvNeXt-V2)).

**Multiple caches per slide** already work: `features/<feature_id>/` is keyed per encoder (`feature_store.py:108-109`), and `list_feature_caches` returns all of them (`:237-253`). Nothing changes on disk. Storage is about `N×768×4 B` per encoder; for example, 10k patches is 30.7 MB.

**Weights CLI** (`weights.py`). `choices=sorted(ENCODER_SPECS)` (`:57`) picks up new ids automatically. `download` works as is if the redirect works. Add `--accept-license` for `CC-BY-NC` specs: print the licence and require the flag, and `status` shows the licence.

### 2.5 `wsi_ai.inference` — exact artifacts, dual-encoder changes, LLM input

**`result.json`** (`pipeline.py:156-188`). All fields are required by `InferenceResult` (`schemas/analysis.py:134-161`) unless noted:

| Field | Type / example |
|---|---|
| `inference_id` | `inf_[0-9a-f]{16}` |
| `status` | `"completed"` |
| `slide_id` | opaque id |
| `slide_version` | `size:mtime_ns:inode` |
| `extraction_id` | `ext_…` |
| `task_id`, `task_name` | from the contract `task` |
| `model_id`, `model_version`, `model_architecture`, `model_provenance` | `trained_on_labeled_data` \| `synthetic_test_fixture` |
| `encoder_id`, `encoder_version`, `encoder_category` | category is optional |
| `feature_cache_id`, `feature_cache_hit` | `feat_…`, bool |
| `class_names`, `predicted_class`, `predicted_index`, `class_probabilities` | softmax values |
| `patch_count`, `attention_available` | int, `true` |
| `device` | `ResolvedDevice.to_dict()` |
| `runtime` | `{total_seconds, mil_inference_seconds, feature_extraction}` |
| `pipeline_version` | `"1.0.0"` |
| `disclaimer` | `pipeline.py:55-58` |
| `created_at` | timestamp |

**`attention.h5`** (`pipeline.py:204-212`):

| Name | Kind | Shape / dtype |
|---|---|---|
| `attention` | dataset | `[N]` float32, softmax weights (sum 1) |
| `patch_index` | dataset | `[N]` int64 (0..N-1) |
| `x_level0`, `y_level0`, `width_level0`, `height_level0` | dataset | `[N]` int64 |
| `inference_id`, `note` | attrs | str |

There is no `patch_id` dataset; it lives in `features.h5`. Grid stride and footprint live in `patch_manifest.json` (`"stride"` and `"footprint"`, `patch_manifest.py:122-123`).

**Heatmap input.** Read `attention` plus the level-0 boxes and the manifest stride, then rasterise one cell per stride. Normalise by rank/percentile, because raw values are ≈1/N. Label the output "relative attention; association, not localisation" (P6).

**Top-k.** `argsort(-attention)[:k]` gives manifest rows. Thumbnails need a new route that reads the persisted manifest (F9).

**Dual encoder → inference changes:**
- `SlideInferenceRequest` (`:61-72`) is unchanged.
- In `run_slide_inference`, `:94-116` loops over `contract.encoders`: for each, check spec, availability, SHA-256 and fingerprint (the `:96-103` logic), then find or collect the missing caches. `:118-134` calls `extract_features_multi` for the misses. `:145-151` validates all parts with `check_features_compatibility`, then concatenates `load_embeddings()` in contract order.
- `result.json` gains `feature_cache_ids: list[str]` and `encoder_ids: list[str]`; `feature_cache_id` and `encoder_id` stay equal to part 0 so 1.0 consumers keep working. `_write_result` is unchanged, because all parts share one patch table.

**`inference_id`** (`results.py:28-31`, `sha256(f"{feature_id}|{model_id}|{sha}|{INFERENCE_PIPELINE_VERSION}")`). Add `bag_feature_key(feature_ids) = feature_ids[0] if len==1 else "+".join(feature_ids)` in `results.py`, which is torch-free. For a single encoder the id stays **identical**. The API computes the id before submission (`analysis_service.py:290-291`), so the API and the worker must call the same helper. Do not bump `INFERENCE_PIPELINE_VERSION` unless result semantics change. If it is bumped, do it once, before any report cites an `inference_id`, because a bump orphans every stored result. Recomputation is cheap: a cache hit plus about 1 ms of ABMIL.

**LLM grounded-input contract** (new, torch-free, `wsi_ai/rag/grounded_input.py`). It is built **only** from `result.json` and retrieved snippets, as the grounded-only interface of PAPER.md §5 requires:

```json
{ "schema_version": "1.0", "language": "en|vi",
  "task": {"task_id": "...", "task_name": "...", "class_names": ["LUAD","LUSC"]},
  "prediction": {"predicted_class": "LUAD", "model_score": 0.83,
                 "score_semantics": "uncalibrated model probability, not severity/stage"},
  "model": {"model_id": "...", "model_version": "...", "architecture": "fusion_abmil",
            "provenance": "trained_on_labeled_data", "encoder_ids": ["..."]},
  "inference_id": "inf_...", "question": null,
  "snippets": [{"chunk_id": "...", "source_id": "...", "title": "...", "publication_year": 2024,
                "section": "...", "guideline_context": "...", "citation": "...", "url": "...",
                "license": "...", "language": "en", "text": "...", "score": 0.71}] }
```

The following are excluded: slide filename or `display_name` (TCGA barcodes), paths, attention values and any patient metadata. Refuse generation, with a stable code, when `model_provenance != trained_on_labeled_data` or when no registered model exists. This keeps the honest-unavailable rule (ADR-24).

### 2.6 `wsi_ai.workers` — job kinds, progress, errors, GPU

- Kinds today: `feature_extraction`, `inference` (`analysis_worker.py:29-31`), dispatched in `run_job` (`:52-57`).
- Specs are JSON dicts. Feature extraction: `slide_id, slide_path, expected_slide_version, extraction_dir, encoder_id, encoder_weights_dir, processed_dir, extraction{batch_size,num_workers,device,precision}` (`analysis_service.py:237-246`). Inference adds `model_id, models_dir, allow_synthetic_models, feature_id` (`:298-310`).
- Progress uses `ThrottledProgress(stage, done, total)` at 0.5 s intervals (`:34-49`). `update_progress` also accepts `message` (`job_store.py:249-257`), but the worker never passes it.
- Error codes (`:148-176`): `encoder_unavailable`, `model_unavailable`, `incompatible_model`, `invalid_checkpoint`, `stale_patch_manifest`, `empty_patch_manifest`, `invalid_patch_manifest`, `cuda_out_of_memory`, `device_unavailable`, `invalid_precision`, `feature_cache_busy`, `feature_cache_error`, `empty_bag`, `slide_unreadable`, `file_unavailable`, `internal_error`. The dispatcher adds `interrupted`, `worker_crashed` and `worker_launch_failed` (`job_service.py:99,154,175`).
- GPU: the device is resolved per job; there is a single slot (`WSI_AI_MAX_CONCURRENT_JOBS=1`); memory is released at exit (`:200-206`).

**Adding a kind** is a five-step checklist:
1. Add a constant, in a torch-free module.
2. Add a `run_job` branch that imports lazily.
3. Add error mappings.
4. Submit from the service with a **prefixed dedup key**: `feat_…`, `inf_…`, `rep_…`, `kbi_…`.
5. Add the job type to the frontend filters (`AnalysisPanel.tsx:95-96`).

| New kind | Resource class | Dedup key | Notes |
|---|---|---|---|
| `feature_extraction` (extended) | gpu-torch | `feat_a+feat_b` (bag key) | Spec gains `encoder_ids`; still accepts legacy `encoder_id`. Result gains `feature_ids[]`. |
| `inference` (unchanged kind) | gpu-torch | `inference_id` | Spec gains `feature_ids[]`. |
| `report_generation` | llm (Ollama) | `report_id` | Torch-free. Stages `retrieval` → `generation` (done = tokens) → `safety` → `persist`. |
| `kb_index_build` (optional; a CLI may suffice) | llm/cpu | `index_id` | Global job with no slide: `slide_id NOT NULL` (`job_store.py:39`), so use a sentinel `"global"` instead of a schema migration. |

New error codes: `llm_unavailable`, `llm_model_missing`, `llm_timeout`, `index_unavailable`, `index_incompatible` (embedder mismatch), `grounding_failed`, `safety_blocked`, `compute_busy`, `synthetic_model_refused`. Guard the `finally` release block with `if "torch" in sys.modules` (F11).

### 2.7 Backend

| Plug-in point | Location | Change |
|---|---|---|
| Settings | `app/core/config.py:51-68` (AI block) | New RAG block: `rag_enabled=True`, `llm_provider="ollama"`, `ollama_base_url="http://127.0.0.1:11434"`, `llm_model="qwen2.5:7b-instruct-q4_K_M"`, `llm_model_digest` (pin, checked against `/api/tags`), `llm_num_ctx`, `llm_temperature=0.2`, `llm_seed`, `llm_timeout_s`, `llm_keep_alive`, `embedder_id`, `kb_dir=../../data/kb`, `indexes_dir=../../data/indexes`, `rag_db=../../data/rag/rag.sqlite3`, `report_languages="en,vi"`, `allow_fake_llm=False` (tests only, like `allow_synthetic_models`, `:67-68`). Also fix `.env.example:22`: `WSI_OPENSILIDE_CACHE_BYTES` is misspelled and silently ignored because of `extra="ignore"` (`:26`). |
| Lifespan | `app/main.py:31-82` | After `AnalysisService` (`:70`), construct `RagService(settings, analysis_service, job_service, provider, retriever)`. It must not connect to Ollama at startup; probe lazily for `/api/rag/status`. Close its resources in the `finally` at `:80-82`. |
| Dependency injection | `app/api/deps.py:40-41` | Add `get_rag_service`. |
| Routes | `main.py:92-96` | Add `app/api/routes/insight.py` (reports, Q&A, attention overlay, top-k) and `routes/kb.py` (sources and index status). CORS allows `GET, HEAD, OPTIONS, POST` only (`:89`); add `DELETE` only if conversations become deletable. |
| Schemas | `app/schemas/analysis.py` | Add optional `encoder_ids: list[str] = []` and `feature_cache_ids: list[str] = []` to `InferenceResult` (`:134-161`) and `ModelInfo` (`:60-72`). `FeatureExtractionRequest` (`:102-104`) gains `encoder_ids: list[str] \| None` (max 4). New `schemas/insight.py` defines `REPORT_ID_REGEX=^rep_[0-9a-f]{16}$` plus the conversation and turn ids. |
| Analysis service | `services/analysis_service.py:224-247` (features), `:270-311` (predict), `:313-332` (get_inference), `:346-361` (status) | Make the encoder paths iterate over lists. Compute inference ids with the shared helper. Add a status field `rag: {available, reason}`. `_result_fields` (`:386-387`) already drops unknown keys and so tolerates old or new results. |
| Job service | `services/job_service.py:156-164` (`_dispatch`), `:166-180` (`_launch`) | Add the compute-arbitration hook (§4.3). Before launching a gpu-torch job, ask Ollama to unload its models. |
| Errors | `app/errors.py:99-131` | Add `LlmUnavailableError` (503), `KnowledgeIndexUnavailableError` (503), `ReportNotFoundError` (404), `ComputeBusyError` (409, with `Retry-After`), `SyntheticModelRefusedError` (409). A safety refusal is **not** an HTTP error: it is a 200 response with `status: "blocked"` and a safe message. |
| No-torch test | `tests/test_analysis_api.py:178-196` | Extend it. Assert that none of `torch`, `torchvision`, `timm`, `transformers`, `sentence_transformers` or `safetensors.torch` is in `sys.modules`. Hit the new RAG endpoints with the fake provider or an unreachable Ollama. Add a sibling test in `src/ai/tests` that imports every `wsi_ai.rag.*` module in a clean subprocess. |

**Proposed endpoints** (all under `/api`, opaque ids only):

| Method + path | Behaviour |
|---|---|
| `GET /rag/status` | Provider reachable, model present and digest, embedder, active `index_id`, languages, `compute_busy`. |
| `GET /inference/{inference_id}/attention/overlay.png` | Torch-free raster (numpy + PIL, reusing the tissue overlay pattern at `routes/tissue.py:50-76`) with `X-Level0-Width/Height` headers. |
| `GET /inference/{inference_id}/top-patches?k=12` | `[{rank,row,patch_id,x_level0,y_level0,width_level0,height_level0,attention,percentile}]` |
| `GET /slides/{id}/patch-extractions/{ext}/patches/{row}.jpeg` | Reads the **persisted** manifest plus `read_patch` through `SlideManager`. Fixes F9. |
| `POST /inference/{inference_id}/reports {language}` | 200 when the report is cached; 202 with a job (`report_generation`); 409 `synthetic_model_refused`; 503 `llm_unavailable`. |
| `GET /reports/{report_id}`; `GET /reports/{report_id}/pdf` | Stored report; the PDF is rendered on demand and cached. |
| `POST /reports/{report_id}/questions {question, language, conversation_id?}` | `EventSourceResponse` streaming the events `retrieval` (citations), `token`, `safety`, `done` (`turn_id`) and `error`. |
| `GET /reports/{report_id}/conversations/{conversation_id}` | Q&A history for the UI and the PDF. |

### 2.8 Frontend

| Existing mechanism | Location | Reuse / change |
|---|---|---|
| Tissue overlay: `<img>` spanning the full level-0 extent via `viewer.addOverlay` | `WSIViewer.tsx:150-180`; URL built in `App.tsx:44-46` | Use the **same mechanism** for the heatmap PNG. Replace `viewer.clearOverlays()` (`:157`) with per-key add and remove, keyed `tissue` and `heatmap`. Add `image-rendering: pixelated` and an opacity prop. |
| Canvas overlay for ROI and patch grid, viewport-culled, `MAX_RENDER=2000` | `WSIViewer.tsx:301-356` | Reuse it for top-k patch boxes, highlighted and clickable. It is not suitable for a 10k-cell heatmap. |
| Right column: stacked Processing, Analysis and Metadata panels, 340 px, `overflow-y: auto` | `App.tsx:78-100`, `global.css:132-143` | Add an "Insight" panel (AI Insight, language toggle, follow-up box, Download Report). Put the right column behind tabs to avoid a very long scroll. |
| Analysis panel: single encoder `status.encoders[0]`; cache matched on `extraction_id + encoder_id`; job filters by `job_type` | `AnalysisPanel.tsx:83,91-96,99-102` | Derive the required encoders from the selected model's `encoder_ids`; a button extracts features for that model. Add a "Show attention heatmap" toggle and a top-k gallery to `PredictionView` (`:322-369`). Lift heatmap state into `App.tsx`, the way the tissue state is lifted (`:19-26`). |
| API client: `jsonOrThrow`, `ApiError(code, status)`, `postJson`, 1 s polling while jobs are active | `services/api.ts:36-61,392-398`; `AnalysisPanel.tsx:70-76` | Report jobs reuse the polling. Q&A uses `fetch` plus a `ReadableStream` SSE parser, because `EventSource` cannot POST a body. Mirror the new TypeScript interfaces (`InferenceResult` `:333`, `ModelInfo` `:278`). The PDF downloads from a same-origin `<a href download>`. Vite proxy `/api` (`vite.config.ts`). Whether SSE passes through that proxy unbuffered is **UNVERIFIED — test in the phase**. |
| Tests | `AnalysisPanel.test.tsx` (`vi.stubGlobal("fetch")`), `WSIViewer.test.tsx` (OSD mock without `addOverlay`/`removeOverlay`), `tests/browser/viewer.spec.ts` plus `global.setup.ts` (spawns backend with a synthetic WSI) | Extend the OSD mock with `addOverlay`, `removeOverlay` and `world.getItemAt().getContentSize`. Add an SSE-parser unit test. Add a Playwright spec using the fake LLM provider. |

UI chrome can stay in English. The report/answer language selector (`en`/`vi`) is state in `App.tsx`, and may be remembered in `localStorage`. Citations are rendered in their source language (D4).

### 2.9 `experiments/`

| Script | Today | Extension |
|---|---|---|
| `prepare_features.py` | One `--encoder-id` (`:92`), loaded once (`:130`), per-slide loop (`:134-152`) | Make `--encoder-id` repeatable (`action="append"`, default resnet). Load all encoders and call `extract_features_multi`. Report `feature_ids{encoder: id}` for each slide. Add a `--gpu-lease` guard (§4.3). |
| `train_mil.py` | Single split (`:103-109`); one `FeatureSelector` (`:126-131`); rejects mixed encoders (`:149-156`); builds contract 1.0 (`:185-212`) | Refactor `main` into an importable `run_training(cfg, split) -> dict`. `features.encoders: [{encoder_id, encoder_weights_dir}, ...]` builds a list of selectors, and the identity check applies per part. Add a `cv:` block → run directory `fold_{k}/` with `report.json` and a checkpoint, plus `cv_report.json` (mean ± sd, per-class). The final model is retrained on development data with an inner validation split for early stopping, and **the test set is evaluated once**. Add `architecture:` and `model:` for fusion. |
| New `run_ablation.py` | — | Matrix YAML (arms × folds × lr grid) → calls `run_training`. The same folds (same `cv_split.json`) are reused for every arm. |
| New `stats_compare.py` | — | Welch's t-test with Holm correction and Cohen's d, as in the paper (`scipy.stats.ttest_ind(equal_var=False)`; scipy 1.18.1 is present). Also report a **paired** test across shared folds, which fits better, plus bootstrap CIs. |
| New `eval_rag.py` | — | Retrieval (recall@k/MRR against a gold set), grounding and citation validity, safety-violation rate for EN/VI red-team prompts, latency (Ollama `eval_count`/`eval_duration`). Optional LLM judge `hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF` (installed). Output goes to `experiments/runs/rag-*/report.json`. |
| `register_model.py` | Validates and copies; never overwrites | Works for 1.1 once `load_checkpoint` uses the factory. |
| `benchmarks/benchmark_feature_extraction.py` | `DEFAULT_ENCODER_ID` only (`:35,58,106,142`) | Add `--encoder-id` (repeatable) and a dual-pass mode that reports patches/s and peak VRAM per configuration. Add a new `benchmark_llm.py` measuring tokens/s and time to first token with GPU offload vs `num_gpu:0`. |
| `configs/` | `train_abmil.yaml`, `task_template.yaml` | Add `task_tcga_nsclc.yaml` (LUAD:0, LUSC:1, `grouping: patient`, label_source = GDC metadata), `train_fusion_cv.yaml` and `ablation_table5.yaml`. |
| `tests/` | 4 tests on synthetic caches, encoder `test_tiny_cnn` | Add a synthetic two-encoder CV run, an ablation smoke test, and a stats unit test. Keep `provenance: synthetic_test_fixture`. |

### 2.10 Tests and commands (verified 2026-09-28 by collection)

| Suite | Command (AGENTS.md) | Collected | Files |
|---|---|---|---|
| Backend | `cd src/backend && .venv/bin/python -m pytest` | **88** | 12, including 13 real-SVS tests (`test_integration_real_svs` 2, `test_phase2_real_svs` 7, `test_phase3_real_svs` 4) |
| wsi_ai | `cd src/ai && ../backend/.venv/bin/python -m pytest` | **207** | 12: abmil_and_checkpoint 38, tasks_and_splits 27, patch_extraction 23, coordinate_transform 22, feature_cache 19, encoder_and_dataset 15, metrics_and_device 13, tissue 13, inference 11, worker 11, patch_manifest 9, training 6 |
| Experiments | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests` | **4** | 1 |
| Frontend unit | `cd src/frontend && npx vitest run` | **16** (counted `it(`) | api 4, SlideBrowser 4, AnalysisPanel 6, WSIViewer 2 |
| Browser | `npx playwright test` (needs `vite build`) | **1** | `tests/browser/viewer.spec.ts` |

Several tests skip when weights are missing (`requires_weights` in `test_analysis_api.py:28`, `requires_real_encoder` in the ai `conftest.py`). New encoder tests must follow that pattern with the new specs, and should use the synthetic `tiny_encoder` fixture (ai `conftest.py`) for plumbing. Real LLM tests get a `requires_ollama_model` skip marker; the default suites must use the fake provider.

---

## 3. Dependency deltas (which process sees what)

| Package | Extra / owner | Process | Why |
|---|---|---|---|
| `timm==1.0.x` (pinned), `safetensors` (via timm) | `wsi-ai[ml]` | worker, experiments | ConvNeXtV2 and Swin builders; safe weight loading |
| `qdrant-client==1.19.x` (Apache-2.0; deps grpcio, httpx[http2], numpy, portalocker, protobuf, pydantic ≥1.10.8; [PyPI](https://pypi.org/project/qdrant-client/)) | new `wsi-ai[rag]` | API, worker, experiments | Retrieval; no torch |
| `httpx` | `wsi-ai[rag]` (currently backend `[dev]` only) | API, worker | Ollama provider (streaming NDJSON) |
| `networkx` | declare in `[rag]` (today it arrives through scikit-image and torch) | API, worker | Knowledge-graph expansion |
| `jinja2` (optional) | declare if used (today it arrives only through torch) | API | Prompt templates; or use `string.Template` |
| PDF renderer (reportlab or fpdf2 — **choice for the report phase**) plus a Unicode TTF (DejaVu/Noto) for Vietnamese | `wsi-ai[rag]` | API | PDF export; pure Python |
| `fastembed` / `onnxruntime` (optional) | `[rag-onnx]` | API | Only if query embeddings are not served by Ollama; must be pre-installed and pinned, never auto-downloaded |
| `sentence-transformers` / `transformers` | **forbidden** in the API | worker only | Imports torch |

---

## 4. Where RAG/LLM code should live

### 4.1 Options evaluated against the rules

| Criterion | A. All RAG and LLM in the API process (Ollama over HTTP) | B. Worker subprocess per request (report **and** Q&A as jobs) | C. Long-lived RAG sidecar service | **D. Hybrid (recommended)** |
|---|---|---|---|---|
| API stays torch-free | ✅ (embedder must be Ollama or ONNX) | ✅ | ✅ | ✅ |
| "Heavy AI only in workers" | ⚠ LLM compute happens in Ollama, not in the API; needs an ADR | ✅ literally | ❌ adds a service | ⚠/✅: generation of the persisted report is a job; only interactive Q&A is orchestrated by the API while Ollama computes |
| No new infrastructure | ✅ | ✅ | ❌ violates "no microservices" | ✅ |
| Qdrant local lock (exclusive portalocker flock per storage path; [source](https://github.com/qdrant/qdrant-client/blob/master/qdrant_client/local/qdrant_local.py), [issue #1018](https://github.com/qdrant/qdrant-client/issues/1018)) | OK in a single process | ❌ collides with any other process holding the path | n/a | ✅ with the canonical-files + in-memory design (§4.2) |
| Q&A latency | Best: no spawn, no queue | ❌ Python spawn plus FIFO **behind 2–10 min extraction jobs** (single slot) | Good | Best for Q&A |
| Streaming | ✅ `fastapi.sse` | ❌ only coarse, polling through `job.message` | ✅ | ✅ for Q&A; the report job reports token progress |
| Serialisation with GPU jobs | Needs an in-process arbiter | ✅ free (single slot) | Needs a cross-process lock | Report job: free; Q&A: arbiter (§4.3) |
| Robust to page reload / deduplication | Needs custom code | ✅ job dedup, persisted | Custom | ✅ report job; Q&A turns persisted to SQLite |

### 4.2 Recommendation (option D)

1. **One implementation in `wsi_ai/rag/`**, torch-free, with a subprocess import test:
   - `query.py`: deterministic clinical query formulation from (task_id, class, question intent).
   - `kb/`: source allowlist loader, chunker, and index **format** — `index_manifest.json`, `vectors.h5`, `chunks.jsonl`, `kg.json`.
   - `retriever.py`: wraps `QdrantClient(":memory:")` loaded from the canonical files.
   - `kg.py`: networkx expansion.
   - `providers/`: `LLMProvider` protocol and `OllamaProvider` (httpx streaming `/api/chat`, `keep_alive`, `options.{num_ctx,num_gpu,seed,temperature}`, final `eval_count`/`eval_duration`; [Ollama API](https://github.com/ollama/ollama/blob/main/docs/api.md)), plus `FakeProvider` for tests.
   - `embedders/`: `OllamaEmbedder` (`/api/embed`) by default; `FastEmbedEmbedder` is optional.
   - `prompts/`: versioned templates for EN and VI.
   - `safety.py`: versioned EN/VI rule sets covering dosage, prescription, start/stop/change treatment, diagnosis wording, and urgent-symptom routing.
   - `citations.py`: checks snippet-to-text alignment and that the cited chunk ids are the ones retrieved.
   - `report.py`: assembles the report and renders the PDF.
2. **Canonical index = our own immutable files** under `data/indexes/<index_id>/`, published atomically. This is the same pattern as feature caches (`atomic_publish_dir`, `patch_manifest.py:149-157`).
   - `index_id = "kbi_" + sha256(corpus_sha256 | chunker_version | embedder_id | embedder_digest | kg_version)[:16]`.
   - Every process that retrieves (the API, the report job, `eval_rag.py`) loads it into `QdrantClient(":memory:")`, taking about 20 MB for 5k chunks × 1024 d.
   - Consequences: no cross-process `.lock` contention, and **no unpickling of Qdrant storage**. The local persistence layer stores points with `pickle` ([persistence.py](https://github.com/qdrant/qdrant-client/blob/master/qdrant_client/local/persistence.py)), so a persistent local folder must never come from an untrusted source.
   - Local mode warns above 20,000 points (`LARGE_DATA_THRESHOLD`, same source). The curated corpus should stay well below that. The in-memory load time is **UNVERIFIED — measure**.
   - Activation is explicit: `python -m wsi_ai.rag.index activate <index_id>` writes `data/indexes/active.json`. `RagService` reloads when that file changes.
   - The index manifest pins the embedder id and digest. The query-time embedder must match, otherwise the error is `index_incompatible`. This is the same discipline as encoder SHA-256 for features.
3. **Index build**: a CLI (`python -m wsi_ai.rag.build_index --sources kb/sources.yaml --out data/indexes`), run on demand by the developer, like the weights CLI and `register_model.py`. A `kb_index_build` job kind is optional.
4. **Initial "AI Insight" report**: job kind `report_generation`.
   - The result is `data/processed/<slide_id>/reports/<report_id>/report.json`. The PDF is cached next to it.
   - `report_id = "rep_" + sha256(inference_id | index_id | language | template_ver | safety_ver | provider | model | model_digest | gen_params)[:16]`.
   - Temperature is low and the seed is fixed, so the report is deterministic and can be deduplicated.
5. **Follow-up Q&A**: `RagService` in the API process streams SSE, retrieving in memory and generating through Ollama. Turns are persisted in `data/rag/rag.sqlite3`, a separate file, so the `jobs` schema is untouched:

```sql
CREATE TABLE conversations (conversation_id TEXT PRIMARY KEY, report_id TEXT NOT NULL,
  inference_id TEXT NOT NULL, slide_id TEXT NOT NULL, language TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE qa_turns (turn_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, turn_index INTEGER NOT NULL,
  question TEXT NOT NULL, language TEXT NOT NULL, status TEXT NOT NULL,          -- completed|blocked|failed
  answer_json TEXT, citations_json TEXT, retrieval_json TEXT, safety_json TEXT,
  llm_model TEXT, llm_digest TEXT, index_id TEXT, template_version TEXT,
  ttft_ms INTEGER, total_ms INTEGER, tokens_in INTEGER, tokens_out INTEGER, created_at TEXT NOT NULL,
  UNIQUE (conversation_id, turn_index));
CREATE TABLE safety_events (event_id TEXT PRIMARY KEY, turn_id TEXT, report_id TEXT, rule_id TEXT,
  rule_version TEXT, language TEXT, action TEXT, created_at TEXT NOT NULL);
```

   Use the same connection discipline as `JobStore`: a short-lived connection per call, WAL, and `busy_timeout` (`job_store.py:142-162`).
6. **Fallback if the user rejects the ADR for D:** run Q&A as a job too (option B), with partial text written through `update_progress(message=…)`. The UX degrades to polling and queueing behind GPU jobs. Record the decision as ADR-25 either way.

### 4.3 Compute arbitration (VRAM and RAM)

Measured facts:
- About 3.5 GiB of VRAM is free when the desktop is idle.
- Qwen2.5-7B Q4_K_M is 4.7 GB, which means partial CPU offload that holds several GB of RAM (**UNVERIFIED how much**).
- Only about 4 GiB of RAM is available.
- The Phase 3 worker peak RSS was 1.56 GB.

The LLM and a torch encoder job must never overlap. The arbitration works as follows:

- **Cross-process `GpuLease`** in a new `wsi_ai/runtime/gpu_lease.py`, torch-free. It reuses `_FileLock` (`feature_store.py:259-296`) on `data/jobs/gpu.lock`; flock is kernel-released on process death and already works on this ntfs3 volume. It is acquired by:
  - gpu-torch worker jobs,
  - `prepare_features.py` and `train_mil.py` (experiments bypass the dispatcher),
  - LLM activity: the report job, and a Q&A stream in the API, which holds the lease for the whole stream.
- **Before a gpu-torch job**, the dispatcher or worker unloads Ollama models: `GET /api/ps`, then `POST /api/generate {"model": m, "keep_alive": 0}` for each loaded model (documented unload; [Ollama API](https://github.com/ollama/ollama/blob/main/docs/api.md)). Otherwise the default 5-minute `keep_alive` keeps VRAM and RAM pinned.
- **While a torch job holds the lease**, a Q&A request returns 409 `compute_busy` with the running job's progress. Degrading to `options.num_gpu: 0` (CPU) is optional; its RAM risk is **UNVERIFIED**.
- Throughput and latency on this machine are **UNVERIFIED**: measure with `benchmark_llm.py`.

---

## 5. Backward-compatibility risks

| Artifact | Risk | Are existing caches and results still valid? | Mitigation |
|---|---|---|---|
| `PreprocessingConfig` fields (`encoder_specs.py:37-57`) | A new field changes `preprocessing_fingerprint` for **every** encoder, so feature ids change and every checkpoint's `encoder.preprocessing_fingerprint` stops matching. | ❌ if a field is added; ✅ if only new spec *values* are added | Add no fields. If one is unavoidable, serialise only non-default fields and pin a test on `527fffca099d25b1`. |
| `FeatureCacheIdentity` (`feature_store.py:66-105`) | A new field changes the `feature_id` formula. `open_feature_cache` rejects old caches (hash mismatch, `:193-194`), while `list_feature_caches` still lists them (`:237-253`), which leaves the UI inconsistent. | ❌ if changed | Keep it unchanged. Multi-encoder identity is a *bag key* (ordered feature ids), not a cache identity. |
| `FEATURE_ALGORITHM_VERSION` (`:49`) | A bump makes every cache fail `FeatureSelector` (`bag_dataset.py:55-58`) and `check_feature_compatibility` (`checkpoint.py:203-206`). | ❌ if bumped | Do not bump it for dual-pass extraction; the algorithm per encoder is unchanged. |
| The existing CMU-1 cache `feat_4f087f39734f8c14` (identity inspected) | None if the three rules above hold | ✅ | Add a regression test: recompute the identity from the manifest and assert the same id. |
| `inference_id` (`results.py:28-31`) | A new formula or a pipeline-version bump orphans stored results and any report that cites them. | ✅ for single-encoder models with `bag_feature_key` | Bump at most once, before reports exist. |
| Checkpoint `format_version` (`checkpoint.py:39,120`) | Old code rejects 1.1 and lists it as `invalid`. New code must read 1.0. | ✅ 1.0 is read through normalisation | Add tests loading a 1.0 fixture and a 1.1 fixture, plus the synthetic-provenance gate for both. |
| `result.json` / `InferenceResult` | New required fields would break old results. | ✅ if new fields are optional with defaults | `_result_fields` already filters keys (`analysis_service.py:386-387`). |
| `jobs` table (`job_store.py:35-59`) | `CREATE TABLE IF NOT EXISTS` never adds columns, and `slide_id NOT NULL`. | ✅ if no columns are added | Use a new `rag.sqlite3`; use the sentinel `slide_id="global"` for global jobs. |
| `feature_extraction` job spec | New `encoder_ids` | ✅ if the legacy `encoder_id` is still accepted | Workers read `encoder_ids or [encoder_id]`. |
| Encoder ordering / API default | A new spec inserted first changes `encoders[0]` in the UI, and a test asserts the order. | — | Append new specs; keep `DEFAULT_ENCODER_ID`. |
| Phase 2 manifests (`MANIFEST_FORMAT_VERSION="1.1"`) | None required | ✅ | Do not touch. TCGA preparation reuses `prepare_features.prepare_manifest`. |
| Multi-part bag assembly | Parts drawn from different extractions give silently misaligned rows. | — | Group parts by extraction and fingerprint; assert equal `patch_count` and `patch_index`. |
| `.gitignore` coverage | `data/kb`, `data/indexes`, `data/rag` and `data/processed/*/reports` would partly leak: only `processed/` is covered. | — | Change it to `data/*` + `!data/raw/README.txt`, or list the new directories. Keep reviewed corpus metadata (`kb/sources.yaml`) in git. |
| Torch import on the error or exit path | RAG jobs load torch needlessly (F11). | — | Add the `sys.modules` guard, and move `EncoderUnavailableError` to a torch-free module. |

---

## 6. Unverified or open items

- VRAM and throughput for ConvNeXtV2-T + Swin-T dual pass on the RTX 3050 (a concurrent benchmark is running).
- Whether `timm` `reset_classifier(0)` output semantics and dimensions (768/768) hold for both models.
- Whether `torch.hub.download_url_to_file` follows HF 302 redirects.
- Ollama Qwen2.5-7B tokens/s, time to first token and RAM footprint with partial offload on this laptop.
- Whether the Vite dev and preview proxies stream SSE unbuffered.
- Qdrant `:memory:` load time for the final corpus size.
- How strongly TCGA tissue-source-site codes are confounded with project in the selected subset.
- Whether a PDF engine renders Vietnamese diacritics correctly (the font is to be chosen).
- Whether the user accepts ADR-25 (Q&A orchestrated in the API, with compute in Ollama) or requires option B.

---

## 7. Recommendations for the roadmap

The phase names are suggestions; map them onto the milestone's phase numbering. Every phase keeps the torch-free API test green and the existing test counts non-decreasing, and reports honesty levels.

1. **Phase "Contracts & CV foundation"** (torch-light, SYNTHETIC-TESTED)
   - `CVConfig`/`make_cv_split` with patient and site grouping, and leakage assertions for each fold.
   - A `site_id` column and `GroupingStrategy.SITE`.
   - `TaskConfig.to_dict` emits `extra`.
   - `TrainingConfig`: ReduceLROnPlateau and paper-default config files.
   - A model factory, multi-part `BagRecord` and `resolve_bags` grouped by extraction.
   - Checkpoint contract 1.1 (with 1.0 read compatibility) and `check_features_compatibility`.
   - Regression tests pinning the current fingerprint and feature id.
   - Fix `.gitignore` and `.env.example`.
2. **Phase "Dual encoders"** (IMPLEMENTED → REAL-VERIFIED on CMU-1)
   - Append the `convnextv2_tiny_in22k` and `swin_tiny_in1k` specs with the pinned revisions, full SHA-256 values and licences from §2.4.
   - timm builder with safetensors; `HF_HUB_OFFLINE=1`; add `timm` to `[ml]`.
   - `--accept-license` in the weights CLI.
   - A shared 224 bicubic preprocessing config.
   - `extract_features_multi` plus a multi-preprocessing `ManifestPatchDataset`.
   - Repeatable `--encoder-id` in `prepare_features.py` and in the benchmark.
   - Measure patches/s and peak VRAM.
   - Report the CC-BY-NC terms in docs and in the UI encoder badge.
3. **Phase "TCGA-NSCLC dataset"** (BLOCKED until the user downloads)
   - A GDC metadata → labels CSV builder (patient = `cases.submitter_id`, label = project, `site_id` from metadata, never from filenames), with query and response SHA-256 recorded in `label_provenance`.
   - `task_tcga_nsclc.yaml`.
   - Batch Phase 2 plus triple-encoder feature preparation, under the GPU lease.
4. **Phase "Fusion model & ablation"** (TRAINED-ON-REAL when data exists)
   - `FusionABMIL` with channel attention inside `instance_encoder`.
   - `run_training` refactor, the `cv:` block, `run_ablation.py` (Table 5 arms plus the ResNet baseline, on the same folds), `stats_compare.py` (Welch+Holm, Cohen's d, paired test, bootstrap CIs).
   - The final model is retrained on development data, the held-out test is evaluated **once**, and the model is registered.
   - Pipeline, API and worker handle multi-encoder inference (`bag_feature_key`, `feature_ids` in spec and result, `encoder_ids` in `ModelInfo`). `AnalysisPanel` selects encoders from the model.
5. **Phase "Attention visualisation"** (torch-free API)
   - `overlay.png` (rank-normalised, one cell per stride), `top-patches`, and a persisted-manifest patch JPEG route (fixes F9).
   - WSIViewer keyed overlays (replace `clearOverlays`), a heatmap toggle and opacity, a top-k gallery, and the "association, not localisation" caveat.
6. **Phase "Knowledge base & index"**
   - `kb/sources.yaml` allowlist (in git) and the corpus under `data/kb` (ignored).
   - Chunker with the normalised payload schema from PAPER.md §5; our own KG spec (`kg.json`).
   - The embedder via Ollama by default, with the digest pinned.
   - `build_index`/`activate` CLI producing immutable `data/indexes/<index_id>/`.
   - In-memory Qdrant loader.
   - Metadata validation before indexing.
7. **Phase "Grounded LLM service"**
   - `wsi_ai.rag` provider interface, `OllamaProvider`/`FakeProvider`, grounded-input builder (§2.5) with synthetic and unavailable-model refusal.
   - Versioned EN/VI prompts, EN/VI safety filters, and the citation/provenance validator.
   - `report_generation` job and `report_id`.
   - `RagService` SSE Q&A and `rag.sqlite3`.
   - `GpuLease` plus Ollama unload before torch jobs.
   - New error codes and settings; the extended no-torch test; ADR-25.
8. **Phase "Insight UI & PDF report"**
   - Right-column tabs; an Insight panel with language toggle, streaming follow-up box, citations list and disclaimers.
   - "AI Screening Support Report" PDF (heatmap thumbnail, what typically happens next, Q&A pairs, safety statement) with a Unicode font.
   - vitest SSE-parser tests and a Playwright flow using the fake provider.
9. **Phase "Evaluation & hardening"**
   - `eval_rag.py`: retrieval, grounding, citations, EN/VI red-team safety, latency; optional Selene judge.
   - LLM and extraction benchmarks; calibration of the classifier score (ECE on CV folds) before it is shown as "model score".
   - Update `docs/ARCHITECTURE.md`, `DECISIONS.md` (ADR-25..), `TODO.md` and `AGENTS.md` test counts.
