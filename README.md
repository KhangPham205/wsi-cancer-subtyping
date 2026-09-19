# wsi-cancer-subtyping

Deep learning-based cancer subtyping from histopathological whole-slide images using multiple instance learning, with a focus on efficient image processing and interpretable predictions.

---

## Phase 1 — WSI Viewer

A local-first web app that opens genuine pyramidal whole-slide images (.svs,
.tif, .tiff) directly from the backend filesystem and displays them with
smooth pan/zoom in the browser. **No AI models, training, or inference** —
this phase establishes the WSI viewing infrastructure only.

**Stack:** FastAPI + OpenSlide + DeepZoom + Pillow + Pydantic (backend);
React + TypeScript + Vite + OpenSeadragon (frontend).

### Quick start

```bash
# Backend
cd src/backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload          # http://localhost:8000

# Frontend (separate terminal)
cd src/frontend
npm install && npm run dev             # http://localhost:5173
```

Place WSI files in `data/raw/` and open http://localhost:5173.

### API

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Liveness probe |
| `GET /api/slides` | List slide summaries |
| `GET /api/slides/{id}` | Slide metadata (dimensions, levels, mpp) |
| `GET /api/slides/{id}/slide.dzi` | Deep Zoom XML descriptor |
| `GET /api/slides/{id}/slide_files/{L}/{C}_{R}.jpeg` | Tile JPEG (OpenSeadragon-compatible) |

### Tests

```bash
cd src/backend && pytest                    # 28 passed, 2 skipped
cd src/frontend && npx vitest run           # 10 passed
cd src/frontend && npx playwright test      # 1 passed (browser integration)
```

### Documentation

- **[docs/phase1-viewer.md](docs/phase1-viewer.md)** — design decisions, API
  contract, coordinate conventions, test limitations, performance.
- **[.env.example](.env.example)** — backend configuration template.
- **[perf_results/phase1.json](perf_results/phase1.json)** — performance measurements.
