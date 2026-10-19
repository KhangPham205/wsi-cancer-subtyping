---
phase: 09
slug: agdpf-wsi-fusion-model-table-5-ablation
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-17
---

# Phase 09 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `09-RESEARCH.md` § Validation Architecture. `REPO` is the repository root; the path
> contains spaces, so always quote it.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (three Python suites: `src/ai`, `experiments`, `src/backend`); vitest + Playwright + `tsc` + `vite build` (frontend) |
| **Config file** | `src/ai/pyproject.toml` `[tool.pytest.ini_options]`; `experiments/pytest.ini` (makes `experiments/` the rootdir so `experiments/conftest.py` isolation loads); `src/backend/pyproject.toml`; `src/frontend/package.json` |
| **Quick run command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/<file>.py -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/<file>.py -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/<file>.py -q` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | per-task quick loop ≤ 30 s (synthetic ablation file ~60–120 s); full Python suites several minutes |

**Baselines (AGENTS.md, pre-Phase-8-close):** src/ai 1427 passed / 1 skipped, backend 177, experiments 426,
vitest 24, Playwright 1. Phase 8 will move these; record post-Phase-8 numbers at plan start.
CONTEXT exit-checklist minimum increments: ≥ 48 wsi_ai, ≥ 7 backend, ≥ 23 experiments, ≥ 3 vitest.

**Isolation:** synthetic tests set every `WSI_*` directory to tmp through the autouse fixtures and never
read or write real `data/`. Do not run suites while Phase 8 plan 08-03 holds the GPU lease.

---

## Sampling Rate

- **After every task commit:** run the new/edited test file for that task (quick commands above). Keep the synthetic CV tiny (3 folds × 2 repeats, 3 epochs).
- **After every plan wave:** run the three Python full suites (src/ai, experiments, backend); frontend suites in waves that touch the frontend.
- **Before `/gsd-verify-work`:** all Python suites, vitest, `tsc --noEmit`, `vite build` and Playwright green; real gates evidenced by run directories and the real-check commands below.
- **Max feedback latency:** 60 seconds (Phase 7 convention).

---

## Per-Task Verification Map

Task IDs are assigned by the planner; this table is seeded per requirement and is completed when plans exist.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| TBD | TBD | TBD | FUS-01 | — | N/A | unit | `src/ai`: `pytest tests/test_dual_path.py -q -k param_counts` (V0 328,835 / V1,V2 330,627 / V3 594,563 / V4,V5 627,875) | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-01 | — | N/A | unit | `src/ai`: `pytest tests/test_dual_path.py -q -k chunked` (logits, attention, contributions, gates; atol 1e-5, N=1000, chunk=128; concat / SE / residual) | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-01 | — | N/A | unit | `src/ai`: `pytest tests/test_dual_path.py -q -k class_contribution_sums` (abmil, V1, V4) | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-01 | — | N/A | unit (seeded CPU, ≤ 20 s each) | `src/ai`: `pytest tests/test_dual_path.py -q -k "signal_only or constant_shift"` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-01 | — | Contract validator rejects malformed / mixed-extraction checkpoints | unit | `src/ai`: `pytest tests/test_abmil_and_checkpoint.py tests/test_checkpoint_v11.py -q` (+ `-k cross_branch`) | ✅ extend | ⬜ pending |
| TBD | TBD | TBD | FUS-02 | — | Legacy PIL spec → `encoder_unavailable`; different extractions rejected | integration (CPU, tiny encoders) | `src/ai`: `pytest tests/test_inference.py -q -k MultiEncoderPipeline` | ✅ extend | ⬜ pending |
| TBD | TBD | TBD | FUS-02 | — | N/A | unit | `src/ai`: `pytest tests/test_inference_results_v11.py tests/test_contract_regression_pins.py -q`; `git log --oneline -S 'INFERENCE_PIPELINE_VERSION = "1.1.0"' -- src/ai/wsi_ai/inference/results.py` shows exactly one commit | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-02 | — | API process imports no torch | integration | `src/ai`: `pytest tests/test_worker.py -q`; `src/backend`: `pytest tests/test_analysis_api.py tests/test_multi_encoder_api.py -q` | ✅ extend | ⬜ pending |
| TBD | TBD | TBD | FUS-02 | — | N/A | frontend unit | `cd "$REPO/src/frontend" && npx vitest run src/features/analysis` | ✅ extend | ⬜ pending |
| TBD | TBD | TBD | FUS-02 | — | N/A | real (skip-guarded) | `cd "$REPO/src/backend" && .venv/bin/python -m pytest tests/test_phase9_real_tcga.py -rs`; `experiments/verify_inference.py --processed-dir data/processed --inference-id <inf_id>` (residual ≤ 1e-3) | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-03 | — | No test ids in run dir; preflight refusals (exit 2/3/4/5/6) | integration (synthetic sited cohort, CPU, 3 epochs) | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/test_ablation.py -q` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-03 | — | N/A | unit/integration | `experiments`: `pytest tests/test_ablation.py -q -k stats_compare`; `src/ai`: `pytest tests/test_evaluation_wording.py -q` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-03 | — | Test accessed 0 times | real check | `comparisons.json`: `complete`, `test_access_count == 0`, H1–H3 present | after real CV | ⬜ pending |
| TBD | TBD | TBD | FUS-04 | — | Frozen set refuses unregistered / sha-mismatched member; `--deployed` only for protocol variant | integration | `experiments`: `pytest tests/test_ablation.py -q -k "refit_register_freeze or freeze_refuses or deployed"`, `pytest tests/test_refit_register.py -q`; `src/ai`: `pytest tests/test_model_card.py -q` | ✅ extend / ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | FUS-05 | — | Same test hash for sensitivity split | integration | `experiments`: `pytest tests/test_ablation.py -q -k sensitivity`; `pytest tests/test_cv_freeze*.py tests/test_run_cv.py -q` (primary behaviour unchanged) | ❌ W0 / ✅ extend | ⬜ pending |
| TBD | TBD | TBD | cross-cutting | — | Test lock keyed by `test_set_sha256`, invariant to dev folds and serialisation | integration | `experiments`: `pytest tests/test_ablation.py -q -k "lock or legacy or shared_phase5_runner"`; `src/ai`: `pytest tests/test_runner_dual_path.py -q` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | real gate | — | Held-out lock count 0 before/after | CLI | `src/backend/.venv/bin/python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` → `access_count: 0` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_dual_path.py`, `src/ai/tests/test_inference_results_v11.py`, `src/ai/tests/test_evaluation_wording.py`, `src/ai/tests/test_runner_dual_path.py`
- [ ] `src/ai/tests/fixtures/inference_pipeline_versions.json` (synthetic ids only; passes `scan_public_payload(forbid_internal_ids=False)`)
- [ ] `experiments/tests/test_ablation.py`; multi-encoder sited-world helpers in `src/ai/tests/site_cohort_fixtures.py` (`write_cache(..., encoder_id=, dim=)` in `test_training_runner.py` already supports more encoders)
- [ ] `src/backend/tests/test_phase9_real_tcga.py` (skip-guarded); vitest additions in `AnalysisPanel.test.tsx`
- [ ] Framework install: none needed (existing infrastructure)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Deployed V4 produces a calibrated prediction in the running app | FUS-02 / FUS-04 | Needs the real registered V4, a real development slide and the running stack | Start backend + worker + frontend, open a development slide, run Analysis with the default (deployed) model, confirm both encoder ids listed and calibrated probabilities shown; confirm `attention.h5` `class_contribution` residual ≤ 1e-3 via `experiments/verify_inference.py` |
| Real V0–V5 CV, refit, registration and FUS-05 runs | FUS-03 / FUS-04 / FUS-05 | GPU-lease, real data (`data/raw` git-ignored → main checkout only), user approvals per CONTEXT "User Actions & Approvals" | Run `experiments/run_ablation.py` stages in the main checkout after `cohort_features_v1.json` is N/N; check run directories and the real-check commands above |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
