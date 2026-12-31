# Phases 19–20 report: pathology encoder, shared context-MIL, TransMIL vs MambaMIL

> **Scope.** This report combines Phase 19 (pathology encoder and the shared context-MIL base) and Phase 20 (TransMIL vs
> MambaMIL, sub-tracks 20A, 20B and 20C) up to 2026-12-07, branch `phase20c-compare`. It covers what was built, how it was
> run, which decisions were taken, the results and what is still open.
>
> **How to read the numbers.** Every ROC-AUC below is a **cross-validation (CV) model-selection estimate on the 120
> development slides** (5 folds × 3 repeats). None is a held-out result. The held-out split was never opened, and Kaggle never
> held it (`test_access_count: 0` in every run). No model is called better or worse than another here: the pre-registered
> paired comparisons (ADR-75) have not been computed yet (see §6).
>
> **Sources (they win over this summary on detail).** `.planning/PHASES-19-20-PLAN.vi.md`, `.planning/phases/19-*/`,
> `.planning/phases/20-transmil-vs-mambamil/` (`20A-TRANS-RUN.md`, `20A-HANDOFF.md`, `20B-MAMBA-RUN.md`,
> `20C-COMPARE-RUN.md`), `docs/DECISIONS.md` (ADR-74, ADR-75), the ADR 76 and ADR 77 drafts in `.planning/` (`PHASE-19-ADR…draft.md`,
> `PHASE-20A-ADR…draft.md`), `experiments/kaggle/README.md`, `experiments/kaggle/phase19_baseline_refit/RESULTS.md`,
> `experiments/configs/phase19_dev_pins.yaml` and `experiments/configs/phase19_run_binding.json`.

>
> **Update 2026-12-31.** This report stops at 2026-12-07 and is kept as written. The signed comparison was completed later: P1 reached a CV
> ROC-AUC of 0.921 (0.848-0.994) against V4's 0.824, Holm-adjusted p = 0.047, and P1 is now the app's default model. See
> [`phase24-abmil-p1.md`](phase24-abmil-p1.md).

---

## 1. Summary

| Question | Answer as of 2026-12-07 |
|---|---|
| Is the shared base done? | Yes. Phikon-v2 encoder spec, grid coordinates through training and inference, `context_mil` with a mixer registry, checkpoint 1.2, `attention.h5` 1.2, and the shared contract suite. ADR-74 is accepted. |
| Are the features extracted? | Yes. Phikon-v2 features for 120/120 development slides, `--verify-only` exit 0, private Kaggle dataset `honolulu0630/wsi-feat-phikon2-dev` version 1. One slide has a recorded 1-patch grid deviation. |
| Is the protocol fixed? | Yes. ADR-75 (pre-registration) is signed by both people; the shared learning rate `1e-4` is bound by the P1-cls pilot. |
| Which signed CV runs exist? | P1, P1-cls (TV3), T1 TransMIL (TV3), M1 MambaMIL (Hung), and the supplementary T1-orig. All 15/15 folds, same pins. |
| Has the comparison been run? | **No.** The comparison tool is built and tested (20C-01), but P1/P1-cls/T1 outputs and V4's per-unit CV are not yet on this host. Only a partial M1 + T1-orig run was done. |
| Can we say which model wins? | **No.** That needs the four Holm-adjusted paired comparisons of ADR-75. |

Signed-protocol CV results (mean ROC-AUC over 15 folds, corrected repeated-CV 95 % CI):

| Variant | Model | Role | ROC-AUC | 95 % CI |
|---|---|---|---:|---|
| V4 | Phase 9 dual-path ABMIL, ImageNet encoders (frozen v1) | reference | 0.824 | [0.759, 0.889] |
| P1 | ABMIL on Phikon-v2 | primary | done, not on this host | — |
| P1-cls | `context_mil` + `identity` mixer | primary | done, not on this host | — |
| **T1** | `context_mil` + real-grid TransMIL | primary | **0.8421** | [0.7571, 0.9272] |
| **M1** | `context_mil` + bidirectional MambaMIL | primary | **0.8417** | [0.7664, 0.9169] |
| T1-orig | square-grid TransMIL with CLS token | supplementary | 0.8208 | [0.7423, 0.8994] |

The intervals overlap widely. With 120 slides, a difference of a few hundredths of AUC cannot be read from the means alone.

---

## 2. Goal and plan

Phase 9 selected V4, a dual-path ABMIL on two ImageNet-22k encoders (CV ROC-AUC 0.824), and v1 froze it (ADR-72). Phases
19–20 ask two research questions on the same development cohort, without touching the released v1:

1. Does a **pathology foundation-model encoder** (Phikon-v2) beat the ImageNet encoders? → P1 vs V4.
2. Does **spatial context between patches** help, and is a Transformer (TransMIL) or a state-space model (MambaMIL) the
   better mixer? → T1 vs P1-cls, M1 vs P1-cls, T1 vs M1.

To make the comparison fair, both context models share one architecture and differ only in the **mixer**: same projection,
same class-specific attention head, same loss, training loop, folds, cache, image and learning rate.

```mermaid
flowchart LR
    G0["G0 handoff + K-01/02/03<br/>(env, Phikon-v2, Mamba kernels)"] --> S1["19-S1 contract<br/>ADR-74"]
    S1 --> S2["19-S2a coords (Hung)<br/>19-S2b ContextMIL (TV3)"]
    G0 --> K04["K-04 Phikon-v2 extraction<br/>(Kaggle, 120 dev slides)"]
    S2 --> S3["19-S3 pre-registration<br/>ADR-75"]
    S3 --> PIL["P1-cls LR pilot<br/>→ lr 1e-4 binding"]
    K04 --> PIL
    PIL --> B["19-05 P1 / P1-cls CV + refit"]
    PIL --> T["20A T1 / T1-orig CV (TV3)"]
    PIL --> M["20B M1 CV (Hung)"]
    B --> C["20C joint comparison<br/>(Holm, selection rule)"]
    T --> C
    M --> C
```

**Who did what.** Hung (HungPham-VNU): Phikon-v2 spec, coordinates (19-S2a), K-04 extraction, the ADR 76 draft, MambaMIL (20B)
and the 20C comparison CLI. TV3 (thành viên 3): `ContextMIL` and the contract suite (19-S2b), P1/P1-cls baselines and refit
(19-05), TransMIL T1 and T1-orig (20A), the ADR 77 draft. TV2 owns the development/held-out cohort handoff and V4's Phase 9
runs.

---

## 3. Process

### 3.1 Working method

- **GSD plan → execute.** Each plan was executed sequentially on the main tree, without plan-checker or verifier agents,
  all tests in the foreground. Each plan ends with a SUMMARY (19-01, 19-02, 19-03, 19-04, 19-07, 19-08); later work is
  recorded in run records (20A, 20B, 20C).
- **Notebook first** (user decision 2026-11-13). Each plan was first prototyped in a local Jupyter notebook under
  `experiments/notebooks/phase19/` or `phase20/` on synthetic or dev-only data, then ported to `src/ai` with tests. Two
  notebook findings changed the code: transformers 5.x renamed the Dinov2 keys (so the loader uses offline `from_pretrained`,
  not a raw `load_state_dict`), and the real level-0 stride is in the patch manifest's top-level `stride`, not in
  `extraction_config` (19-08).
- **Kaggle as the run host.** This machine writes code and tests. Every extraction and labelled CV run happens on Kaggle
  (2× Tesla T4, pinned image `…@sha256:fc720c15…`). Code reaches Kaggle as a git bundle in a private dataset; inputs are
  private datasets; outputs are downloaded to git-ignored `data/` folders and checked by SHA-256.
- **Sign-offs.** Approval checkpoints are auto-signed as HungPham-VNU under the standing instruction of 2026-10-22. That
  covers approvals only, never facts, live results or a teammate's signature. TV3's signatures were recorded only after TV3
  signed.

### 3.2 Timeline

| Date | Event |
|---|---|
| 2026-11-10 | Phikon-v2 licence (Owkin, non-commercial) accepted by HungPham-VNU. |
| 2026-11-12 | 19-01, 19-02, 19-08, 19-04, 19-03, 19-07 executed (coordinates, encoder spec, inference coords, drafts). Hung signs the 19-S1 contract. |
| 2026-11-13 | K-04 and K-04b notebooks authored; dev-only `summary_v1.json` stub approved to unblock K-04. |
| 2026-11-14 | 20B-01..03 (Hilbert order, Bi-Mamba mixer, stub base); K-04 fixed after a local rehearsal (8 defects). |
| 2026-11-15 | TV3 signs the contract: **ADR-74 accepted**; TV3 implements `ContextMIL` + identity mixer. |
| 2026-11-19 | K-20B resource probe (Mamba kernels on T4); M1 moved onto the shared `context_mil` base. |
| 2026-11-20 | **K-04 complete, 120/120**; grid deviation accepted; dataset v1 pinned. T1 mixer committed. M1 run 1 (deviation). Hung signs 19-S3. |
| 2026-11-21 | TV3 signs: **ADR-75 accepted**. P1-cls pilot binds lr `1e-4`. P1 + P1-cls full CV and refit. T1 run 1 (deviation). T1-orig mixer. |
| 2026-11-22 | Signed T1 CV (v3) and signed M1 CV (v2). M1 merged onto TV3's protocol-checking runner. |
| 2026-11-26 | 20C started: `phase20a-transmil` merged into `phase20c-compare`; comparison CLI and tests committed. |
| 2026-12-02 | T1-orig output downloaded; partial 20C run (M1 + T1-orig). |

---

## 4. Phase 19: what was built

### 4.1 Grid coordinates (19-01, 19-02, 19-08, 19-03)

Both mixers need each patch's position. Positions already existed in every feature cache's patch table; the work was to
carry them through the code without changing v1.

- **`models/coords.py`** (torch-free, numpy only): `grid_coords` turns level-0 patch origins into integer `(row, col)` cells
  relative to the bag minimum. A non-integer or duplicate cell raises `CoordinateGridError`; it is never rounded or
  deduplicated. `MissingCoordinatesError` is raised when a model needs coordinates and gets none.
- **Stride source (19-08 gap closure).** The first version read `extraction_config.stride_x/y`. The notebook showed that
  field is `None` on all 120 real dev manifests (0/120 worked). The fix reads the source patch manifest's top-level
  `stride {x, y}` (256–565 px; 120/120 worked). This also made 14 failing `experiments/` tests pass again.
- **Training path.** `FeatureBagDataset` returns `(embeddings, coords, label, slide_id)`; `coords` is `None` unless
  `with_coords=True`, so v1 training never reads a stride. The `max_instances` subsample uses the same indices for features
  and coordinates. `ABMIL.forward` takes keyword-only `coords` and ignores it; outputs are byte-identical (tested).
- **Inference path.** `predictor`, `batch_predict` and `pipeline` compute coordinates only when the loaded model has
  `requires_coords=True`.
- **`attention.h5` schema 1.2.** The frozen validator `inference/results.py` now also accepts 1.2 (adds `class_attention
  [N, C]`, column sums within 1e-4, `attention` equal to the predicted-class column within 1e-6). The writer stays 1.1 and
  `INFERENCE_PIPELINE_VERSION` stays `1.1.0`, so no v1 `inference_id` changes.

### 4.2 Phikon-v2 encoder (19-04)

- `phikon_v2` `EncoderSpec`: Dinov2 ViT-L/16 CLS, 1024-d, revision `2ae989a9…`, weights SHA-256 `261ae680…8569`
  (1 213 455 560 B), `config.json` pinned as an auxiliary file, licence `owkin-phikon-v2-nc` with acceptance required.
- Offline loader `features/hf_dinov2.py`: `HF_HUB_OFFLINE=1`, `from_pretrained(local dir, local_files_only=True)`, refuses to
  load unless missing/unexpected/mismatched keys are all empty.
- Dev-only pins go into a new file, `experiments/configs/phase19_dev_pins.yaml`, because the v1 task config is release-frozen.
- K-02a measurement (synthetic patches): fp16 vs fp32 cosine ≥ 0.99999; 76 patches/s at batch 32 and 2.0 GiB peak on the
  local RTX 3050 Ti.

### 4.3 Shared `context_mil` (19-S2b, TV3)

One architecture with a mixer registry (`identity`, `transmil`, `transmil_orig`, `mamba`). The mixer maps `[N, d]` tokens and
grid cells to `[N, d]` tokens; then a shared class-specific gated attention head gives per-class attention and logits.
`attention [N]` is the predicted class's map; `class_contribution` sums exactly to the logits. Checkpoint format 1.2 records
`mixer`, `mixer_config`, `requires_coords`, `coord_unit`, `ordering`, `supports_exact_contribution` and
`permutation_invariant`. V0–V5 checkpoints stay 1.1 and byte-identical. The contract suite
(`test_context_mil_contract.py`) runs over every registered mixer.

### 4.4 K-04: Phikon-v2 extraction on Kaggle (19-05)

- Resumable per-slide loop: GDC download → MD5 → extract on the pinned Phase 7 grid → verify → delete the slide. Run across
  several sessions (`wsi-k04-extract` v9 for 100 slides, then `wsi-k04-extract-s2`).
- A local rehearsal against the real handoff found eight defects before the real run (wrong input lookup, missing `.sha256`
  sidecars, manifests outside `--processed-dir`, output path, `min_patches` drift, a 20 MB output guard that would reject
  every cache, label pins that a 120-row table cannot meet, licence file location). All were fixed.
- **Result:** 120/120 slides, `--verify-only` exit 0; 600 manifest files, 5.29 GB; privacy scan of 730 files found 0
  identifiers. Dataset `honolulu0630/wsi-feat-phikon2-dev` v1, cache identity = SHA-256 of `k04/k04_manifest.json` =
  `0e1c4fe1…5920`.
- **Recorded grid deviation (accepted 2026-11-20).** On one slide, one borderline patch (tissue fraction exactly at the 0.1
  threshold) is rejected on Kaggle but was accepted on TV2's host: 2 555 → 2 554 patches (0.04 %). Most likely cause: different
  OpenSlide/Pillow/OpenCV versions move one mask pixel. Every geometry field is equal. Only this slide and these exact counts
  are accepted (`k04_grid_deviations_v1.json`, `dev_subset.accepted_grid_deviation`); any other mismatch still fails.

### 4.5 Dev-subset re-pin

TV2's handoff removed the 30 held-out slides, so the frozen pins (bound to the 150-row label table) cannot be met.
`wsi_ai.datasets.dev_subset` proves the 120-row files are the development part of the pinned originals: P1 handoff hashes
match, P2 the frozen config/split/registry name the same parents, P3 120 dev rows and 0 held-out rows, **P4 recomputing the CV
split on the 120 rows reproduces all 15 fold units exactly**. No frozen file is edited. Every CV notebook re-runs this proof.

### 4.6 Baselines P1 and P1-cls (19-05, TV3)

- **Learning-rate pilot** (P1-cls, repeat 0, 5 folds per rate): mean fold ROC-AUC 0.926 at `1e-4` and 0.908 at `5e-4` →
  **`1e-4`**. This AUC binds the rate only; it is not a model estimate. Binding:
  `experiments/configs/phase19_run_binding.json` (SHA-256 `373ccf14…`). 0.199 h notebook time.
- **Full CV**, P1 and P1-cls, 15/15 folds each at `1e-4`; 0.581 h notebook time; Kaggle `dinhtri950/wsi-phase19-baselines-cv`
  v1, manifest `240b4356…`. **Their AUC values are not recorded in this repository**; the outputs are private to TV3 (§6).
- **Refit** (development only): both refitted for 10 epochs (lower-median best epoch), temperature fitted on OOF logits
  (P1 1.444, P1-cls 1.472), chance-level guard passed. Temperature scaling did **not** improve the OOF Brier score (P1 0.1192 →
  0.1234; P1-cls 0.1241 → 0.1304); the temperatures are kept because the method was fixed in advance.

---

## 5. Phase 20: the two mixers and their runs

### 5.1 T1 TransMIL (20A, TV3)

- **Mixer:** hidden 256, two Nyström attention blocks (8 heads, 256 landmarks), depthwise 7/5/3 PPEG between them. Tokens are
  placed in their **real grid cells** (empty cells zeroed), PPEG runs on 128-cell tiles with a 3-cell halo, then tokens return
  to input order. 877 332 parameters.
- **T1-orig (supplementary):** the original paper's layout: tokens in input order on a square √N grid, a learned CLS token.
  It ignores real geometry, is not permutation-invariant, and its patch maps are approximate
  (`supports_exact_contribution=False`).
- **Resource probe** (real folds, T4): ~14 s/epoch, peak reserved 5 392 MiB of 14 912 MiB.

### 5.2 M1 MambaMIL (20B, Hung)

- **Ordering:** a Hilbert curve over the grid cells (`models/hilbert.py`), so neighbours on the slide stay near each other in
  the sequence.
- **Mixer:** bidirectional Mamba, `x + Mamba_fwd(LN(x)) + flip(Mamba_bwd(flip(LN(x))))` with one shared pre-norm. Variants:
  M1 (1 204 996 total parameters), M1-uni (one direction, 767 236), M1-pe (with positional encoding, 1 213 444). All within the
  budget (mixer ≤ 1.0 M, total ≤ 1.5 M).
- **Kernels:** `mamba_ssm` and `causal-conv1d` built from source for the T4 (sm_75), saved as the private dataset
  `wsi-wheels-t4`; kernel vs pure-PyTorch `mambapy` parity passed (atol 2e-3).
- **Resource probe** (synthetic, one train step at N = 8 192): M1 0.455 GiB peak reserved, P1/P1-cls 0.137 GiB. N = 8 192 was
  the first N that fits every model with ≥ 2 GiB free, and it became the shared training cap.

### 5.3 Signed-protocol CV results

All runs: signed protocol `7f6d4242…`, binding `373ccf14…` (lr `1e-4`), split `1809edae…`, cache `0e1c4fe1…`, the same
Kaggle image, dropout 0.25, training cap 8 192 patches, full-bag validation, 120 slides from 120 patients and 23 institutions,
15/15 folds, held-out access 0, identifier scan clean.

| | T1 | M1 | T1-orig (suppl.) |
|---|---:|---:|---:|
| **ROC-AUC** (mean ± SD) | **0.8421** | **0.8417 ± 0.0623** | 0.8208 ± 0.065 |
| Corrected 95 % CI | [0.7571, 0.9272] | [0.7664, 0.9169] | [0.7423, 0.8994] |
| Balanced accuracy | — | 0.7250 [0.6303, 0.8197] | — |
| Macro-F1 | — | 0.7185 [0.6156, 0.8214] | — |
| Brier / ECE (uncalibrated) | — | 0.2032 / 0.1914 | — |
| Median best epoch | — | 2 (range 1–4) | 2 |
| Median epoch time | — (median unit 99.30 s) | 8.9 s | 10.63 s |
| Max CUDA peak reserved | 5 392 MiB | — | 5 472 MiB |
| Notebook wall time (2× T4) | 1 052.5 s | 912 s | 873.5 s |
| Kaggle notebook | `dinhtri950/wsi-phase20a-signed-t1-cv` v3 | `honolulu0630/wsi-k20b-mamba-cv` v2 | `dinhtri950/wsi-phase20a-t1-orig-cv` v1 |

"—" means the value is not in the run records on this host.

Observations (descriptive, not conclusions):

- All models reach their best validation loss after 1–2 epochs and then overfit (M1 unit r0f0: train loss 0.67 → 0.03 by epoch
  7 while validation loss rises). Early-stopped weights are used.
- M1 per-fold ROC-AUC ranges 0.743–0.972; repeat means 0.817 / 0.840 / 0.868. The fold-to-fold spread is larger than the
  differences between models.
- T1 and M1 have nearly the same mean. T1-orig, which ignores real geometry, is lower, but the supplementary row is outside the
  Holm family and no paired test was run, so no claim follows.

### 5.4 Earlier runs: protocol deviations, descriptive only

Before ADR-75 was signed, both mixers ran a first CV with a model-specific learning-rate pilot. These are kept as recorded
deviations and do **not** enter the comparison:

| Run | Pilot | Selected lr | CV ROC-AUC | 95 % CI |
|---|---|---|---:|---|
| T1 run 1 (2026-11-21) | 0.825 @ 1e-4, 0.860 @ 5e-4 | 5e-4 | 0.8398 | [0.7247, 0.9549] |
| M1 run 1 (2026-11-20) | 0.817 @ 1e-4, 0.849 @ 5e-4 | 5e-4 | 0.854 | [0.781, 0.927] |

Why they are excluded: 19-S3 was unsigned, each model chose its own rate after seeing labelled results, and the split was
re-pinned before the proof was reviewed. The signed reruns at the shared `1e-4` replace them.

---

## 6. Phase 20C: joint comparison (in progress)

**Built:** `experiments/compare_context_mil.py` (commit `736aee1`), 15 tests (`3fac565`), prototype notebook
`experiments/notebooks/phase20/20C-01_compare_context_mil.ipynb`. Before any statistic it runs an integrity gate: signed, no
deviations, equal protocol/binding/split/cache/lr/image pins, 15/15 units, held-out access 0. Then it computes the four ADR-75
comparisons (corrected Nadeau–Bengio paired test, Holm across four p-values), the selection rule, and supplementary rows
outside Holm. 20C-01 was assigned to TV3; Hung built it so the comparison can run once inputs arrive. TV3 should review it
before its numbers are quoted.

**Run so far:** partial mode (`--allow-partial`) with M1 + T1-orig. Both pass the integrity gate together; the CLI reproduces
`summary.json` exactly (M1 0.8417 ± 0.0623). No primary comparison is computed; selection is `undetermined`.

**Blocked — inputs not on this host:**

| Input | Owner | Needed for |
|---|---|---|
| P1 and P1-cls CV outputs (`dinhtri950/wsi-phase19-baselines-cv` v1) | TV3 | all four comparisons |
| T1 signed CV output (`dinhtri950/wsi-phase20a-signed-t1-cv` v3) | TV3 | T1 vs P1-cls, T1 vs M1 |
| V4 Phase 9 per-unit CV (`variants/V4/cv/`) | TV2 | P1 vs V4 |
| Inference s/slide for each model, one method | both | tie-break only |

The Kaggle API denies `kernels.get` on TV3's private notebooks from this account. TV3 can add `honolulu0630` as a
collaborator, or pass the `runs/<variant>/lr1e-4/` folders privately. Per-unit OOF files hold patient-level rows and stay in
git-ignored `data/`.

**Next:** receive inputs → check hashes against `20A-HANDOFF.md` and the refit `RESULTS.md` → run all four comparisons → if the
rule selects a candidate other than V4, 20C-02 (refit + calibration) and possibly one held-out access → 20C-04 report and
ADRs 76/77/78.

---

## 7. Decisions

### 7.1 Architecture and recorded ADRs

| ADR | Status | Decision |
|---|---|---|
| **ADR-74** | Accepted (Hung 2026-11-12, TV3 2026-11-15) | One `context_mil` architecture with a mixer registry; keyword-only `coords` on every model; integer grid cells; shared class-specific head; full-bag context mixers with `max_full_bag` 32 768 (dev max 28 345); checkpoint 1.2; `attention.h5` 1.2 with no pipeline-version bump; frozen-file edits need equivalence evidence + freeze + approval; API process stays torch-free; shared contract suite. |
| **ADR-75** | Accepted (Hung 2026-11-20, TV3 2026-11-21) | Variants P1, P1-cls, T1, M1 (primary), V4 reference, T1-orig and Mamba ablations supplementary. Frozen bindings (cache, split, image, recipe, dropout 0.25, N = 8 192). LR grid {1e-4, 5e-4} chosen once on P1-cls, gap ≤ 0.005 → 1e-4. Four comparisons with Holm at α 0.05; a win needs adjusted p < 0.05 **and** a CI entirely on one side of 0. Selection rule and a single, conditional held-out access. |
| ADR 76 | Draft (`.planning/PHASE-19-ADR…draft.md`), Hung signed, awaiting TV3 | Phikon-v2 encoder, Owkin non-commercial licence, Kaggle as external run host, privacy rules, TCGA-overlap caveat for P1 vs V4. |
| ADR 77 | Draft (`.planning/PHASE-20A-ADR…draft.md`) | TransMIL T1 (real grid) and T1-orig (supplementary). Cannot enter `DECISIONS.md` before ADR 76 (contiguous numbering). |
| ADR 78 | Reserved | MambaMIL mixer; to be written in 20C-04. |

### 7.2 User and team decisions

| Date | Decision | Status |
|---|---|---|
| 2026-10-22 | Phase sign-offs by HungPham-VNU with auto-approval (approvals only, never facts or teammates' signatures) | Approved |
| 2026-11-10 | Phikon-v2 licence (Owkin, non-commercial) | Approved |
| 2026-11-12 | 19-S1 contract with defaults Q1–Q7; Hung's track proceeds before TV3's review; checkpoint version 1.2 (the plan's 1.3 was wrong) | Approved |
| 2026-11-13 | Notebook first, then code, in local Jupyter | Approved |
| 2026-11-13 | Minimal dev-only `summary_v1.json` stub (no counts, no test info) to unblock K-04 | Approved |
| 2026-11-14 | Fix K-04 and launch it | Approved |
| 2026-11-14 | MambaMIL on a minimal stub base while `context_mil` was missing | Approved |
| 2026-11-14 | Full M1 CV before 19-S3 was signed, as a recorded deviation | Approved |
| 2026-11-14 | Re-pin the 120-row handoff with a dev-subset proof | Approved |
| 2026-11-19 | Switch M1 to the shared `context_mil` base with mixer `mamba` | Approved |
| 2026-11-20 | K-04 slide-110 grid deviation with a ±1-patch tolerance | Approved |
| 2026-11-20 | T1 CV before 19-S3 was signed, as a recorded deviation (TV3) | Approved |
| 2026-11-21 | M1 on TV3's protocol-checking runner, shared lr, no own pilot | Approved |
| 2026-11-26 | Hung builds 20C-01 (assigned to TV3 in the plan) | Approved |

### 7.3 Engineering rules kept throughout

- **Release freeze (ADR-72).** Two frozen files changed, both additively: `inference/results.py` (accept 1.2) and
  `features/encoder_specs.py` (Phikon-v2 spec). Each has a `release freeze` entry and an approval line. No v1 identity
  (`model_id`, `weights_sha256`, `feature_id`, `inference_id`) changed.
- **Fail loudly.** Missing stride, missing coordinates, non-integer cells, too-large bags and pin mismatches all raise errors;
  nothing silently falls back to input order, truncation or a default.
- **Privacy.** No GDC ids or TCGA barcodes in logs, commits or docs; no held-out data on Kaggle (`WSI_EVAL_LOCKS_DIR` is an
  empty read-only directory); no encoder weights in Kaggle outputs or datasets; patient-level OOF files never committed.

---

## 8. Testing and verification

| Check | Result |
|---|---|
| `src/ai` full suite (latest recorded, 2026-11-26 after the 20C merge) | all pass except **2 host-environment failures**: `timm` not installed, and the editable `wsi-ai` metadata reads 0.2.0 instead of 1.0.0. Both pre-date Phase 19. Earlier counts: 5 528 (19-02), 5 567 (19-08), 5 583 (19-03) passed. |
| New suites | `test_grid_coords.py` 30, `test_abmil_identity_coords.py` 5, `test_inference_coords.py` 16, `test_encoder_specs_phikon.py` 11, `test_hf_dinov2.py` 10 (+1 skip), `test_context_mil_contract.py` 6, `test_runner_context_mil.py` 10, `test_run_context_cv.py` 28, `test_compare_context_mil.py` 15, plus Hilbert, Mamba, TransMIL and dev-subset suites. |
| `experiments/` subset | 322 passed, 2 skipped (19-08). |
| Kaggle synthetic checks | ContextMIL contract, T1 contract + smoke training, T1-orig contract, Mamba kernel parity: all passed. |
| `release check` | **Not green.** Check 2 needs a reachable Ollama and is recorded as deferred; checks on V0/V4 weights are unavailable on this host (no registered checkpoints). |

---

## 9. Open items

1. **20C primary comparisons**: get P1, P1-cls, T1 outputs from TV3 and V4 per-unit CV from TV2; run the four comparisons
   and the selection rule.
2. **D10(a) equivalence evidence** for the two frozen-file edits: the K-04b notebook (V0/V4 base vs PR on 3 dev slides,
   within 1e-6) is authored but its run is not recorded; 19-06 has no SUMMARY yet.
3. **`release check`** stays not green until it runs on a host with Ollama and the V0/V4 artefacts.
4. **ADRs**: TV3 signs ADR 76, then ADR 76 → ADR 77 → ADR 78 go into `docs/DECISIONS.md` in order.
5. **Reports**: TV3's `docs/phase19-report.md` and the final `docs/phase20-report.md` (20C-04) are not written yet; this file is
   an interim combined record, not a replacement for them.
6. **Reviews**: TV3 to review the Mamba adapter on the shared base and the 20C CLI; then delete `context_mil_stub`.
7. **Not yet measured**: inference seconds/slide with one shared method; final T1-orig parameter count in the 20C table.
8. **Not started**: 20C-02 (refit + calibration of a selected candidate), 20C-03 (backend/UI for per-class attention layers),
   20C-05 (conditional held-out access), UNI / P2, Mamba ablation CV runs.
9. **Requirements**: CTX-02, PFM-03 and PRE-01 stay unchecked in `REQUIREMENTS.md` until their remaining plans finish.
