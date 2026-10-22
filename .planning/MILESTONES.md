# Project Milestones: wsi-cancer-subtyping

## v0.3 WSI Foundation (Shipped: 2026-09-23)

**Delivered:** Local WSI viewer, tissue/patch processing and a frozen-encoder ABMIL feature/inference
pipeline with worker jobs and honest unavailable states.

**Phases completed:** 1–3 (executed before GSD adoption; see `docs/phase1-viewer.md`,
`docs/phase2-report.md`, `docs/phase3-report.md`)

**Key accomplishments:**
- OpenSlide + Deep Zoom + OpenSeadragon viewer with bounded handle pool and HTTP caching
- MPP-aware deterministic patch manifests with tissue detection and ROI selection
- Versioned atomic feature cache, gated ABMIL, checkpoint contract 1.0, trusted registry
- SQLite job store + worker subprocess; API process never imports torch

**Stats:** wsi_ai 207 · backend 88 · experiments 4 · vitest 16 · Playwright 1 tests passing

**Git range:** `02efb84` → `8b2dd35`

**What's next:** v1.0 ClinicGraphRAG-WSI (Phases 4–18) — see `.planning/ROADMAP.md`.
Real-data training (blocked in Phase 3) is resolved by Phases 6–7.

---
