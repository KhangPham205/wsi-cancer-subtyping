---
phase: 17-rag-safety-systems-evaluation
plan: 07
subsystem: evaluation
tags: [statistics-delegation, r-36, kappa, headline-rule, bm25, d-17, d-21, d-27, d-31, f-05]

requires:
  - phase: 05-evaluation-harness
    provides: "wsi_ai.evaluation.stats (cluster_bootstrap, paired_permutation_test, holm_adjust, mcnemar_exact) and uncertainty.wilson_interval (05-13)"
  - phase: 11-knowledge-base
    provides: "wsi_ai.text.normalize.fold (11-02)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-05 dynamic import guard (covers the three new modules); 17-06 (value, reason) convention"
provides:
  - "wsi_ai.evaluation.rag_stats: group_mean_scores, paired_group_delta, holm_family, wilson95, mcnemar_paired, phase5_kwargs (F-05 name mapping); aggregation only, no resampling code"
  - "wsi_ai.evaluation.agreement: cohen_kappa, quadratic_weighted_kappa, agreement_report (item-bootstrap CI via stats.cluster_bootstrap), headline_choice, HEADLINE_MIN_KAPPA 0.60, HEADLINE_MIN_N 30"
  - "wsi_ai.evaluation.bm25: tokenize, BM25Index (Okapi, k1 1.2, b 0.75, ties by chunk_id), the optional B0 baseline"
affects: [17-15, 17-24, 17-26, 17-27, 17-35, every Phase 17 plan that compares systems, scores evaluators against humans or runs B0]

actuals:
  tokens: 9200
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Delegation through the module (stats.cluster_bootstrap(...)), so a spy on the Phase 5 module sees every call"
    - "Integer-arithmetic kappa (chance agreement compared exactly), so a kappa of exactly 0.60 lands on the headline boundary"
    - "AST self-test for a no-resampling-code rule, with a second test proving the scan detects each forbidden form"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/rag_stats.py
    - src/ai/wsi_ai/evaluation/agreement.py
    - src/ai/wsi_ai/evaluation/bm25.py
    - src/ai/tests/test_eval_rag_stats.py
    - src/ai/tests/test_eval_agreement.py
    - src/ai/tests/test_eval_bm25.py
  modified: []

key-decisions:
  - "paired_group_delta takes an optional permutation_seed (default: seed) and phase5_kwargs returns both seeds, so seeds.bootstrap and seeds.permutation map to separate Phase 5 calls (F-05); no stats.py or uncertainty.py edit was needed"
  - "The CI key is ci95 for confidence 0.95 and ci<percent> otherwise; groups present on one side only are counted in n_excluded and never compared"
  - "A kappa is undefined (None, 'single_category') exactly when chance agreement is 1 (both raters on one category throughout); two raters that each use a different single category give kappa 0, not undefined"
  - "agreement_report prevalence is per category and per rater (rater_1, rater_2); the confusion matrix has the first rater in rows, in the declared (binary: sorted seen; ordinal: 1-5) category order"
  - "BM25 scores each distinct query term once, returns only documents with a positive score and orders ties by chunk_id ascending"

patterns-established:
  - "Tracer gate in auto-mode form by the user's earlier choice: after the tracer commit its verify was re-run before the expansion tasks"

requirements-completed: []

coverage:
  - id: D1
    description: "Item scores become group means before any test; the paired delta carries a Phase 5 cluster-bootstrap CI (cluster = group_id, seeded) and a Phase 5 paired permutation p-value (exact 0.0625 at 5 groups, Monte Carlo with the +1 correction at 20)"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_stats.py#test_group_average_before_test, #test_permutation_delegated_to_phase5_exact_n5_min_p_0625, #test_permutation_mc_plus_one_via_phase5, #test_cluster_bootstrap_delegated_group_id_seeded"
        status: pass
    human_judgment: false
  - id: D2
    description: "Holm, Wilson and McNemar reach Phase 5 through spies; rag_stats.py contains no resampling code (AST scan, itself tested for detection)"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_stats.py#test_holm_wilson_mcnemar_delegated, #test_rag_stats_contains_no_resampling_code, #test_ast_check_detects_the_forbidden_forms"
        status: pass
    human_judgment: false
  - id: D3
    description: "Cohen's kappa 0.40 on the textbook table, quadratic-weighted kappa 26/37 on a hand-computed 1-5 example, (None, 'single_category') when undefined, and a report with raw agreement, prevalence, confusion, n and a B=2000 seed-1337 item-bootstrap CI"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_agreement.py#test_cohen_kappa_textbook, #test_quadratic_weighted_kappa_hand, #test_kappa_undefined_single_category_reason, #test_raw_agreement_and_prevalence_reported, #test_agreement_report_default_bootstrap_is_b2000_seed_1337"
        status: pass
    human_judgment: false
  - id: D4
    description: "The D-31 headline rule is one function: automatic iff kappa >= 0.60 and n >= 30 (0.60 with n 30 automatic; 0.5999, n 29 and an undefined kappa are human)"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_agreement.py#test_headline_rule_boundary_kappa_060_n30_unit"
        status: pass
    human_judgment: false
  - id: D5
    description: "B0 BM25 matches the hand formula within 1e-9, folds NFC/NFD Vietnamese input to the same tokens, orders ties by chunk_id and adds no dependency"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_bm25.py#test_bm25_hand_computed_toy, #test_bm25_vi_tokens_folded, #test_bm25_ties_ordered_by_chunk_id"
        status: pass
    human_judgment: false

duration: ~10 min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 07: Statistics delegation, agreement and B0 Summary

**Group aggregation that hands every CI, p-value, Holm, McNemar and Wilson call to Phase 5 (AST-checked to hold no resampling code), Cohen and quadratic-weighted kappa with an item-bootstrap report and the pre-registered kappa >= 0.60 and n >= 30 headline rule, and a hand-verified Okapi BM25 baseline with no new dependency.**

## Performance

- **Duration:** ~10 min
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files:** 6 created, 0 modified (plus this SUMMARY)
- **Commits:** 5 task commits

## Accomplishments

- `rag_stats.py` averages item scores to `group_id` means (None and non-finite values excluded and counted) and calls `stats.cluster_bootstrap` (cluster = `group_id`), `stats.paired_permutation_test`, `stats.holm_adjust`, `stats.mcnemar_exact` and `uncertainty.wilson_interval` through their modules; `phase5_kwargs(cfg)` is the one place config names become Phase 5 parameter names. Phase 5 modules are untouched.
- `agreement.py` gives kappa values that match the textbook (0.40) and a hand-computed weighted example (26/37), and a report with the item-bootstrap CI delegated to Phase 5; `headline_choice` encodes D-31 in one function.
- `bm25.py` reproduces a hand-written BM25 score within 1e-9 on a three-document Vietnamese toy and treats NFD and NFC input identically.
- All three modules are covered by the 17-05 import guard with no edit to it (26 passed together with the new tests).

## Task Commits

1. **Task 1 (tracer): group aggregation delegating to Phase 5** - `b2b89ea` (feat)
2. **Task 2 (TDD):** `64709fc` (test, RED: collection fails, module missing) then `7113d93` (feat, GREEN)
3. **Task 3 (TDD):** `8dd6849` (test, RED: collection fails, module missing) then `fcbea27` (feat, GREEN)

**Tracer gate:** ran in auto-mode form by the user's earlier choice "Approved, no more stops" (given at 17-05). After `b2b89ea` the tracer verify (`tests/test_eval_rag_stats.py`) was re-run: 10 passed. Tasks 2 and 3 then started.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/rag_stats.py` - aggregation and delegation, F-05 mapping
- `src/ai/wsi_ai/evaluation/agreement.py` - kappa statistics, report, headline rule
- `src/ai/wsi_ai/evaluation/bm25.py` - B0 baseline
- `src/ai/tests/test_eval_rag_stats.py` - 10 tests (the 6 planned plus group-mean split, unpaired groups, phase5_kwargs and an AST-detection self-test)
- `src/ai/tests/test_eval_agreement.py` - 8 tests (the 5 planned plus category validation, default B2000/seed 1337, ordinal and undefined reports)
- `src/ai/tests/test_eval_bm25.py` - 4 tests (the 3 planned plus edge cases)

## Decisions Made

See key-decisions. No architectural decisions.

## Deviations from Plan

None - plan executed exactly as written. Additions beyond the plan (the `permutation_seed` argument that lets the two config seeds stay separate, the `ci<percent>` key rule, extra tests) are strictness, not changes of scope.

## Issues Encountered

- One test regex of mine expected the word "category" in the out-of-category error text while the first message only said "categories"; the message was reworded to contain both (fixed inside Task 2 before its GREEN commit).
- `requirements.ready-ids` held EVR-01, EVR-02 and EVR-03 back (0/3 ready: later Phase 17 plans declare them too), so no requirement was marked complete (`requirements-completed: []`) and `requirements.mark-complete` was not called.

## Known Stubs

None.

## Threat Flags

None. T-17-07-01 (second resampling implementation) is mitigated by delegation, spies and the AST test; T-17-07-02 (item-level n) by group means before any test (`test_group_average_before_test`); T-17-07-03 (unvalidated evaluator as headline) by the boundary tests of `headline_choice`.

## Next Phase Readiness

Ready for 17-15 and the later scoring plans. They call `group_mean_scores` then `paired_group_delta(**phase5_kwargs(cfg))` per family and `holm_family` per metric; the item-level exclusion counts (`n_excluded` from `group_mean_scores`) are theirs to record next to each result.

## Self-Check: PASSED

- Files exist: rag_stats.py, agreement.py, bm25.py, test_eval_rag_stats.py, test_eval_agreement.py, test_eval_bm25.py.
- Commits found in git log: b2b89ea, 64709fc, 7113d93, 8dd6849, fcbea27.
- Plan verification: `pytest tests/test_eval_rag_stats.py tests/test_eval_agreement.py tests/test_eval_bm25.py` (22 passed) and with `tests/test_eval_import_guard.py` (26 passed); `git diff --name-only` on stats.py, uncertainty.py and pyproject.toml prints nothing.
