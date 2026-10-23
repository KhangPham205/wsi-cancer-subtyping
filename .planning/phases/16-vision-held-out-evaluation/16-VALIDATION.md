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
| 16-30-T1, 16-30-T2 | 16-30 | 1 | EVV-02, EVV-03 | T-16-104..107: card names its stage and level | Card block carries `randomisation_stage`, `randomisation_level`, `attention_uv_median_rho`, `attention_uv_level` copied unchanged; validator all-or-none and pre-registered; six registered cards still load | unit + integration | `experiments`: `pytest tests/test_update_model_card.py -v -o addopts="" -k "attention or torch_free or atomic"`; `src/ai`: `pytest tests/test_model_card.py tests/test_heldout_eval.py tests/test_evaluation_wording.py -q -o addopts=""`; `load_model_card` over the six registered cards with the lock sha256 equal before and after | ✅ | ✅ green (16-39 full runs: 27 `test_evaluated_block_attention*` and the two `held_out_card_block` tests passed in src/ai; the two card tests of 16-30 and `test_update_model_card_is_torch_free` passed in experiments) |
| 16-31-T1, 16-31-T2 | 16-31 | 2 | EVV-01, EVV-03 | T-16-108..110: named-key projection | Card endpoint projects the uv rho and allowlisted level tokens (old cards unchanged); IN-06b typed `HeldOutRocAuc` (closed five keys); IN-05b real-state test follows the lock count | backend | `src/backend`: `.venv/bin/python -m pytest tests/test_screening_api.py -q -o addopts="" -k "held_out or projection or card"`; `.venv/bin/python -m pytest -q -o addopts="" -rs` | ✅ | ✅ green (16-39 full backend run: 373 passed, 0 skipped; the three projection tests, `test_held_out_roc_auc_is_a_typed_model` and the lock-following `test_registered_deployed_card_evaluated_access_count_1` passed) |
| 16-32-T1..T3 | 16-32 | 3 | EVV-02, EVV-03 | T-16-111..113: label, token, guard | Rho brackets read "95 % CI of the per-slide mean" (EN, VI); level-named lines plus the attention_head line; IN-05a rule 5 fails closed on a missing weights prefix | vitest + tsc + build | `src/frontend`: `npx vitest run src/features/screening/ModelCard.test.tsx src/i18n/i18n.test.tsx && npx tsc --noEmit`; `npx vitest run src/features/screening src/i18n src/services/api.test.ts && npx tsc --noEmit`; `npx vitest run && npx tsc --noEmit && npx vite build` | ✅ | ✅ green (16-39: vitest 421 passed (22 files), tsc clean, build ok; Playwright 20 passed) |
| 16-33-T1..T3 | 16-33 | 4 | EVV-02, EVV-03 | T-16-114..117: re-apply of registered cards | Six cards re-applied after the user's approval; V0 and V4 name the level and carry the uv rho, V1, V2, V3 and V5 byte-identical; lock count 1 | real-state (skip-guarded) | `experiments/update_model_card.py --run-dir 20261021-0558_heldout_74321782 --model-id <id> --dry-run` for the six ids exits 0 and `test_lock status` shows access_count 1; `src/backend`: `.venv/bin/python -m pytest tests/test_phase16_heldout_card.py -rs` | ✅ | ✅ green (16-39 full backend run: `test_registered_attention_cards_name_the_randomisation_level` passed, 0 skipped; lock sha256 and access_count 1 unchanged) |
| 16-34-T1..T3 | 16-34 | 5 | EVV-02, EVV-03 | T-16-118..120: no identifier in a screenshot | Eight re-captured V4 and V0 held-out screenshots (EN and VI, 380 px and widened) DOM-checked, then approved by the user | manual + DOM check | Playwright capture on scratch copies with a DOM identifier check and a content check per crop; user reply "approved" (recorded in the 16-34 SUMMARY) | ✅ | ✅ green (8 of 8 DOM-clean, 24 PNG files in `uat/`; Playwright suite 20 passed in 16-39) |
| 16-35-T1..T3 | 16-35 | 1 | EVV-01 | T-16-121..126: second access prepared on a spent lock | `--new-test-access --reason` at preflight, seed-refits and freeze reads the spent lock and never writes it; one acquire at the run stage; refusals (reason length, lone flag, count 0, spent run dir, `subject_already_accessed`, count drift) leave the lock byte-identical | integration (tmp world) | `experiments`: `pytest tests/test_evaluate_test.py -q -o addopts="" -k "second_access_prepared or new_member_refused_then_second_access or lock_nonzero_before_first_unlock or repeated_preflight_on_a_spent_lock or preflight_refuses_a_run_dir_with_a_frozen_access_set or reason_exit_table"`; `-k "prepare_new_access or reopens_a_spent_run_dir or subject_already_accessed or prepared_reason or prepared_count_drift or unused_stage_flags or take_only_their_flags"`; `-k "seed_refits_accept_a_spent_lock or seed_refit_changes_weights_default_seed_unchanged"`; `grep -v '^\s*#' experiments/evaluate_test.py \| grep -c "lock\.acquire("` is 1 | ✅ | ✅ green (16-39 full experiments run: 818 passed, 1 skipped, 0 failed; the eight 16-35 tests passed; one production `lock.acquire(`) |
| 16-36-T1, 16-36-T2 | 16-36 | 2 | EVV-01, EVV-02 | T-16-127..130: help derived from STAGE_FLAGS | Help of `--confirm-unlock`, `--new-test-access`, `--reason`, `--rerun` names the stages that take it (closes the 16-25 help-text item); IN-02 positive class check at preflight; IN-03 deletion bootstrap uses the protocol seed; IN-04 guarded branch roles | integration + CLI | `experiments`: `pytest tests/test_evaluate_test.py -q -o addopts="" -k "flag_help_names_the_stages or unused_stage_flags or reason_exit_table"` and `COLUMNS=400 python evaluate_test.py --help \| grep -q "stages: run, attention"`; `-k "positive_class_must_be_the_last or deletion_bootstrap_uses_the_protocol or branch_roles_tolerates or attention_checks_json_schema or real_heldout_plan_is_pinned"` | ✅ | ✅ green (16-39 full experiments run: the five tests passed, including `test_real_heldout_plan_is_pinned` on the real plan) |
| 16-37-T1, 16-37-T2 | 16-37 | 1 | EVV-01 | T-16-131, T-16-132 | IN-01 `TestLock.acquire` reads `LOCK_TIMEOUT_S`; IN-06a one `SYNTHETIC_FIXTURE_BANNER` object, text unchanged | unit | `src/ai`: `pytest tests/test_test_lock.py -q -o addopts=""`; `pytest tests/test_evaluation_wording.py tests/test_cv_analysis.py -q -o addopts=""`; `experiments`: `pytest tests/test_analyze_cv.py -q -o addopts=""` | ✅ | ✅ green (16-39 full src/ai run: `test_acquire_uses_the_module_lock_timeout` and `test_cv_analysis_banner_is_the_wording_constant` passed) |
| 16-39-T1 | 16-39 | 6 | EVV-01..03 | T-16-135, T-16-137: suites on the real state | Five suites on the main checkout after the last code change; src/ai at exactly its known baseline; lock sha256 and count unchanged; exit greps hold | full suites + grep | the five suite commands of `AGENTS.md` (verified commands) run one at a time in the background; `grep -rn "INFERENCE_PIPELINE_VERSION = " src/ai/wsi_ai` one line; XR-12 grep empty; `test_lock status` access_count 1 | ✅ | ✅ green (src/ai 4500 passed, 1 skipped, 124 failed + 94 errors = the known 218, none outside `test_knowledge_*` and `test_retrieval_linking*`; experiments 818 passed, 1 skipped, including the two `-I` torch-free tests; backend 373; vitest 421; Playwright 20) |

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

---

## Validation Audit 2026-10-22 (gap-closure round, 16-39)

| Metric | Count |
|--------|-------|
| Gaps found | 0 |
| Resolved | 2 (the two open notes of the 2026-10-21 audit) |
| Escalated | 0 |

The per-task map above gained nine rows (16-30 to 16-37 and 16-39); no earlier row or frontmatter value changed. The five full suites ran on the main checkout after the last gap-closure code change (16-39 Task 1, exit codes and junit or summary output kept in the session scratchpad):

- src/ai: 4500 passed, 1 skipped, 124 failed + 94 errors = the known 218 `[rag-build]` cases, all in `test_knowledge_*` and `test_retrieval_linking*` files, none elsewhere (host without the `[rag-build]` extra);
- experiments: 818 passed, 1 skipped (the opt-in rehearsal), 0 failed or errored, including `test_update_model_card_is_torch_free` and `test_report_is_torch_free`;
- backend: 373 passed, 0 skipped;
- vitest: 421 passed (22 files); `tsc --noEmit` clean; `vite build` ok;
- Playwright: 20 passed.

Exit checks after the suites: lock `access_count` 1 with an unchanged sha256, one `INFERENCE_PIPELINE_VERSION = "1.1.0"`, the XR-12 grep empty, one production `lock.acquire(` (inside `_acquire_access`).

Resolved notes of the 2026-10-21 audit:

- **Missing attention-label tests: RESOLVED.** 16-30 (card-block unit tests and the validator rules), 16-31 (backend projection tests) and 16-32 (vitest for the EN and VI lines, the CI-of-the-mean label and the level-named lines) added the tests that note asked for; the rows above name them and the 16-39 runs passed them.
- **Review-fix worktree caveat: CLOSED.** The `/gsd-code-review 16 --fix` fixes (16-REVIEW-FIX.md: CR-01 `380b255`, CR-02 `73e5426` and `7c89956`, WR-01 `d333932`, WR-05 `31fb0cc`, plus the WR-03 report regeneration `a40eddc`) are merged on this branch; the suites above ran after them on the main checkout (so the two `-I` torch-free tests the fix worktree could not run now pass), and the user confirmed the four logic-change fixes at the 16-39 blocking checkpoint.

Still open from the sign-off: the feedback-latency item (the experiments module takes about 79 min in a full run; the per-task selections are the quick loop). Manual-only checks are unchanged; the 16-34 screenshots were approved by the user.
