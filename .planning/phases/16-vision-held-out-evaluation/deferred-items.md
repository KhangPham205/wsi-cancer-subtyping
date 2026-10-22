# Phase 16 deferred items

Out-of-scope discoveries logged by plan executors; none blocks the plan that found it.

## From 16-14 (backend held-out fields)

- `src/backend/tests/test_phase10_real_heatmap.py` lines 258 and 273 assert that the real V0 card's screening summary and
  card body still carry `HELD_OUT_NOT_EVALUATED`. The test passes today. Once 16-23 writes the evaluated block into the
  real V0 card it will fail, so 16-23 (or the 16-01 closure) must change those assertions to follow the real held-out lock
  read-only, as `expected_held_out_status` / `real_test_lock_access_count` in `src/backend/tests/test_phase7_real_tcga.py`
  now do. Not edited by 16-14: the file is outside that plan's declared files.
  **RESOLVED in 16-02** (commit `4fa30c3`, test-only): both assertions now follow the read-only lock count through
  `expected_held_out_status` / `real_test_lock_access_count` (0 accesses: exact "not yet evaluated"; from 1: the evaluated D-01
  wording with the same access count). Full backend suite after the fix: 368 passed, 0 skipped.

## From 16-25 (held-out runbook and ADRs)

- **RESOLVED by 16-36** (commit `757bcb1`: the help of `--confirm-unlock`, `--new-test-access`, `--reason` and `--rerun` is generated from `STAGE_FLAGS` by `_stages_taking` and pinned by `test_flag_help_names_the_stages_that_take_it`, which passed in the 16-39 full run). Original item: `experiments/evaluate_test.py --help` describes `--reason` and `--rerun` as "(stage run only)", but `STAGE_FLAGS["attention"]`
  accepts both (an attention rerun, 16-21) and the module docstring says so. The runbook documents the code (`--stage attention
  --rerun --reason TEXT`); the two argparse help strings are stale. A one-line help-text fix belongs to a later code plan or the
  gap plan; docs-only 16-25 did not touch `experiments/evaluate_test.py`.
- **INFORMATIONAL, left as is by decision (16-39).** The stdout closing line is `Held-out test accessed N time(s)` (`access_count_line`), while 16-CONTEXT D-27 words it
  `test accessed N time(s)`. The runbook uses the code's text; the label and access line inside reports and cards
  (`test accessed N time(s)`) are a different string and unchanged.

## From 16-20 (reasoned second access at the run stage)

- **RESOLVED by the Phase 16 gap plan (16-35, 16-36, 16-38).** Original limit: a run directory for a second test access could not be prepared after access 1, because preflight,
  seed-refits and freeze exit 4 on a spent lock; only the run stage took a reasoned second access. 16-35 (commits `9c45be2`, `d862adb`, `5072c13`) accepts a spent lock at those
  three stages only with `--new-test-access --reason` (read only, reason and lock count recorded and re-checked at every later stage, one acquire at the run stage, a frozen set that
  is already an access refused as `subject_already_accessed`); 16-36 derives the flag help from `STAGE_FLAGS`; 16-38 documents the flow (runbook, DEV_GUIDE, ADR-49 amendment).
  Proven on synthetic worlds only; the real lock stays at count 1 and no real second access exists or is planned.

## From 16-39 (closure, full suites on the main checkout)

- No new gap item. The four logic-change fixes of the review round (CR-01, CR-02, WR-01, WR-05) were confirmed by the user at the 16-39 blocking checkpoint (reply "confirmed"); the
  WR-03 follow-up (the published report regenerated with small-strata suppression) was already done in `a40eddc`. Measured counts of the closing run (2026-10-22): src/ai 4500 passed,
  1 skipped, the known 218 `[rag-build]` failures and nothing else; experiments 818 passed, 1 skipped; backend 373 passed, 0 skipped; vitest 421; Playwright 20.

## From 16-02 (post-unlock closure, user decision at the card checkpoint)

- **RESOLVED by the Phase 16 gap plan (16-30..16-34)** (commits 3728852, 1c06b6c, 6cf1d48, 0d6fae7, 636bcf9, 62e5ded, 576db9d, d0e46a3 and the screenshot commit 195e4b1; the six cards re-applied at 16-33 with no test access, lock count 1; the user approved the re-captured screenshots at 16-34). Original item (opened at 16-02, extended at 16-29): The six registered cards were updated as shown by the dry
  runs, with this known presentation gap: the attention block on the V0 and V4 cards should (a) name its randomisation stage
  (`instance_encoder`, the pre-registered `encoder_and_head` flag-level stage, D-23) next to `randomisation_median_rho`, which
  today carries no stage name, and (b) also show the `attention_uv` rho (V0 -0.27, V4 -0.50, absolute value 0.497), which is in
  REPORT.md and `docs/vision-heldout-report.md` but not on any card. Fix: change the card builder
  (`wsi_ai.evaluation.heldout.held_out_card_block` and the `attention_summary` contract it consumes, with the 16-23
  `update_model_card.py` summary builder and the 16-10 validator), then **re-apply the six cards with
  `experiments/update_model_card.py`** (the before copy of the first update is kept, the after copy is rewritten). Route:
  `/gsd-plan-phase 16 --gaps` after verification. The cards stay as written until then; they say nothing false, they omit the
  stage name and the attention_uv value. No access is involved (the lock stays at 1; a card rewrite reads the run files only).
  **EXTENDED at 16-29 (user reply "approved + extend gap item (Recommended)", 2026-10-21):** (c) the UI attention lines (EN and
  VI frontend catalogue keys `modelcard.held_out.attention_randomisation` and `modelcard.held_out.attention_fold`) must label the
  bracket as the 95 % CI of the per-slide mean, not imply a CI of the median. Today they read "median rho = 0.013 (95 % CI -0.020
  to 0.051)" (the fold-stability line likewise, EN and VI), which reads as a CI of the median, while the interval is the 95 %
  patient-cluster bootstrap CI of the per-slide MEAN (REPORT.md and the card JSON label it correctly). This is a frontend
  catalogue (i18n) fix in addition to the card-builder fix above; the plan for it must keep the EN/VI catalogue parity test green
  and update the vitest fixtures that assert the lines. No access is involved.
  **16-29 extension also RESOLVED by the Phase 16 gap plan (16-30..16-34)** (UI lines 636bcf9, 62e5ded, 576db9d; screenshots 195e4b1).

## From 16-29 (closure, full experiments suite)

- **RESOLVED (`66a0d1a`, test-only; experiments suite now 795 passed, 1 skipped).** Both tests now snapshot the real path (existence, sha256 of each file, mtime) before the refused call and assert it identical after, through a new `real_path_state` helper in `test_evaluate_test.py` (reused by `test_heldout_report.py`). Original finding: the full experiments run (793 passed, 1 skipped, 2 failed, 39 min) fails two real-state guards that were true
  only while the test was unspent: `experiments/tests/test_evaluate_test.py::test_allow_synthetic_fixture_refuses_real_dirs` (line 462,
  `assert not real_locks.exists()` on the real eval-locks directory, which exists since the real unlock of 16-01) and
  `experiments/tests/test_heldout_report.py::test_publish_refuses_synthetic_run_and_passes_privacy_scan` (line 433, `assert not real_report.exists()` on
  `docs/vision-heldout-report.md`, which exists since the 16-02 publish). Both re-ran in isolation with the same result (deterministic). No product code is involved:
  both passed at the 16-24 pre-real baseline (795 passed, 1 skipped), nothing in the code under test changed since, and the first test's refusal assertions (exit 2, the
  message) pass before the failing line; the second test stops at its first assertion, before it exercises the refusal. Fix: snapshot the real path (existence, and size or hash
  when present) before the call and assert it is unchanged after, the pattern `real_dirs_unchanged` already uses. The src/ai, backend, frontend and Playwright suites
  are green (src/ai: exactly the 218 known failures).
