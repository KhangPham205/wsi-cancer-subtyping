# Research — Vision: adapting AGDPF-Net to WSI (user decision D1)

> Date: 2026-09-28 · Area: VISION · Status: planning research only. No repo code changed, nothing
> installed, no weights or datasets downloaded.
> Inputs read: `.planning/research/PAPER.md`, `.planning/research/EVALUATION.md` (the V0–V5 IDs
> are reused here), `src/ai/wsi_ai/features/{encoder_specs,encoder,weights,extractor,feature_store,patch_dataset}.py`,
> `models/{abmil,checkpoint}.py`, `training/{trainer,bag_dataset}.py`, `inference/pipeline.py`,
> `docs/phase3-report.md`, `docs/DECISIONS.md` (ADR-17…24), and the paper PDF (§3.3–3.7, Table 5).
> Legend: **MEASURED** = run on this machine today · **VERIFIED** = checked against a primary
> source (URL given) · **UNVERIFIED** = estimate or claim I could not check.

---

## 0. Decision summary

| # | Topic | Recommendation |
|---|-------|----------------|
| 1 | CNN branch | timm `convnextv2_tiny.fcmae_ft_in22k_in1k`: 768-d, 27.9 M backbone params, **CC-BY-NC-4.0** weights. Registry ID `convnextv2_tiny_in22k_imagenet` |
| 2 | Transformer branch | timm `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k`: 768-d, 27.5 M backbone params, **MIT**. Registry ID `swin_tiny_in22k_imagenet`. Both branches then use IN-22k-stage weights, so the CNN-vs-Swin ablation is not confounded by pretraining data |
| 3 | Library | Add **timm** (`timm>=1.0.30,<1.1`) to the `[ml]` extra only. torchvision 0.29 has no ConvNeXtV2 (verified in the installed source). Import timm lazily inside worker code |
| 4 | Weights | Pinned HF URL `…/resolve/<commit>/model.safetensors`, full SHA-256 in `EncoderSpec`, installed with the existing `weights download` CLI plus an `--accept-license` flag for NC licences. Load offline with `pretrained_cfg_overlay={"file": path}` |
| 5 | Preprocessing | Keep the Phase 2 manifest (256 px @ 0.5 mpp). Resize to **224** (bicubic, antialias) **on the GPU** for both new encoders, so the full field of view is kept (effective 0.571 mpp). resnet50 keeps 256 native. The resnet preprocessing fingerprint `527fffca099d25b1` must not change |
| 6 | Pooling | GAP per patch for both branches (768 + 768). Reject the paper's flattened Swin map (37,632-d → 113 GB fp16 for 150 slides × 10 k patches). Swin 2×2 pooling (3,072-d) is an optional extra row |
| 7 | Fusion (primary V4) | Per branch: LN → Linear 768→256 → GELU → Dropout 0.35. Then concat (512) → SE channel attention (r = 16, sigmoid) → existing gated ABMIL (hidden 256, attention 128, dropout 0.35) → linear classifier. **≈ 628 k params** |
| 8 | Contract | New architecture `dual_path_abmil`, checkpoint `format_version` 1.1 with an ordered `encoders[]` list (role, ID, version, weights SHA, preprocessing fingerprint, dim) plus `fusion` config. Every branch cache must come from the same `extraction_id` and manifest fingerprint |
| 9 | Extraction | One multi-encoder pass: read each patch **once** and run resnet50 + ConvNeXtV2 + Swin on the same batch, one cache per encoder. MEASURED GPU-only: dual 140–154 patches/s, triple 117 patches/s, peak VRAM ≤ 1.25 GiB at batch 64 |
| 10 | Training | AdamW; lr grid {1e-4, 5e-4}; wd 5e-4; ReduceLROnPlateau(factor 0.5, patience 2); early stop patience 5 on val loss; ≤ 100 epochs; w_c = N/(K·n_c) (already what `compute_class_weights` does); one bag per step, no accumulation by default |

---

## 1. What the paper actually specifies (and where it is ambiguous)

Source: paper §3.3–3.7 and Table 2 (local PDF, extracted with `pdftotext`).

| Element | Paper text | Ambiguity / our reading |
|---|---|---|
| ConvNeXtV2 | "ImageNet pre-trained ConvNeXtV2 encoder as a **fixed feature extractor**" → GAP → optional "MLP" alignment | Size and tag not stated. The comparison baselines are "ConvNeXt-Tiny" and "Swin", so the Tiny variants are the likely match (**UNVERIFIED**) |
| Swin | stem → stride 4 → "Stage 1, 2, 3" → "Final Feature Map" → **flattened** | After Stage 3 of Swin-T at 224 px the map is 14×14×384 = 75,264-d. After Stage 4 it is 7×7×768 = 37,632-d. Frozen or trained is not stated. D1 fixes it as frozen |
| MLP | Only on the **ConvNeXtV2** branch ("lightweight projection or alignment step") | We align **both** branches symmetrically (deviation, §5.1) |
| Channel attention | "attention weights through fully connected layers … reweight the concatenated feature channels", then "Feature Fusion" → FC → softmax | Reduction ratio, activation and gate function are not given. We use SE-style FC–ReLU–FC–sigmoid |
| Input | 224×224, ImageNet normalisation | For WSI patches, see §3 |
| Regularisation | Dropout 0.35, weight decay 5e-4, early stop patience 5 on val loss | Dropout placement is not given |
| Table 5 | CNN 96.85 / Swin 97.42 / concat 97.88 / concat + CA 98.67 (accuracy %) | Gaps of 0.5–1.4 pp on CT images. At our n they cannot be detected (EVALUATION.md §3.8) |

---

## 2. (a) Encoders and weights

### 2.1 Candidates (all VERIFIED via the HF API / model cards on 2026-09-28)

Licence, file size, SHA-256 and commit come from `https://huggingface.co/api/models/timm/<name>?blobs=true`. The HEAD response `x-linked-etag` of the pinned resolve URL equals the LFS SHA-256.

| timm name | Licence | Params (card, incl. 1000-cls head) | GMACs @224 | Out dim | Native input | IN-1k top-1 @224 | `model.safetensors` bytes | SHA-256 | HF commit |
|---|---|---|---|---|---|---|---|---|---|
| `convnextv2_tiny.fcmae_ft_in22k_in1k` ★ | cc-by-nc-4.0 | 28.6 M | 4.5 | 768 | 224 train / 288 test (fully conv) | 83.90 | 114,561,694 | `6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9` | `b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817` |
| `convnextv2_tiny.fcmae_ft_in1k` | cc-by-nc-4.0 | 28.6 M | 4.5 | 768 | 224 / 288 | 82.95 | 114,561,694 | `fdfb4edfa5abb3b4ea29ab17e6fae5c117dc6cc32ecfb1d0726a156f40a4c1a5` | `508caf1bc24fd02c69d15778b994e808670dbc28` |
| `convnextv2_nano.fcmae_ft_in22k_in1k` (fallback) | cc-by-nc-4.0 | 15.6 M | 2.5 | **640** | 224 / 288 | 82.04 | 62,511,014 | `cfe56a92303c90a6154fc4dedee2ff8d38a137672dd4316931402999f2110314` | `aacb23b94d2adf0b206df6c8a75798b672183d6d` |
| `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` ★ | mit | 28.3 M | 4.5 | 768 | **224 fixed** (`fixed_input_size: true`) | 80.97 | 114,286,722 | `ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f` | `d80a6aa3419a7f825d780d7dfe7fbf78f4a65039` |
| `swin_tiny_patch4_window7_224.ms_in1k` (timm default tag) | mit | 28.3 M | 4.5 | 768 | 224 fixed | 81.39 | 114,286,722 | `fb01861f793143135fa0d6cd97b1631e4b33eaa3ee162bbea9e62de1c76ebac1` | `4cc3a7275b50b53a7bec45f32c236ebe64227cff` |
| `swinv2_tiny_window8_256.ms_in1k` (alt: native 256) | mit | 28.3 M | 6.0 | 768 | 256 fixed | 81.82 @256 | 114,918,618 | `c47f52b4556ff4436aa9502f5efbc93aac77fdab42d9d70dd845931757ff5d65` | `9fc48f948b7a735e67e0a06a9fd5a57d9f5b26e2` |
| torchvision `swin_t` IMAGENET1K_V1 (alt, no timm) | same terms as the existing resnet50 spec | 28.29 M | 4.49 | 768 | 224 (torchvision pads windows for other sizes) | 81.47 | 113,445,839 (`swin_t-704ceda3.pth`) | prefix `704ceda3` | download.pytorch.org |

Sources and notes:
- **Licence of ConvNeXt V2 weights: CC-BY-NC (VERIFIED).** The official repo says "This project is released under the MIT license except ImageNet pre-trained and fine-tuned models which are licensed under a CC-BY-NC" ([facebookresearch/ConvNeXt-V2](https://github.com/facebookresearch/ConvNeXt-V2)). timm's `pretrained_cfg.license = "cc-by-nc-4.0"` ([model card](https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k)).
- Swin weights: MIT ([timm card](https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k), [microsoft/Swin-Transformer](https://github.com/microsoft/Swin-Transformer)).
- Top-1 values come from timm [`results-imagenet.csv`](https://github.com/huggingface/pytorch-image-models/blob/main/results/results-imagenet.csv).
- Backbone-only parameter counts (**MEASURED**, head removed): ConvNeXtV2-T 27.87 M, ConvNeXtV2-N 14.98 M, Swin-T 27.52 M, resnet50_trunc 8.54 M.
- All pretrained configs use ImageNet mean/std, bicubic interpolation and a 7×7 final pool (224 input).
- Consequence of CC-BY-NC: any checkpoint trained on these features is for non-commercial use only (a course or research project is fine). `EncoderSpec.license` must say so, the `/api/encoders` payload and the PDF report footer must show it, and the weights must never be committed. They live under `data/models/encoders/`, which is git-ignored.

### 2.2 Choice and rationale

- **ConvNeXtV2-Tiny with IN-22k fine-tuning, plus Swin-Tiny IN-22k→1k.**
  - Tiny is the paper-plausible size.
  - The two branches are the same scale (≈28 M params, 4.5 GMACs, 768-d each), so the fusion is symmetric.
  - Both went through ImageNet-22k supervision, so V1-vs-V2 compares architectures, not pretraining data.
  - timm's *default* tags (what a bare `timm.create_model("convnextv2_tiny", pretrained=True)` gives) are `fcmae_ft_in22k_in1k` and `ms_in1k`. This is the most likely configuration the paper used (**UNVERIFIED**). Switching Swin to `ms_in1k` is a one-line spec change with identical dims.
  - That IN-22k features transfer better to H&E is **UNVERIFIED**. The matched pair is chosen for a clean ablation, not because it has a proven advantage.
- **Fallback:** `convnextv2_nano.fcmae_ft_in22k_in1k` (640-d, measured 1.6× faster than Tiny) if extraction time becomes the bottleneck.
- **Not chosen:** SwinV2-T/8 @256 would avoid the resize but is 1.6× slower than Swin-T (MEASURED 229 vs 367 patches/s) and is not the paper's Swin (V1).

### 2.3 timm vs torchvision-only

- **VERIFIED in the installed torchvision 0.29:**
  - `torchvision/models/convnext.py` defines only `convnext_tiny/small/base/large` (V1). There is no GRN block and no V2.
  - `swin_t` / `swin_v2_t` are available.
- ConvNeXtV2 therefore needs one of these:
  1. **timm** (recommended);
  2. HF `transformers` (`ConvNextV2Model`): a much heavier dependency, not recommended;
  3. vendoring about 80 lines of the MIT-licensed ConvNeXtV2 code and remapping keys. This needs a parity test against a reference implementation, which in practice needs timm anyway.
- Once timm is present, use it for **both** branches: one loading path, one feature-extraction API (`forward_features` / `forward_head(pre_logits=True)`) and one config source.
- timm 1.0.30 (released 2026-09-22) is Apache-2.0. `requires_dist = [torch, torchvision, pyyaml, huggingface_hub, safetensors]`. Current versions: huggingface_hub 2.0.0, safetensors 0.8.0 ([PyPI](https://pypi.org/pypi/timm/json)). Compatibility with torch 2.14 is **UNVERIFIED** until installed; the first implementation task runs the smoke test.
- Placement: add `timm>=1.0.30,<1.1` to `src/ai/pyproject.toml` `[ml]`. It must **never** be in core dependencies.
  - timm imports torch, so the existing "API never imports torch" test (ADR-17) also guards timm.
  - `encoder_specs.py` stays torch- and timm-free (metadata only).
- Record `timm.__version__` in `extractor.software_versions()` and in every feature manifest. The weights SHA pins the parameters but not the timm code, so add a numeric parity test (§2.5).

### 2.4 `EncoderSpec` additions (torch-free, `encoder_specs.py`)

```python
library: str = "torchvision"            # "torchvision" | "timm"
library_model_name: str | None = None   # "convnextv2_tiny.fcmae_ft_in22k_in1k" (never "hf-hub:..." prefix)
weights_revision: str | None = None     # HF commit sha pinned in the URL
weights_sha256: str | None = None       # FULL sha256; passed as hash_prefix to download_url_to_file
weights_size_bytes: int | None = None
license_requires_acceptance: bool = False   # True for cc-by-nc-*, cc-by-nc-nd-*, "other"
input_size: int | None = None           # 224 for the new encoders; None = Phase 2 patch size
pooling: str = "gap"                    # "gap" | "gap_prelogits" (ConvNeXt head.norm) | "avg_2x2"
```

Registry entries (`encoder_version="1.0.0"`, `pretraining_domain="natural_images"`, `category="ImageNet-pretrained engineering baseline"`):

| encoder_id | weights_filename | weights_url | embedding_dim | license |
|---|---|---|---|---|
| `convnextv2_tiny_in22k_imagenet` | `model.safetensors` | `https://huggingface.co/timm/convnextv2_tiny.fcmae_ft_in22k_in1k/resolve/b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817/model.safetensors` | 768 | CC-BY-NC-4.0 (Meta ConvNeXt-V2 weights) |
| `swin_tiny_in22k_imagenet` | `model.safetensors` | `https://huggingface.co/timm/swin_tiny_patch4_window7_224.ms_in22k_ft_in1k/resolve/d80a6aa3419a7f825d780d7dfe7fbf78f4a65039/model.safetensors` | 768 | MIT (Microsoft Swin weights via timm) |
| (opt.) `swin_tiny_in22k_imagenet_avg2x2` | same file as above | same | 3072 | MIT |
| (fallback) `convnextv2_nano_in22k_imagenet` | `model.safetensors` | `…/timm/convnextv2_nano.fcmae_ft_in22k_in1k/resolve/aacb23b94d2adf0b206df6c8a75798b672183d6d/model.safetensors` | 640 | CC-BY-NC-4.0 |

- `encoder_weights_path()` already namespaces by `encoder_id`, so two `model.safetensors` files do not collide.
- The avg2x2 spec can reference the same weights file. Either add a `weights_dir_alias` field or install it twice; 114 MB is cheap.

### 2.5 Explicit install and offline loading

- **Install:**
  - `python -m wsi_ai.features.weights download --encoder convnextv2_tiny_in22k_imagenet --dest data/models/encoders --accept-license cc-by-nc-4.0`
  - This is the existing `torch.hub.download_url_to_file(url, dst, hash_prefix=<full sha256>)`. Torch compares `digest[:len(hash_prefix)]`, so a full hash works.
  - HEAD of both pinned URLs returns `302` to the HF Xet CDN with the expected `x-linked-size` / `x-linked-etag` (VERIFIED). That `urllib` follows this redirect chain end to end is **UNVERIFIED**. Nothing was downloaded.
  - Without `--accept-license` for an NC licence, the CLI exits with the licence text and URL. This is "reported, never bypassed", even though the file is not gated.
- **Loader** (`encoder.py`; worker only). Verified against timm v1.0.30 `_builder.py`:
  - `_resolve_pretrained_source` gives a `file` override priority over the HF hub unless the name uses the `hf-hub:` prefix.
  - `load_pretrained` keeps `strict=True` when `num_classes` equals the pretrained head (1000).
  - The Swin `checkpoint_filter_fn` drops `relative_position_index` / `attn_mask` buffers.
  - `.safetensors` is read with safetensors (no pickle).

```python
def build_timm_backbone(spec, path):
    import os; os.environ.setdefault("HF_HUB_OFFLINE", "1")   # belt and braces
    import timm                                                 # never imported by the API process
    m = timm.create_model(spec.library_model_name, pretrained=True,
                          pretrained_cfg_overlay={"file": str(path)})  # strict load incl. 1000-cls head
    m.reset_classifier(0)          # drop head.fc only; ConvNeXt keeps head.norm (pre-logits LN)
    return m.eval()
# ConvNeXtV2: f = m.forward_head(m.forward_features(x), pre_logits=True)   -> [B, 768] (GAP + LayerNorm)
# Swin:       y = m.forward_features(x)  (NHWC [B,7,7,768], final LN applied); f = y.mean((1, 2)) -> [B, 768]
# Swin 2x2:   f = flatten(adaptive_avg_pool2d(y.permute(0,3,1,2), 2))                    -> [B, 3072]
```

- **Tests to add (skip with a reason when weights are absent):**
  1. Loading succeeds with `socket.socket` monkeypatched to raise (no network).
  2. Output dim and shape.
  3. A golden embedding checksum on a fixed synthetic 224 input, fp32 CPU, tolerance 1e-4. This catches timm code drift.
  4. fp16-autocast vs fp32 cosine ≥ 0.999 on ≥ 256 real CMU-1 patches (ADR-19 practice). Fall back to bf16 if not (Ampere supports it). **UNVERIFIED** until measured.
  5. A wrong-SHA file is refused.

---

## 3. (b) Patch preprocessing

Phase 2 patches are 256×256 at 0.5 mpp. For 40× TCGA slides they are read from level 0 as 512² regions and resized with LANCZOS (`patch_extraction.read_patch`).

| Option | Field of view | Resolution | Patch grid | Verdict |
|---|---|---|---|---|
| **A. Resize 256→224 (bicubic, antialias)** | 100 % kept | 0.571 mpp effective | same Phase 2 manifest for all encoders | **Recommended** |
| B. Centre-crop 224 | **loses 23.4 %** of every patch (1 − (224/256)²); with a non-overlapping grid that tissue is never seen | 0.5 mpp | same manifest | Rejected. ImageNet-style crops assume a centred object; patches have none |
| C. New Phase 2 manifest at 224 px @ 0.5 mpp | 100 % | 0.5 mpp | a different grid, ≈1.31× more patches (+31 % extraction time); resnet would need a second manifest, so heatmaps are not comparable across rows | Rejected for the ablation. Possible later as a separate study |
| D. Feed 256 directly | 100 % | 0.5 mpp | same | ConvNeXtV2 is fully convolutional, but 256 costs +31 % FLOPs (MEASURED 204 vs 256 patches/s). timm Swin-V1 is `fixed_input_size`; changing window/img size changes the pretrained function; torchvision `swin_t` zero-pads windows (distribution shift). Rejected |
| E. SwinV2-T/8 @256 | 100 % | 0.5 mpp | same | Not the paper's Swin; 1.6× slower. Keep as an alternative only |

Implementation decisions:
- **Both new encoders see the same 224 image**, which mirrors the paper, where both branches get one 224 input. The resnet50 baseline keeps 256 native, so its existing caches remain valid. This is a documented confound between V0 and V1–V4, not within V1–V4.
- **Read once, preprocess per encoder on the GPU:**
  - `ManifestPatchDataset` gains a raw mode returning `uint8 [3,256,256]` (the exact Phase 2 pixels).
  - Each encoder then applies `x.float()/255 → F.interpolate(size=224, mode="bicubic", antialias=True, align_corners=False) → (x-mean)/std` on the device.
  - The GPU transfer is 12.6 MB per batch of 64 uint8. MEASURED: the resize is included in the throughput numbers of §7.
- **Fingerprint:**
  - Add `antialias: bool | None = None` and `resize_backend: str | None = None` (`"torch"` | `"pil"`) to `PreprocessingConfig`.
  - Only **non-None** fields go into `to_dict()`. Then the resnet fingerprint stays `527fffca099d25b1` (MEASURED today from `ENCODER_SPECS`) and the existing `feat_*` caches stay valid. Add a regression test pinning that value.
  - New encoders: `resize_to=224, interpolation="bicubic", antialias=True, resize_backend="torch"`, ImageNet mean/std, `divide_by_255`.
  - PIL-bicubic vs torch-bicubic produce slightly different pixels. The backend therefore *is* identity, while the device (CPU/GPU rounding) is runtime metadata only (ADR-19).
- Double resampling (LANCZOS 512→256 in Phase 2, then bicubic 256→224) is accepted and documented. A single 512→224 resample would break the "one manifest, pixel-parity with preview" invariant.
- No stain normalisation or augmentation for the cached features. Wölflein et al. found that skipping stain normalisation and augmentation "does not degrade performance" while the feature extractor choice is "the most consequential factor" ([arXiv:2311.11772](https://arxiv.org/abs/2311.11772)).

---

## 4. (c) Feature pooling and storage

- Patches per slide: TCGA-NSCLC at 20× is reported between ≈4 k (ProtoMIL/DSMIL-style preprocessing) and 15,371 (TransMIL) ([TransMIL](https://arxiv.org/pdf/2106.00908), [DSMIL](https://arxiv.org/pdf/2011.08939)). CMU-1 gave 4,524 (MEASURED, Phase 3).
- Planning value: 10 k patches per slide, 150 slides. Storage = N × D × bytes.

| Per-patch feature | D | fp16 / slide @10 k | fp16 150 slides @10 k (@15 k) | fp32 150 slides @10 k | Notes |
|---|---|---|---|---|---|
| ConvNeXtV2-T GAP (+head LN) | 768 | 15.4 MB | 2.3 GB (3.5) | 4.6 GB | recommended |
| Swin-T GAP | 768 | 15.4 MB | 2.3 GB (3.5) | 4.6 GB | recommended |
| Swin-T 2×2 adaptive avg | 3,072 | 61.4 MB | 9.2 GB (13.8) | 18.4 GB | optional V7; same forward pass, extra disk only |
| Swin-T flatten 7×7×768 (paper, after Stage 4) | 37,632 | 753 MB | **113 GB (169)** | 226 GB | rejected |
| Swin-T flatten 14×14×384 (paper literally "after Stage 3") | 75,264 | 1.5 GB | **226 GB (339)** | 452 GB | rejected |
| resnet50_trunc (baseline) | 1,024 | 20.5 MB | 3.1 GB (4.6) | 6.1 GB | existing, fp32 |

Why the flattened map is rejected. It is not only disk (113 GB would fit in 589 GB):
1. A training step would need 8,192 × 37,632 fp32 = 1.23 GB per bag on a 4 GB GPU. The first Linear becomes 37,632→256 = **9.6 M params** (ABMIL total 9.70 M) for about 100 training slides, which invites overfitting.
2. Each epoch would re-read ~113 GB from NVMe. MEASURED on the existing cache: cold h5py read ≈ 0.2 GB/s for small files, warm 2.3–2.7 GB/s. That is minutes per epoch before any compute.
3. Flattening encodes the *position within a patch*. Tissue has no canonical orientation, so a rotated or flipped patch would get unrelated coordinates. GAP is rotation-robust and is the MIL standard (CLAM: 1024-d GAP after ResNet layer3).

Recommendation:
- Cache **GAP 768-d per encoder, float32**, unchanged from the ADR-19 format. The total for 150 × 10 k with all three encoders is ≈ 15.4 GB fp32; no format change is needed.
- fp16 storage (`format_version 1.1`, dtype attribute) is a later optimisation, only if the training pilot shows I/O dominating (EVALUATION.md §9).
- Always read the full bag and subsample in memory. MEASURED: h5py fancy-indexing 2,048 random rows took 60 ms vs 7 ms for the full 4,524×1,024 read.

---

## 5. (d) Fusion module for MIL

### 5.1 Primary design (V4, `dual_path_abmil`, fusion = `concat_channel_attention`, scope `instance`)

For each patch i with x_c ∈ ℝ⁷⁶⁸ (ConvNeXtV2) and x_s ∈ ℝ⁷⁶⁸ (Swin):

```
u_c = Dropout_0.35(GELU(W_c · LN(x_c)))              # 768→256   paper's "MLP" alignment (both branches: deviation)
u_s = Dropout_0.35(GELU(W_s · LN(x_s)))              # 768→256
u   = [u_c ‖ u_s]                                    # 512        "Feature Concatenation"
g   = sigmoid(W_2 · ReLU(W_1 · u)),  W_1: 512→32, W_2: 32→512      # SE on a vector, r = 16  "Channel Attention Block"
v   = u ⊙ g                                          #            channel re-weighting
h   = Dropout_0.35(ReLU(W_h · v))                    # 512→256    = existing ABMIL instance_encoder ("Feature Fusion")
a   = softmax_i( w·(tanh(V h_i) ⊙ sigmoid(U h_i)) )  #            existing gated attention (V,U: 256→128)
z   = Σ_i a_i h_i ;  logits = W_cls z                #            256→C (C = 2: LUAD, LUSC)
```

- **Per-branch LayerNorm.** ConvNeXt pre-logits are LN-normalised, Swin GAP comes after the final LN, and resnet features are post-ReLU with an arbitrary scale. Instance-wise LN needs no training-set statistics, so it cannot leak.
- **Symmetric alignment** (deviation from the paper, where only the CNN branch has an MLP). Our branches are both 768-d GAP vectors, not flattened-Swin + pooled-CNN. Aligning both keeps the SE input balanced (256 + 256) and gives V1/V2 the same head as V3/V4.
- **Dropout 0.35 goes in exactly two places:** after each alignment projection, and in the ABMIL instance encoder (the existing `ABMILConfig.dropout`). It is *not* applied to the gate g, to the attention branch, or to z. With one bag per step, dropout on the single slide vector z is very noisy.
- **Chunked exact inference still works.** The fusion is per-instance, so `_chunked_pool` simply applies `fuse(bag_chunk)` before `instance_encoder`, and the two-pass softmax stays exact.
- **Attention heatmap** (replaces Grad-CAM): one attention vector per slide, row i = manifest row i, written to `attention.h5` exactly as today.
  - Optional extra datasets: `gate_mean_cnn` and `gate_mean_transformer`, the mean of g over each half per patch. Label them "channel-gate summary, not importance". The following linear layer can rescale channels, so these are association-only, like attention.

### 5.2 Alternatives (parameter counts computed exactly, C = 2, hidden 256, attention 128, gated)

| ID | Variant | Where fusion happens | Params | Notes |
|---|---|---|---|---|
| V0 | resnet50 → ABMIL(1024) | — | 328,835 | current Phase 3 model |
| V1 / V2 | LN + align 768→256 + ABMIL(256), one branch | — | 330,627 | capacity-matched to V0 |
| V3 | 2 × (LN + align) → concat 512 → ABMIL(512) | instance | 594,563 | Table 5 "concatenation only" |
| **V4** | V3 + SE(512, r=16) | instance | **627,875** | proposed. r = 8: 660,675; r = 4: 726,275 |
| V5 | V3 + residual MLP 512→32→512, `v = u + MLP(u)`, no sigmoid | instance | 627,875 | parameter-matched control (EVALUATION.md V5) |
| F-a | raw concat 1536 → SE(1536, r=16) → ABMIL(1536), no alignment | instance | 756,451 | closest to the paper's "concat raw features then attend" |
| F-b | branch gating: β = softmax(W[u_c‖u_s]) ∈ ℝ², v = [β_c u_c ‖ β_s u_s] | instance | 595,589 | gives an interpretable per-patch "CNN vs Swin reliance" map |
| F-c | bag-context SE: gate from the mean of u over patches, shared by all patches | slide context | ≈627,875 | SE's true "squeeze" is over positions, i.e. patches. Needs one extra chunked pass at inference |
| V6 | late fusion: per-branch ABMIL pooling → [z_c ‖ z_s] (512) → SE → classifier | after MIL pooling | 694,564 | closest to the paper's image-level fusion, but gives **two** attention maps; optional |
| V7 | Swin 2×2 (3072) → LN + align 3072→256 → ABMIL (Swin-only) | — | 925,059 | optional; closest feasible to the "flattened Swin" idea |
| — | paper-literal flatten 37,632 → ABMIL | — | 9,700,483 | rejected (§4) |

All of these train at ≈ 0.3–0.9 M params on ≈ 100 slides per fold, the same order as CLAM/ABMIL heads on frozen features.

### 5.3 Checkpoint contract and data-path changes

`checkpoint.json` (format 1.1; readers keep accepting 1.0 single-encoder `abmil`):

```json
{
  "format_version": "1.1",
  "architecture": "dual_path_abmil",
  "embedding_dim": 1536,
  "encoder": null,
  "encoders": [
    {"role": "cnn", "encoder_id": "convnextv2_tiny_in22k_imagenet", "encoder_version": "1.0.0",
     "encoder_weights_sha256": "6652fd90…c2a9", "preprocessing_fingerprint": "<16 hex>",
     "embedding_dim": 768, "license": "CC-BY-NC-4.0"},
    {"role": "transformer", "encoder_id": "swin_tiny_in22k_imagenet", "encoder_version": "1.0.0",
     "encoder_weights_sha256": "ccf22229…a1f", "preprocessing_fingerprint": "<16 hex>",
     "embedding_dim": 768, "license": "MIT"}
  ],
  "model_config": {"branch_roles": ["cnn", "transformer"], "branch_dims": [768, 768],
    "input_norm": "layernorm", "align_dim": 256, "align_activation": "gelu",
    "fusion": "concat_channel_attention", "fusion_scope": "instance", "ca_reduction": 16,
    "ca_gate": "sigmoid", "hidden_dim": 256, "attention_dim": 128, "gated": true,
    "dropout": 0.35, "num_classes": 2},
  "feature_algorithm": {"name": "frozen_encoder_patch_features", "version": "1.0.0"}
}
```

Changes needed:
- **`checkpoint.validate()`:**
  - `SUPPORTED_ARCHITECTURES += ("dual_path_abmil",)`.
  - Validation depends on the architecture: `abmil` requires `encoder`; `dual_path_abmil` requires `encoders` with unique roles, `sum(branch_dims) == embedding_dim`, and `encoders[k].embedding_dim == branch_dims[k]`.
  - `fusion` must be one of {`concat`, `concat_channel_attention`, `concat_residual_mlp`, `late_channel_attention`}. This single architecture expresses V1–V6: V1/V2 have one branch, V3 uses `fusion=concat`.
- **`check_feature_compatibility`:**
  - Runs once per role (same identity keys as today).
  - New cross-branch rule: every role's cache has the same `extraction_id`, `manifest_fingerprint`, `slide_version` and `patch_count`. This is what guarantees row i is the same patch in every branch.
- **`bag_dataset`:**
  - `FeatureSetSelector(roles=[FeatureSelector, …])` resolves one cache per role from the *same* extraction. A `BagRecord` holds per-role entries.
  - `__getitem__` returns `[N, Σd]` concatenated in role order, and the model slices by `branch_dims`.
  - Instance subsampling uses **one** index set for all branches.
- **Inference:**
  - `compute_inference_id` takes a composite feature key, `"cnn:feat_x|transformer:feat_y"`, hashed. For single-encoder models it stays exactly `feature_id`, so existing IDs are unchanged.
  - The predict job triggers a multi-encoder extraction for the missing roles only.
  - The job dedup key is the composite key.
- **API/UI:** the model summary lists `encoders[]` and licences. A synthetic-provenance checkpoint still shows the warning. `ModelRegistry` compatibility filtering checks all roles.

---

## 6. (e) Ablation matrix (mirrors paper Table 5, on cached features; IDs match EVALUATION.md §3.10)

| ID | Table 5 row | ConvNeXtV2 | Swin | Fusion | Channel attention | Head params | Extra extraction |
|---|---|:-:|:-:|---|:-:|---|---|
| V0 | (baseline, not in Table 5) | — | — | — (resnet50_trunc 1024) | — | 328,835 | resnet |
| V1 | Single CNN | ✔ | | — | | 330,627 | shared pass |
| V2 | Single transformer | | ✔ | — | | 330,627 | shared pass |
| V3 | Dual-path, concatenation only | ✔ | ✔ | concat | | 594,563 | none |
| **V4** | Dual-path + attention (proposed, deployed) | ✔ | ✔ | concat | ✔ SE r=16 | 627,875 | none |
| V5 (opt.) | parameter-matched control | ✔ | ✔ | concat + residual MLP | ✘ (no gating) | 627,875 | none |
| V6 (opt.) | late fusion | ✔ | ✔ | after MIL pooling | ✔ | 694,564 | none |
| V7 (opt.) | "flattened-Swin" proxy | | ✔ 2×2 | — | | 925,059 | disk only (+18 GB fp32) |

**Held constant across all rows:**
- cohort, labels and `split.json` sha256 (outer test + 5-fold × 3 repeats, patient-grouped, stratified label × institution, per EVALUATION.md §3.2);
- one Phase 2 manifest per slide (256 px, 0.5 mpp, same tissue parameters) → identical patch sets, so attention maps are comparable;
- MIL head (gated ABMIL 256/128), alignment dim 256, input LN, dropout 0.35, class weighting, optimiser, lr chosen once on repeat 1 and applied to all rows, scheduler, early stopping, ≤ 100 epochs, `max_instances_train` 8192, seeds per (repeat, fold);
- preprocessing within V1–V7 (224 bicubic GPU resize). V0 differs (256 native) and is reported as such.

**What varies:** only the branch set and the fusion operator. V3→V4 isolates channel attention. V4 vs V5 isolates *gating* from *extra parameters*. max(V1, V2)→V3 isolates the second branch.

**Detectability (honest):**
- The paper's Table 5 gaps are 0.5–1.4 pp.
- With about 120 development slides, the AUROC SE is ≈ 0.026–0.029 at AUC 0.9 (Hanley–McNeil, 60–75 per class; computed here).
- A paired difference with inter-model correlation ≈ 0.7 has SE ≈ 0.02. Differences below ≈ 0.04 AUROC are therefore not detectable.
- "No significant difference" is the expected and publishable outcome. Statistics follow EVALUATION.md §3.7 (corrected repeated-CV paired t-test + Holm).

---

## 7. (f) Throughput and VRAM on the RTX 3050 Laptop (4 GB)

### 7.1 MEASURED today

- **Setup:** `scratchpad/bench_encoders.py`; torch 2.14, fp16 autocast, `cudnn.benchmark`, random-init weights. Speed does not depend on weight values.
- **Timing scope:** GPU-only. A uint8 256² batch already on the GPU → GPU resize/normalise → forward. No slide reading.
- **Models:** ConvNeXtV2 is a faithful reference re-implementation (GRN, LN, 7×7 depthwise conv, NHWC MLP), because timm is not installed. Swin/ConvNeXt-V1/ResNet are the torchvision implementations.

| Encoder @ input | GMACs (counted) | Out dim | bs 32 patches/s | bs 64 patches/s | Peak alloc bs32 / bs64 |
|---|---|---|---|---|---|
| resnet50_trunc @256 (current) | 4.28 | 1024 | 529 | 552 | 491 / 949 MiB |
| ConvNeXt-T **V1** (torchvision) @224 | 4.45 | 768 | 485 | 499 | 361 / 607 MiB |
| **ConvNeXtV2-T** @224 | 4.45 | 768 | **256** | 250 | 601 / 1,084 MiB |
| ConvNeXtV2-T @256 | 5.82 | 768 | 204 | 203 | 745 / 1,375 MiB |
| ConvNeXtV2-N @224 | 2.44 | 640 | 407 | 417 | 474 / 884 MiB |
| **Swin-T** @224 (GAP or 2×2, same cost) | 4.49 | 768 / 3072 | **367** | 375 | 482 / 849 MiB |
| SwinV2-T/8 @256 | 5.94 | 768 | 229 | 226 | 601 / 1,087 MiB |
| **ConvNeXtV2-T + Swin-T, same batch** | 8.94 | 768+768 | **140–151** | 149–154 | 709 / 1,192 MiB |
| ConvNeXtV2-N + Swin-T | 6.93 | 640+768 | 181–191 | 194–197 | 581 / 991 MiB |
| resnet50 + ConvNeXtV2-T + Swin-T | 13.2 | 3 caches | 117–118 | 117–118 | 742 / 1,224 MiB |

Findings:
- **Calibration:** the resnet GPU-only rate (529 patches/s) matches the Phase 3 production encode rate (4,524 patches in 8.58 s = 527 patches/s), so these numbers transfer to the real extractor.
- **Cross-check** against timm's own RTX 3090 AMP table ([benchmark-infer-amp-nchw-pt240-cu124-rtx3090.csv](https://github.com/huggingface/pytorch-image-models/blob/main/results/benchmark-infer-amp-nchw-pt240-cu124-rtx3090.csv)): ConvNeXtV2-T / ResNet-50 = 1667/3219 = 0.52 there vs 0.48 here; Swin-T / ResNet-50 = 0.62 there vs 0.69 here.
- **ConvNeXtV2 is about 2× slower than ConvNeXt-V1 at the same FLOPs.** GRN adds memory-bound reductions over the 4×-expanded hidden. FLOPs alone would have predicted ≈ 500 patches/s. That timm's GRN implementation is as fast as the reference one is **UNVERIFIED** (±15 % expected).
- **VRAM:** ≤ 1.4 GiB peak allocated for any configuration at batch 64, plus ≈ 0.3–0.4 GiB CUDA context. Batch 64 fits the 3.67 GiB usable with the existing OOM-split policy as a safety net. Batch 64 brings < 5 % gain, so **keep batch 32** (the current default) unless a pilot shows otherwise.
- **CPU fallback is not viable for extraction.** resnet reached 19 patches/s on CPU in Phase 3; ConvNeXtV2 + Swin on CPU would take days for the cohort (**UNVERIFIED**, not measured).

### 7.2 Extraction time for 150 slides (GPU-bound lower bounds)

| Patches / slide | Total patches | ConvNeXtV2-T + Swin-T (145/s) | + resnet in the same pass (117/s) | resnet separate pass (~470/s) | Nano + Swin (190/s) |
|---|---|---|---|---|---|
| 5 k | 0.75 M | 1.4 h | 1.8 h | 0.4 h | 1.1 h |
| **10 k** | 1.5 M | **2.9 h** | **3.6 h** | 0.9 h | 2.2 h |
| 15 k | 2.25 M | 4.3 h | 5.3 h | 1.3 h | 3.3 h |

Caveats:
- Add ≈ 10–30 % for 40× slides (level-0 512² reads + LANCZOS) and laptop thermal throttling (**UNVERIFIED**; measure on one TCGA slide with `benchmark_feature_extraction.py` first).
- Phase 3 read throughput on 20× CMU-1 was 730 patches/s with 2 workers and 1,233 with 4. At 40× it may drop about 3–4×, near the 145 patches/s GPU rate. Use `num_workers` 3–4 if the pilot shows `main_process_wait_for_data_seconds` > 10 % of wall time; RAM budget ≈ 4–5 GiB free.

### 7.3 Single-pass multi-encoder extraction (recommended design)

- **Job shape:** `extract_features_multi(manifest, encoders=[resnet, convnextv2, swin])` runs in **one worker job** (max 1 concurrent, ADR-21).
  1. Compute each encoder's `feature_id`; skip encoders with a cache hit.
  2. Open one `FeatureCacheWriter` per missing encoder (separate `flock`s and atomic publishes, unchanged format).
  3. Run one DataLoader of raw uint8 patches. Per batch: move to the device once, then for each encoder apply GPU preprocess → forward → `write_batch`.
  4. Commit all writers only after the loop completes; on any failure abort all of them.
- **Why:** each patch is read and decoded once (reading is ≈ 40 % of the per-encoder cost at 40×, **UNVERIFIED**), and the "cache hit → skip" semantics stay per encoder.
- **Trade-off:** the triple pass (3.6 h) vs dual + separate resnet (2.9 + 0.9 = 3.8 h) is a wash on GPU time, but saves one full read pass.
- **Progress reporting:** `progress("feature_extraction", done, total)` counts patches through *all* encoders.
- **OOM split** applies per encoder and batch. The runtime block records per-encoder encode seconds and peak VRAM.
- **GPU arbitration (interface with the LLM area, PAPER.md P10):**
  - Qwen2.5-7B Q4 (~4.7 GB) cannot share 4 GB VRAM with extraction.
  - Before loading encoders, the worker checks `torch.cuda.mem_get_info()` ≥ 2 GiB free. Otherwise it fails with a clear `gpu_busy` code (or asks the LLM layer to unload via Ollama `keep_alive: 0`, per the LLM research file).
  - It never silently falls back to CPU.

---

## 8. (g) Paper training config → MIL trainer

| Paper (Table 2 / §3.7) | Current `TrainingConfig` | Plan for V1–V7 (and V0 rerun) | Notes |
|---|---|---|---|
| AdamW | AdamW ✔ | AdamW | — |
| lr 5e-4 (text) / 1e-4 (best run) | 2e-4 | grid {1e-4, 5e-4} on repeat 1 (EVALUATION.md G); one value shared by all rows | PAPER.md P2 |
| weight decay 5e-4 | 1e-4 | **5e-4** | — |
| ReduceLROnPlateau | none | **new** `lr_scheduler: plateau`, mode min on val loss, **factor 0.5, patience 2**, min_lr 1e-6 | The paper gives no factor or patience. PyTorch defaults (factor 0.1, patience 10) would never fire before early stopping at 5 |
| Early stop patience 5 on val loss, restore best | patience 10, `val_macro_f1` | **patience 5, `selection_metric: val_loss`**, restore best ✔ | val = the *inner* early-stopping split (EVALUATION.md §3.2). Expect noisy stops on ~15 slides; record `best_epoch` |
| ≤ 100 epochs | 50 | **100** | — |
| class weights w_c = N/(K·n_c), training fold only | `inverse_frequency`: `counts.sum() / (present.sum() * counts)` | unchanged. This **is** N/(K·n_c) when all classes are present | computed on the fold's training bags only ✔ |
| Dropout 0.35 | ABMIL 0.25 | **0.35** at the two places in §5.1 | — |
| Batch 32 / 16 | one bag per step | **one bag per step, `grad_accum_bags: 1`** by default; optional `16` for paper-fidelity sensitivity only | A bag already holds thousands of instances; it is the MIL analogue of an image batch. Accumulating 16 bags leaves ≈ 5 optimiser steps per epoch on ~85 training bags (≈ 500 steps in 100 epochs), a likely under-training artefact. If used, divide the loss by the accumulation count and step the scheduler per epoch |
| Image augmentation (Table 1) | seeded instance subsampling | `max_instances_train: 8192` (unchanged) | PAPER.md P5 |
| 5-fold stratified CV, seed 42 | single split | patient-grouped 5-fold × 3 + outer test (EVALUATION.md) | — |
| Grad-CAM | `attention.h5` | ABMIL attention heatmap + top-k patch gallery | "association, not localisation" |

- **Training cost:** each step is an ABMIL forward and backward on ≤ 8,192 × 1,536. The paper's CT-scale per-step cost does not apply.
- **Expected I/O per fused bag:** 10 k × 1,536 fp32 = 61 MB (two HDF5 files). At NVMe speed that is ≈ 30–300 ms cold, which may dominate a 100-epoch run (EVALUATION.md pilot G measures it).
- **Mitigations, in order:**
  1. rely on the OS page cache;
  2. an fp16 cache format;
  3. an in-RAM per-fold bag cache, only if the budget check passes (104 bags × 8,192 × 1,536 × 2 B ≈ 2.6 GB is borderline with ~4–5 GiB free).

---

## 9. (h) Pathology foundation models: out of scope, reported honestly

Licence and gating were VERIFIED on 2026-09-28 via `https://huggingface.co/api/models/<repo>`. Architecture notes come from model cards and are not re-verified.

| Model | HF repo | Gated | Licence tag | Why out of scope now |
|---|---|---|---|---|
| UNI / UNI2-h | `MahmoodLab/UNI`, `MahmoodLab/UNI2-h` | yes (auto) | cc-by-nc-nd-4.0 | gated licence acceptance; ViT-L / ViT-H |
| CONCH | `MahmoodLab/CONCH` | yes (auto) | cc-by-nc-nd-4.0 | gated; vision-language |
| Virchow / Virchow2 | `paige-ai/Virchow`, `paige-ai/Virchow2` | yes (auto) | apache-2.0 / cc-by-nc-nd-4.0 | gated; ViT-H scale, too large for 4 GB at useful batch sizes (**UNVERIFIED**) |
| Phikon / Phikon-v2 | `owkin/phikon`, `owkin/phikon-v2` | no | "other" (custom) | custom licence needs review (Phase 3 audit) |
| Hibou-B / -L | `histai/hibou-b`, `histai/hibou-L` | yes (auto) | apache-2.0 | gated; Hibou-B (ViT-B) would fit 4 GB (**UNVERIFIED**) |
| H-optimus-0 / -1 | `bioptimus/H-optimus-0`, `-1` | auto / manual | apache-2.0 / cc-by-nc-nd-4.0 | gated; ViT-g 1.1 B |
| Prov-GigaPath | `prov-gigapath/prov-gigapath` | yes (auto) | apache-2.0 | gated; ViT-g |
| Midnight | `kaiko-ai/midnight` | no | mit | ungated, but ViT-g 1.1 B, too large (ADR-18) |

Why ImageNet features are expected to be weaker on H&E:
- **Domain gap:** object-centric natural-image priors vs texture and cell-morphology statistics; a narrow pink/purple colour space; no canonical orientation; nuclei are ≈ 10–20 px at 0.5–0.57 mpp.
- **Frozen backbone:** a frozen ImageNet backbone cannot adapt.
- **Literature:**
  - Domain-aligned self-supervised pretraining helps pathology, especially with little labelled data (Kang et al., CVPR 2023, [arXiv:2212.04690](https://arxiv.org/abs/2212.04690)).
  - The choice of feature extractor dominates downstream performance ([Wölflein et al., arXiv:2311.11772](https://arxiv.org/abs/2311.11772)).
  - UNI was evaluated on 34 tasks against ImageNet and pathology baselines ([Chen et al., Nat Med 2024](https://www.nature.com/articles/s41591-024-02857-3)).
- **Reference point:** CLAM reported NSCLC subtyping AUC 0.956 with ImageNet ResNet-50-trunc features on 1,967 TCGA + CPTAC slides ([Lu et al., Nat BME 2021](https://www.nature.com/articles/s41551-020-00682-w); [arXiv](https://ar5iv.labs.arxiv.org/html/2004.09666)). With about 120 development slides, expect lower; a plausible range is 0.85–0.93 (**UNVERIFIED**).
- **Site effects:** TCGA site-specific signatures survive colour normalisation ([Howard et al., Nat Commun 2021](https://www.nature.com/articles/s41467-021-24698-1)). This is why EVALUATION.md adds institution-grouped CV.
- **What this means for the ablation:** the paper's CT-based dual-path gain says nothing about frozen ImageNet features on H&E. Any V4 > V1/V2 claim must stand on its own statistics.
- **Future work:** the fusion model is encoder-agnostic. A pathology encoder is later a new `EncoderSpec` plus a user licence-acceptance step, with no contract change.

---

## 10. Risks and open questions

| Risk | Impact | Mitigation |
|---|---|---|
| CC-BY-NC ConvNeXtV2 weights | non-commercial only, which propagates to trained checkpoints | shown in the spec, API, UI and report; `--accept-license`; fallback: torchvision ConvNeXt-V1 (not V2, so it breaks D1 fidelity) |
| timm/torch 2.14 incompatibility | blocks both encoders | smoke test first; pin the timm range; the golden-embedding test catches drift |
| fp16 numerics in GRN / attention | silent feature drift | fp16-vs-fp32 cosine test on real patches; bf16 fallback |
| 40× read throughput | 30–50 % longer extraction | pilot on one TCGA slide; tune `num_workers` |
| GPU contention with Ollama | OOM / failed jobs | VRAM pre-check, `gpu_busy` error, LLM unload protocol |
| Changing `PreprocessingConfig.to_dict` | invalidates existing resnet caches | only add non-None fields; pin the fingerprint `527fffca099d25b1` in a test |
| Small-n ablation | differences undetectable | pre-register; report CIs; V5 control |
| Early stopping on a noisy inner-val loss | premature stops | log `best_epoch`; optional `min_epochs` recorded as a deviation |

**Open questions for the user:**
1. Accept CC-BY-NC for ConvNeXtV2 weights (course/research use)?
2. IN-22k-matched pair (recommended) or timm defaults (`ms_in1k` Swin)?
3. Include optional V6 (late fusion) and V7 (Swin 2×2) in the budget?

---

## 11. Recommendations for the roadmap

Honesty levels follow the project's scheme (IMPLEMENTED / SYNTHETIC-TESTED / REAL-VERIFIED / TRAINED-ON-REAL / BLOCKED).

**Phase V-A — Encoder registry and weights (target: REAL-VERIFIED on CMU-1)**
- Add `timm>=1.0.30,<1.1` to `[ml]`; smoke-import it in the worker venv; record `timm` in `software_versions()`.
- Extend `EncoderSpec` (§2.4) and register `convnextv2_tiny_in22k_imagenet` and `swin_tiny_in22k_imagenet` with pinned URLs, full SHA-256 and licences. Add the Nano fallback and Swin avg2x2 specs as unregistered-by-default.
- `weights.py`: full-hash verification, `--accept-license` for NC/"other" licences, and `status` output showing licence and size.
- `encoder.py`: timm builders via `pretrained_cfg_overlay={"file": …}` + `reset_classifier(0)`, GAP/pre-logits heads, lazy timm import.
- `PreprocessingConfig`: `antialias` and `resize_backend` fields excluded when None; a regression test pins the resnet fingerprint `527fffca099d25b1`.
- Tests:
  - no-network load, output dims, golden embedding, wrong-SHA refusal;
  - the API process still never imports torch or timm;
  - fp16-vs-fp32 cosine on CMU-1 patches.

**Phase V-B — Single-pass multi-encoder extraction (target: REAL-VERIFIED on CMU-1, then one TCGA slide)**
- Raw-uint8 mode in `ManifestPatchDataset`; GPU-side per-encoder preprocessing; `extract_features_multi` with per-encoder cache-hit skipping, N writers, and all-or-nothing commit.
- Worker job type `feature_extraction_multi` with a dedup key over the sorted feature_ids; VRAM pre-check with a `gpu_busy` error; `prepare_features.py --encoders resnet50_trunc_imagenet,convnextv2_tiny_in22k_imagenet,swin_tiny_in22k_imagenet`.
- Benchmark on CMU-1 and one 40× TCGA DX slide. Record patches/s, read-wait share, peak VRAM, and the thermal behaviour over a 30-minute run. This replaces the §7 estimates.

**Phase V-C — Fusion MIL model and contract (target: SYNTHETIC-TESTED)**
- `wsi_ai.models.fusion`: `DualPathABMIL` with the §5.1 design and the {concat, concat_channel_attention, concat_residual_mlp, late_channel_attention} options; exact chunked inference (tested equal to unchunked); optional gate summaries.
- Checkpoint format 1.1: `encoders[]`, `branch_dims`, fusion validation, and cross-branch extraction compatibility; 1.0 stays readable.
- `FeatureSetSelector` and multi-role bags with a shared subsample index; composite inference_id with the single-encoder IDs unchanged.
- Trainer additions:
  - fields: `lr_scheduler=plateau(0.5, 2)`, `grad_accum_bags`, dropout 0.35, `selection_metric=val_loss`, patience 5, epochs 100, wd 5e-4;
  - tests on synthetic features, including one where the signal is only in branch 2, so fusion must use it.

**Phase V-D — Cohort extraction and ablation runs (target: TRAINED-ON-REAL; BLOCKED until DATASET delivers labels and split.json)**
- Freeze `split.json` before extraction (EVALUATION.md §3.2). Run the triple-encoder pass on ≈ 150 slides (≈ 3.6 h at 10 k patches/slide; plan an overnight run).
- Pilot G (lr grid on V0/V4) to measure epoch time, then V0–V4 (+V5), 5 folds × 3 repeats, with the same settings throughout. V6/V7 only if the budget allows.
- Refit the pre-registered V4 on the development set, register it, and evaluate the test once (EVALUATION.md §3.3). Report parameter counts and extraction cost per row, and the CC-BY-NC licence of V1/V3–V7.

**Phase V-E — Heatmap and UI (target: REAL-VERIFIED with a trained checkpoint)**
- Attention overlay on the existing OpenSeadragon viewer and a top-k patch gallery (replaces Grad-CAM). Optional channel-gate summary overlay labelled "association, not localisation".
- Show both encoder identities, their licences and the "ImageNet-pretrained engineering baseline, not a pathology foundation model" label in AnalysisPanel and in the "AI Screening Support Report".
