# Developer Guide

> Verified commands as of 2026-09-23. Run from the repository root unless noted.

## Prerequisites

| Requirement | Version | Check |
|-------------|---------|-------|
| Python | ≥3.11, <3.15 (verified 3.12.3) | `python3 --version` |
| Node.js | ≥18 | `node --version` |
| libopenslide0 | 3.4.1 | `openslide-show-properties` or backend health |
| NVIDIA driver + GPU | optional (verified RTX 3050 Laptop 4 GB, driver CUDA 13.2) | `nvidia-smi` |

```bash
sudo apt install openslide-tools libopenslide0      # Debian/Ubuntu
brew install openslide                              # macOS
```

## Python environment (one venv for API, worker, and experiments)

```bash
cd src/backend
python -m venv .venv
.venv/bin/pip install -e "../ai[ml,dev]" -e ".[dev]"   # wsi-ai (+PyTorch) and backend
.venv/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

`wsi-ai[ml]` installs PyTorch/torchvision (verified torch 2.14.0+cu130). The
FastAPI process does not import torch; worker processes and experiments do.

### Encoder weights (explicit, one-time)

```bash
src/backend/.venv/bin/python -m wsi_ai.features.weights download \
    --encoder resnet50_trunc_imagenet --dest data/models/encoders
src/backend/.venv/bin/python -m wsi_ai.features.weights status --dest data/models/encoders
```

Downloads torchvision `IMAGENET1K_V1` ResNet-50 (102 MB, BSD-3) and verifies
its SHA-256 prefix. This is an ImageNet engineering baseline, not a pathology
foundation model. The loader never downloads implicitly.

## Frontend setup

```bash
cd src/frontend && npm install     # postinstall copies OSD nav images
```

## Running

```bash
# Terminal 1 — backend (http://localhost:8000); also starts the AI job dispatcher
cd src/backend && .venv/bin/uvicorn app.main:app --reload
# Terminal 2 — frontend (http://localhost:5173, proxies /api → :8000)
cd src/frontend && npm run dev
```

Workflow in the UI: select slide → Processing: detect tissue → (ROI) → Extract &
Save → AI Analysis: Extract features → select model → Run prediction. Without a
registered trained checkpoint the panel shows "Model unavailable —
training/checkpoint required."

## Configuration (`WSI_` prefix; copy `.env.example` to `src/backend/.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `WSI_DATA_DIR` | `../../data/raw` | Slide directory |
| `WSI_PROCESSED_DIR` | `../../data/processed` | Manifests, feature caches, inference results |
| `WSI_MODELS_DIR` | `../../data/models/checkpoints` | Trusted MIL checkpoint registry |
| `WSI_ENCODER_WEIGHTS_DIR` | `../../data/models/encoders` | Installed encoder weights |
| `WSI_JOBS_DIR` | `../../data/jobs` | SQLite job store + worker logs |
| `WSI_AI_DEVICE` | `auto` | `auto` / `cpu` / `cuda` (explicit `cuda` never falls back silently) |
| `WSI_AI_PRECISION` | `auto` | `auto` (fp16 autocast on CUDA, fp32 on CPU) / `fp32` / `fp16` / `bf16` |
| `WSI_AI_BATCH_SIZE` | `32` | Encoder batch size |
| `WSI_AI_NUM_WORKERS` | `2` | DataLoader workers per job |
| `WSI_AI_MAX_CONCURRENT_JOBS` | `1` | Concurrent worker processes |
| `WSI_AI_WORKER_ENABLED` | `true` | Start the dispatcher with the app |
| `WSI_ALLOW_SYNTHETIC_MODELS` | `false` | Tests only |
| `WSI_TILE_SIZE`, `WSI_JPEG_QUALITY`, `WSI_MAX_OPEN_SLIDES`, `WSI_CORS_ORIGINS` | see `.env.example` | Phase 1 |

Relative paths resolve against the backend working directory (`src/backend`).

## Testing

```bash
cd src/ai && ../backend/.venv/bin/python -m pytest            # wsi_ai: 207 passed
cd src/backend && .venv/bin/python -m pytest                  # 119 passed (incl. 13 real-SVS, 29 repo-hygiene)
cd experiments && ../src/backend/.venv/bin/python -m pytest tests   # 60 passed
cd src/frontend && npx vitest run                             # 16 passed
cd src/frontend && npx tsc --noEmit && npx vite build         # clean / success
cd src/frontend && npx playwright test                        # 1 passed (uses dist/: build first)
```

- Real-SVS tests run when `data/raw/*.svs` exists; Phase 3 real tests also need
  the encoder weights and a saved Phase 2 manifest (created by
  `test_phase2_real_svs.py`).
- Tests that need encoder weights or CUDA skip with an explicit reason otherwise.
- All synthetic fixtures (tiny CNN, random-init checkpoints, synthetic feature
  caches) verify software behavior only — never classification performance.

## Data policy

`data/` is local-only: slides, derived artifacts, weights, indexes, databases,
reviews, staging and spike outputs are never committed. The only tracked file
is `data/raw/README.txt`. `src/backend/tests/test_repo_hygiene.py` proves it
(`git check-ignore --no-index` plus `git ls-files data/`); API responses carry
IDs, never filesystem paths (ADR-26).

## Experiments

See `experiments/README.md` (prepare features → train → register).

## Feasibility spikes

Phase 4 measurement scripts live in `experiments/spikes/` (see its `README.md`).
They are not product code; results are `spike-result/1.0` JSON in
`experiments/benchmarks/`, guarded by `experiments/tests/test_benchmark_json_hygiene.py`.

```bash
# Install sequence (after review; the user approves installs): dry-run with constraints first
cd src/backend && .venv/bin/pip install --dry-run \
  -r ../../experiments/spikes/requirements-spikes.txt -c ../../experiments/spikes/constraints-spikes.txt
# review: torch 2.14.0+cu130, torchvision 0.29.0+cu130, numpy 2.5.3, pydantic 2.13.5 must not change; then rerun without --dry-run
# Run (from any CWD, always the shared venv)
src/backend/.venv/bin/python experiments/spikes/<script>.py --out experiments/benchmarks/<name>.json
```

- Measurement hygiene (D-20): serialized sessions, no test suite / build / pip /
  download during a window; GPU spikes refuse below 3.5 GiB MemAvailable.
- Outputs: committed JSON only inside `experiments/benchmarks/`; local artifacts
  (selections, downloads, PDFs) only under `data/spikes/` or a `WSI_*` directory.

## Benchmarks

```bash
cd src/backend
.venv/bin/python scripts/perf_check.py                                   # Phase 1
.venv/bin/python ../../experiments/benchmarks/benchmark_feature_extraction.py \
  --slide ../../data/raw/CMU-1.svs --manifest ../../data/processed/<slide_id>/<extraction_id> \
  --weights-dir ../../data/models/encoders --output ../../perf_results/phase3_feature_extraction.json
.venv/bin/python ../../experiments/benchmarks/viewer_responsiveness.py \
  --data-dir ../../data/raw --manifest ../../data/processed/<slide_id>/<extraction_id> \
  --weights-dir ../../data/models/encoders
```

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `encoder_unavailable` (409) | Weights not installed / checksum mismatch | Run the weights download command |
| `model_unavailable` (404) | No trained checkpoint in `WSI_MODELS_DIR` | Train + `experiments/register_model.py` |
| `stale_patch_manifest` (409) | Slide file changed after Phase 2 extraction | Re-run Extract & Save |
| Job `failed` / `cuda_out_of_memory` | Batch too large for VRAM (after split retries) | Lower `WSI_AI_BATCH_SIZE`, use fp16, or `WSI_AI_DEVICE=cpu` |
| Job `failed` / `device_unavailable` | `cuda` requested without a usable GPU | Use `auto` or `cpu` |
| Job `failed` / `interrupted` | Backend restarted while the job ran | Submit again (cache/result reuse is automatic) |
| Worker details | — | `data/jobs/logs/<job_id>.log` |
| `ModuleNotFoundError: openslide` | libopenslide missing | Install the system package |
| Playwright: no tiles | OSD renders to canvas | Test asserts network requests (see `global.css` notes) |

## Notes

- CPU feature extraction works but is slow (measured ~19 patches/s vs ~500 on
  the RTX 3050); a 5k-patch slide takes minutes on CPU.
- Production deployment, multi-user operation, and very large slides under
  sustained load are not verified.
