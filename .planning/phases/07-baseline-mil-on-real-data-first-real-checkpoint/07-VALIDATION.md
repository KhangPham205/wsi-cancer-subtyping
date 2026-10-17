---
phase: 7
slug: baseline-mil-on-real-data-first-real-checkpoint
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: validated
nyquist_compliant: true
wave_0_complete: true
created: 2026-10-15
validated: 2026-10-17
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

*Filled 2026-10-17 by `/gsd-validate-phase 07` from all 32 PLAN files (88 tasks; Task ID = 7-<plan>-<task>). Status reflects the
full suites run on 2026-10-17 (src/ai 1427 passed / 1 skipped, src/backend 177, experiments 426, vitest 24, tsc and vite build clean).
Per-task threat refs live in `07-SECURITY.md` (123/123 closed). Requirement-level map: `07-RESEARCH.md` § Phase Requirements → Test Map.*

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 7-01-01 | 07-01 | 4 | BAS-01 | see 07-SECURITY.md | Task 1: [USER] Approve the full 150-slide preparation and the replacement policy | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-01-02 | 07-01 | 4 | BAS-01 | see 07-SECURITY.md | Task 2: Full cohort run end to end — preflight → 150 slides under one lease → report → pin | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-01-03 | 07-01 | 4 | BAS-01 | see 07-SECURITY.md | Task 3: Route every failure (D-07), converge to 150/150 ok and verify the registry | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-02-01 | 07-02 | 5 | BAS-02 | see 07-SECURITY.md | Task 1: Draft v1 from the template on the real task, validate it end to end (protocol chec | unit/integration | src/ai/tests/test_eval_protocol_template.py, src/ai/tests/test_run_manifest.py | ✅ | ✅ green |
| 7-02-02 | 07-02 | 5 | BAS-02 | see 07-SECURITY.md | Task 2: [USER] Freeze the pre-registration (protocol v1 + V0 config with the split sha) an | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-02-03 | 07-02 | 5 | BAS-02 | see 07-SECURITY.md | Task 3: Commit v1, freeze and verify the split, pin and commit the split sha, preflight pi | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-03-01 | 07-03 | 1 | BAS-04 | see 07-SECURITY.md | Task 1: Calibrated probabilities end to end — contract temperature → Prediction.calibrated | unit/integration | src/ai/tests/test_inference.py | ✅ | ✅ green |
| 7-03-02 | 07-03 | 1 | BAS-04 | see 07-SECURITY.md | Task 2: format_confidence_percent and the shared case file (D-37, XR-11) | unit/integration (TDD) | src/ai/tests/test_confidence_format.py | ✅ | ✅ green |
| 7-03-03 | 07-03 | 1 | BAS-04 | see 07-SECURITY.md | Task 3: model_card.py — build, validate and load model-card/1.0 bound to the weights sha ( | unit/integration (TDD) | src/ai/tests/test_model_card.py | ✅ | ✅ green |
| 7-04-01 | 07-04 | 1 | BAS-01 | see 07-SECURITY.md | Task 1: slides_qc rows → select_pilot → pilot rows → build_pilot_benchmark → assert_public | unit/integration | src/ai/tests/test_cohort_batch.py | ✅ | ✅ green |
| 7-04-02 | 07-04 | 1 | BAS-01 | see 07-SECURITY.md | Task 2: Failure taxonomy, routing and redaction (D-07) | unit/integration (TDD) | src/ai/tests/test_cohort_batch.py | ✅ | ✅ green |
| 7-04-03 | 07-04 | 1 | BAS-01 | see 07-SECURITY.md | Task 3: Runtime aggregates, worker-trial rule, prepare-report check and the pinned-extract | unit/integration (TDD) | src/ai/tests/test_cohort_batch.py | ✅ | ✅ green |
| 7-05-01 | 07-05 | 1 | BAS-01 | see 07-SECURITY.md | Task 1: Fail-closed walker and broadened PATH_LIKE, proven on every new shape and every le | unit/integration | src/ai/tests/test_privacy.py, experiments/tests/test_privacy_spikelib_parity.py | ✅ | ✅ green |
| 7-05-02 | 07-05 | 1 | BAS-01 | see 07-SECURITY.md | Task 2: Download CLI prints slide_ids and counts, registry logs no file names (WR-04, WR-0 | unit/integration (TDD) | experiments/tests/test_tcga_nsclc_download_cli.py, src/backend/tests/test_registry.py, src/backend/tests/test_tcga_redaction.py | ✅ | ✅ green |
| 7-06-01 | 07-06 | 1 | BAS-03, BAS-02 | see 07-SECURITY.md | Task 1: OOF rows → per-unit metrics → corrected-CI summary, end to end on synthetic OOF | unit/integration | src/ai/tests/test_cv_analysis.py | ✅ | ✅ green |
| 7-06-02 | 07-06 | 1 | BAS-03, BAS-02 | see 07-SECURITY.md | Task 2: Pooled-OOF bootstrap and the pooled / cross-fitted temperature with reliability da | unit/integration (TDD) | src/ai/tests/test_cv_analysis.py | ✅ | ✅ green |
| 7-06-03 | 07-06 | 1 | BAS-03, BAS-02 | see 07-SECURITY.md | Task 3: scan_run_dir — the precise D-03(e) leak scan (C-07) | unit/integration (TDD) | src/ai/tests/test_cv_analysis.py | ✅ | ✅ green |
| 7-07-01 | 07-07 | 1 | BAS-03 | see 07-SECURITY.md | Task 1: Metadata → mean-pooled pinned features → site probe with permutation p-value, end  | unit/integration | src/ai/tests/test_bias_checks.py | ✅ | ✅ green |
| 7-07-02 | 07-07 | 1 | BAS-03 | see 07-SECURITY.md | Task 2: Scanner probe and confounder-only baselines (D-25) | unit/integration (TDD) | src/ai/tests/test_bias_checks.py | ✅ | ✅ green |
| 7-07-03 | 07-07 | 1 | BAS-03 | see 07-SECURITY.md | Task 3: Stratified OOF metrics with Wilson CIs (D-26) | unit/integration (TDD) | src/ai/tests/test_bias_checks.py | ✅ | ✅ green |
| 7-08-01 | 07-08 | 2 | BAS-02 | see 07-SECURITY.md | Task 1: Fixtures + one make_cv_split call → extras under extra → write_cv_split → load, en | unit/integration | src/ai/tests/test_cv_freeze.py, src/ai/tests/test_cv_splits.py | ✅ | ✅ green |
| 7-08-02 | 07-08 | 2 | BAS-02 | see 07-SECURITY.md | Task 2: Re-assertions on the loaded file, protocol drift and the sensitivity hook | unit/integration (TDD) | src/ai/tests/test_cv_freeze.py | ✅ | ✅ green |
| 7-08-03 | 07-08 | 2 | BAS-02 | see 07-SECURITY.md | Task 3: experiments/freeze_cv_split.py — write, refuse overwrite, --verify, run manifest a | unit/integration (TDD) | src/ai/tests/test_cv_freeze.py, experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-09-01 | 07-09 | 2 | BAS-01 | see 07-SECURITY.md | Task 1: One synthetic slide end to end — path defaults → per-slide pre-checks → manifest + | unit/integration | experiments/tests/test_prepare_features_batch.py, experiments/tests/test_experiment_scripts.py, experiments/tests/test_prepare_manifest_tolerance.py | ✅ | ✅ green |
| 7-09-02 | 07-09 | 2 | BAS-01 | see 07-SECURITY.md | Task 2: Lease order, --allow-cpu, --preflight, CWD independence and the prepare run manife | unit/integration (TDD) | experiments/tests/test_prepare_features_batch.py | ✅ | ✅ green |
| 7-09-03 | 07-09 | 2 | BAS-01 | see 07-SECURITY.md | Task 3: --pilot, --benchmark-out, --worker-trial-of, --extractions-out, and the benchmark  | unit/integration (TDD) | experiments/tests/test_prepare_features_batch.py, experiments/tests/test_benchmark_json_hygiene.py, experiments/tests/test_estimates_ledger.py | ✅ | ✅ green |
| 7-10-01 | 07-10 | 2 | BAS-02 | see 07-SECURITY.md | Task 1: CVContext + run_cv_unit end to end — one synthetic unit through Phase 5 run_traini | unit/integration | src/ai/tests/test_cv_runner.py, src/ai/tests/test_training_runner.py | ✅ | ✅ green |
| 7-10-02 | 07-10 | 2 | BAS-02 | see 07-SECURITY.md | Task 2: Unit guards — locked test ids, caller-held lease, seeds and divergence (D-03(c), D | unit/integration (TDD) | src/ai/tests/test_cv_runner.py | ✅ | ✅ green |
| 7-10-03 | 07-10 | 2 | BAS-02 | see 07-SECURITY.md | Task 3: Protocol v1 freeze from the template, lr-selection rule, amendment v2 and shared h | unit/integration (TDD) | src/ai/tests/test_eval_protocol.py, src/ai/tests/test_eval_protocol_template.py | ✅ | ✅ green |
| 7-11-01 | 07-11 | 2 | BAS-04 | see 07-SECURITY.md | Task 1: Card summary and calibrated fields end to end — model_card.json → list_models → GE | unit/integration | src/backend/tests/test_analysis_api.py | ✅ | ✅ green |
| 7-11-02 | 07-11 | 2 | BAS-04 | see 07-SECURITY.md | Task 2: Skip-guarded real V0 prediction test on the D-04 development slide (D-35) | unit/integration | src/backend/tests/test_phase7_real_tcga.py | ✅ | ✅ green |
| 7-12-01 | 07-12 | 3 | BAS-04 | see 07-SECURITY.md | Task 1: TS mirror + modelConfidence + PredictionView confidence block end to end, proven b | unit/integration | src/frontend/src/features/analysis/AnalysisPanel.test.tsx | ✅ | ✅ green |
| 7-12-02 | 07-12 | 3 | BAS-04 | see 07-SECURITY.md | Task 2: Scope line, model-card line, held-out status and the wording rule; full frontend g | full suite | cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test | ✅ | ✅ green |
| 7-13-01 | 07-13 | 3 | BAS-02 | see 07-SECURITY.md | Task 1: CV mode end to end on the synthetic site world — v2 protocol → frozen split → pinn | unit/integration | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-13-02 | 07-13 | 3 | BAS-02 | see 07-SECURITY.md | Task 2: Pre-registration checks, held-out lock key, --preflight / --check-protocol and the | unit/integration (TDD) | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-13-03 | 07-13 | 3 | BAS-02 | see 07-SECURITY.md | Task 3: One lease per invocation, divergence recording, resume and the paper-default confi | unit/integration (TDD) | experiments/tests/test_run_cv.py, experiments/tests/test_train_mil_contracts.py | ✅ | ✅ green |
| 7-14-01 | 07-14 | 3 | BAS-01 | see 07-SECURITY.md | Task 1: [USER] Approve the real 10-slide pilot on the GPU | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-14-02 | 07-14 | 3 | BAS-01 | see 07-SECURITY.md | Task 2: Real pilot end to end — preflight → pilot run under the lease → worker trial if ne | unit/integration | experiments/tests/test_benchmark_json_hygiene.py | ✅ | ✅ green |
| 7-14-03 | 07-14 | 3 | BAS-01 | see 07-SECURITY.md | Task 3: SUMMARY Key numbers become measured (M, Phase 7 pilot) | doc check (grep) | grep checks on docs (see PLAN `<automated>`) | ✅ | ✅ green |
| 7-15-01 | 07-15 | 4 | BAS-03 | see 07-SECURITY.md | Task 1: analyze_cv end to end on a synthetic CV run — recorded inputs → OOF → summary + te | unit/integration | experiments/tests/test_analyze_cv.py | ✅ | ✅ green |
| 7-15-02 | 07-15 | 4 | BAS-03 | see 07-SECURITY.md | Task 2: Bias outputs wired into the analysis — metadata, mean-pooled pinned features, prob | unit/integration (TDD) | experiments/tests/test_analyze_cv.py | ✅ | ✅ green |
| 7-15-03 | 07-15 | 4 | BAS-03 | see 07-SECURITY.md | Task 3: REPORT.md sections, wording rules, shortcut trigger and the torch-free import test | unit/integration (TDD) | src/ai/tests/test_cv_analysis.py, experiments/tests/test_analyze_cv.py | ✅ | ✅ green |
| 7-16-01 | 07-16 | 1 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 1: Patient-level leak refused and calibration carried end to end through run_training | unit/integration | src/ai/tests/test_runner_hardening.py, src/ai/tests/test_training_runner.py, src/ai/tests/test_training.py | ✅ | ✅ green |
| 7-16-02 | 07-16 | 1 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 2: Divergence is a named failure — NonFiniteProbabilitiesError → TrainingDivergedErro | unit/integration (TDD) | src/ai/tests/test_runner_hardening.py, src/ai/tests/test_eval_metrics_ext.py, src/ai/tests/test_trainer_scheduler.py | ✅ | ✅ green |
| 7-16-03 | 07-16 | 1 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 3: Legacy train_mil held-out protections — deny-by-default for cohorts (D-03(d)) and  | unit/integration (TDD) | experiments/tests/test_train_mil_contracts.py, experiments/tests/test_experiment_scripts.py | ✅ | ✅ green |
| 7-17-01 | 07-17 | 5 | BAS-02 | see 07-SECURITY.md | Task 1: Pilot G end to end on the synthetic world — v1 → 2 lrs × repeat 0 → pilot_g.json w | unit/integration | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-17-02 | 07-17 | 5 | BAS-02 | see 07-SECURITY.md | Task 2: --record-pilot-g writes amendment v2 and the shared-hparams file | unit/integration (TDD) | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-17-03 | 07-17 | 5 | BAS-02 | see 07-SECURITY.md | Task 3: CV runs finish with reproducibility.json and the analysis; the full synthetic chai | full suite | cd experiments && python -m pytest -q -o pythonpath=../src/ai tests | ✅ | ✅ green |
| 7-18-01 | 07-18 | 5 | BAS-04 | see 07-SECURITY.md | Task 1: Synthetic refit end to end — completed CV run → run_refit → calibrated contract 1. | unit/integration | src/ai/tests/test_cv_runner.py, experiments/tests/test_refit_register.py | ✅ | ✅ green |
| 7-18-02 | 07-18 | 5 | BAS-04 | see 07-SECURITY.md | Task 2: register_model.py writes a validated model card bound to the weights sha (exits 7  | unit/integration (TDD) | experiments/tests/test_refit_register.py, experiments/tests/test_experiment_scripts.py, experiments/tests/test_train_mil_contracts.py | ✅ | ✅ green |
| 7-18-03 | 07-18 | 5 | BAS-04 | see 07-SECURITY.md | Task 3: Fold checkpoints refused, refit run-dir confinement and refit divergence | full suite | cd experiments && python -m pytest -q -o pythonpath=../src/ai tests && cd ../src/ai && python -m pytest -q | ✅ | ✅ green |
| 7-19-01 | 07-19 | 1 | BAS-02 | see 07-SECURITY.md | Task 1: Processed and models dirs isolated in all three suites, CMU-1 real pin still PASSE | unit/integration | src/ai/tests/test_contract_regression_pins.py, src/ai/tests/test_runtime_paths.py | ✅ | ✅ green |
| 7-19-02 | 07-19 | 1 | BAS-02 | see 07-SECURITY.md | Task 2: Phase 5 template tests read a fixture copy; manifests record the live protocol sta | unit/integration (TDD) | src/ai/tests/test_eval_protocol_template.py, src/ai/tests/test_run_manifest.py, src/ai/tests/test_training_runner.py | ✅ | ✅ green |
| 7-19-03 | 07-19 | 1 | BAS-02 | see 07-SECURITY.md | Task 3: Total, token-aware argv scrub in run manifests (05-REVIEW WR-01) | unit/integration (TDD) | src/ai/tests/test_run_manifest.py | ✅ | ✅ green |
| 7-20-01 | 07-20 | 6 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 1: Runbook, dev-slide rule and the shared exit-code table (README, DEV_GUIDE, Phase 6 | unit/integration | src/ai/tests/test_datasets_docs.py | ✅ | ✅ green |
| 7-20-02 | 07-20 | 6 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 2: ARCHITECTURE and the two Phase 7 ADRs | doc check (grep) | grep checks on docs (see PLAN `<automated>`) | ✅ | ✅ green |
| 7-21-01 | 07-21 | 6 | BAS-02, BAS-03 | see 07-SECURITY.md | Task 1: Real pilot G end to end — preflight → 10 units under one lease → pilot_g.json → am | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-21-02 | 07-21 | 6 | BAS-02, BAS-03 | see 07-SECURITY.md | Task 2: [USER] Commit protocol v2 + shared hparams and approve the V0 CV run | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-21-03 | 07-21 | 6 | BAS-02, BAS-03 | see 07-SECURITY.md | Task 3: Commit v2, run the real V0 CV with analysis, and check every BAS-02/BAS-03 exit it | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-22-01 | 07-22 | 7 | BAS-04 | see 07-SECURITY.md | Task 1: [USER] Approve the V0 refit and its permanent registration | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-22-02 | 07-22 | 7 | BAS-04 | see 07-SECURITY.md | Task 2: Refit → register → real backend prediction test, end to end on the real cohort | unit/integration | src/backend/tests/test_phase7_real_tcga.py | ✅ | ✅ green |
| 7-22-03 | 07-22 | 7 | BAS-04 | see 07-SECURITY.md | Task 3: Restart the app, smoke the real API, and hand the visual check to the end-of-phase | real-data gate (point-in-time) | curl live `/api/models` + privacy scan (07-22 halted; superseded by 07-32) | n/a | ⬜ superseded |
| 7-23-01 | 07-23 | 11 | BAS-01, BAS-02, BAS-03, BAS-04 | see 07-SECURITY.md | Task 1: Phase exit checks end to end — all suites, counts, XR-03 with its recorded excepti | unit/integration | src/backend/tests/test_phase7_real_tcga.py | ✅ | ✅ green |
| 7-23-02 | 07-23 | 11 | BAS-01, BAS-02, BAS-03, BAS-04 | see 07-SECURITY.md | Task 2: Vietnamese phase report, Key numbers and requirement traceability from the run JSO | unit/integration | src/ai/tests/test_datasets_docs.py | ✅ | ✅ green |
| 7-23-03 | 07-23 | 11 | BAS-01, BAS-02, BAS-03, BAS-04 | see 07-SECURITY.md | Task 3: Tell Phases 9 and 16 that the Phase 7 pin is protocol v3, and point 07-CONTEXT D-2 | unit/integration | src/ai/tests/test_datasets_docs.py | ✅ | ✅ green |
| 7-24-01 | 07-24 | 1 | BAS-04 | see 07-SECURITY.md | Task 1: End-to-end final-weights opt-in through train_mil, default path proven unchanged | unit/integration (TDD) | src/ai/tests/test_trainer_final_weights.py, src/ai/tests/test_trainer_scheduler.py, src/ai/tests/test_training.py | ✅ | ✅ green |
| 7-24-02 | 07-24 | 1 | BAS-04 | see 07-SECURITY.md | Task 2: The opt-in reaches the checkpoint contract through run_training; CV and runner sui | unit/integration (TDD) | src/ai/tests/test_trainer_final_weights.py, src/ai/tests/test_training_runner.py, src/ai/tests/test_cv_runner.py, src/ai/tests/test_contract_regression_pins.py | ✅ | ✅ green |
| 7-25-01 | 07-25 | 3 | BAS-04 | see 07-SECURITY.md | Task 1: refit_rule.py end to end — canonical v3 block → E → training overrides → guard ver | unit/integration (TDD) | src/ai/tests/test_refit_rule.py | ✅ | ✅ green |
| 7-25-02 | 07-25 | 3 | BAS-04 | see 07-SECURITY.md | Task 2: protocol v3 — record_refit_rule, check_refit_amendment, check_protocol_chain, v3-a | unit/integration (TDD) | src/ai/tests/test_eval_protocol.py, src/ai/tests/test_eval_protocol_template.py, src/ai/tests/test_refit_rule.py | ✅ | ✅ green |
| 7-26-01 | 07-26 | 4 | BAS-04 | see 07-SECURITY.md | Task 1: Held-out accounting and the shipped temperature, end to end through build → valida | unit/integration (TDD) | src/ai/tests/test_model_card.py, src/backend/tests/test_analysis_api.py | ✅ | ✅ green |
| 7-26-02 | 07-26 | 4 | BAS-04 | see 07-SECURITY.md | Task 2: Architecture, variant and limitations from the contract and the refit rule | unit/integration (TDD) | src/ai/tests/test_model_card.py, src/ai/tests/test_inference.py, src/backend/tests/test_analysis_api.py | ✅ | ✅ green |
| 7-27-01 | 07-27 | 6 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 1: Protocol v3 through the CLIs end to end — record from a complete synthetic CV run, | unit/integration | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-27-02 | 07-27 | 6 | BAS-02, BAS-04 | see 07-SECURITY.md | Task 2: CR-01 for CV runs — no completed manifest after a lock change or a dirty scan; loa | unit/integration (TDD) | experiments/tests/test_run_cv.py | ✅ | ✅ green |
| 7-28-01 | 07-28 | 7 | BAS-04 | see 07-SECURITY.md | Task 1: Protocol-v3 refit end to end — CV run → E → run_refit (fixed epochs, final weights | unit/integration (TDD) | src/ai/tests/test_cv_runner.py, experiments/tests/test_refit_register.py | ✅ | ✅ green |
| 7-28-02 | 07-28 | 7 | BAS-04 | see 07-SECURITY.md | Task 2: Chance-level guard and CR-01 ordering — 'completed' is the last write, exit 9 for  | unit/integration (TDD) | experiments/tests/test_refit_register.py | ✅ | ✅ green |
| 7-28-03 | 07-28 | 7 | BAS-04 | see 07-SECURITY.md | Task 3: Temperature fit flags (WR-02) and binding the refit to the CV run's configuration  | unit/integration (TDD) | experiments/tests/test_refit_register.py | ✅ | ✅ green |
| 7-29-01 | 07-29 | 8 | BAS-04 | see 07-SECURITY.md | Task 1: Registration gate end to end — guard verdict, held-out accounting, v3 rule, at-bou | unit/integration (TDD) | experiments/tests/test_refit_register.py | ✅ | ✅ green |
| 7-29-02 | 07-29 | 8 | BAS-04 | see 07-SECURITY.md | Task 2: register_model.py --dry-run shows the exact card and writes nothing | unit/integration (TDD) | experiments/tests/test_refit_register.py, experiments/tests/test_experiment_scripts.py, experiments/tests/test_train_mil_contracts.py | ✅ | ✅ green (flaky dry-run comparison fixed in `7560134`) |
| 7-29-03 | 07-29 | 8 | BAS-04 | see 07-SECURITY.md | Task 3: Exit-code table 0-9, the v3 runbook steps and the architecture text | unit/integration | src/ai/tests/test_datasets_docs.py | ✅ | ✅ green |
| 7-30-01 | 07-30 | 5 | BAS-04 | see 07-SECURITY.md | Task 1: D-37 display strings end to end — backend result → API → TS type → rendered percen | unit/integration (TDD) | src/backend/tests/test_analysis_api.py | ✅ | ✅ green |
| 7-30-02 | 07-30 | 5 | BAS-04 | see 07-SECURITY.md | Task 2: ModelCardLine crash guard, no-card honesty line and vitest coverage | full suite | cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build | ✅ | ✅ green |
| 7-31-01 | 07-31 | 9 | BAS-04 | see 07-SECURITY.md | Task 1: Real back-test → E → v3 drafted by the CLI → chain checked → ADR-38 drafted (nothi | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-31-02 | 07-31 | 9 | BAS-04 | see 07-SECURITY.md | Task 2: [USER] Approve protocol v3 and ADR-38 as one pre-registration commit | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-31-03 | 07-31 | 9 | BAS-04 | see 07-SECURITY.md | Task 3: One pre-registration commit, then the post-commit checks the refit will run | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-32-01 | 07-32 | 10 | BAS-04 | see 07-SECURITY.md | Task 1: v3 refit end to end on the real cohort → guard → dry-run card; halted run refused  | real-data gate (point-in-time) | inline check on git-ignored real run dirs / the approved commit (see PLAN `<automated>`) | n/a | ✅ green at execution |
| 7-32-02 | 07-32 | 10 | BAS-04 | see 07-SECURITY.md | Task 2: [USER] Approve the permanent registration of V0 with the card shown | human gate (checkpoint:decision, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |
| 7-32-03 | 07-32 | 10 | BAS-04 | see 07-SECURITY.md | Task 3: Register V0, pass the real backend test, restart the app for Task 4 and smoke the  | unit/integration | src/backend/tests/test_phase7_real_tcga.py | ✅ | ✅ green |
| 7-32-04 | 07-32 | 10 | BAS-04 | see 07-SECURITY.md | Task 4: [USER] Check the real V0 prediction in the app (blocking; the reply is recorded ve | human gate (checkpoint:human-verify, blocking-human) | — (user decision / visual check; reply recorded verbatim in the SUMMARY) | n/a | ✅ manual (done) |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [x] `experiments/conftest.py`, `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` — isolate `WSI_PROCESSED_DIR` and `WSI_MODELS_DIR` to absolute tmp paths (C-06)
- [x] `src/ai/tests/fixtures/eval_protocol_template.yaml` + edits to `test_eval_protocol_template.py` and `test_run_manifest.py:53` — decouple Phase 5 template tests from the live protocol file **before** the real protocol freeze (C-02)
- [x] `experiments/tests/test_benchmark_json_hygiene.py` — envelope test accepts `bench-tcga-prepare/1.0` (C-03)
- [x] Shared synthetic site-cohort fixture (8 sites × 6 patients, `split`/`site_id`/`fold`, caches with a pinned `extraction_id`) plus the 5-fold Phase 6-shaped fixture for `test_cv_freeze.py`
- [x] `src/ai/tests/fixtures/confidence_format_cases.json` — D-37 rows including the mandatory trap rows
- [x] New test files: `test_cohort_batch.py`, `test_cv_runner.py`, `test_eval_protocol.py`, `test_cv_freeze.py`, `test_cv_analysis.py`, `test_bias_checks.py`, `test_model_card.py`, `test_confidence_format.py` (src/ai); `test_prepare_features_batch.py`, `test_run_cv.py`, `test_refit_register.py` (experiments); `test_phase7_real_tcga.py` (backend, skip-guarded)
- [x] No new framework install

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Pilot JSON committed; every cohort slide prepared with a pinned `extraction_id`; `cohort_extractions_v1.json` + sidecar | BAS-01 | Real cohort + GPU lease + user approval | D-08 / D-10 commands; `assert_committed_json_clean` on `experiments/benchmarks/tcga_resnet_pilot.json` |
| Frozen split verifies; pilot G; v2 amendment; V0 CV run dir with `test_access_count: 0`, `test_ids_absent: true` | BAS-02 | Real data, pre-registration commits by the user | `freeze_cv_split.py … --verify`; `run_cv.py --check-protocol`; `--pilot-g`; `--record-pilot-g`; full run; `check_amendment == []` |
| REPORT.md labelled as model-selection estimate; `summary.json`, `temperature.json`, `bias/*.json` exist | BAS-03 | Depends on the real CV run | `analyze_cv.py --run <cv_run> --qc-csv …` |
| Real V0 prediction on a TCGA dev slide in the AnalysisPanel with calibrated probabilities; model card says "held-out test: not yet evaluated" | BAS-04 | Real model + app | `pytest tests/test_phase7_real_tcga.py -rs` (backend, 1 passed 2026-10-17) + visual check in the app (07-32: user reply "confirmed", screenshot `07-32-analysis-panel.png`) |
| Protocol v3 + ADR-38 pre-registered on the real configuration before the refit; guard back-test on the real CV units and the halted 07-22 refit; E = 39 | BAS-04 | One-way pre-registration commit by the user on real evidence | 07-31: `run_cv.py --record-refit-rule`, `--check-protocol` all PASS, `check_protocol_chain == []`; user reply `approve-executor-commits` (commit `c5627c6`) |
| v3 refit guard pass, registration decision on the exact dry-run card, halted-refit negative check | BAS-04 | Real refit + one-way registration | 07-32: refit run `20261017-0237_refit_v0_1d848a6d` (guard passed, test access 0); `register_model.py --dry-run` on the halted refit exits 7; user reply `approve` |

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags
- [x] Feedback latency < 60s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** validated 2026-10-17

---

## Validation Audit 2026-10-17

| Metric | Count |
|--------|-------|
| Tasks mapped | 88 (80 automated, 8 human gates) |
| Gaps found | 1 (07-29/2 flaky: dry-run vs written card compared `created_at`) |
| Resolved | 1 (test compares cards without the registration timestamp; `7560134`) |
| Escalated | 0 |

Out of scope (Phase 6 test, noted in STATE.md): `src/ai/tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`
failed once in a combined run on 2026-10-17 and passed 3/3 alone and in a full re-run.
