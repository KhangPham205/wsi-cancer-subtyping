# 19-06 — ADR-76 draft: pathology encoder, licence, Kaggle infrastructure, privacy (Hung's share)

> **Status:** Proposed (Phase 19, 19-06; Hung-signed-draft-awaiting-TV3, mirroring the 19-S1 draft header).
> When ADR-74 and ADR-75 have both landed in `docs/DECISIONS.md`, the "ADR-76" section below is copied
> verbatim into `docs/DECISIONS.md` (status changed to *Accepted*), number 76 is removed from `ADR_OWNERS`
> in `src/backend/tests/test_docs_consistency.py`, and this draft file is deleted. Promotion never happens
> before ADR-74/75 land: `test_adr_numbers_unique_and_contiguous` forbids gaps, so this draft stays in
> `.planning/` and `docs/DECISIONS.md` is untouched by the 19-07 plans.
> **Drafted by:** Hung (AI-assisted), 2026-11-12, from code at `phase19-shared` @ `4ed3853`, the committed
> sources plan `.planning/PHASES-19-20-PLAN.vi.md` (§4.1 G0-06 incl. the licence note, §4.2 K-01/K-02a/K-03a,
> §6 Kaggle operations), `19-04-SUMMARY.md` (pins, acceptance record, D10 evidence) and `19-08-SUMMARY.md`
> (level-0 stride finding for K-04). TV3 authors the companion `docs/phase19-report.md` (19-06 split, plan §4.3).
>
> **How to sign:** read the Decision D1–D8 below, then fill the signature table at the end. Edit this file
> directly through a PR into `phase19-shared`. thành viên 3's line is left empty and is never filled by an agent.

---

## ADR-76: Pathology foundation-model encoder (Phikon-v2), licences, Kaggle as the external run host, and privacy (Phase 19, 19-06)

**Status:** Proposed (Phase 19, 19-06; to be signed by HungPham-VNU and thành viên 3 before any 19-04/19-05
labelled run result is reported; the number 76 is reserved — see the reservation note in `docs/DECISIONS.md`).

**Context:** The Phase 9 ablation (ADR-42) compared ImageNet-pretrained encoders only: the deployed V4
(ConvNeXtV2-T + Swin-T, channel attention) reaches a CV model-selection estimate of ROC-AUC 0.824
(corrected 95 % CI 0.759–0.889) against V0 0.737 on the frozen site-preserved folds. Phase 19 asks whether a
pathology foundation-model encoder beats that ImageNet baseline (research question 1, plan §1). UNI access was
not granted, so the encoder for Phase 19 is Owkin Phikon-v2 (ViT-L/16, DINOv2, 1024-d CLS), registered as the
`phikon_v2` EncoderSpec in 19-04 (PFM-01). The 120 development slides are extracted on Kaggle (2 × T4), because
the local hosts lack the weights environment and the GPU budget; Kaggle is infrastructure, never a data owner.
All committed sources only — nothing here is measured on the held-out test, which stays locked (ADR-57/58).

**Decision:**

- **D1 Encoder choice: Phikon-v2, not UNI yet.** `phikon_v2` (`src/ai/wsi_ai/features/encoder_specs.py`,
  version 1.0.0, `pretraining_domain="pathology"`): `transformers` `Dinov2Model` ViT-L/16 frozen backbone +
  CLS token (1024-d), `pooling="cls"`, `library="transformers"`, `DUAL_PATH_PREPROCESSING` (256 → 224 bicubic
  antialiased resize, ImageNet mean/std). UNI stays an optional P2 cell (plan §1 table E2): weights are gated
  and each person applies with their own institutional email; no UNI weights exist anywhere in this project.
- **D2 Pinned weights and aux file.** Hugging Face revision
  `2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd` (repo last modified 2026-01-19, ungated):
  `model.safetensors`, 1 213 455 560 bytes, sha256
  `261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569` (full digest in the spec;
  pinned at `experiments/configs/phase19_dev_pins.yaml`);
  aux `config.json`, 1 214 bytes, sha256
  `31b069a93e6b68741aba703e9b44b01c2e0d00a251023fde2af8e6fd80bc77fc`, required to build the
  model offline (`hf_dinov2.py`: `Dinov2Model.from_pretrained` local dir, `local_files_only=True`, empty
  loading-info refusal — strict `load_state_dict` fails because transformers 5.x renamed the DINOv2 keys;
  19-04 notebook finding). Weights are installed explicitly with
  `python -m wsi_ai.features.weights {download,accept,status}`, never auto-downloaded and never committed.
- **D3 Licence: Owkin non-commercial.** `license_id` `owkin-phikon-v2-nc`, `license_requires_acceptance=True`
  (the same `--accept-license owkin-phikon-v2-nc` gate as ConvNeXtV2's CC-BY-NC-4.0). The acceptance record
  (`LICENSE_ACCEPTED.json`, sha-bound) binds both digests; a tampered aux revokes availability (19-04).
  HungPham-VNU accepted the Owkin non-commercial terms for this project on 2026-11-10 ("Yes, I accept";
  recorded in `phase19_dev_pins.yaml`). Key terms read from `LICENSE.pdf` (14 pages, sha256
  `8a9b8325b19305ed8438d04ae76de08e8d072ad03c32982764c73ab7c1237739`): research-only use by
  non-profit organisations; no commercial use, contract research or patent filings. **ShareAlike
  propagation:** Derivative Works and "Results" (every result of using the model) when shared carry the same
  non-commercial terms — so the Phikon-v2 feature caches, the P/T/M checkpoints trained on them and every
  reported number inherit this restriction (exactly as the ConvNeXtV2 CC-BY-NC-4.0 propagates to V1/V3/V4/V5).
  Sharing the model itself needs attribution, the licence link and a change statement; this project never
  shares weights (Kaggle notebooks download from Hugging Face into scratch only, see D4), so attribution in
  reports and model cards suffices. Owkin may amend or terminate the licence at any time, hence the pinned
  revision and both shas above.
- **D4 Kaggle is external infrastructure.** Pinned image
  `gcr.io/kaggle-gpu-images/python@sha256:de153e6d303881930c51286216393d56f56b264862d1350305a1e8144eea01`
  (K-01 `env.json`; "Pin to original environment" in each notebook's Settings). Private datasets only,
  shared with Hung and TV3: `wsi-code` (git bundle of the exact pushed commit — `run_ablation.py` refuses
  untracked/dirty configs, so no `git archive`), `wsi-cohort-meta` (dev-only G0-02 handoff), `wsi-models-v1`
  (V0–V5 checkpoints + Phase 9 CV results), `wsi-feat-phikon2-dev` (120/120 dev caches, `--verify-only` N/N).
  Code runs from the bundle; outputs record `commit_sha`, image, `gpu_name` and dataset shas in the run
  manifest. K-02a spike (synthetic patches, same pipeline: uint8 256 px → GPU bicubic 224 → ImageNet norm →
  fp16 autocast CLS): fp16 vs fp32 cosine min 1.000000, max abs diff 8.3e-4 → fp16; **136 patches/s per T4**
  (batch 64, VRAM 1.7 GB; batch 128–512 no faster), 240 patches/s on 2 T4, i.e. **≈ 2.5 GPU-h for the
  1 225 601 dev patches** (120 slides: min 663, median 10 302, p90 17 758, max 28 345); 5.0 GB float32 caches.
  GDC download and OpenSlide patch-read throughput on 4 CPUs is the likely real bottleneck (K-02b, needs
  `summary_v1.json`). Mamba timing reference (K-03a): bidirectional `mamba_ssm` CUDA kernel (sm_75 build),
  875 520 parameters, full-bag 28 345 patches in 0.064 s fwd+bwd (531 MiB fp16 peak) — the mixer budget (§5)
  is realistic. Phikon-v2/UNI weights live in scratch only; every notebook ends with a no-weights-under-
  `/kaggle/working` assertion (T-19-05-03).
- **D5 Privacy rules (plan §6.4, plan §4.1–4.2).** Every notebook and dataset is private. Logs print counts
  and `slide_id` only — never GDC file ids or TCGA barcodes (ADR-58 vocabulary; the TV2 handoff under
  `~/Documents/SE374/` stays outside the repo because it carries GDC ids and barcodes). No test slide, test
  feature, test id or `WSI_EVAL_LOCKS_DIR` write target ever reaches Kaggle (the CV runner's
  `test_ids_absent` check plus a read-only empty `WSI_EVAL_LOCKS_DIR`). Tokens/secrets via `kaggle_secrets`
  only, never pasted in cells. End-of-notebook id scan asserts no identifier patterns in `/kaggle/working`.
- **D6 TCGA pre-training overlap caveat (must accompany every P1-vs-V4 number).** Phikon-v2 was pre-trained
  self-supervised (no labels) on PANCAN-XL — **29 502 TCGA WSIs**. This project's TCGA-NSCLC cohort,
  including the 30 held-out test slides, is therefore likely inside the encoder's pre-training data. The
  "P1 vs V4" comparison must always carry this limit: unlabelled pre-train leakage at the representation
  level (no label was ever used, but the encoder has seen TCGA morphology). UNI (pre-trained on Mass-100K,
  no TCGA) is the better control if access is granted — report it instead of retyping this caveat.
- **D7 Numbers live in the phase report, not here.** R-level measurements (extraction throughput on real
  slides, P1 pilot/CV/refit) belong to `docs/phase19-report.md` — TV3's 19-06 share (plan §4.3) — and to the
  model cards. This ADR records the encoder, the licence, the infrastructure and the rules; it makes no
  classification or performance claim (the K-02a numbers above are infrastructure sizing, not quality).
- **D8 Frozen-file and identity hygiene (D10 of 19-S1).** The `encoder_specs.py` Phikon-v2 edit of 19-04 was
  additive and non-semantic, recorded with D10(b) re-freeze (`frozen_tree_sha256`
  `3b338bdde813105a86c6359509b438927c5c5e32...`) and D10(c) approval (HungPham-VNU, auto-approved per the
  2026-10-22 standing instruction); `release check` check 2 stays deferred (Ollama unreachable on this host),
  never green. D10(a) equivalence evidence is 19-06 (Kaggle, gated). No v1 identity (`model_id`,
  `weights_sha256`, `feature_id`, `inference_id`) changed; `tcga_nsclc_luad_lusc.yaml` byte-unchanged.
  Level-0 stride follow-up (19-08): K-04 must ship each slide's `<extraction_id>/patch_manifest.json` next to
  `features/` — `with_coords=True` resolves the stride from that sibling file's top-level `stride {x, y}`
  via `source_patch_manifest.extraction_id`; `extraction_config.stride_x/y` is never read (None on 120/120
  real dev manifests when unset).

**Trade-off:** A pathology encoder can close the domain gap that costs V4 against the literature context
(0.85–0.93), at the price of a non-commercial ShareAlike licence that propagates to every downstream artefact
and of a pre-training overlap with TCGA that weakens the "P1 vs V4" reading. Kaggle gives 2 × T4 on demand at
the price of a strict privacy and pinning discipline (bundles, shas, private datasets, id scans).

**Revisit if:** UNI access is granted (re-run the E2 column and prefer it as the control); Owkin amends the
licence (re-read `LICENSE.pdf`, re-pin, re-accept); the K-04 real run shows extraction, not encode, dominates
(revise quota, never the pins); v2 re-cuts the release freeze.

**Evidence:** plan `.planning/PHASES-19-20-PLAN.vi.md` (§4.1 G0-06 licence block, §4.2 K-01/K-02a/K-03a,
§6 Kaggle operations incl. §6.4 privacy); `19-04-SUMMARY.md` (spec pins, `owkin-phikon-v2-nc` gate,
acceptance record, D10(b)(c) freeze + deferred check); `19-08-SUMMARY.md` (level-0 stride from the source
patch manifest, K-04 `patch_manifest.json` requirement); `src/ai/wsi_ai/features/encoder_specs.py`
(`phikon_v2` spec); `experiments/configs/phase19_dev_pins.yaml` (revision, both shas, licence acceptance);
ADR-39 (dual-path encoder precedent), ADR-41/42 (fusion + ablation precedent), ADR-72 (freeze).

---

## Ký / Signatures

| Người | Đồng ý với D1–D8 ở trên | Ngày |
|---|---|---|
| HungPham-VNU | Đồng ý D1–D8 ("Continue the work, accept approval with "HungPham-VNU"", auto-approved per the 2026-10-22 standing instruction) | 2026-11-12 |
| thành viên 3 | | |
