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

Plan IDs follow the 32-plan split (ROADMAP Phase 10). "10-01/10-02/10-03" are the closures of the backend, frontend
and phase families; the task IDs below are `<plan>-T<n>`.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 10-04-T1..T3 | 10-04 | 1 | XAI-01 | T-10-04-01/03 | Misaligned/colliding grids raise; library torch-free (gate modules too) | unit | ai: `pytest tests/test_visualization_heatmap.py -q` | ❌ W0 (10-04 creates) | ⬜ pending |
| 10-09-T1..T3 | 10-09 | 2 | XAI-01, XAI-02 | T-10-09-01..03 | One attention reader; fixture labelled synthetic; real-shaped card identifier-free | unit | ai: `pytest tests/test_synthetic_fixture.py tests/test_visualization_heatmap.py -q` | ❌ W0 (10-09 creates) | ⬜ pending |
| 10-14-T1..T2 | 10-14 | 3 | XAI-01 | T-10-14-01..05 | Fresh-check order; hidden synthetic 404 before 409; extraction_id revalidated; bounded caches | API/unit | backend: `pytest tests/test_fresh_inference.py -q` | ❌ W0 (10-14 creates) | ⬜ pending |
| 10-17-T1..T3 | 10-17 | 4 | XAI-01, XAI-04 | T-10-17-01..05 | ETag/304 only after the fresh check; 409 on stale; 404 hides synthetic; deterministic ordering | API | backend: `pytest tests/test_explainability_api.py -q` | ❌ W0 (10-17 creates) | ⬜ pending |
| 10-20-T1..T2 | 10-20 | 5 | XAI-01, XAI-02 | T-10-20-01..04 | 404 for out-of-range patch index; manifest-backed read after restart (MAE < 3); stale 409 on all 5 routes | API | backend: `pytest tests/test_explainability_api.py -q -k "patch_image or overview or stale"` | ❌ W0 | ⬜ pending |
| 10-26-T1 | 10-26 | 8 | XAI-01/02/04 (R) | T-10-26-02/03/05 | No identifiers; dev split only; real data copied to tmp | real | backend: `pytest tests/test_phase10_real_heatmap.py -q -rs` (passed, not skipped) | ❌ W0 (10-26 creates) | ⬜ pending |
| 10-08-T1..T2, 10-13-T1..T2, 10-16-T1..T2 | 10-08/10-13/10-16 | 2/3/4 | XAI-03 | T-10-13-01/02, T-10-16-01..03 | Caption whenever heatmap set; no clear-all overlays; culling + DPR | unit/component | frontend: `npx vitest run src/features/wsi-viewer` | ❌ W0 | ⬜ pending |
| 10-31-T1..T3 | 10-31 | 11 | XAI-03, XAI-04, XAI-05 | T-10-31-01/02 | Toggle/opacity/threshold/hover/gallery-pan/tissue coexistence; every D-36 row; EN↔VI | E2E | frontend: `npx vite build && npx playwright test --project seeded screening.spec.ts` | ❌ W0 (10-31 creates) | ⬜ pending |
| 10-30-T1..T2 | 10-30 | 12 | XAI-03 / SC2 | T-10-30-01..03 | Measurements alone in their wave; JSON identifier-free | perf | `npx playwright test --project seeded heatmap-perf.spec.ts`; `python experiments/benchmarks/heatmap_overhead.py --manifest ...`; hygiene test | ❌ W0 | ⬜ pending |
| 10-21-T1..T3, 10-23-T1..T2 | 10-21/10-23 | 5/6 | XAI-04 | T-10-21-01..04, T-10-23-01..04 | Card projection tolerant of the real V0 shape; scope from safety texts; calibration only via model_confidence; no bands without thresholds | API | backend: `pytest tests/test_screening_api.py tests/test_about_data_api.py -q` | ❌ W0 | ⬜ pending |
| 10-18-T1..T3, 10-22-T1..T2, 10-24/10-25, 10-02-T1..T2, 10-28-T2 | 10-18/10-22/10-24/10-25/10-02/10-28 | 4-9 | XAI-04 / SC3 | T-10-18-01, T-10-22-01..03, T-10-02-01/02 | Every unavailable state is honest (no fabricated values); forbidden terms only negated/allowlisted | unit/component + E2E | frontend: `npx vitest run src/features/screening`; `npx playwright test --project clean` | ❌ W0 | ⬜ pending |
| 10-07-T1..T3, 10-12-T1..T2, 10-15-T1..T3 | 10-07/10-12/10-15 | 1-3 | XAI-05 / SC4 | T-10-07-01..03, T-10-12-01, T-10-15-02 | VI strings carry UNVERIFIED markers; one percent formatter; stale-language responses discarded | unit | frontend: `npx vitest run src/i18n` | ❌ W0 | ⬜ pending |
| 10-27-T1..T2, 10-29-T1..T2 | 10-27/10-29 | 9/10 | XAI-05 | T-10-27-01/02, T-10-29-01/02 | Byte-identical EN; existing tests unchanged | unit | frontend: `npx vitest run` | ✅ extend | ⬜ pending |
| 10-05-T1..T2, 10-10-T1..T2 | 10-05/10-10 | 1/2 | XAI-05 | T-10-05-01..03, T-10-10-01..04 | Safety texts from one backend source; safe_load; torch-free | unit + API | ai: `pytest tests/test_safety_texts_v0.py -q`; backend: `pytest tests/test_safety_texts_api.py -q` | ❌ W0 | ⬜ pending |
| 10-06-T1..T2 | 10-06 | 1 | XAI-06 | T-10-06-01..03 | Library imports no held-out lock module; split-agnostic | unit | ai: `pytest tests/test_attention_checks.py -q` | ❌ W0 (10-06 creates) | ⬜ pending |
| 10-11-T1..T2 | 10-11 | 2 | XAI-06 / R-49 | T-10-11-01..05 | `--split test` exit 4 without a grant; blank split fails closed; dev = {train, val}; privacy scan | CLI | experiments: `pytest tests/test_attention_checks_cli.py -q` | ❌ W0 (10-11 creates) | ⬜ pending |
| 10-07-T1 | 10-07 | 1 | R-44 | T-10-07-03 | Shared fixture, trap rows, RangeError | vitest | frontend: `npx vitest run src/i18n -t "shared confidence fixture"` | ❌ W0 | ⬜ pending |
| 10-26-T2, 10-30-T2 | 10-26/10-30 | 8/12 | R-43 | T-10-26-01, T-10-30-01 | Committed benchmark JSON identifier-free with registered schemas | pytest | experiments: `pytest tests/test_benchmark_json_hygiene.py -q` | ✅ extend | ⬜ pending |
| 10-01-T3, 10-03-T2 | 10-01/10-03 | 7/13 | Invariants | T-10-01-01/02 | API process torch-free; privacy scan over all payloads; exit greps | grep + pytest | backend: `pytest tests/test_analysis_api.py -k does_not_import_torch -q`; the 10-03 Task 2 verify block | ✅ extend | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/` `write_synthetic_inference` fixture (D-50) — nearly every new test depends on it; created by 10-09 (wave 2), before every API test plan
- [ ] `src/frontend/src/test/setup.ts` — shims for `ResizeObserver`, a canvas 2D context stub that records `drawImage`, `Image.prototype.decode`, `matchMedia` (jsdom lacks them; research F9) — created by 10-08 (wave 2)
- [ ] A real-card-shaped fixture model card (strings copied from the registered V0 card: `class_display_names` with `vi_review`, `n_slides: null`, dict `n_patients`, `label_source`, `task_name`, `calibration.qualification`) for `test_screening_api.py`, `ScreeningOutput.test.tsx`, `ModelCard.test.tsx` (research F3/F4) — `src/ai/tests/fixtures/model_card_v0_shape.json` from 10-09; the frontend view fixture in 10-22/10-24
- [ ] `experiments/tests/test_benchmark_json_hygiene.py` — register `heatmap-overhead/1.0` and `heatmap-frame-time/1.0` (research F5) — registered by 10-26 before 10-30 writes the files
- [ ] No test-framework installs needed (`@types/node` stays absent: use a relative JSON import for the shared fixture and `loadEnv` from `vite` — research F1)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Heatmap visually aligns with tissue on a real TCGA prediction; gallery click pans to the tile | XAI-03 / SC1 | Visual judgement on a real slide; the in-sample V0 inference is plumbing evidence only (research F7) | Open the registered V0 inference in the viewer, toggle/fade/threshold the heatmap, hover a cell, click a gallery tile; capture cropped, barcode-free UAT screenshots (10-03 Task 1 captures them automatically; Task 3 is the human review) |
| VI wording quality | XAI-05 / SC4 | Requires a Vietnamese reviewer; strings stay marked UNVERIFIED until reviewed | Switch EN ↔ VI; confirm chrome changes, `<html lang>` changes, UNVERIFIED markers present |
| DPR 2 frame-time gate on this machine | SC2 | Research proxy measured heatmap-off p95 25–30 ms at DPR 2 (environment-limited); D-53 forbids the executor from relaxing the gate | User decides at plan approval, or at the 10-30 Task 3 decision checkpoint after measuring, whether DPR 2 stays a hard gate or becomes informational with DPR 1 as the gate |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
