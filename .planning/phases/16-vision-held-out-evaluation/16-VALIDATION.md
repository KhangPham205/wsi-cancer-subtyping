---
phase: 16
slug: vision-held-out-evaluation
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: validated
nyquist_compliant: true
wave_0_complete: true
created: 2026-10-19
---

# Phase 16 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `16-RESEARCH.md` § Validation Architecture. `REPO` is the repository root; the path
> contains spaces, so always quote it.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (three Python suites: `src/ai`, `experiments`, `src/backend`); vitest 2.0.3 + @testing-library/react 15; Playwright 1.63; `tsc --noEmit`; `vite build` |
| **Config file** | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q"`); `experiments/pytest.ini` + `experiments/conftest.py` (autouse `_isolate_wsi_env`: `WSI_EVAL_LOCKS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_SPLITS_DIR`, `WSI_JOBS_DIR` → `tmp_path`); `src/backend/tests/conftest.py`; `src/frontend/package.json` |
| **Quick run command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_heldout_eval.py tests/test_attention_checks.py tests/test_heldout_attention.py tests/test_model_card.py tests/test_test_lock.py -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests/test_evaluate_test.py -q` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` (≈ 14 min) ; `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | per-task quick loop ≤ 60 s; experiments full suite ≈ 14 min; other full suites several minutes |

**Baselines (AGENTS.md, Phase 9 close):** src/ai 1728 passed / 1 skipped, backend 208, experiments 599,
vitest 35, Playwright 1. Phase 10 is executing now and will move these; record post-Phase-10 numbers at
plan start. CONTEXT exit-checklist minimum increments: ≥ 28 wsi_ai, ≥ 3 backend, ≥ 29 experiments,
≥ 2 vitest (plus the extra tests 16-RESEARCH.md recommends).

**Isolation:** synthetic tests set every `WSI_*` directory to tmp through the autouse fixtures and never
read or write the real `data/eval_locks/` or `experiments/runs/` (an autouse guard asserts both are
unchanged). **The real held-out test is never touched by any test or quick command.** The one real
`test_lock status` probe runs only after the unlock plan.

---

## Sampling Rate

- **After every task commit:** run the single test file(s) of the task (never the full experiments suite: ≈ 14 min).
- **After every plan wave:** the quick-run set above + `tests/test_attention_checks.py` + `tests/test_test_lock.py` + `tests/test_run_manifest.py`; frontend suites in waves that touch the frontend; backend suite in waves that touch the backend.
- **Before `/gsd-verify-work`:** all five suites green, the API import guard green, grep gates empty. The real unlock plan also requires the real preflight to PASS and the user's explicit go.
- **Max feedback latency:** 60 seconds (Phase 7 convention).

---

## Per-Task Verification Map

Task IDs are assigned by the planner. This table was seeded per requirement and filled on 2026-10-19 from the 29-plan breakdown (16-01..16-29); `T<n>` is the task number inside the plan.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 16-05-T1, 16-05-T2 | 16-05 | 1 | EVV-01 | — | N/A | unit | `src/ai`: `pytest tests/test_heldout_eval.py -q` (hand-computed toy; AUC symmetric; per-class PR-AUC + prevalence; Wilson 27/30 [0.744, 0.965] ±1e-3; shared seeded indices; delegates to `stats`) | ✅ | ✅ green (30 passed) |
| 16-12-T1 | 16-12 | 3 | EVV-01 | — | Checkpoint T applied, never fitted on test | unit | `src/ai`: `pytest tests/test_heldout_eval.py -q -k calibration` (monkeypatch `calibration.fit_temperature` to raise; missing T → null + reason; argmax unchanged) | ✅ | ✅ green (5 passed) |
| 16-12-T2; wording 16-03 | 16-12, 16-03 | 3, 1 | EVV-01 | — | No "better/outperforms/significant" wording | unit | `src/ai`: `pytest tests/test_heldout_eval.py tests/test_evaluation_wording.py -q -k "comparison or wording"` (McNemar b=6,c=0 → 0.03125; identical models ΔAUC 0; V0 confound sentence) | ✅ | ✅ green (38 passed) |
| 16-12-T2 | 16-12 | 3 | EVV-01 | — | N/A | unit | `src/ai`: `pytest tests/test_heldout_eval.py -q -k "strata or cv_vs_test"` (single-class stratum AUC null + reason; shortcut trigger > 0.95) | ✅ | ✅ green (3 passed) |
| 16-06-T1 | 16-06 | 1 | EVV-01 | — | One prediction implementation | unit | `src/ai`: `pytest tests/test_inference.py -q -k batch_predict_matches_run_slide_inference` (abs Δlogit ≤ 1e-5, attention equal, dual-path) | ✅ | ✅ green (2 passed) |
| 16-11-T1..T3, 16-13-T1..T3 | 16-11, 16-13 | 2, 3 | EVV-01 | T: second held-out access | Preflight is read-only; lock acquired once; new member refused | integration (tmp world) | `experiments`: `pytest tests/test_evaluate_test.py -q` (preflight exit 2/3/4/6 rows, alias/deployed V4, leakage, plan uncommitted / protocol mismatch C10/C11, lock nonzero, confirm-unlock, single access + versioned rerun, identical slide set, prior-peek disclosure, SYNTHETIC label, seed refit, pseudonymous + scanned before lock, run dir outside runs, gpu_busy) | ✅ | ✅ green (72 passed (full module, 22 min)) |
| 16-20-T2 | 16-20 | 6 | EVV-01 (XR-01) | T: lock namespace split | Lock path/count invariant to dev folds and serialisation | integration | `experiments`: `pytest tests/test_evaluate_test.py -q -k "lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds or new_member_refused_then_second_access_with_reason"` | ✅ | ✅ green (2 passed) |
| 16-17-T2 (exit 5), 16-13-T2 (exit 6) | 16-17, 16-13 | 5, 3 | EVV-01 (XR-12) | T: silent CPU fallback | Held lease → exit 5 `gpu_busy`, no predictions, no lock; missing cache → exit 6 | integration + grep | `experiments`: `pytest tests/test_evaluate_test.py -q -k "gpu_busy_exit_5 or missing_test_features_exit_6 or slide_set_mismatch_exit_6"`; `grep -nE 'exit.{0,12}75\|75.{0,12}gpu_busy' experiments/evaluate_test.py experiments/heldout_report.py experiments/update_model_card.py experiments/README.md` is empty | ✅ | ✅ green (4 passed; grep empty) |
| 16-04-T1, 16-04-T2 | 16-04 | 1 | EVV-02 | — | Library stays split-agnostic (no lock import) | unit | `src/ai`: `pytest tests/test_heldout_attention.py tests/test_attention_checks.py -q` (cascade level map; deterministic per seed, parent untouched; classifier re-init leaves attention unchanged; deletion count ceil, ≥ 1 kept; top > random on planted signal; stability pairs + Jaccard; gate summary only for channel attention) | ✅ | ✅ green (24 passed) |
| 16-21-T1 | 16-21 | 7 | EVV-02 (XR-15) | T: second held-out access | Attention stage reuses the evaluation grant in-process; count stays 1 | integration | `experiments`: `pytest tests/test_evaluate_test.py -q -k "attention_stage_reuses_evaluation_grant_in_process or attention_before_unlock_exit_4"` | ✅ | ✅ green (2 passed) |
| 16-22-T1..T3 | 16-22 | 8 | EVV-03 | T: identifier leak in published report | Publish refuses SYNTHETIC and passes the full privacy scan | unit | `experiments`: `pytest tests/test_heldout_report.py -q` (rendered from JSON, prints access/rerun counts; paper values carry page/modality/`comparable:false`/config notes; banned phrases absent, negations allowed) | ✅ | ✅ green (13 passed) |
| 16-10-T1, 16-10-T2 | 16-10 | 2 | EVV-03 | — | Card validator accepts 1.0/1.1/1.2 incl. dual-path 1.2 (C2); "evaluated once" rejected at count > 1 | unit | `src/ai`: `pytest tests/test_model_card.py -q` | ✅ | ✅ green (87 passed) |
| 16-23-T1..T3; refusal test 16-24-T2 | 16-23, 16-24 | 8, 9 | EVV-03 | — | Card update atomic, before copy, full-sha match; invalid card leaves file unchanged | integration | `experiments`: `pytest tests/test_update_model_card.py -q`; `pytest tests/test_heldout_report.py -q -k report_and_card_cli_refuse_run_dir_outside_experiments_runs` | ✅ | ✅ green (15 passed; refusal test 1 passed) |
| 16-14-T1..T3 (backend); 16-16, 16-18, 16-19 (vitest) | 16-14, 16-16, 16-18, 16-19 | 3, 4, 5, 6 | EVV-03 | T: identifier leak via API | `/api/models` and card endpoint expose held-out fields privacy-clean | backend + vitest | `src/backend`: `pytest tests/test_analysis_api.py tests/test_phase16_heldout_card.py -rs`; `src/frontend`: `npx vitest run` | ✅ | ✅ green (backend 57 passed; vitest 413 passed) |
| 16-14-T3; real re-run 16-02-T3 | 16-14, 16-02 | 3, 14 | EVV-03 (C15) | — | Real-state test accepts `evaluated` after the run | backend (real, skip-guarded) | `src/backend`: `pytest tests/test_phase7_real_tcga.py -rs` | ✅ | ✅ green (1 passed (real, evaluated, count 1)) |
| 16-24-T1 | 16-24 | 9 | EVV-01..03 | — | Synthetic end-to-end dry run through the real CLI | integration | `experiments`: `pytest tests/test_evaluate_test.py::test_full_pipeline_synthetic_end_to_end -q` | ✅ | ✅ green (1 passed) |
| 16-24-T2 | 16-24 | 9 | Exit invariants | — | Single `INFERENCE_PIPELINE_VERSION = "1.1.0"`; API import guard green | grep | `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` shows one line | ✅ | ✅ green (one `1.1.0` line) |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [x] `experiments/tests/heldout_world.py` — shared Phase-9-shaped synthetic world (extract the `registered_run` machinery from `test_ablation.py` so both modules import it; deployed variant V4, 3×2 folds, test partition, V0–V5 registered, `frozen_set.json`, fold checkpoints, `cohort-features/1.0`, QC CSV with `site_id/scanner_id/mag_class/compression`)
- [x] a trained-provenance tiny-checkpoint builder (real-mode rows) + an autouse guard asserting the real `data/eval_locks/` and `experiments/runs/` did not change
- [x] a tmp git repo helper that commits `heldout_eval.yaml` + protocol (copy `test_ablation.py::init_repo`)
- [x] skeletons per CONTEXT test names: `src/ai/tests/test_heldout_eval.py`, `src/ai/tests/test_heldout_attention.py`, `experiments/tests/test_evaluate_test.py`, `experiments/tests/test_heldout_report.py`, `src/backend/tests/test_phase16_heldout_card.py`
- [x] no framework install needed (pytest, vitest and Playwright are present)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| The one-time held-out unlock | EVV-01 | Irreversible; the user approves it (CONTEXT `<user_actions>`) | After the real preflight PASSES and the user gives an explicit go: run `evaluate_test.py --stage run --confirm-unlock`, then `python -m wsi_ai.evaluation.test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` shows access count 1. Never run the status probe before the unlock. |
| Model-card update on the six registered cards | EVV-03 | Mutates registered artefacts; user-approved | `update_model_card.py` per member; the before copies and full-sha matches are kept in the run directory |
| Model card and AnalysisPanel show the test metrics | EVV-03 | Visual check of the real UI | Open the deployed V4 in the app; the ModelCard table and the AnalysisPanel line show the held-out metrics with the access count; take a screenshot for the SUMMARY |

All three manual-only checks were done with the user on 2026-10-21. The unlock: 16-01, reply "approve"; lock count 1, read-only status. The card update: 16-02, reply "approve + gap item (Recommended)"; six cards at 1.2, evaluated. The UI check: 16-29, reply "approved + extend gap item (Recommended)"; 24 screenshots in `uat/`.

---

## Validation Sign-Off

- [x] All tasks have `<automated>` verify or Wave 0 dependencies
- [x] Sampling continuity: no 3 consecutive tasks without automated verify
- [x] Wave 0 covers all MISSING references
- [x] No watch-mode flags (`npx vitest run`, one-shot pytest)
- [ ] Feedback latency < 60s. Not met for the whole experiments module: `test_evaluate_test.py` takes about 22 min and its selected tests 1–3 min, because every CLI test builds the synthetic world. The `src/ai`, backend and vitest selections each run in under 3 s to 70 s.
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** validated 2026-10-21 (`/gsd-validate-phase 16`)

---

## Validation Audit 2026-10-21

| Metric | Count |
|--------|-------|
| Gaps found | 0 |
| Resolved | 0 |
| Escalated | 0 |

Every row's automated command was run as written, at HEAD `bc96bef`, and exited 0. Every `-k` selector matched at least one test, and the two grep gates passed. The real state was unchanged throughout: lock count 1, tracked tree clean. Notes:

- The suite-wide numbers come from 16-29 and the guard-test fix `66a0d1a`:
  - src/ai 4466 passed, with exactly the 218 known `[rag-build]` failures (the host has no `[rag-build]` extra);
  - experiments 795 passed, 1 skipped (the opt-in rehearsal);
  - backend 368 passed;
  - vitest 413;
  - Playwright 20.
- 16-VERIFICATION.md reports a behaviour gap, not a coverage gap: the card and UI attention labelling. The randomisation stage is not named, the attention_uv ρ is not shown, and the UI labels the interval like a CI of the median. No test asserts these labels today. The Phase 16 gap plan must add one (vitest for the EN/VI lines and a card-block unit test) when it fixes them.
- A concurrent `/gsd-code-review 16 --fix` run in another session (worktree branch `gsd-reviewfix/16-740607`, started 20:29) may change code these rows cover. Re-run this audit after it merges.
