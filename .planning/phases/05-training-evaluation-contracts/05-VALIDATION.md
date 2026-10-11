---
phase: "05"
slug: "training-evaluation-contracts"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: true
created: "2026-10-06"
updated: "2026-10-11"
---

# Phase 05 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `05-RESEARCH.md` § Validation Architecture; task rows bound to the 17 PLAN.md files (05-01 … 05-17).
> **2026-10-11 manual regeneration.** The seed covered 4 plans; the phase now has 17. Every `<automated>` command of the 15 executed plans was re-run on the main checkout (branch `phase05`) on 2026-10-11, exactly as written in the PLAN, with `$REPO` = repo root and `$PY` = `src/backend/.venv/bin/python`. Status below is the exit code of that run.
> `status` stays `draft`: validate-phase §6 owns setting `validated`, and this was not a validate-phase run.

**Frontmatter notes**

- `wave_0_complete: true` — every Wave-0 test file listed below exists (checked 2026-10-11).
- `nyquist_compliant: false` — all 15 executed plans are green, but RUN-01's live requirement (05-16: user-approved Ollama + CUDA check) has no result (`experiments/benchmarks/gpu_lease_live.json` does not exist), 05-16 Task 2 is a human checkpoint with no automated verify, and 05-17 (docs closure, blocked on the Phase 4 merge) has not run. Those are open gaps, so this is not compliant yet. Flip to `true` once 05-16 records a result (REAL-VERIFIED, or RUN-01 recorded as I+S with a reason) and 05-17's verifies pass.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest, three suites: wsi_ai (`src/ai`), backend (`src/backend`), experiments (`experiments/`); vitest / tsc / vite / Playwright as no-regression gates only (05-17 Task 1) |
| **Config file** | `src/ai/pyproject.toml` (declares `scipy>=1.11`); `src/backend/pyproject.toml`; `experiments/pytest.ini` + `experiments/conftest.py` (05-04 added `_isolate_wsi_env` there; there is no `experiments/tests/conftest.py`) |
| **Quick run command** | the task's own test files, e.g. `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_cv_splits.py` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` · `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | targeted single-file runs 1–11 s; tasks that include a full suite 25–106 s (measured 2026-10-11). The `-q` summary line is suppressed in this environment, so status is read from the exit code |

---

## Sampling Rate

- **After every task commit:** run that task's targeted test files (never an unfiltered full suite mid-plan, except a plan's final "full suites" task)
- **Pin-first rule (hard):** each pinning plan's first task writes its pins and runs them green on **unmodified** code — 05-05 `test_make_split_assignments_pinned`; 05-06 `test_contract_regression_pins.py`; 05-07 Phase 3 history pin in `test_trainer_scheduler.py`
- **After every plan wave:** the plan's Verify block (suites + torch-free import check)
- **Before `/gsd-verify-work`:** all suites green, `test_api_process_does_not_import_torch` green, `git check-ignore -q data/eval_locks/t/x.json && git check-ignore -q data/jobs/gpu.lock.json`, and either `gpu_lease_live.json` with `passed: true` or RUN-01 recorded as I+S with reason
- **Never during the RUN-01 live check (05-16):** no suite, no CUDA test, no other GPU app
- **Max feedback latency:** targeted single-file runs (≤ 11 s measured)

---

## Per-Task Verification Map

Commands are abbreviated to the test file and `-k` / node selector; the exact chained command is the task's `<automated>` block in the PLAN. `src/ai` = `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`; `exp` = `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q`; `backend` = `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`.

| Task ID | Plan | Wave | Requirement | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------|-------------------|-------------|--------|
| 05-05-01 | 05-05 | 1 | CV-02 (pin) | — | unit | src/ai `test_cv_splits.py::test_make_split_assignments_pinned test_labels_sites_folds.py test_tasks_and_splits.py test_training.py` | ✅ | ✅ green |
| 05-05-02 | 05-05 | 1 | CV-02 | — | unit | src/ai `test_labels_sites_folds.py test_tasks_and_splits.py test_cv_splits.py::test_make_split_assignments_pinned` | ✅ | ✅ green |
| 05-05-03 | 05-05 | 1 | CV-02 (no paths in task provenance) | path leak | unit + import | src/ai `test_labels_sites_folds.py test_tasks_and_splits.py test_training.py` + torch/numpy-free import of `tasks.task_config`, `tasks.labels` | ✅ | ✅ green |
| 05-06-01 | 05-06 | 1 | CTR-03 (pins), CTR-01 | — | unit | src/ai `test_contract_regression_pins.py test_checkpoint_v11.py test_abmil_and_checkpoint.py -rs` | ✅ | ✅ green (CMU-1 real-cache pin skipped: no `data/processed` on this host) |
| 05-06-02 | 05-06 | 1 | CTR-01 | — | unit | src/ai `test_checkpoint_v11.py test_abmil_and_checkpoint.py test_contract_regression_pins.py test_inference.py` | ✅ | ✅ green |
| 05-06-03 | 05-06 | 1 | CTR-01, CTR-03 | — | unit + full suites | src/ai `test_checkpoint_v11.py test_contract_regression_pins.py test_abmil_and_checkpoint.py test_training.py test_inference.py` && backend (full) && exp `tests` | ✅ | ✅ green |
| 05-04-01 | 05-04 | 1 | RUN-01 (path policy) | path policy | unit + CLI | src/ai `test_runtime_paths.py` + `python -m wsi_ai.runtime.paths --json` (gpu_lock suffix; relative `WSI_JOBS_DIR` → exit 2, no traceback) | ✅ | ✅ green |
| 05-04-02 | 05-04 | 1 | RUN-01, XR-08 (parity, SF-4) | path policy | unit/integration | backend `test_paths_parity.py test_analysis_api.py` && src/ai `test_runtime_paths.py test_worker.py` && exp `tests` | ✅ | ✅ green |
| 05-04-03 | 05-04 | 1 | RUN-01 (file lock, hygiene) | lock tamper | unit + check | src/ai `test_filelock.py test_feature_cache_and_extraction.py` && backend `test_repo_hygiene_runtime_state.py -rs` && `git check-ignore -q data/eval_locks/t/x.json data/jobs/gpu.lock.json` | ✅ | ✅ green |
| 05-12-01 | 05-12 | 1 | EVL-01 (calibration) | — | unit | src/ai `test_calibration.py test_metrics_and_device.py` + `grep '"scipy>=1.11"' pyproject.toml` | ✅ | ✅ green |
| 05-12-02 | 05-12 | 1 | EVL-01 (metrics) | — | unit | src/ai `test_eval_metrics_ext.py test_metrics_and_device.py test_training.py` | ✅ | ✅ green |
| 05-12-03 | 05-12 | 1 | EVL-01 (ECE, temperature) | — | unit + import | src/ai `test_calibration.py test_eval_metrics_ext.py` + torch-free import | ✅ | ✅ green |
| 05-13-01 | 05-13 | 1 | EVL-01 (uncertainty) | — | unit | src/ai `test_uncertainty.py test_stats.py` | ✅ | ✅ green |
| 05-13-02 | 05-13 | 1 | EVL-01 (CV t-test, Holm) | — | unit | src/ai `test_stats.py` | ✅ | ✅ green |
| 05-13-03 | 05-13 | 1 | EVL-01 (permutation, McNemar) | — | unit + import | src/ai `test_stats.py test_uncertainty.py` + torch-free import | ✅ | ✅ green |
| 05-01-01 | 05-01 | 2 | CV-01 | — | unit | src/ai `test_cv_splits.py test_tasks_and_splits.py test_training.py` | ✅ | ✅ green |
| 05-01-02 | 05-01 | 2 | CV-03 | — | unit | src/ai `test_cv_splits.py test_tasks_and_splits.py`; `test_cv_splits.py -k "site_preserved_kfold or mixed_fold_columns"` | ✅ | ✅ green |
| 05-01-03 | 05-01 | 2 | CV-01, XR-02 (one CV call) | — | unit + import | src/ai `test_cv_splits.py -k "r41 or patient_sensitivity or freeze_verify or extra_roundtrip or legacy_cvconfig or from_protocol_cv"`; `test_labels_sites_folds.py test_cv_splits.py test_tasks_and_splits.py test_training.py` + torch-free import | ✅ | ✅ green |
| 05-02-01 | 05-02 | 2 | CTR-02, CTR-03 | — | unit | src/ai `test_multipart_bags.py test_contract_regression_pins.py test_training.py` | ✅ | ✅ green |
| 05-02-02 | 05-02 | 2 | CTR-04 | — | unit | src/ai `test_multipart_bags.py test_checkpoint_v11.py test_abmil_and_checkpoint.py test_inference.py test_training.py`; `test_multipart_bags.py::test_check_features_compatibility_multi_part_and_cross_part_errors ::test_single_part_wrapper_messages_unchanged` | ✅ | ✅ green |
| 05-02-03 | 05-02 | 2 | CTR-04 (refuse multi-encoder inference) | — | unit + full suites | src/ai contract files + full src/ai && backend (full) && exp `tests` | ✅ | ✅ green |
| 05-07-01 | 05-07 | 2 | TRN-01 (history pin, scheduler) | — | unit | src/ai `test_trainer_scheduler.py test_training.py` | ✅ | ✅ green |
| 05-07-02 | 05-07 | 2 | TRN-01 (accumulation, early stop) | — | unit | src/ai `test_trainer_scheduler.py test_training.py` | ✅ | ✅ green |
| 05-07-03 | 05-07 | 2 | TRN-01 (scheduler config) | — | unit + full suite | src/ai `test_trainer_scheduler.py test_training.py` && full src/ai | ✅ | ✅ green |
| 05-09-01 | 05-09 | 2 | RUN-01 (lease) | lease | unit + CLI | src/ai `test_gpu_lease.py` + `python -m wsi_ai.runtime.gpu_lease status` → `"held": false` | ✅ | ✅ green |
| 05-09-02 | 05-09 | 2 | RUN-01 (Ollama unload) | proxy env | unit | src/ai `test_gpu_lease.py -k "unload or resolve_ollama_host or proxy"` | ✅ | ✅ green |
| 05-09-03 | 05-09 | 2 | RUN-01 (headroom, lease policy) | lease | unit + import | src/ai `test_gpu_lease.py` + torch/numpy-free import | ✅ | ✅ green |
| 05-14-01 | 05-14 | 2 | EVL-03, EVL-02 | — | unit + check | src/ai `test_eval_protocol_template.py test_run_manifest.py` + template schema/status/V4 assert | ✅ | ✅ green |
| 05-14-02 | 05-14 | 2 | EVL-03 | — | unit | src/ai `test_eval_protocol_template.py` | ✅ | ✅ green |
| 05-14-03 | 05-14 | 2 | EVL-02 (run manifest) | path leak | unit + import | src/ai `test_run_manifest.py test_eval_protocol_template.py` + torch-free import | ✅ | ✅ green |
| 05-08-01 | 05-08 | 3 | TRN-01, CV-02 | — | unit/integration | src/ai `test_training_runner.py test_training.py` | ✅ | ✅ green |
| 05-08-02 | 05-08 | 3 | TRN-01, XR-03 (runner base) | — | unit | src/ai `test_training_runner.py -k "consumer_context or variant_overrides"`; `test_training_runner.py test_multipart_bags.py test_trainer_scheduler.py` | ✅ | ✅ green |
| 05-08-03 | 05-08 | 3 | TRN-01 (R-11 defaults), CV-02 | — | unit + full suites | src/ai `test_training_runner.py::test_template_cv_block_equals_r41_configs ::test_paper_defaults_yaml_encodes_R11_and_requires_lr` && full src/ai && exp `tests` | ✅ | ✅ green |
| 05-10-01 | 05-10 | 3 | RUN-01 (worker under lease) | lease | unit + import | src/ai `test_worker_gpu_arbitration.py test_worker.py` + torch-free worker import | ✅ | ✅ green |
| 05-10-02 | 05-10 | 3 | RUN-01 (two-stage headroom) | — | unit | src/ai `test_device_headroom.py test_gpu_session.py test_metrics_and_device.py test_worker_gpu_arbitration.py` | ✅ | ✅ green |
| 05-10-03 | 05-10 | 3 | RUN-01 (off/auto/on, gpu_busy) | lease | unit + backend suite | src/ai `test_gpu_lease.py test_gpu_session.py test_device_headroom.py test_worker_gpu_arbitration.py test_worker.py test_metrics_and_device.py` + torch-free import && backend (full) | ✅ | ✅ green |
| 05-15-01 | 05-15 | 3 | EVL-02 (test lock) | test-once | unit | src/ai `test_test_lock.py` | ✅ | ✅ green |
| 05-15-02 | 05-15 | 3 | EVL-02 (lock rules) | lock tamper | unit | src/ai `test_test_lock.py` | ✅ | ✅ green |
| 05-15-03 | 05-15 | 3 | EVL-02, XR-01 (lock key) | test-once | unit + import | src/ai `test_test_lock.py -k "invariant_to_dev_folds or same_test_ids_refused or rejects_mismatched or numpy_free"`; `test_test_lock.py test_run_manifest.py` + torch/numpy-free import | ✅ | ✅ green |
| 05-03-01 | 05-03 | 4 | TRN-01, EVL-02 | — | integration | exp `tests/test_experiment_scripts.py tests/test_train_mil_contracts.py` | ✅ | ✅ green |
| 05-03-02 | 05-03 | 4 | RUN-01, XR-12 (exit codes, SF-6) | lease | integration | exp `tests/test_train_mil_contracts.py tests/test_gpu_lease_cli.py -k "exit"`; `tests/test_experiment_scripts.py` | ✅ | ✅ green |
| 05-03-03 | 05-03 | 4 | TRN-01, CV-02, EVL-03 | path leak | integration + full suites | exp `tests` && full src/ai && backend (full) | ✅ | ✅ green |
| 05-11-01 | 05-11 | 4 | RUN-01 (prepare_features lease) | lease | integration | exp `tests -k "gpu_lease or prepare_features"` | ✅ | ✅ green |
| 05-11-02 | 05-11 | 4 | RUN-01 (benchmark flags) | — | integration + CLI | exp `tests -k "benchmark"` + `benchmark_feature_extraction.py --help \| grep -- --gpu-lease` | ✅ | ✅ green |
| 05-11-03 | 05-11 | 4 | RUN-01 (live-check script, offline) | — | integration | exp `tests -k "live" -rs`; exp `tests` | ✅ | ✅ green (1 skip: `wsi_ai.privacy lands in 06-01`) |
| 05-16-01 | 05-16 | 5 | RUN-01 (live preflight) | — | check | `"$PY" -m wsi_ai.runtime.gpu_lease status && test ! -e data/jobs/.flock_probe && test ! -e experiments/benchmarks/gpu_lease_live.json` | ✅ | ⏸ not-run — part of the user-gated live check; run only when 05-16 starts |
| 05-16-02 | 05-16 | 5 | RUN-01 | — | manual | none — `checkpoint:human-action` (user approves and names the model tag) | — | ⏸ not-run — awaiting user approval |
| 05-16-03 | 05-16 | 5 | RUN-01 (R) | lease / proxy env | live + integration | `jq -e '.passed == true and .honesty_level == "REAL-VERIFIED" …' experiments/benchmarks/gpu_lease_live.json` && exp `tests/test_gpu_lease_cli.py tests/test_benchmark_json_hygiene.py -rs` | ❌ (`gpu_lease_live.json` not yet produced) | ⏸ not-run — needs CUDA, Ollama and user approval |
| 05-17-01 | 05-17 | 6 | all (suite counts in docs) | — | full suites | all four suites incl. frontend vitest / tsc / vite / Playwright | ✅ | ⏸ not-run — 05-17 blocked on Phase 4 merge |
| 05-17-02 | 05-17 | 6 | all (ADRs) | — | check | `grep` + `$PY` ADR-number assert on `docs/DECISIONS.md`; `grep eval_locks docs/ARCHITECTURE.md` | ✅ | ⏸ not-run — blocked on Phase 4 merge |
| 05-17-03 | 05-17 | 6 | all (traceability), XR-19, XR-12 | — | check | `test ! -e .planning/phases/_context_status.json` + doc greps + REQUIREMENTS RUN-01 row assert | ✅ | ⏸ not-run — blocked on Phase 4 merge and 05-16 |

**Additional rows (2026-10-11 code-review fixes and phase-wide invariants)**

| Task ID | Plan | Wave | Requirement | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------|-------------------|-------------|--------|
| 05-REVIEW CR-01 | fix 7532e61 | — | TRN-01 (class weights applied per bag) | — | unit | src/ai `test_class_weighting.py` | ✅ | ✅ green |
| 05-REVIEW CR-02, WR-02 | fix 3e01979 | — | TRN-01, CV-02 (no leaky train/val/eval layouts) | leakage | unit | src/ai `test_training_runner.py -k "refuses_leaky_set_layouts or accepts_named_copies_and_disjoint_eval_sets"` | ✅ | ✅ green |
| Torch-free invariant | 05-04 / 05-06 / 05-10 | — | all | — | smoke | backend `tests/test_analysis_api.py -k does_not_import_torch` | ✅ | ✅ green |
| XR-19 stale status | any | — | — | — | check | `test ! -e "$REPO/.planning/phases/_context_status.json"` | ✅ | ✅ green |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky · ⏸ not-run (manual or blocked, reason given)*

**Counts (2026-10-11):** 51 task rows: 45 ✅ green, 0 ❌ red, 6 ⏸ not-run (05-16 ×3, 05-17 ×3). Additional rows: 4 ✅ green.

**Requirement coverage (automated, green):** CV-01 05-01 · CV-02 05-05, 05-08, 05-03 · CV-03 05-01 · CTR-01 05-06 · CTR-02 05-02 · CTR-03 05-06, 05-02 · CTR-04 05-02 · TRN-01 05-07, 05-08, 05-03, CR-01 fix · EVL-01 05-12, 05-13 · EVL-02 05-14, 05-15, 05-03 · EVL-03 05-14, 05-03 · RUN-01 at I+S level: 05-04, 05-09, 05-10, 05-11, 05-03. **RUN-01 at R level (live) is open: 05-16.**

---

## Wave 0 Requirements

- [x] `src/ai/tests/test_labels_sites_folds.py` (05-05), `test_cv_splits.py` (05-05 pin, 05-01)
- [x] `src/ai/tests/test_checkpoint_v11.py`, `test_contract_regression_pins.py` (05-06); `test_multipart_bags.py` and one added test in `test_inference.py` (05-02)
- [x] `src/ai/tests/test_eval_metrics_ext.py`, `test_calibration.py` (05-12); `test_uncertainty.py`, `test_stats.py` (05-13)
- [x] `src/ai/tests/test_eval_protocol_template.py`, `test_run_manifest.py` (05-14); `test_test_lock.py` (05-15)
- [x] `src/ai/tests/test_runtime_paths.py`, `test_filelock.py`; `src/backend/tests/test_paths_parity.py`, `test_repo_hygiene_runtime_state.py` (05-04)
- [x] `src/ai/tests/test_gpu_lease.py`, `fake_ollama.py` (05-09); `test_gpu_session.py`, `test_device_headroom.py`, `test_worker_gpu_arbitration.py` (05-10); `experiments/tests/test_gpu_lease_cli.py` (05-11)
- [x] `src/ai/tests/test_trainer_scheduler.py` (05-07); `test_training_runner.py` (05-08); `experiments/tests/test_train_mil_contracts.py` (05-03)
- [x] `src/ai/tests/test_class_weighting.py` (05-REVIEW CR-01 fix, 2026-10-11)
- [x] `_isolate_wsi_env` autouse in `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` and `experiments/conftest.py` (05-04; SF-7)
- [x] Framework install: none (`scipy>=1.11` declared in `src/ai/pyproject.toml`)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live GPU arbitration: Ollama model loaded → worker job + CLI run → model unloaded and run on cuda, or `gpu_busy`; never CPU | RUN-01 (R) — plan 05-16 | Needs user approval, CUDA, running Ollama and a pulled model | `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model <tag> --out experiments/benchmarks/gpu_lease_live.json` then `jq -e '.passed == true and .honesty_level == "REAL-VERIFIED"' experiments/benchmarks/gpu_lease_live.json`; if not runnable, record RUN-01 as I+S with reason |
| `eval_protocol.yaml` values reviewed | EVL-03 | User review (CONTEXT `<user_actions>` 4) | User reads the template and confirms R-10/R-11 values before freeze |
| CMU-1 real-cache identity pin | CTR-03 | Needs `data/processed` populated (skipped on this host) | Re-run `test_contract_regression_pins.py -rs` on the reference host after Phase 4 is merged |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies — all except 05-16 Task 2 (human checkpoint)
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency: targeted single-file runs (≤ 11 s)
- [ ] `nyquist_compliant: true` set in frontmatter — not yet

**Outstanding before approval:**

1. 05-16 — user approves and runs the RUN-01 live check (or records RUN-01 as I+S with reason); `gpu_lease_live.json` committed and 05-16 Task 3 verify green.
2. 05-17 — after Phase 4 is merged: all four suites incl. frontend gates, ADRs, docs and REQUIREMENTS traceability; its three verifies green.
3. CMU-1 real-cache pin re-run on the reference host (currently skipped).
4. User review of `eval_protocol.yaml` R-10/R-11 values (EVL-03).
5. Then run `/gsd-validate-phase 05` to set `status: validated` and `nyquist_compliant: true`.

**Approval:** pending
