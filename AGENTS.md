# AGENTS.md — AI Coding Entry Point

> **Reading order:** this file → `docs/TODO.md` → task-specific docs.
> For milestone v1.0 work, also read `.planning/STATE.md` → `.planning/ROADMAP.md`, then
> `.planning/phases/<NN-*>/<NN>-CONTEXT.md` for the phase in hand.
> Verify code before modifying; docs are navigation aids, not proof.

## Project

Cancer subtyping from histopathological whole-slide images (WSI). Roadmap
(canonical: `docs/PLAN.md`):
1. WSI Viewer ✅
2. WSI Image Processing ✅ (tissue detection, ROI, patches)
3. Feature Extraction, MIL & Inference ✅ engineering · real-data training done in Phase 7 (below), held-out test pending Phase 16
4–18. **Milestone v1.0 "ClinicGraphRAG-WSI"** (planned 2026-09-28; Phases 4–5 done, Phase 6
   TCGA-NSCLC cohort acquired and QC-complete: 150 slides, DATA-06 Partial; Phase 7: V0 trained,
   calibrated and registered under pre-registered protocol v3, its CV model-selection estimate is
   ROC-AUC 0.739 (corrected 95 % CI 0.624-0.855), held-out test not yet evaluated and pending Phase 16;
   report `docs/phase7-report.md`, ADR-36..38; Phase 8: ConvNeXtV2-T and Swin-T features extracted for all
   150 cohort slides next to the ResNet-50 caches, N/N, no classification claim for any encoder; report
   `docs/phase8-report.md`, ADR-39) — re-implements
   `docs/s44163-026-01492-w.pdf` on WSI:
   - TCGA-NSCLC data;
   - dual-path fusion MIL;
   - an LLM/RAG layer with safety rules;
   - Insight, Q&A and a PDF report;
   - evaluation.

   **Plan: `.planning/ROADMAP.md`** (GSD). State: `.planning/STATE.md`. Decisions:
   `.planning/research/SUMMARY.md`. Supersedes the old future Phases 4–5.
v2. Data Management & Usability (future: upload, dataset management, history)

## Tech stack (verified 2026-09-23)

| Layer | Stack |
|-------|-------|
| Backend | FastAPI + OpenSlide + DeepZoom + Pydantic v2; SQLite job store; worker subprocesses |
| Frontend | React 18 + TypeScript + Vite 5 + OpenSeadragon 4.1 |
| AI | `wsi_ai`: OpenCV/scikit-image/NumPy/HDF5; `[ml]` extra: PyTorch 2.14 + torchvision |
| Tests | pytest (wsi_ai, backend, experiments), vitest, Playwright |
| Runtime | Python ≥3.11,<3.15 · Node 18+ · libopenslide0 3.4.1 · optional CUDA GPU |

## Repository map

```
src/backend/app/        FastAPI: core/config.py, schemas/, services/, api/routes/, errors.py, main.py
  services/             slide_registry, slide_manager, tile_service, tissue_service,
                        patch_service, analysis_service (Phase 3), job_service (Phase 3)
src/backend/tests/      196 passed, 0 skipped (incl. real-SVS tests, the real V0 test and repo-hygiene; Phase 8 start 177)
src/ai/wsi_ai/          imaging/ features/ models/ tasks/ training/ evaluation/ inference/ workers/ runtime/
                        datasets/ (TCGA-NSCLC cohort, Phase 6), privacy.py (identifier scans)
                        evaluation/refit_rule.py (protocol-v3 fixed-epoch refit rule + chance-level guard, ADR-38)
src/ai/tests/           1586 passed, 1 skipped (Phase 8 start 1427 + 1)
src/frontend/src/       features/{wsi-viewer,processing,analysis,...}, services/api.ts
experiments/            prepare_features.py, train_mil.py, register_model.py, configs/, benchmarks/, spikes/, tests/,
                        datasets/tcga_nsclc/ (cohort CLIs)
                        Phase 7: freeze_cv_split.py, run_cv.py (+ --pilot-g, --record-pilot-g, --record-refit-rule),
                        analyze_cv.py, refit_model.py, register_model.py --dry-run (prints the exact card, writes nothing)
docs/                   PLAN, TODO, ARCHITECTURE, DECISIONS, DEV_GUIDE, phase reports
data/ (local-only)      everything git-ignored except data/raw/README.txt (test_repo_hygiene.py)
```

## Critical conventions

- **Formats:** `.svs`, `.tif`, `.tiff`. **Coordinates:** level-0 WSI pixels, top-left origin.
- **IDs, never paths, in APIs:** `slide_id` (`wsi_ai.slide_identity`), `extraction_id`,
  `feature_id`, `model_id`, `inference_id`, `job_id`.
- **MPP/magnification** from metadata only; never assume 40× or level = magnification.
- **One implementation:** algorithms/models live in `wsi_ai`; backend orchestrates,
  `experiments/` imports. The FastAPI process must not import torch (tested).
- **Heavy AI work** runs only in worker processes (`wsi_ai.workers.analysis_worker`),
  each owning its OpenSlide handles and CUDA context; max 1 concurrent by default.
- **Phase 2 manifests** are read/written only via `wsi_ai/imaging/patch_manifest.py`.
- **Feature caches** are keyed by slide version + manifest fingerprint + encoder weights
  + preprocessing; written atomically; row i == manifest row i.
- **Encoders (Phase 8, three registered; none is a pathology foundation model):**
  `resnet50_trunc_imagenet` (default, 1024-d, BSD-3, the V0 baseline),
  `convnextv2_tiny_in22k_imagenet` (768-d, **CC-BY-NC-4.0, non-commercial use only**) and
  `swin_tiny_in22k_imagenet` (768-d, MIT). Weights are installed explicitly with
  `python -m wsi_ai.features.weights {download,accept,status}`, never auto-downloaded and never
  committed. ConvNeXtV2 needs `--accept-license cc-by-nc-4.0` (or `weights accept`), recorded in a
  sha-bound, git-ignored `LICENSE_ACCEPTED.json`; **the non-commercial restriction propagates to
  every checkpoint trained on its features**. `timm` and `safetensors` are in the `[ml]` extra only,
  imported lazily inside worker processes (the API stays torch- and timm-free). Several caches of one
  extraction are produced by `extract_features_multi` (one patch read, one cache per encoder,
  every cache is finalised before any is published; an error between publishes can leave a subset,
  each individually valid and reused on rerun); the API takes `encoder_ids` (legacy `encoder_id` still
  accepted) and refuses multi-encoder prediction until Phase 9.
- **Models:** only from the trusted registry (`WSI_MODELS_DIR`), `weights_only` loading,
  contract-checked. No trained model → "Model unavailable — training/checkpoint required."
- **Labels:** explicit task config + validated CSV; never inferred; patient-grouped splits;
  test set evaluated once. Synthetic fixtures must never be reported as performance.
- **TCGA names/paths never exposed; outputs use `patient_key`; public payloads go through
  `wsi_ai.privacy`.** Barcodes, GDC UUIDs and slide file names exist only under
  `data/raw/tcga_nsclc/**` and in memory; docs, committed files, CLI output and API bodies carry
  counts, `slide_id` and `patient_key` (`wsi_ai.tasks.labels.patient_key`). The acknowledgement
  and citation texts come from `wsi_ai.datasets.tcga_nsclc` constants, never retyped.
- **Paths come from `WSI_*` (absolute only) or the repo root (`wsi_ai.runtime.paths`);
  never CWD-relative.** Probe: `python -m wsi_ai.runtime.paths --json`.
- **Every GPU consumer holds the lease** (`gpu_session`: lease, unload Ollama, headroom,
  CUDA init); `gpu_busy` (exit 5), never a silent CPU fallback.

## Development commands (verified)

```bash
cd src/backend && .venv/bin/pip install -e "../ai[ml,dev]" -e ".[dev]"
.venv/bin/python -m wsi_ai.features.weights download --encoder resnet50_trunc_imagenet --dest ../../data/models/encoders
cd src/backend && .venv/bin/python -m pytest              # 196 passed (incl. the real V0 test; it skips when no V0 is registered)
cd src/ai && ../backend/.venv/bin/python -m pytest        # 1586 passed, 1 skipped (test_filelock.py:133, Linux reads /proc)
cd experiments && ../src/backend/.venv/bin/python -m pytest tests   # 475 passed
cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build   # 28 passed
cd src/frontend && npx playwright test                    # 1 passed
cd src/backend && .venv/bin/uvicorn app.main:app --reload # + npm run dev in src/frontend
```

TCGA-NSCLC cohort CLIs (Phase 6; flags, order and operating rules in `docs/dataset-tcga-nsclc.md`, decision ADR-35):

```bash
experiments/datasets/tcga_nsclc/build_selection.py {freeze,frame,draw,verify}   # metadata freeze, frame, draw [--dry-run], byte-verify
experiments/datasets/tcga_nsclc/probe_headers.py   {run,finalize}               # remote header probe (Range reads)
experiments/datasets/tcga_nsclc/download.py        {fetch,status,prune}         # resumable MD5-verified download; prune never deletes
experiments/datasets/tcga_nsclc/qc_slides.py       {run,add-failure,finalize}   # QC, Phase 7 failure intake, honest finalize
```

Details: `docs/DEV_GUIDE.md`, `experiments/README.md`.

## Updating context

- After a milestone: update `docs/TODO.md` + only the docs affected.
- If code and docs disagree: inspect code, fix the discrepancy, update docs.
- One source of truth per topic; link instead of duplicating.
- Never commit secrets, patient data, slides, embeddings, or checkpoints.
