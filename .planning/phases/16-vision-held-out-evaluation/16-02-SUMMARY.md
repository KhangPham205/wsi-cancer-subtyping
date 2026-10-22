---
phase: 16-vision-held-out-evaluation
plan: 02
subsystem: evaluation
tags: [real-data, main-checkout, report-publish, model-card-update, user-approval, phase-18-input, d-30, d-34, d-37, evv-02, evv-03, test-accessed-1]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-01 THE unlock (run 20261021-0558_heldout_74321782, access 1) and 16-28 the attention checks under that access (count stays 1)"
  - phase: 16-vision-held-out-evaluation
    provides: "16-23 update_model_card.py (weights-bound, atomic, before and after copies), 16-22 heldout_report.py (report and --publish), 16-14 backend held-out projection and the real evaluated-card test"
provides:
  - "REPORT.md in the git-ignored run directory 20261021-0558_heldout_74321782 (14 sections, 30,692 bytes) and the committed aggregates-only docs/vision-heldout-report.md (30,473 bytes, Phase 18 input)"
  - "Six registered cards (V0-V5) at model-card/1.2, held_out_test.status evaluated, test_access_count 1, rerun_count 0, label 'held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))'; V0 and V4 carry attention_checks, V1-V3 and V5 carry null with a reason"
  - "Before and after copies of every card under <run>/model_cards/; checkpoint.json and the weights unchanged"
  - "test_phase10_real_heatmap.py follows the read-only held-out lock; the full backend suite is 368 passed, 0 skipped"
  - "The user's gap item (card attention block: name the randomisation stage, show attention_uv rho, then re-apply the six cards) recorded for the post-verification gap plan"
affects: [16-29 closure and UI evidence on the evaluated real cards, Phase 16 gap plan (card attention block; 16-20 second-access path), Phase 17, Phase 18 report and consumers of docs/vision-heldout-report.md]

actuals:
  tokens: 8500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "A real-card test follows the held-out lock read-only: the expected status and wording are derived from the lock access count (0 gives exactly 'not yet evaluated', from 1 the evaluated D-01 wording with the same count), never from a hard-coded state"
    - "Card updates by full weights hash, V4 (the deployed model) first, one run per card, each keeping its before copy; the registered cards are verified against a sha256 snapshot taken before the first write"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-02-SUMMARY.md"
    - "docs/vision-heldout-report.md (commit 3dc8e60)"
  modified:
    - "src/backend/tests/test_phase10_real_heatmap.py (commit 4fa30c3, test-only, outside the plan's declared files, documented Rule 3 deviation)"
    - ".planning/phases/16-vision-held-out-evaluation/deferred-items.md"
  git-ignored-outputs:
    - "run directory 20261021-0558_heldout_74321782: REPORT.md and model_cards/<model_id>.before.json and .after.json for the six ids"
    - "the registered model_card.json of each of V0, V1, V2, V3, V4 and V5 (git-ignored registry) (replaced in place; before copies kept in the run)"

key-decisions:
  - "16-02: the user approved the six card updates with a gap item; reply recorded verbatim at Task 2: \"approve + gap item (Recommended)\" (option approve, no shortcut-review note because the shortcut review was not triggered)"
  - "Gap item for the post-verification gap plan: the card's attention block should name its randomisation stage (instance_encoder / encoder_and_head) and also show the attention_uv rho; after that card-builder fix, re-apply the six cards with update_model_card.py"
  - "The Phase 10 real heatmap test now follows the read-only lock instead of asserting 'not yet evaluated' (reusing expected_held_out_status and real_test_lock_access_count from test_phase7_real_tcga); the assertion is not weakened: at count 1 it requires the evaluated wording with 'test accessed 1 time(s)'"

patterns-established:
  - "Post-unlock closure order: render report, publish aggregates, user approval of the dry-run cards, update the cards deployed model first, real tests, lock re-read after every step"

requirements-completed: [EVV-02, EVV-03]

coverage:
  - id: D1
    description: "REPORT.md rendered in the run and the aggregates-only docs/vision-heldout-report.md published and committed: 'test accessed 1 time(s)' x7, 'not comparable' x63, no TCGA barcodes, privacy scan and check_heldout_text clean, attention table labels the CI as the CI of the mean, shortcut review not triggered"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "Task 1 verify command (REPORT.md exists; 'test accessed 1 time(s)' and 'not comparable' in the published file; scan_public_payload(forbid_internal_ids=True) empty; check_heldout_text) exit 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "The user approved the six model-card updates after seeing every dry-run card and the shortcut status (reply recorded verbatim)"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "A consent decision (T-16-99); there is no automated check of consent, the verbatim reply is the audit record"
  - id: D3
    description: "All six registered cards are model-card/1.2 with held_out_test.status evaluated and test_access_count 1, loaded through load_model_card; before and after copies exist; checkpoint.json and the weights are unchanged"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "Task 3 verify command (load_model_card on the six ids, schema model-card/1.2, status evaluated, count 1) -> six cards ok; update_model_card.py x6 exit 0"
        status: pass
    human_judgment: false
  - id: D4
    description: "The real backend tests pass without skipping on the evaluated cards, including the real evaluated-card test, the real V0 and the real V4 prediction tests"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_registered_deployed_card_evaluated_access_count_1"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_phase7_real_tcga.py#test_real_v0_prediction_on_dev_slide"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_phase9_real_tcga.py#test_real_v4_prediction_on_dev_slide"
        status: pass
    human_judgment: false
  - id: D5
    description: "The Phase 10 real heatmap test follows the read-only lock and the full backend suite is green (368 passed, 0 skipped)"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase10_real_heatmap.py#test_real_v0_dev_slide_renders_aligned_through_every_backend_route"
        status: pass
      - kind: other
        ref: "cd src/backend && .venv/bin/python -m pytest -> 368 passed in 133.31 s"
        status: pass
    human_judgment: false
  - id: D6
    description: "The held-out lock still reports access_count 1 after every step and git status over the data tree prints nothing"
    requirement: EVV-02
    verification:
      - kind: other
        ref: "test_lock status on the frozen CV split, filtered for the line access_count 1"
        status: pass
    human_judgment: false
  - id: D7
    description: "The gap item (card attention block names its randomisation stage and shows attention_uv rho; re-apply the six cards afterwards) is recorded in this SUMMARY, deferred-items.md and STATE.md"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "A hand-off to the post-verification gap plan; nothing executes it yet, so only the planner and the user can judge that it is carried"

duration: 17min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 02: Post-unlock closure Summary

**The held-out report is published as an aggregates-only committed file and all six registered cards (V0-V5) now carry the evaluated held-out block at model-card/1.2 with "test accessed 1 time(s)"; V4, the deployed model, reads ROC-AUC 0.8267 (95 % CI 0.6533-0.9600) on 30 patients from 5 institutions, a held-out estimate that cannot rank variants.**

## Performance

- **Duration:** 17 min wall clock (07:25Z to 07:42Z), including the wait for the user's reply at the card checkpoint
- **Tasks:** 3 (a tracer, a blocking-human decision, an auto task)
- **Files modified:** 2 tracked files by task commits (`docs/vision-heldout-report.md` created, `test_phase10_real_heatmap.py` edited); 6 git-ignored registry cards replaced

## Accomplishments

- **Task 1: report and publish (tracer, `3dc8e60`).** `heldout_report.py --run-dir 20261021-0558_heldout_74321782` and `--publish` both exited 0. REPORT.md (git-ignored) is 30,692 bytes with 14 sections (Header; Held-out results V0-V5; CV versus held-out; Descriptive comparisons; Calibration; Strata; Attention checks and caveats; Paper comparison; Small-n; Deviations and reruns; Limitations; Shortcut review; Disclosure; Provenance). The published copy is 30,473 bytes and aggregates only: "test accessed 1 time(s)" appears 7 times, "not comparable" 63 times, there is no TCGA barcode (only the cohort name "TCGA-NSCLC"), and the privacy scan and `check_heldout_text` are clean. The attention table labels the interval as the interval of the mean; the `attention_uv` rows are shown plainly (V0 -0.270, V4 -0.497); the shortcut review was not triggered. The tracer verify passed before the commit, so the later tasks went ahead.
- **Task 2: six dry runs shown, user approved with a gap item.** See below.
- **Task 3: six real card updates.** `update_model_card.py --run-dir 20261021-0558_heldout_74321782 --model-id <id>` (no `--dry-run`, no `--shortcut-review-note`) was run for V4 first, then V0, V1, V2, V3 and V5. All six exited 0, each printing `schema model-card/1.2`, `test_access_count 1`, `rerun_count 0` and the line `Held-out test accessed 1 time(s)`. V4 and V0 reported `attention_checks true`; V1, V2, V3 and V5 reported `attention_checks false` (null with the reason "attention checks were not run for V<n> (they ran for V0, V4)").
  - **Before and after copies.** `<run>/model_cards/<model_id>.before.json` and `.after.json` exist for all six. Each before copy has the same sha256 as the registered card in the snapshot taken before the first write; each after copy has the same sha256 as the card now registered.
  - **Checkpoint and weights unchanged.** The CLI hashes `checkpoint.json` and the weights before and after each replace (exit 0 means unchanged); independently, each registered weights file still hashes to the `weights_sha256` of its `checkpoint.json` (V0 dd5681a1820a, V1 8ffa26551d31, V2 deef5c8eb58e, V3 e51d84ac94eb, V4 1d7b92f4cc49, V5 8b275c759b34 as 12-hex prefixes).
  - **Task 3 verify.** The six cards load at `model-card/1.2` with status evaluated and count 1 ("six cards ok"). Real backend tests: 9 passed, 0 skipped across `test_phase16_heldout_card.py` (7), `test_phase7_real_tcga.py` (1) and `test_phase9_real_tcga.py` (1). `test_registered_deployed_card_evaluated_access_count_1` is **PASSED, not skipped** (it skipped in 16-14 while the lock read 0). The lock reads `"access_count": 1`; `git status --porcelain` over the data tree prints nothing.

## Task 2: dry-run summaries shown to the user (all six exit 0, nothing written)

Every card: `model-card/1.2`, status evaluated, label "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))", access count 1, rerun count 0, `shortcut_review_required` false (threshold 0.95), `shortcut_review` null.

| Model | Card change | Held-out ROC-AUC (95 % CI) | Attention block |
|-------|-------------|----------------------------|-----------------|
| V4 (deployed, frozen:V4 1d7b92f4cc49) | 1.1 to 1.2 | 0.8267 (0.6533-0.9600) | randomisation_median_rho 0.0131 [-0.0200, 0.0511]; deletion_d_q10 0.1830 [0.0723, 0.3002]; fold_stability_median_rho 0.7044 [0.6385, 0.7396] |
| V0 (frozen:V0 dd5681a1820a) | 1.0 to 1.2 | 0.7156 (0.5111-0.8844) | -0.0057 [-0.0108, 0.0576]; 0.1197 [0.0321, 0.2093]; 0.5596 [0.5153, 0.6034] |
| V1 | to 1.2 | 0.8133 (0.6311-0.9600) | null, "attention checks were not run for V1 (they ran for V0, V4)" |
| V2 | to 1.2 | 0.8578 (0.7021-0.9733) | null, same reason form |
| V3 | to 1.2 | 0.8133 (0.6354-0.9556) | null, same reason form |
| V5 | to 1.2 | 0.7956 (0.6089-0.9467) | null, same reason form |

**Finding presented with the decision.** The card's `randomisation_median_rho` is the pre-registered `instance_encoder` (`encoder_and_head`) stage (the D-23 flag level), but the card does not name the stage; and the `attention_uv` rho (V0 -0.27, V4 -0.50, absolute value 0.497) is not on the cards (it is in REPORT.md and the published docs).

**User reply, verbatim:** "approve + gap item (Recommended)"

Meaning, as executed: proceed exactly as the option "approve" (no shortcut note), and record a gap item for the post-verification gap plan: the card's attention block should name its randomisation stage (instance_encoder / encoder_and_head) and also show the attention_uv rho; after that card-builder fix, re-apply the six cards with `update_model_card.py`. The gap item is recorded in this SUMMARY (key-decisions and the hand-offs below), in `.planning/phases/16-vision-held-out-evaluation/deferred-items.md` and as an OPEN bullet in STATE.md's Blockers/Concerns next to the 16-20 second-access item.

## Task Commits

1. **Task 1: Render REPORT.md and publish docs/vision-heldout-report.md (tracer)** - `3dc8e60` (docs; the published file alone)
2. **Task 2: Approve the six model-card updates** - no commit (decision recorded here)
3. **Task 3: Update the six cards and run the real backend tests** - no tracked file changes (the registry is git-ignored); the one tracked change of the task is the documented Phase 10 test fix `4fa30c3` (test)

**Plan metadata:** the docs commit that carries this file, deferred-items.md, STATE.md and ROADMAP.md (plus REQUIREMENTS.md when it changed).

## Files Created/Modified

- `docs/vision-heldout-report.md` - the aggregates-only published held-out report (Phase 18 input)
- `src/backend/tests/test_phase10_real_heatmap.py` - the real V0 screening and card assertions follow the lock read-only (helper `_assert_held_out_text_follows_lock`)
- `.planning/phases/16-vision-held-out-evaluation/deferred-items.md` - 16-14 item marked resolved; the 16-02 gap item added
- Git-ignored: REPORT.md, the twelve before and after card copies, the six registry cards

## Decisions Made

See `key-decisions`. In short: the user approved all six updates and asked for a gap item rather than a card rebuild before the update (the cards are valid and honest as written, only less informative than the report); the Phase 10 real test was made lock-following rather than relaxed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Phase 10 real heatmap test asserted the V0 card "not yet evaluated"**
- **Found during:** Task 3 (the full backend suite, run after the six updates; 367 passed, 1 failed)
- **Issue:** `src/backend/tests/test_phase10_real_heatmap.py` (the screening summary text at the first assertion, the card body at the second) compared the real V0 card text with `HELD_OUT_NOT_EVALUATED`. The real card now carries the evaluated block, so the test failed exactly as 16-14 and 16-23 had predicted (logged in `deferred-items.md` and handed to this plan). It was the only failure of the suite and the file is outside the plan's declared files.
- **Fix:** test-only. The assertions follow the real lock read-only with `expected_held_out_status` and `real_test_lock_access_count` from `test_phase7_real_tcga.py` (the same helpers as `test_phase16_heldout_card.py`). At 0 accesses the text must equal `HELD_OUT_NOT_EVALUATED`; from 1 it must differ from it, start with "Held-out test (site-disjoint;", contain "test accessed 1 time(s)" (the live count) and "ROC-AUC", and the card body status must equal the expected status. Not weakened; no product code touched.
- **Files modified:** `src/backend/tests/test_phase10_real_heatmap.py`
- **Verification:** the test alone passes; the full backend suite: 368 passed, 0 skipped (133 s); `ruff check` clean on the file.
- **Committed in:** `4fa30c3`

---

**Total deviations:** 1 auto-fixed (1 blocking, test-only, pre-announced by 16-14 and 16-23)
**Impact on plan:** None on behaviour; the known follow-up was closed here as handed over.

## Issues Encountered

- The first full-suite run after the card updates failed in the Phase 10 test above (expected); nothing else failed.
- `pytest -q -v` collapses the per-test lines (the project config adds `-q`); the named PASSED lines were obtained with `-o addopts=""`.
- Frontend checks: **skipped by design.** No frontend test reads the real registry: Playwright starts two backends on isolated temporary roots with seeded synthetic cards (`global.setup.ts` sets every `WSI_*` directory under its own root) and `api.test.ts` only uses a model id string as mock data. The UI evidence on the evaluated real cards is a 16-29 item.

## Verification

- Preconditions (read only): lock `access_count 1`; the six registered cards matched the before snapshot; `git status --porcelain` clean.
- Task 1 verify exit 0; Task 3 verify exit 0 (cards, 9 real tests, lock); `git status --porcelain` over the git-ignored data and run trees prints nothing before and after.
- Full backend suite: first run 367 passed, 1 failed (the expected Phase 10 test); after `4fa30c3`: **368 passed, 0 skipped**, versus the 367 passed plus 1 skipped baseline (the skip became a pass).
- The lock was never touched: no `evaluate_test.py` stage, `--confirm-unlock`, `--new-test-access` or `--rerun` was run; nothing was fitted, tuned or re-selected from the results.
- Run logs are kept in the session scratchpad (`16-02-backend-suite-1.txt`, `16-02-backend-suite-2.txt`, `16-02-task3-verify.txt`, `real_<V0..V5>.out`).

## Known Stubs

None.

## Threat Flags

None. The only write surfaces are the ones the plan's threat model covers: the committed report (T-16-98: scanned, aggregates only) and the registered cards (T-16-99: user approval and dry runs before the write; T-16-100: full-weights binding, verified again by hashing every registered weights file against its checkpoint record).

## Hand-offs

- **16-29 (closure).** Take the UI evidence on the now-evaluated real cards: the AnalysisPanel and the Screening model card for V4 (deployed) and V0 must show the held-out ROC-AUC with its interval and "test accessed 1 time(s)" (the backend serves them: `GET /api/models` reports `held_out_test_status` evaluated for all six). The frontend suites use seeded synthetic cards, so this is a real-card screenshot or read, not a test rerun. Report EVV-02 (results in the report and cards) and EVV-03 (report and cards at the L level, UI evidence pending) with these commits: `3dc8e60`, `4fa30c3`, and the lock at count 1.
- **Gap item (post-verification gap plan, user-approved).** The card's attention block should name its randomisation stage (instance_encoder / encoder_and_head, the D-23 flag level) and also show the attention_uv rho (V0 -0.27, V4 -0.50, |rho| 0.497); after that card-builder fix (`held_out_card_block` / `attention_summary` contract, `update_model_card.py` summary, the 16-10 validator), re-apply the six cards with `update_model_card.py`. No access is involved. Also in deferred-items.md and STATE.md.
- **16-20 second-access gap (OPEN, user decision 2026-10-21: gap plan later).** A run dir for a second test access cannot be prepared after access 1; `/gsd-plan-phase 16 --gaps` adds a spent-lock `--new-test-access --reason` path to preflight, seed-refits and freeze. Unchanged by this plan.
- **EVV traceability.** EVV-01 (the unlock, 16-01), EVV-02 (results in `docs/vision-heldout-report.md` and the cards, this plan) and EVV-03 (report, cards, API; this plan, with UI evidence in 16-29). Phase 18 consumers read `docs/vision-heldout-report.md` and the evaluated cards: V4 0.8267 (0.6533-0.9600), V0 0.7156 (0.5111-0.8844) on 30 patients from 5 institutions; the held-out numbers are descriptive and not comparable across variants (n about 30, wide intervals; the shortcut review was not triggered).

## Self-Check: PASSED

- `docs/vision-heldout-report.md` exists; commits `3dc8e60` and `4fa30c3` exist (`git log --grep="(16-02)"`).
- The six registered cards load at `model-card/1.2`, evaluated, count 1; twelve before and after copies exist; the lock reads count 1; `git status --porcelain` over the data tree is empty.
- Every task acceptance criterion re-run and passing; the plan-level verification (Task 1 and Task 3 verify, lock count 1) is green; full backend suite 368 passed, 0 skipped.
- The text of this SUMMARY was scanned with `scan_public_payload({'body': text}, forbid_internal_ids=True)`: 0 findings (path-like repo paths were reworded first); `check_heldout_text` passes.
