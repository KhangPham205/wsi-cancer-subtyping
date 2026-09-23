# wsi-cancer-subtyping

Cancer subtyping from histopathological whole-slide images (WSI) with multiple
instance learning — a university medical-image-processing software project.

## Status (2026-09-23)

| Phase | Status |
|-------|--------|
| 1 — WSI Viewer (OpenSlide + Deep Zoom + OpenSeadragon) | ✅ implemented |
| 2 — Image processing (tissue detection, ROI, patch manifests) | ✅ implemented |
| 3 — Feature extraction, ABMIL training, WSI-level inference | ✅ engineering implemented and verified on a real SVS · ⛔ real supervised training blocked (no labeled dataset; no trained checkpoint) |
| 4 — Visualization & evaluation · 5 — Performance & packaging · 6 — Data management & usability | future |

The app never shows invented predictions: without a trained checkpoint it
reports "Model unavailable — training/checkpoint required." The bundled
encoder is an ImageNet-pretrained engineering baseline, not a pathology
foundation model.

## Quick start

```bash
cd src/backend
python -m venv .venv
.venv/bin/pip install -e "../ai[ml,dev]" -e ".[dev]"
.venv/bin/python -m wsi_ai.features.weights download \
    --encoder resnet50_trunc_imagenet --dest ../../data/models/encoders   # optional, for AI features
.venv/bin/uvicorn app.main:app --reload                                    # http://localhost:8000

cd src/frontend && npm install && npm run dev                              # http://localhost:5173
```

Place WSI files (`.svs`, `.tif`, `.tiff`) in `data/raw/`.

## Documentation

- [`AGENTS.md`](AGENTS.md) — entry point for contributors and AI agents
- [`docs/PLAN.md`](docs/PLAN.md) — roadmap and phase status · [`docs/TODO.md`](docs/TODO.md) — task status
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, data flows, API
- [`docs/DEV_GUIDE.md`](docs/DEV_GUIDE.md) — setup, configuration, tests, troubleshooting
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — architectural decisions
- [`experiments/README.md`](experiments/README.md) — preparing features, training, registering models
- Phase reports: [`phase1-viewer.md`](docs/phase1-viewer.md), [`phase2-report.md`](docs/phase2-report.md), [`phase3-report.md`](docs/phase3-report.md)
