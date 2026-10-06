---
phase: "05"
slug: "training-evaluation-contracts"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-06"
---

# Phase 05 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `05-RESEARCH.md` § Validation Architecture (test file/test names fixed in `05-CONTEXT.md` `<plan_breakdown>`; **(R+)** = research-recommended additions).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest, three suites: wsi_ai (`src/ai`), backend (`src/backend`), experiments (`experiments/`); vitest / tsc / vite / Playwright as no-regression gates only |
| **Config file** | `src/ai/pyproject.toml`; `src/backend/pyproject.toml`; `experiments/tests/conftest.py` (created by Phase 4 04-01 — 05-04 **extends** it, SF-7) |
| **Quick run command** | the plan's own test files, e.g. `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` · `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | not measured; targeted single-file runs are seconds (bootstrap tests use `n_boot` 500–2000) |

---

## Sampling Rate

- **After every task commit:** run that task's targeted test files (never an unfiltered full suite mid-plan, except the plan's final "Full suites" task)
- **Pin-first rule (hard):** each plan's first task writes its pins and runs them green on **unmodified** code — 05-01 `test_make_split_assignments_pinned`; 05-02 `test_contract_regression_pins.py`; 05-03 `test_default_config_history_unchanged` (`pytest.approx(rel=1e-5)`)
- **After every plan wave:** the plan's Verify block (4 suites + torch-free import check)
- **Before `/gsd-verify-work`:** all suites green, `test_api_process_does_not_import_torch` green, `git check-ignore -q data/eval_locks/t/x.json && git check-ignore -q data/jobs/gpu.lock.json`, and either `gpu_lease_live.json` with `passed: true` or RUN-01 recorded as I+S with reason
- **Never during the RUN-01 live check:** no suite, no CUDA test, no other GPU app
- **Max feedback latency:** targeted single-file runs

---

## Per-Task Verification Map

Requirement-level map (task IDs are bound when PLAN.md files are generated).

| Req / Finding | Plan | Wave | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------------|------|------|------------|-----------|-------------------|-------------|--------|
| CV-01 (+pin, R+ SF-1/SF-2) | 05-01 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py tests/test_tasks_and_splits.py tests/test_training.py` | ❌ W0 | ⬜ pending |
| CV-02 | 05-01 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_labels_sites_folds.py tests/test_tasks_and_splits.py` | ❌ W0 | ⬜ pending |
| CV-02 wiring | 05-03 | 2 | — | integration | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py::test_report_task_extra_sanitised_and_no_raw_patient_ids` | ❌ W0 | ⬜ pending |
| CV-03 | 05-01 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py -k "site_preserved_kfold or mixed_fold_columns"` | ❌ W0 | ⬜ pending |
| CTR-01 | 05-02 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_checkpoint_v11.py tests/test_abmil_and_checkpoint.py` | ❌ W0 | ⬜ pending |
| CTR-02 | 05-02 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_multipart_bags.py tests/test_training.py` | ❌ W0 | ⬜ pending |
| CTR-03 (pins, SF-5) | 05-02 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_contract_regression_pins.py tests/test_inference.py` | ❌ W0 | ⬜ pending |
| CTR-04 | 05-02 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_multipart_bags.py tests/test_inference.py::test_multi_encoder_contract_refused_before_extraction` | ❌ W0 | ⬜ pending |
| TRN-01 | 05-03 | 2 | — | unit/integration | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_trainer_scheduler.py tests/test_training_runner.py tests/test_training.py` | ❌ W0 | ⬜ pending |
| EVL-01 | 05-04 | 1 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_eval_metrics_ext.py tests/test_calibration.py tests/test_uncertainty.py tests/test_stats.py` | ❌ W0 | ⬜ pending |
| EVL-02 | 05-04 / 05-03 | 1 / 2 | lock tamper / path leak | unit/integration | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_run_manifest.py tests/test_test_lock.py` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py` | ❌ W0 | ⬜ pending |
| EVL-03 | 05-04 / 05-03 | 1 / 2 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_eval_protocol_template.py` | ❌ W0 | ⬜ pending |
| RUN-01 (I,S) | 05-04 | 1 | lease / proxy env | unit/integration | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_gpu_lease.py tests/test_gpu_session.py tests/test_device_headroom.py tests/test_worker_gpu_arbitration.py tests/test_worker.py tests/test_metrics_and_device.py` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_gpu_lease_cli.py` | ❌ W0 | ⬜ pending |
| Torch-free invariant | 05-02 / 05-04 | 1 | — | smoke | `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_analysis_api.py -k does_not_import_torch` | ✅ | ⬜ pending |
| XR-01 lock key | 05-04 | 1 | test-once | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_test_lock.py` | ❌ W0 | ⬜ pending |
| XR-02 one CV call | 05-01 / 05-03 | 1 / 2 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py -k "r41 or patient_sensitivity or freeze_verify or extra_roundtrip or legacy_cvconfig or from_protocol_cv"` | ❌ W0 | ⬜ pending |
| XR-03 runner base | 05-03 | 2 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_training_runner.py -k "consumer_context or variant_overrides"` | ❌ W0 | ⬜ pending |
| XR-08 paths parity (SF-4) | 05-04 | 1 | path policy | unit | `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_paths_parity.py` · `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_runtime_paths.py` | ❌ W0 | ⬜ pending |
| XR-12 exit codes (SF-6) | 05-03 / 05-04 | 2 / 1 | — | integration | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_train_mil_contracts.py tests/test_gpu_lease_cli.py -k "exit"` | ❌ W0 | ⬜ pending |
| XR-19 stale status | any | — | — | check | `test ! -e "$REPO/.planning/phases/_context_status.json"` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_labels_sites_folds.py`, `test_cv_splits.py` (05-01)
- [ ] `src/ai/tests/test_checkpoint_v11.py`, `test_multipart_bags.py`, `test_contract_regression_pins.py`; one added test in `test_inference.py` (05-02)
- [ ] `src/ai/tests/test_eval_metrics_ext.py`, `test_calibration.py`, `test_uncertainty.py`, `test_stats.py`, `test_eval_protocol_template.py`, `test_run_manifest.py`, `test_test_lock.py`, `test_runtime_paths.py`, `test_gpu_lease.py`, `test_gpu_session.py`, `test_device_headroom.py`, `test_worker_gpu_arbitration.py`, `fake_ollama.py` (05-04)
- [ ] `src/backend/tests/test_paths_parity.py` (05-04); `experiments/tests/test_gpu_lease_cli.py` (05-04)
- [ ] `src/ai/tests/test_trainer_scheduler.py`, `test_training_runner.py`; `experiments/tests/test_train_mil_contracts.py` (05-03)
- [ ] `_isolate_wsi_env` autouse in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py`, and extension of Phase 4's `experiments/tests/conftest.py` (05-04; SF-7)
- [ ] Framework install: none (scipy only needs the `pyproject.toml` declaration)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live GPU arbitration: Ollama model loaded → worker job + CLI run → model unloaded and run on cuda, or `gpu_busy`; never CPU | RUN-01 (R) | Needs user approval, CUDA, running Ollama and a pulled model | `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/gpu_lease_live.json` then `jq -e '.passed == true and .honesty_level == "REAL-VERIFIED"' experiments/benchmarks/gpu_lease_live.json`; if not runnable, record RUN-01 as I+S with reason |
| `eval_protocol.yaml` values reviewed | EVL-03 | User review (CONTEXT `<user_actions>` 4) | User reads the template and confirms R-10/R-11 values before freeze |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency: targeted single-file runs
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
