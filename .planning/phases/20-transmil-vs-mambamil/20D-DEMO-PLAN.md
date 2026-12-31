# 20D — experimental demo of the Phase 19/20 pipeline (Phikon-v2 + MambaMIL M1): plan

Written 2026-12-13 on branch `phase20c-compare` (HungPham-VNU, AI-assisted). Revised the same day after two user decisions:

- "go ahead with A" (register one Phase 19/20 model **next to** V4 as an **experimental, non-deployed** model and demo it);
- **Route 2**: "i pick the route 2, i will use my M1 result and continue to refit and work on the demo on that".

No input from TV3 or TV2 is needed. V4 stays the deployed model, so the release freeze (ADR-72,
`experiments/configs/release_v1.yaml`) is not touched. No T1 vs M1 comparison is run in this plan.

## 1. Why M1 and what it costs

- Signed M1 CV (ADR-75 protocol, 15/15 units, test access 0): ROC-AUC **0.8417**, corrected 95 % CI [0.7664, 0.9169].
  Output on this host: git-ignored `data/kaggle-output-phase20b-m1-cv-v2/runs/M1/lr1e-4/` (SHA-256 checked in `20C-COMPARE-RUN.md`).
- M1 is **not selected under ADR-75**: the four primary comparisons were not run. The card and the demo say so.
- Inference on this laptop (RTX 3050 Ti 4 GB, no `mamba_ssm`, reference scan, fold checkpoint, random 1024-d bag):
  N = 10 000: 0.84 s, 1.1 GB · N = 28 345 (largest dev bag): 2.4 s, 3.2 GB peak with OOM retries. Acceptable for a demo,
  but the worker must hold the GPU lease with Ollama unloaded (as `gpu_session` already does).
- The CV checkpoints pin `mixer_config.scan_backend: "kernel"`, which refuses to build without `mamba_ssm`
  (`src/ai/wsi_ai/models/mixers/mamba.py:126`). Kernel vs reference parity was proven at atol 2e-3 (K-03a), so the
  reference scan is the same model up to that tolerance, not bit-equal. How the demo runs it is decided in D2.

## 2. Steps

Notebook first (`experiments/notebooks/phase20/`), then code with tests. **[USER]** marks a pause for the user.

| # | Step | Output |
|---|------|--------|
| D1 | **Refit script for M1.** `experiments/refit_context_baselines.py:32` accepts only `P1`/`P1-cls`; add `M1`. Everything else already fits the M1 run: `run_config.json` carries variant M1, lr 1e-4, `protocol_status: signed`, protocol `7f6d4242…`, split `1809edae…`, cache `0e1c4fe1…`, binding `373ccf14…`; 15 `report.json` + `oof.json` (360 OOF rows). Refit epochs = lower-median of best epochs `[2,4,2,2,1,3,1,3,2,1,3,1,3,4,1]` = **2**; temperature fitted on pooled OOF logits; chance-level guard. Prototype the source/calibration half locally (CPU, no training) in a notebook, then the test. | refit script + test, notebook |
| D2 | **Reference-scan decision.** Pick one, recorded on the card: **(a)** an explicit registry-side inference override `scan_backend: reference` for this model only (no silent fallback; the checkpoint stays byte-identical); or **(b)** build `mamba_ssm` for sm_86 locally (needs a CUDA toolkit without sudo; risky). Recommended (a). Add a parity check: refit checkpoint, kernel (Kaggle) vs reference (local) logits on the same bags within 2e-3. | decision + parity record |
| D3 | **DONE 2026-12-14 (kernel v3, 29/29 checks, record in `20B-MAMBA-RUN.md`).** **[USER] Kaggle refit.** New notebook `experiments/kaggle/phase20d_m1_refit/` from `phase19_baseline_refit/make_notebook.py`, under `honolulu0630`, inputs: a new code bundle (git bundle of this branch), `honolulu0630/wsi-cohort-meta`, `honolulu0630/wsi-feat-phikon2-dev`, `honolulu0630/wsi-wheels-t4` (Mamba kernels) and the M1 CV output as a private dataset. Dev-subset proof with zero held-out rows. You approve the push and the run. In the same notebook, compute the D2 kernel logits on a few dev bags. Download, check SHA-256 against `refit_result.json`, record in `20B-MAMBA-RUN.md`. | `refit_m1/` checkpoint 1.2 + calibration |
| D4 | **Registration of an experimental context-MIL model.** `wsi_ai.models.model_card`: add `deployment.status = "experimental"` next to `deployed`/`ablation_member` (`_newest_deployed_claim` must ignore it). `experiments/register_model.py`: accept `architecture: context_mil`, checkpoint 1.2, `--cv-run` M1 + `--refit-run` + `--experimental`. Card: CV estimate, "not selected under ADR-75", no held-out block, Owkin non-commercial licence notice, `encoder_ids: [phikon_v2]`, the D2 override. Build and test it with an M1 **fold** checkpoint as a stand-in while D3 runs. | `tcga_nsclc_m1_context_mil_mamba_phikonv2_v1` registered |
| D5 | **App path with the new pipeline.** Worker: Phikon-v2 extraction (transformers branch, offline), grid coords from the manifest stride, M1 inference with the override, `attention.h5` 1.2. UI: Analysis panel lists M1 as experimental and requests `phikon_v2`; heatmap and Screening read the 1.2 class contributions; texts stay backend-owned. Fix only what breaks; per-class layers (20C-03) are out of scope. Backend + frontend suites, import guard (API stays torch- and transformers-free). | green suites; synthetic end-to-end run |
| D6 | **[USER] Runtime on this laptop.** Accept the Phikon-v2 licence here; register V0/V4 from the local TV2 handoff (`~/Documents/SE374/data-wsi/handoff_tv2_dev_only_20261104/`, cards without the held-out block; said in the demo) and download the ConvNeXtV2/Swin weights, so that `doctor.py --scope runtime` exits 0. Ollama and `timm` done 2026-12-13. | doctor exit 0 |
| D7 | **[USER] Demo slides.** Download 1 LUAD + 1 LUSC **development** slide from GDC (open access) with the cohort CLI, e.g. the two handoff equivalence slides. Labelled "seen in training". Never a held-out slide. | slides under `data/raw/` |
| D8 | **Rehearsal.** `bash scripts/run_demo.sh`; slide → Phikon-v2 extraction → M1 predict → heatmap → Screening → Insight/Q&A → PDF; same slide with V4 for contrast. `demo_smoke.py` record (mechanics only), timings, screenshots. | rehearsal record |
| D9 | **Docs.** `20B-MAMBA-RUN.md` (refit), this file, `docs/phase19-20-report.md` §6/§9, `docs/TODO.md`. No ADR now (76–78 must enter in order; the M1 decision goes into ADR 78 later). | — |

## 3. Order (fastest path)

1. D1 → D2 decision → D3 push (the Kaggle run is the long pole; start it as early as possible).
2. While D3 runs: D4 with a fold checkpoint stand-in, D5, D6, D7.
3. When D3 lands: register the real refit, D2 parity, D8 rehearsal, D9.

## 4. Honesty rules for the demo

- M1's only performance number is the development CV estimate; no held-out number exists and none is shown.
- No "better" wording for M1 vs V4 or vs T1: no comparison was run.
- The demo slides are development (training) slides: the prediction demonstrates the pipeline, not generalisation.
- Phikon-v2 is non-commercial (Owkin licence), and so is every checkpoint trained on its features.
- The reference scan is disclosed on the card (same model within 2e-3 of the kernel).

## 5. Progress log

- **2026-12-14, D4 real registration.** `refit_m1` registered from the verified Kaggle v3 refit (experimental, override
  `mixer_config.scan_backend=reference`). The v4 refit with the descriptive id stayed queued for over 4 h and was not used.
- **2026-12-14, D6.** Encoder weights and licences installed by the user (ResNet-50, ConvNeXtV2 cc-by-nc-4.0, Swin, Phikon-v2
  owkin-phikon-v2-nc). V0 and V4 registered from the dev-only TV2 handoff (checksums OK, weights equal to the release freeze).
  The handoff removed their `held_out_test` blocks, which the schema-1.2 card requires (the app then showed V4 as not deployed
  and without a card). User decision: proceed without TV2. The blocks were rebuilt from committed Phase 16 records only
  (`docs/vision-heldout-report.md`, the Phase 16 line of `AGENTS.md`, `16-01-SUMMARY.md`, `16-VERIFICATION.md`) with
  `tools/reconstruct_v0v4_cards.py`: ROC-AUC at 4 decimals, other metrics at the report's 3 decimals, NLL/ECE and attention
  checks omitted (no published interval), a `reconstruction_note` on each block. No test access, lock untouched. Both cards
  validate; the API lists V4 as deployed with held-out ROC-AUC 0.8267 [0.6533, 0.9600]. `doctor.py --scope runtime` exit 0.
- **2026-12-14, D7.** Two development slides (training split; LUAD `slide_00e926eeeac0623b`, LUSC `slide_00eeaaabb9d9ba87`)
  downloaded from GDC with the cohort CLI, MD5-verified (2.68 GB), after copying the dev-only handoff metadata and the
  user-approved 2026-11-13 summary stub into git-ignored `data/raw/tcga_nsclc/`.
