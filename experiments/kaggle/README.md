# Kaggle notebooks (Phases 19–20)

Kaggle (GPU T4 ×2) is the official run host for Phase 19–20 feature extraction and CV runs; this machine writes code and
tests. Plan: `.planning/PHASES-19-20-PLAN.vi.md` (§4.2 tasks K-01..K-06, §6 Kaggle operations).

| Notebook | Task | Owner | What it does |
|---|---|---|---|
| `k01_env/k01_env.ipynb` | K-01 | Hung | clones the code bundle, installs `wsi_ai[ml,dev]` + `openslide-bin`, lays out the `WSI_*` workspace, checks the 526 handoff files, runs the `src/ai` suite, writes `env.json` |
| `k02a_phikon/k02a_phikon.ipynb` | K-02 (part a) | Hung | synthetic patches only: downloads Phikon-v2 at the pinned revision into scratch (sha256-checked, licence accepted 2026-11-10), checks fp16-autocast parity, measures patches/s on 1 and 2 T4s, estimates GPU hours for the 1 225 601 dev patches |
| `k03a_mamba/k03a_mamba.ipynb` | K-03a | Hung | synthetic tensors only: builds `causal-conv1d` + `mamba-ssm` from source for sm_75 (no torch 2.11 wheels), checks kernel parity, installs the pure-PyTorch `mambapy` fallback, benchmarks a bidirectional d=256 mixer at the median / p90 / max dev bag (10 302 / 17 758 / 28 345) |
| `k04_extract/k04_extract.ipynb` | K-04 | Hung | per-slide GDC download (TV2 `summary_v1.json` gate) → pinned-grid Phikon-v2 extract (`prepare_features.py --encoder-id phikon_v2 --partition dev --extractions-in … --split-file …`) → `--verify-only` N/N, resumable with `done.json` markers; writes `wsi-feat-phikon2-dev` (120 slides, N/N verified) |
| `k04b_equiv/k04b_equiv.ipynb` | K-04b | Hung | D10(a) equivalence evidence (19-06): V0/V4 base-vs-PR on the same caches of 3 dev slides (probs and attention within 1e-6, identical argmax, 1.1 validator verdict identical); *CPU-only* (no accelerator); gated on the slide caches (same TV2 handoff blocker as K-04); generator `~/.cache/wsi-gen/make_k04b.py` |

## Inputs (private datasets, owner `honolulu0630`, shared with TV3 as viewer)

| Dataset | Mounted at | Content |
|---|---|---|
| `wsi-code` | found by search (`**/wsi-code-*.bundle`) | `wsi-code-<sha>.bundle`: one dataset version per commit used in an official run |
| `wsi-cohort-meta` | `…/cohort-meta/data/` (found by search) | dev-only cohort metadata (`raw/`, `splits/`, `processed/`), `dev_file_ids.txt`, `handoff-SHA256SUMS.txt` |
| `wsi-models-v1` | `…/{checkpoints-v0-v5,phase9-ablation-run}/` (found by search) | V0–V5 checkpoints and the Phase 9 ablation run |

Kaggle extracted the uploaded `.tar` files into folders named after them, and it chooses the mount root itself (not always `/kaggle/input/<slug>/`), so notebooks locate inputs with a recursive search under `/kaggle/input` and record the result in `env.json`. Verify with `handoff-SHA256SUMS.txt`.

K-04 writes `/kaggle/working/wsi-feat-phikon2-dev` (the 120 dev slides, `--verify-only` N/N: each slide's `<extraction_id>/patch_manifest.json` plus the `patches.h5` coordinate table next to `features/`); the saved version becomes the private dataset `wsi-feat-phikon2-dev`.

## Rules

- **Nothing about the test split is on Kaggle.** `WSI_EVAL_LOCKS_DIR` points at an empty read-only directory, so every
  held-out command fails.
- **Identifiers:** the cohort metadata holds GDC file and case ids and TCGA barcodes. It is copied only to scratch
  (`/tmp/wsi`, not saved with a notebook version); logs print counts and paths only; each notebook scans its
  `/kaggle/working` outputs for barcodes and UUIDs before it ends.
- **Weights:** encoder weights (Phikon-v2, UNI) are downloaded inside the notebook into scratch and never written to
  `/kaggle/working` or to a dataset. UNI uses each person's own Hugging Face token from Kaggle Secrets.
- **Licences:** V1, V3, V4, V5 carry the ConvNeXtV2 CC-BY-NC-4.0 restriction; anything derived from Phikon-v2 carries the
  Owkin non-commercial ShareAlike terms (plan §4.1, G0-06).
- **Environment:** pin each notebook's environment (Settings → Environment → *Pin to original environment*) before an
  official run, and keep the `env.json` of that run.

## Running a notebook

Website: *Create → New Notebook → File → Import notebook*, attach the three datasets, set *GPU T4 ×2* and *Internet on*,
*Run All*, then *Save Version*. CLI (uses GPU quota): `kaggle kernels push -p experiments/kaggle/k01_env`, then
`kaggle kernels status honolulu0630/wsi-k01-env` and `kaggle kernels output honolulu0630/wsi-k01-env -p <dir>`.
TV3 runs a copy under their own account: change `id` in `kernel-metadata.json` to their username.
