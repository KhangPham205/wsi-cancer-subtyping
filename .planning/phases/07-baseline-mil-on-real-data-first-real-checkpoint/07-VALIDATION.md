---
phase: 7
slug: baseline-mil-on-real-data-first-real-checkpoint
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-15
---

# Phase 7 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Seeded from `07-RESEARCH.md` § Validation Architecture.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (`src/ai`, `src/backend`, `experiments`); vitest + Playwright (frontend) |
| **Config file** | `src/ai/pyproject.toml [tool.pytest.ini_options]`; `experiments/pytest.ini` (makes `experiments/` the rootdir so `experiments/conftest.py` loads); `src/backend/pyproject.toml` |
| **Quick run command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/<file>.py -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/<file>.py -q` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | quick ≤ 30 s per file (`test_run_cv.py` ≈ 60+ s); full ≈ 5 min (experiments alone ≈ 200 s) |
| **Baselines (2026-10-15)** | `src/ai` 1180 passed / 1 skipped · `experiments` 308 passed · `src/backend` 160 passed |

---

## Sampling Rate

- **After every task commit:** Run the new or edited test file for that task (quick run command)
- **After every plan wave:** Run the `src/ai`, `experiments` and backend full suites (frontend suites in 07-03)
- **Before `/gsd-verify-work`:** All three Python suites, vitest, `tsc`, `vite build` and Playwright green; real gates evidenced by their run dirs
- **Max feedback latency:** 60 seconds (keep the synthetic CV tiny: 4 epochs, 3 folds × 2 repeats)

---

## Per-Task Verification Map

*Filled from the PLAN.md files once planning completes (task IDs are assigned by the planner).
Requirement-level map: see `07-RESEARCH.md` § Phase Requirements → Test Map.*

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 7-xx-xx | — | — | BAS-01..04 | — | — | — | — | — | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `experiments/conftest.py`, `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` — isolate `WSI_PROCESSED_DIR` and `WSI_MODELS_DIR` to absolute tmp paths (C-06)
- [ ] `src/ai/tests/fixtures/eval_protocol_template.yaml` + edits to `test_eval_protocol_template.py` and `test_run_manifest.py:53` — decouple Phase 5 template tests from the live protocol file **before** the real protocol freeze (C-02)
- [ ] `experiments/tests/test_benchmark_json_hygiene.py` — envelope test accepts `bench-tcga-prepare/1.0` (C-03)
- [ ] Shared synthetic site-cohort fixture (8 sites × 6 patients, `split`/`site_id`/`fold`, caches with a pinned `extraction_id`) plus the 5-fold Phase 6-shaped fixture for `test_cv_freeze.py`
- [ ] `src/ai/tests/fixtures/confidence_format_cases.json` — D-37 rows including the mandatory trap rows
- [ ] New test files: `test_cohort_batch.py`, `test_cv_runner.py`, `test_eval_protocol.py`, `test_cv_freeze.py`, `test_cv_analysis.py`, `test_bias_checks.py`, `test_model_card.py`, `test_confidence_format.py` (src/ai); `test_prepare_features_batch.py`, `test_run_cv.py`, `test_refit_register.py` (experiments); `test_phase7_real_tcga.py` (backend, skip-guarded)
- [ ] No new framework install

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Pilot JSON committed; every cohort slide prepared with a pinned `extraction_id`; `cohort_extractions_v1.json` + sidecar | BAS-01 | Real cohort + GPU lease + user approval | D-08 / D-10 commands; `assert_committed_json_clean` on `experiments/benchmarks/tcga_resnet_pilot.json` |
| Frozen split verifies; pilot G; v2 amendment; V0 CV run dir with `test_access_count: 0`, `test_ids_absent: true` | BAS-02 | Real data, pre-registration commits by the user | `freeze_cv_split.py … --verify`; `run_cv.py --check-protocol`; `--pilot-g`; `--record-pilot-g`; full run; `check_amendment == []` |
| REPORT.md labelled as model-selection estimate; `summary.json`, `temperature.json`, `bias/*.json` exist | BAS-03 | Depends on the real CV run | `analyze_cv.py --run <cv_run> --qc-csv …` |
| Real V0 prediction on a TCGA dev slide in the AnalysisPanel with calibrated probabilities; model card says "held-out test: not yet evaluated" | BAS-04 | Real model + app | `pytest tests/test_phase7_real_tcga.py -rs` (backend) + visual check in the app |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 60s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
