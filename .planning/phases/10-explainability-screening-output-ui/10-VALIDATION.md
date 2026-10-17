---
phase: 10
slug: explainability-screening-output-ui
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-17
---

# Phase 10 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `10-RESEARCH.md` § Validation Architecture. `REPO` is the repository root; the path
> contains spaces, so always quote it.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8 (three Python suites: `src/ai`, `src/backend` with pytest-asyncio `asyncio_mode = "auto"` + `TestClient`, `experiments`); Vitest 2.1.9 + jsdom 24.1.3 + @testing-library/react 15.0.7; Playwright 1.63.0 (Chromium); `tsc --noEmit` + `vite build` |
| **Config file** | `src/ai/pyproject.toml`; `src/backend/pyproject.toml` (autouse `_isolate_wsi_env` in `conftest.py`); `experiments/pytest.ini` (loads `experiments/conftest.py`); `src/frontend/vite.config.ts` (`test` block); `src/frontend/playwright.config.ts`; `src/frontend/src/test/setup.ts` |
| **Quick run command** | ai: `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_visualization_heatmap.py tests/test_synthetic_fixture.py tests/test_safety_texts_v0.py -q` · backend: `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/test_explainability_api.py tests/test_screening_api.py tests/test_safety_texts_api.py tests/test_about_data_api.py -q` · frontend: `cd "$REPO/src/frontend" && npx vitest run <changed test files>` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | per-task quick loop: seconds to tens of seconds (vitest per file < 30 s); full Python suites several minutes; Playwright needs a fresh `dist/` |

**Baselines (measured by research 2026-10-17, not the stale AGENTS.md/CONTEXT figures):** src/ai 1587
collected, backend 196, experiments 475, vitest 28, Playwright 1 spec. Phases 8/9 may still move
these; record the numbers at plan start.

**Isolation:** synthetic tests set every `WSI_*` directory to tmp through the autouse fixtures and never
read or write real `data/`. Real tests follow the Phase 7 pattern (`data_root()` + copy-to-tmp) and skip
honestly when data is absent.

---

## Sampling Rate

- **After every task commit:** run the quick command for the layer the task touched.
- **After every plan wave:** run the full suite of every layer the plan touched; any plan touching the frontend also runs `npx tsc --noEmit && npx vite build && npx playwright test` (rebuild before Playwright).
- **Before `/gsd-verify-work`:** all four suites green with new counts recorded, both benchmark JSONs scanned by the hygiene test, the real test not skipped, UAT screenshots present (cropped, barcode-free).
- **Max feedback latency:** 60 seconds (Phase 7/9 convention).

---

## Per-Task Verification Map

Task IDs are assigned by the planner; this table is seeded per requirement and is completed when plans exist.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| TBD | 10-01 | TBD | XAI-01 | — | N/A | unit | ai: `pytest tests/test_visualization_heatmap.py -q` (grid, normalise, concentration, PNG, overview; real-slide grid aligned) | ❌ W0 | ⬜ pending |
| TBD | 10-01 | TBD | XAI-01 | — | ETag/304 only after the fresh check; 409 on stale; 404 hides synthetic; privacy scan on every public payload | API | backend: `pytest tests/test_explainability_api.py -q` | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | XAI-01 (R) | — | No TCGA identifiers in committed output | real | `pytest tests/test_phase10_real_heatmap.py -rs` (real top-1 cell colour; summary grid equals manifest) | ❌ W0 | ⬜ pending |
| TBD | 10-01 | TBD | XAI-02 | — | 404 for out-of-range patch index; manifest-backed read only | API | backend: `pytest tests/test_explainability_api.py -k patch_image -q` (after app restart; MAE < 3 vs `read_patch` → LANCZOS 128 → JPEG q85) | ❌ W0 | ⬜ pending |
| TBD | 10-02 | TBD | XAI-03 | — | N/A | unit/component | frontend: `npx vitest run src/features/wsi-viewer` (pure layer math; `drawImage` sub-rect; caption; hover; focus; no `clearOverlays`) | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | XAI-03 | — | N/A | E2E | frontend: `npx playwright test --project seeded` (toggle/opacity/threshold/hover/gallery-pan/tissue coexistence on a real canvas) | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | XAI-03 / SC2 | — | N/A | perf | `heatmap-perf.spec.ts` (30k-cell frame p95 < 16 ms) + `python experiments/benchmarks/heatmap_overhead.py` (tile p95 ≤ 1.10 × 11.4 ms idle baseline) | ❌ W0 | ⬜ pending |
| TBD | 10-01 | TBD | XAI-04 | — | Model card projection tolerant of the real V0 card shape; forbidden terms only negated | API | backend: `pytest tests/test_screening_api.py -q` (projection incl. real-card shape; scope text from safety texts; calibration via `model_confidence`) | ❌ W0 | ⬜ pending |
| TBD | 10-02 / 10-03 | TBD | XAI-04 / SC3 | — | Every unavailable state is honest (no fabricated values) | unit/component + E2E | frontend: `npx vitest run src/features/screening`; `screening.spec.ts`, `screening-clean.spec.ts` (every D-36 state-matrix row + precedence) | ❌ W0 | ⬜ pending |
| TBD | 10-02 | TBD | XAI-05 / SC4 | — | VI strings carry UNVERIFIED markers until reviewed | unit | frontend: `npx vitest run src/i18n` (key parity, NFC, fixture-driven `formatPercent`, `<html lang>`) | ❌ W0 | ⬜ pending |
| TBD | 10-01 | TBD | XAI-05 | — | Safety texts served from one backend source; torch-free | unit + API | ai: `pytest tests/test_safety_texts_v0.py -q`; backend: `pytest tests/test_safety_texts_api.py -q` (12 keys, parity, forbidden terms only negated) | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | XAI-06 | — | Library imports no test-lock module | unit | ai: `pytest tests/test_attention_checks.py -q` (Spearman, randomisation cascade, deletion vs random, stability, no lock import) | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | XAI-06 / R-49 | — | CLI refuses `--split test` (exit 4) without acquiring a grant; blank split fails closed; dev = {train, val}; privacy scan | CLI | experiments: `pytest tests/test_attention_checks_cli.py -q` (incl. `test_cli_refuses_test_split_without_grant`, `test_attention_library_split_agnostic_no_lock_import`) | ❌ W0 | ⬜ pending |
| TBD | 10-02 | TBD | R-44 | — | N/A | vitest | frontend: `npx vitest run src/i18n -t "shared confidence fixture"` (13 shared rows incl. ICU traps, EN + VI, `RangeError`) | ❌ W0 | ⬜ pending |
| TBD | 10-03 | TBD | R-43 | — | Committed benchmark JSON contains no identifiers and uses a registered schema | pytest | experiments: `pytest tests/test_benchmark_json_hygiene.py -q` | ✅ extend | ⬜ pending |
| TBD | all | TBD | Invariants | — | API process stays torch-free | grep + pytest | CONTEXT exit-checklist greps (single `INFERENCE_PIPELINE_VERSION = ` hit; no `clearOverlays`; `style: "percent"` only in `format.ts`; no About-data copy); backend: `pytest tests/test_analysis_api.py -k does_not_import_torch -q` | ✅ extend | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/` `write_synthetic_inference` fixture (D-50) — nearly every new test depends on it; schedule first in 10-01
- [ ] `src/frontend/src/test/setup.ts` — shims for `ResizeObserver`, a canvas 2D context stub that records `drawImage`, `Image.prototype.decode`, `matchMedia` (jsdom lacks them; not in CONTEXT's file list — research F9)
- [ ] A real-card-shaped fixture model card (strings copied from the registered V0 card: `class_display_names` with `vi_review`, `n_slides: null`, dict `n_patients`, `label_source`, `task_name`, `calibration.qualification`) for `test_screening_api.py`, `ScreeningOutput.test.tsx`, `ModelCard.test.tsx` (research F3/F4)
- [ ] `experiments/tests/test_benchmark_json_hygiene.py` — register `heatmap-overhead/1.0` and `heatmap-frame-time/1.0` or omit `schema` in the JSON (research F5)
- [ ] No test-framework installs needed (`@types/node` stays absent: use a relative JSON import for the shared fixture and `loadEnv` from `vite` — research F1)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Heatmap visually aligns with tissue on a real TCGA prediction; gallery click pans to the tile | XAI-03 / SC1 | Visual judgement on a real slide; the in-sample V0 inference is plumbing evidence only (research F7) | Open the registered V0 inference in the viewer, toggle/fade/threshold the heatmap, hover a cell, click a gallery tile; capture cropped, barcode-free UAT screenshots |
| VI wording quality | XAI-05 / SC4 | Requires a Vietnamese reviewer; strings stay marked UNVERIFIED until reviewed | Switch EN ↔ VI; confirm chrome changes, `<html lang>` changes, UNVERIFIED markers present |
| DPR 2 frame-time gate on this machine | SC2 | Research proxy measured heatmap-off p95 25–30 ms at DPR 2 (environment-limited); D-53 forbids the executor from relaxing the gate | User decides at plan approval whether DPR 2 stays a hard gate or becomes informational with DPR 1 as the gate |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
