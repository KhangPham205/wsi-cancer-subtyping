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

- **K-20B probe (resource-only, 2026-11-19):** `wsi-k20b-probe`, cells 1-4 of K-20B on synthetic tensors: `mamba-ssm` wheels,
  kernel parity, the 19-S3 review item-2 N ladder and full-bag inference. Memory/time only; result below when it completes.
