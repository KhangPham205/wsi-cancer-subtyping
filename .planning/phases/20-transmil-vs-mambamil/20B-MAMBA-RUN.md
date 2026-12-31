# 20B — MambaMIL on Phikon-v2: build and CV run record (HungPham-VNU)

> Working record of the 20B track (plan `.planning/PHASES-19-20-PLAN.vi.md` §4.4, 20B-01..04), started 2026-11-14.
> AI-assisted. Every CV number below is a **CV model-selection estimate on the 120 development slides** and a
> **protocol deviation** (see "Deviations"); none is a held-out result and none enters the 20C comparison table
> unless both people accept it when 19-S3 is signed.

## User decisions (verbatim, 2026-11-14)

| Question | Answer |
|---|---|
| K-04 failed on Kaggle (task config looked up in the wrong input): fix and launch? | "Fix and launch (Recommended)" |
| The shared `context_mil` base (19-S2b, TV3) does not exist: how to proceed? | "Mamba only, minimal stub" |
| 19-S3 is not signed by TV3: what does "train" mean now? | "Full CV now, as a deviation" |
| The dev-only labels CSV (120 rows) cannot satisfy the 150-row pins: how to unblock? | "Re-pin with a dev-subset proof (Recommended)" |
| (2026-11-19) The shared `context_mil` base now exists: keep the stub or switch? | "switch the runner to the shared context_mil base with mixer mamba, then launch the memory probe run" |

## Deviations (each must be named wherever a number from this track is quoted)

1. **19-S3 unsigned.** The pre-registration draft (`.planning/PHASE-19-S3-PRE-REG.draft.md`) is signed by Hung only; the
   plan's rule is that no labelled pilot/CV of a new variant runs before both sign. The variants, lr grid, tie rule,
   recipe and dropout used here are exactly those of the draft (R1, R2), so nothing was chosen after seeing results.
2. **Dev-subset re-pin.** The TV2 handoff removed the 30 held-out slides from every file, so the frozen pins (all bound
   to the 150-row label table `753356f0…`) cannot be met without re-introducing held-out rows. `wsi_ai.datasets.dev_subset`
   proves the handoff files are the development part of the pinned originals and writes dev-pinned copies:
   P1 every input matches the handoff `SHA256SUMS.txt`; P2 the frozen task config, split and registry name the same
   parents; P3 120 dev rows, 0 held-out rows, the same slides and extraction ids everywhere; **P4 `make_cv_split` on the
   120-row table recomputes all 15 fold units and the refit block of the frozen split exactly.** No frozen file is
   edited (ADR-72). The TV2 README itself says the sha checks must be relaxed for a re-run.
3. **Mamba adapter on the shared base (was: stub base).** Since 2026-11-19 the runner trains TV3's shared `context_mil`
   (19-S2b, ADR-74) with the registered `mamba` mixer (`ContextMambaMixer`: `d_model` = `hidden_dim`, unknown
   `mixer_config` keys refused). The adapter passes TV3's contract test (`test_context_mil_contract.py`) but is not yet
   reviewed by TV3; `context_mil_stub` is no longer used by the runner and can be deleted after that review.
4. **Own CV runner.** `experiments/run_context_cv.py` replaces `run_ablation.py` (whose preflight needs the 150-row pins,
   the V0 reference run and the pre-registration chain), but trains every unit through the same seam
   `wsi_ai.training.runner.run_cv_unit` with the same recipe (`train_paper_defaults.yaml`), folds and unit seeds.
5. **Pre-norm reading of "residual + LN".** The mixer is `x + Mamba_fwd(LN(x)) + flip(Mamba_bwd(flip(LN(x))))`
   (one shared pre-norm), the standard Mamba block layout; the draft's wording does not fix the LN position.

## What was built

| Item | File | Status |
|---|---|---|
| Hilbert order on grid cells (20B-01) | `src/ai/wsi_ai/models/hilbert.py` | I,S (`tests/test_hilbert.py`) |
| Bi-Mamba mixer, M1 / M1-uni / M1-pe (20B-02/03) | `src/ai/wsi_ai/models/mixers/mamba.py` | I,S (`tests/test_mamba_mixer.py`); kernel parity on Kaggle |
| Stub context-MIL model | `src/ai/wsi_ai/models/context_mil_stub.py` (+ factory, checkpoint) | I,S (`tests/test_context_mil_stub.py`) |
| Coordinates through the training seam | `src/ai/wsi_ai/training/runner.py` (`architecture_requires_coords`) | I,S (v1 suites unchanged) |
| Dev-subset proof + CLI | `src/ai/wsi_ai/datasets/dev_subset.py`, `experiments/datasets/tcga_nsclc/derive_dev_pins.py` | I,S; R on the real handoff (P1-P4 pass) |
| CV runner | `experiments/run_context_cv.py` | I,S; rehearsed locally on synthetic caches |
| Notebook prototype | `experiments/notebooks/phase20/20B-01_03_hilbert_mamba_mil.ipynb` | synthetic only |
| Kaggle CV notebook | `experiments/kaggle/k20b_mamba_cv/k20b_mamba_cv.ipynb` | — |

Parameter counts (in_dim 1024): M1 mixer 876,032 (two Mamba blocks 875,520 = the K-03a measurement, plus one
LayerNorm), total 1,204,996; M1-uni 438,272 / 767,236; M1-pe 884,480 / 1,213,444. All within the R1 budget
(mixer ≤ 1.0 M, total ≤ 1.5 M).

## K-04 (Phikon-v2 extraction) fixes found by a local rehearsal

The 2026-11-13 run failed at cell 3. Rehearsing cells 1-5 locally against the real `wsi-cohort-meta` dataset found
seven more defects, all fixed in `fix(19-05)` (84cd256) and the generator: task config looked up in the wrong input;
no `.sha256` sidecars in the handoff; the pinned Phase 7 manifests not under `--processed-dir`; `--features-out` outside
the runs directory; `min_patches` 50 not passed (registry drift); a 20 MB output guard that would have rejected every
feature cache; the dev-only label table failing every pin (→ the dev-subset proof); `LICENSE.pdf` expected next to the
weights (the acceptance record is `LICENSE_ACCEPTED.json`).

## Runs

- **K-20B probe (resource-only, 2026-11-19): `wsi-k20b-probe` v3 COMPLETE**, bundle `d026fa9`, Tesla T4 (14.56 GiB), synthetic
  tensors only (no feature, label or slide). v1 built the sm_75 wheels (causal-conv1d 370 s, mamba-ssm 380 s; re-hosted as the
  private dataset `wsi-wheels-t4`) and stopped on a pytest-output check; v2 stopped on an in-process `import wsi_ai`; both fixed
  (`81c46a8`, `d026fa9`). v3: saved wheels installed, contract tests and kernel-vs-reference parity passed (atol 2e-3), every
  Mamba case ran on the CUDA scan. Results file: `k20b/k20b_probe_results.json` of v3.

  One train step (forward, backward, AdamW), peak reserved GiB (19-S3 review item 2; T1 absent, TV3's):

  | N | P1 | P1-cls | M1 | M1-uni | M1-pe |
  |---|---|---|---|---|---|
  | 8192 | 0.137 | 0.137 | 0.455 | 0.303 | 0.459 |
  | 4096 | 0.086 | 0.082 | 0.268 | 0.188 | 0.271 |
  | 2048 | 0.047 | 0.047 | 0.162 | 0.113 | 0.162 |

  First N with no OOM and >= 2 GiB free for every model present: **8192** (the current recipe value), with >= 14.1 GiB free.
  This is a measurement for the 19-S3 decision, not an adopted N; T1 still has to be measured.
  Full-bag inference at 28,345 patches (eval mode): P1 0.221 GiB / 0.009 s, P1-cls 0.221 / 0.011, M1 0.730 / 0.068,
  M1-uni 0.674 / 0.043, M1-pe 0.758 / 0.069. (The first M1 train step took 6.0 s: one-time CUDA warm-up; later steps
  0.02-0.04 s. Timings are single steps, not the R4 seconds/slide method, which is still to be pinned.)

- **K-20B M1 run 1 (2026-11-20): `wsi-k20b-mamba-cv` v1 COMPLETE**, bundle `e845cad`, inputs `wsi-feat-phikon2-dev` v1 (K-04 120/120),
  2x Tesla T4, 0.29 h wall for setup + pilot + CV + analysis. Every number below is a **CV model-selection estimate on the 120
  development slides** and a **protocol deviation** (19-S3 unsigned; dev-subset re-pin; the Mamba adapter on the shared base not
  yet reviewed by TV3); no held-out slide was used (`test_access_count` 0); output identifier scan clean.

  | Step | Result |
  |---|---|
  | lr pilot (repeat 0, 5 folds per lr) | mean fold ROC-AUC 1e-4: 0.817 · 5e-4: 0.849 -> **lr 5e-4** (difference > 0.005) |
  | **M1 CV 5x3 at 5e-4 (15/15 units)** | **ROC-AUC 0.854 +/- 0.060, corrected 95 % CI [0.781, 0.927]** (corrected repeated-CV t, ratio 0.25) |
  | per-unit ROC-AUC | 0.708 - 0.951; repeat means 0.849 / 0.858 / 0.856 |
  | balanced accuracy / macro-F1 | 0.728 [0.626, 0.830] / 0.719 [0.615, 0.824] |
  | calibration (uncalibrated) | Brier 0.182, ECE (5 eq.-mass bins) 0.164, NLL 0.601 |
  | pooled out-of-fold ROC-AUC per repeat | 0.807 / 0.847 / 0.796 |
  | training | early stopping in 15/15 units; best epoch median 1 (range 1-4); epoch 8.5 s (median) |

  Reading notes: (1) the model reaches its best validation loss after 1-2 epochs and then overfits (unit r0f0: train loss
  0.67 -> 0.03 by epoch 7 while val loss rises from 0.31); the early-stopped weights are used. A refit by protocol v3 would use
  E = lower median best epoch = 1. (2) Pooled OOF AUC is lower than the mean fold AUC because it ranks slides scored by different
  fold models together. (3) V4's CV estimate (0.824 +/- 0.054 [0.759, 0.889]) is context only: no paired comparison has been run,
  and the pre-registered comparison for M1 is against P1-cls (not yet run) under the signed 19-S3 rules.

## Integration with the signed protocol (2026-11-21)

TV3's review (`.planning/PHASE-20A-SHARED-PIPELINE-REVIEW.md`) and the signed ADR-75 moved M1 onto the shared, protocol-checking
pipeline. `phase20b-mamba` now merges `phase19-shared` @ `f0acf86` (a merge, not a rebase: the branch is on GitHub):

- `experiments/run_context_cv.py` is TV3's runner (signed protocol, P1-cls run binding, pinned image and cache checks) plus
  the M1 / M1-uni / M1-pe variants and a `--scan-backend` option that only reaches the Mamba mixer config. No M1 pilot: the
  shared learning rate is 1e-4 from `experiments/configs/phase19_run_binding.json`.
- `training/runner.py`: TV3's inline 1.2 contract flags (the duplicate 20B helper removed); training datasets get grid cells
  when the configured mixer needs them; **evaluation now takes `with_coords` from the evaluated model** (TV3's review point),
  and training refuses datasets that disagree with the trained model. `ContextMambaMixer` declares `coord_unit = "grid"`.
- TV3's contract test fixture `CoordinateRequiredMixer` gains `coord_unit = "grid"`: since `118fd07` ContextMIL reads it, and
  the test already failed on `phase19-shared` alone (TV3 could not run tests on Windows).
- Tests: `test_runner_context_mil.py` 10 (evaluation from the model; mismatch refused), `test_context_mil_contract.py` 6,
  `experiments/tests/test_run_context_cv.py` 28 (the obsolete M1-pilot tests replaced: pilots are P1-cls only; P1-cls binding
  tie rule; Mamba variants build on the shared base; scan backend reaches Mamba configs only, through the real `_context`).
- New signed notebook `experiments/kaggle/phase20b_m1_cv/` (generated by `make_notebook.py` from TV3's signed baseline
  notebook): same bundle/image/split/cache/binding checks, plus saved-wheel install with sha256 and the kernel parity test;
  M1 15 folds sharded over T4 x2 at lr 1e-4. Kaggle kernel `honolulu0630/wsi-k20b-mamba-cv` (its pinned image is the ADR-75
  image `...fc720c15...`, checked in the 2026-11-20 run's environment record). `k20b_mamba_cv.ipynb` is superseded.

## M1 signed-protocol CV (ADR-75), Kaggle version 2, 2026-11-22

Private Kaggle notebook `honolulu0630/wsi-k20b-mamba-cv` version 2 (`experiments/kaggle/phase20b_m1_cv/`) completed all 15
development units (3 repeats x 5 folds). `run_config.json` records `protocol_status: signed` and no deviations. This is the M1
run eligible for the primary ADR-75 comparisons; the 2026-11-20 run (lr 5e-4, 0.854) stays a descriptive protocol deviation.

| Binding | Value |
|---|---|
| Code | `25fa18ae3012454cf2ac5a3271463c22616186c2` (`phase20b-mamba`) |
| Protocol SHA-256 | `7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799` |
| LR binding SHA-256 | `373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996` (shared lr 1e-4, P1-cls pilot) |
| Split SHA-256 | `1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e` |
| K-04 cache manifest SHA-256 | `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920` (dataset version 1) |
| Kaggle image | `...@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf`, 2x Tesla T4, torch 2.11.0+cu130 |
| Kernel | wheels sha256-checked, kernel-vs-reference parity passed; 26 passed, 1 skipped |

| Metric (15 units, CV model-selection estimate) | Mean +/- SD | Corrected 95 % CI |
|---|---|---|
| **ROC-AUC** | **0.8417 +/- 0.0623** | **[0.7664, 0.9169]** |
| Balanced accuracy | 0.7250 +/- 0.0784 | [0.6303, 0.8197] |
| Macro-F1 | 0.7185 +/- 0.0853 | [0.6156, 0.8214] |
| Brier (uncalibrated) | 0.2032 +/- 0.0575 | [0.1338, 0.2726] |
| ECE, 5 equal-mass bins (uncalibrated) | 0.1914 +/- 0.0888 | [0.0843, 0.2986] |

Per-unit ROC-AUC 0.743-0.972; repeat means 0.817 / 0.840 / 0.868. Early stopping in 15/15 units, best epoch median 2 (range 1-4),
median epoch 8.9 s; notebook 912 s, training stage 642 s. `test_access_count` 0; output identifier scan clean.

SHA-256 of the git-ignored run outputs (kept outside the repo; patient-level OOF files must stay uncommitted):
`runs/M1/lr1e-4/summary.json` = `5ae10666f94a1e0a6817e56db2163f112c474f4a124b9b03fbf73ca5d3ecf59c`;
`runs/M1/lr1e-4/run_config.json` = `b47470805d5f0a7c5654f236129978878690bd7c8228eb652945e40279f5fc11`;
`phase20b-m1-cv/run_manifest.json` = `bd8e54c5a59fe25fcfd3102cb0e448803baf40ee8d85f5cb739082b49ae9abb2`.

**Not claimed.** No paired comparison has been run, so nothing here says M1 is better or worse than P1-cls, T1 or V4. The 15 fold
checkpoints are CV artefacts: M1 has no refit, no calibration and no model-registry entry, and the held-out set was not opened.

## 20D-D3 — M1 refit for the experimental demo (2026-12-14, HungPham-VNU, AI-assisted)

Plan: `.planning/phases/20-transmil-vs-mambamil/20D-DEMO-PLAN.md` (Route 2, user decision 2026-12-13). Kaggle kernel
`honolulu0630/wsi-phase20d-m1-refit` **version 3** (2× Tesla T4, pinned image `…@sha256:fc720c15…71cacf`), code bundle
`honolulu0630/wsi-code-20d` v3 (`wsi-code-ef8fcf9.bundle`, SHA-256 `978a58e2…c02e`), inputs `wsi-cohort-meta`,
`wsi-feat-phikon2-dev` v1, `wsi-wheels-t4`, prior output `wsi-k20b-mamba-cv`. Development data only; held-out never mounted.
Output: git-ignored `data/kaggle-output-phase20d-m1-refit-v3/`.

| Item | Value |
|---|---|
| Refit epochs | 2 (lower median of the 15 CV best epochs) |
| Learning rate | 1e-4 (committed binding `373ccf14…`) |
| Temperature (pooled M1 OOF logits) | 3.0487 (equals the local 20D-01 notebook) |
| Chance-level guard | passed: train NLL 0.211 < 0.668, train balanced accuracy 0.92, inner-val AUROC 0.827 (sanity checks only, not a performance estimate) |
| Checkpoint | format 1.2, `context_mil` + `mamba`, `scan_backend: "kernel"` (equal to the signed CV run's model config, enforced by the refit script) |
| `checkpoint.json` SHA-256 | `85b8a4e0e603…` |
| `model_weights.pt` SHA-256 | `4378eeaf3244…` |
| Kernel vs reference scan, same weights | bags of 663 / 10 318 / 28 345 patches: max abs logit diff 1.19e-6 / 6.85e-7 / 2.86e-6, same argmax on all three (tolerance 2e-3) |
| Wall time | 247.6 s notebook, 42.8 s refit |
| Local verification | `~/.cache/wsi-gen/verify_m1_refit.py`: 29/29 checks (hashes, CV source pins, bundle, binding, protocol/split/cache pins, parity recomputed, no identifiers) |

Earlier versions, not used: v1 failed at cell 1 (bundle without a HEAD ref); v2 completed the refit but recorded
`scan_backend: "auto"` because the refit script did not pass the scan backend. That config differs from the signed CV run, and
"auto" would fall back silently on a host without `mamba_ssm`, so v2 was rejected (kept in git-ignored `-v2/` as a record).
Fixes: `ef8fcf9` (`--scan-backend`, model config must equal the CV run's), `684f943` (notebook), `2767c10`/`9ab20d9` (bundle and pins).
